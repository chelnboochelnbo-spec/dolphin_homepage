import { createHash } from 'node:crypto';

export const SITE = 'https://www.bardolphin-kanazawa.com';
const ID = /^\d{5,32}(?:_\d{5,32})?$/;
const HEX = /^[a-f0-9]{64}$/;
export const hash = value => createHash('sha256').update(value).digest('hex');
const fail = code => { throw new Error(code); };
const requireThat = (condition, code) => { if (!condition) fail(code); };
const isObject = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const TOKYO = /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?\+09:00$/;
const MAX_JPG = 8_000_000;

function tokyo(value) {
    requireThat(typeof value === 'string' && TOKYO.test(value), 'invalid_japan_time');
    const date = new Date(value);
    requireThat(Number.isFinite(+date), 'invalid_japan_time');
    const local = new Date(+date + 9 * 3600_000).toISOString().slice(0, 19);
    requireThat(local.startsWith(value.slice(0, -6)), 'invalid_japan_time');
    return +date;
}

export function validateApproval(raw) {
    requireThat(isObject(raw) && raw.schema === 1 && raw.approved === true, 'approval_missing');
    requireThat(Object.keys(raw).every(key => ['schema','approved','approvalRef','eventUrl','slot','channels','caption','imageUrl','imageSha256','publishAt','expiresAt'].includes(key)), 'unexpected_approval_fields');
    requireThat(typeof raw.approvalRef === 'string' && /^[\w:.-]{6,160}$/.test(raw.approvalRef), 'invalid_approval_reference');
    requireThat(typeof raw.eventUrl === 'string' && raw.eventUrl.startsWith(SITE), 'invalid_event_url');
    const event = raw.eventUrl.slice(SITE.length).match(/^\/events\/(\d{4}-\d{2}-\d{2}_[a-z0-9_-]+)\/$/i);
    requireThat(event, 'invalid_event_url');
    requireThat(typeof raw.slot === 'string' && /^(announcement|correction-[1-9]\d{0,2})$/.test(raw.slot), 'invalid_slot');
    requireThat(Array.isArray(raw.channels) && raw.channels.length >= 1 && raw.channels.length <= 2 &&
        raw.channels.every(v => ['instagram','facebook'].includes(v)) && new Set(raw.channels).size === raw.channels.length, 'invalid_channels');
    requireThat(typeof raw.caption === 'string' && raw.caption.trim().length && raw.caption.length <= 2200, 'invalid_caption');
    requireThat(typeof raw.imageUrl === 'string' && raw.imageUrl.startsWith(SITE) &&
        /^\/assets\/(?:[a-zA-Z0-9_-]+\/)+[a-zA-Z0-9_-]+\.jpe?g$/i.test(raw.imageUrl.slice(SITE.length)), 'invalid_jpg_url');
    requireThat(typeof raw.imageSha256 === 'string' && HEX.test(raw.imageSha256), 'invalid_image_hash');
    const publishMs = tokyo(raw.publishAt);
    const expiresMs = tokyo(raw.expiresAt);
    const last = tokyo(event[1].slice(0, 10) + 'T23:59:59+09:00');
    requireThat(publishMs < expiresMs && expiresMs <= last, 'invalid_publication_window');
    const key = hash(event[1].toLowerCase() + ':' + raw.slot);
    const fingerprint = hash(JSON.stringify([raw.approvalRef, raw.eventUrl, raw.slot, raw.caption, raw.imageUrl,
        raw.imageSha256, [...raw.channels].sort(), raw.publishAt, raw.expiresAt]));
    return { ...raw, key, fingerprint, publishMs, expiresMs };
}

export async function preflight(approval, fetcher = fetch) {
    const get = async url => {
        let r;
        try { r = await fetcher(url, {redirect:'error', signal:AbortSignal.timeout(15000)}); }
        catch { fail('public_asset_unavailable'); }
        requireThat(r.ok && r.body, 'public_asset_unavailable');
        return r;
    };
    const event = await get(approval.eventUrl);
    requireThat(event.headers.get('content-type')?.startsWith('text/html'), 'event_is_not_html');
    requireThat(+(event.headers.get('content-length') ?? 0) < 1_000_000, 'event_html_too_large');
    const html = await event.text();
    const urlMeta = (html.match(/<meta\b[^>]*>/gi) ?? []).find(tag => /\bproperty\s*=\s*["']og:url["']/i.test(tag));
    const canonical = urlMeta?.match(/\bcontent\s*=\s*(["'])(.*?)\1/i)?.[2];
    requireThat(canonical === approval.eventUrl, 'event_canonical_mismatch');
    const image = await get(approval.imageUrl);
    const contentType = image.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
    requireThat(contentType === 'image/jpeg' && +(image.headers.get('content-length') ?? 0) <= MAX_JPG, 'invalid_jpg_response');
    const reader = image.body.getReader();
    let size = 0;
    const chunks = [];
    try {
        while (true) {
            const {done, value} = await reader.read();
            if (done) break;
            size += value.length;
            requireThat(size <= MAX_JPG, 'jpg_too_large');
            chunks.push(Buffer.from(value));
        }
    } finally {
        await reader.cancel().catch(() => {});
    }
    const bytes = Buffer.concat(chunks);
    requireThat(bytes.length >= 4 && bytes[0] === 255 && bytes[1] === 216 &&
        bytes.at(-2) === 255 && bytes.at(-1) === 217, 'invalid_jpg_signature');
    requireThat(hash(bytes) === approval.imageSha256, 'image_changed_since_approval');
}

export function metaClient(env, fetcher = fetch) {
    const domain = 'https://graph.facebook.com/';
    const version = env.META_GRAPH_VERSION;
    requireThat(/^v\d{2}\.0$/.test(version ?? ''), 'invalid_graph_version');
    const ig = env.META_IG_USER_ID;
    const expectedPage = '586660311198862';
    const username = 'dolphin_kanazawa';
    const token = env.META_PAGE_ACCESS_TOKEN;
    requireThat(ID.test(ig ?? '') && !ig.includes('_') && token?.length > 20 && !/[\r\n]/.test(token), 'missing_meta_credentials');
    async function call(path, fields, method = 'GET') {
        const u = new URL(version + '/' + path, domain);
        let r, payload;
        const params = new URLSearchParams(fields);
        const headers = {Authorization:'Bearer ' + token};
        if (method === 'GET') u.search = params;
        try {
            r = await fetcher(u, {method, headers, redirect:'error', signal:AbortSignal.timeout(18000),
                ...(method === 'POST' && {body:params})});
            payload = await r.json();
        } catch { fail('meta_response_unavailable'); }
        if (!r.ok || payload?.error) {
            const code = payload?.error?.code;
            fail('meta_http_' + r.status + (Number.isSafeInteger(code) ? '_code_' + code : ''));
        }
        return payload;
    }
    const positiveId = value => {
        requireThat(typeof value === 'string' && ID.test(value), 'meta_missing_publication_id');
        return value;
    };
    return {
        async verifyAccount(channels) {
            const page = await call('me', {fields:'id'});
            requireThat(page.id === expectedPage, 'wrong_facebook_page');
            if (channels.includes('instagram')) {
                const linked = await call(expectedPage, {fields:'instagram_business_account'});
                requireThat(linked.instagram_business_account?.id === ig, 'wrong_instagram_link');
                const owner = await call(ig, {fields:'id,username'});
                requireThat(owner.id === ig && owner.username === username, 'wrong_instagram_account');
            }
        },
        async prepareInstagram(post) {
            const container = await call(ig + '/media', {image_url:post.imageUrl, caption:post.caption}, 'POST');
            const id = positiveId(container.id);
            for (let attempt = 0; attempt < 5; attempt++) {
                const status = await call(id, {fields:'status_code'});
                if (status.status_code === 'FINISHED') return id;
                requireThat(status.status_code === 'IN_PROGRESS', 'instagram_container_not_ready');
                if (attempt < 4) await new Promise(r => setTimeout(r, 15000));
            }
            fail('instagram_container_processing_timeout');
        },
        async publish(channel, post, container) {
            if (channel === 'instagram') {
                const response = await call(ig + '/media_publish', {creation_id:positiveId(container)}, 'POST');
                return {id:positiveId(response.id), object:'media'};
            }
            const response = await call(expectedPage + '/photos',
                {url:post.imageUrl, caption:post.caption, published:'true'}, 'POST');
            return response.post_id ? {id:positiveId(response.post_id),object:'post'} :
                {id:positiveId(response.id),object:'photo'};
        },
        async verifyPublication(channel, receipt) {
            const fields = channel === 'instagram' ? 'id,permalink' : receipt.object === 'post' ? 'id,permalink_url' : 'id,link';
            const item = await call(positiveId(receipt.id), {fields});
            const permalink = item.permalink ?? item.permalink_url ?? item.link;
            requireThat(item.id === receipt.id && typeof permalink === 'string', 'post_not_verified');
            const url = new URL(permalink);
            const base = channel === 'instagram' ? 'instagram.com' : 'facebook.com';
            requireThat(url.protocol === 'https:' && (url.hostname === base || url.hostname === 'www.' + base || url.hostname === 'm.' + base), 'invalid_post_permalink');
            return url.href;
        }
    };
}

const channelRecord = (saved, fingerprint) => {
    if (!saved) return null;
    requireThat(saved.schema === 1 && saved.fingerprint === fingerprint, 'approval_conflict_stop');
    requireThat(['in_flight','accepted','verified'].includes(saved.status), 'invalid_journal');
    if (saved.status !== 'in_flight') {
        requireThat(isObject(saved.receipt) && ID.test(saved.receipt.id ?? '') &&
            ['media','photo','post'].includes(saved.receipt.object), 'invalid_journal');
    }
    return saved;
};

export async function runApproved(raw, deps = {}) {
    const post = validateApproval(raw);
    const mode = deps.mode ?? 'dry_run';
    requireThat(['dry_run','verify_only','publish'].includes(mode), 'invalid_mode');
    const now = deps.now ?? Date.now;
    const report = {};
    const write = mode === 'publish';
    if (mode === 'dry_run') {
        await (deps.preflight ?? preflight)(post);
        return {mode, key:post.key, channels:post.channels, publishAt:post.publishAt};
    }
    const {journal, meta} = deps;
    requireThat(journal && meta, 'publisher_unconfigured');
    const channels = ['instagram','facebook'].filter(x => post.channels.includes(x));
    await meta.verifyAccount(channels);
    let checkedAsset;
    const checkAsset = () => checkedAsset ??= (deps.preflight ?? preflight)(post);
    for (const channel of channels) {
        try {
            const loaded = await journal.read(post.key, channel);
            let state = channelRecord(loaded?.value, post.fingerprint);
            let revision = loaded?.revision;
            const store = async fields => {
                const value = {schema:1, fingerprint:post.fingerprint, ...fields};
                revision = await journal.write(post.key, channel, value, revision);
                requireThat(typeof revision === 'string' && revision.length >= 7, 'journal_not_committed');
                state = value;
            };
            if (state?.status === 'verified') {
                report[channel] = {status:'verified', mediaId:state.receipt.id, permalink:state.permalink};
                continue;
            }
            if (state?.status === 'in_flight') {
                report[channel] = {status:'reconcile_required'};
                continue;
            }
            if (!state) {
                if (!write) { report[channel] = {status:'not_sent'}; continue; }
                if (now() < post.publishMs) { report[channel] = {status:'not_due'}; continue; }
                if (now() >= post.expiresMs) { report[channel] = {status:'expired'}; continue; }
                await checkAsset();
                const container = channel === 'instagram' ? await meta.prepareInstagram(post) : undefined;
                if (now() >= post.expiresMs) { report[channel] = {status:'expired'}; continue; }
                // Atomically reserve a per-channel send before ANY public write.
                await store({status:'in_flight', attemptedAt: new Date(now()).toISOString()});
                if (now() >= post.expiresMs) {
                    report[channel] = {status:'reconcile_required'};
                    continue;
                }
                const receipt = await meta.publish(channel, post, container);
                // Save Meta's ID before attempting verification. Never repeat a public write when it may have happened.
                await store({status:'accepted', receipt});
            }
            const permalink = await meta.verifyPublication(channel, state.receipt);
            await store({status:'verified', receipt:state.receipt, permalink});
            report[channel] = {status:'verified', mediaId:state.receipt.id, permalink};
        } catch (error) {
            const code = /^[a-z][a-z0-9_]{2,90}$/.test(error?.message) ? error.message : 'channel_failed';
            report[channel] = {status:'check_required', code};
        }
    }
    return {mode, key:post.key, report};
}
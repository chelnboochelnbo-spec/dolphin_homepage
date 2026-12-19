import fs from 'node:fs/promises';
import { runApproved, metaClient, validateApproval } from './publisher.mjs';
const env = process.env;
const mode = env.META_MODE ?? 'dry_run';
const queueFile = env.META_QUEUE_FILE;
const args = process.argv.slice(2);
const BRANCH = 'meta-feed-journal';
const shaPattern = /^[a-f0-9]{40,64}$/;
const channelPattern = /^(instagram|facebook)$/;
const keyPattern = /^[a-f0-9]{64}$/;
function fail(s) { throw new Error(s); }

function gitJournal(config, fetcher = fetch) {
    const { GITHUB_REPOSITORY:repo, GITHUB_TOKEN:token } = config;
    if (!/^[a-zA-Z0-9_.-]+\/[a-zA-Z0-9_.-]+$/.test(repo ?? '') || !token) fail('missing_journal_configuration');
    const first = 'https://api.github.com/repos/' + repo;
    async function request(path, method = 'GET', body) {
        let r;
        try {
            r = await fetcher(first + path, {
                method, signal:AbortSignal.timeout(15000), redirect:'error',
                headers:{Authorization:'Bearer ' + token, Accept:'application/vnd.github+json',
                    'X-GitHub-Api-Version':'2022-11-28','Content-Type':'application/json'},
                ...(body && {body:JSON.stringify(body)})
            });
        } catch { fail('journal_response_unavailable'); }
        return r;
    }
    let initialized;
    async function initialize() {
        if (!initialized) {
            const repoResponse = await request('');
            if (!repoResponse.ok || (await repoResponse.json()).private !== true) fail('deployment_repository_must_be_private');
            const ref = await request('/git/ref/heads/' + BRANCH);
            if (!ref.ok) fail('journal_branch_missing_or_inaccessible');
            initialized = true;
        }
    }
    function path(key, channel) {
        if (!keyPattern.test(key) || !channelPattern.test(channel)) fail('invalid_journal_key');
        return '/contents/receipts/' + key + '/' + channel + '.json';
    }
    return {
        async read(key, channel) {
            await initialize();
            const r = await request(path(key, channel) + '?ref=' + BRANCH);
            if (r.status === 404) return null;
            if (!r.ok) fail('journal_read_failed');
            const resource = await r.json();
            if (!shaPattern.test(resource.sha ?? '') || resource.encoding !== 'base64') fail('invalid_journal_blob');
            return {revision:resource.sha, value:JSON.parse(Buffer.from(resource.content, 'base64').toString('utf8'))};
        },
        async write(key, channel, value, revision) {
            await initialize();
            if (revision && !shaPattern.test(revision)) fail('invalid_revision');
            const r = await request(path(key, channel), 'PUT', {branch:BRANCH, ...(revision && {sha:revision}),
                message:'Record Meta feed state: ' + channel + '/' + value.status,
                content:Buffer.from(JSON.stringify(value), 'utf8').toString('base64')});
            // When no previous file SHA exists, creation fails if another runner already created the receipt.
            if (!r.ok) fail('journal_conflict_or_write_failed');
            const result = await r.json();
            if (!shaPattern.test(result.content?.sha ?? '')) fail('journal_commit_unverified');
            return result.content.sha;
        }
    };
}

function queueFilename(file) {
    if (!/^[a-z0-9][a-z0-9_-]{0,94}\.json$/.test(file ?? '')) fail('invalid_queue_filename');
    return file;
}

async function loaded(name) {
    const file = 'queue/' + queueFilename(name);
    const metadata = await fs.lstat(file);
    if (!metadata.isFile() || metadata.size > 12000) fail('invalid_queue_file');
    const raw = JSON.parse(await fs.readFile(file, 'utf8'));
    return [raw, validateApproval(raw)];
}

async function main() {
    if (args.length) fail('use_environment_inputs_only');
    if (!['dry_run','verify_only','publish','scheduled'].includes(mode)) fail('invalid_mode');
    if (mode !== 'dry_run' && env.META_PUBLISH_ENABLED !== 'yes') fail('publication_is_disabled');
    let all;
    if (mode === 'scheduled') {
        const ids = await fs.readdir('queue', {withFileTypes:true});
        const plans = [];
        const now = Date.now();
        for (const file of ids) {
            if (!file.isFile() || !file.name.endsWith('.json')) continue;
            const record = await loaded(file.name);
            if (record[1].publishMs <= now && record[1].expiresMs > now) plans.push(record);
        }
        plans.sort((a,b) => a[1].publishMs-b[1].publishMs);
        if (plans.length > 5) fail('too_many_due_items_use_manual_review');
        all = plans;
    } else {
        all = [await loaded(queueFile)];
    }
    const runtimeMode = mode === 'scheduled' ? 'publish' : mode;
    const meta = mode !== 'dry_run' && all.length ? metaClient(env) : undefined;
    const journal = mode !== 'dry_run' && all.length ? gitJournal(env) : undefined;
    let error = false;
    for (const [raw] of all) {
        const out = await runApproved(raw,{mode:runtimeMode, meta, journal});
        console.log(JSON.stringify(out));
        if (Object.values(out.report ?? {}).some(row => ['reconcile_required','check_required','expired'].includes(row.status))) error = true;
    }
    if (error) process.exitCode = 1;
}

if (process.env.DOLPHIN_META_IMPORT_ONLY !== 'yes') {
    main().catch(err=>{
        const code = /^[a-z][a-z0-9_]{2,90}$/.test(err?.message) ? err.message : 'publisher_failed';
        console.error(code);
        process.exitCode = 1;
    });
}

export { gitJournal };

import test from 'node:test';
import assert from 'node:assert/strict';
import { validateApproval, preflight, runApproved, metaClient, hash } from './publisher.mjs';

const JPG = Buffer.from([255,216,0,10,255,217]);
const now = +new Date('2027-01-02T15:00:00+09:00');
const base = {
    schema:1,approved:true,approvalRef:'TEST_ONLY_approval001',
    eventUrl:'https://www.bardolphin-kanazawa.com/events/2027-01-02_synthetic/',
    slot:'announcement',channels:['instagram','facebook'],caption:'テスト本文\n #Example',
    imageUrl:'https://www.bardolphin-kanazawa.com/assets/flyers/example.jpg',
    imageSha256:hash(JPG),publishAt:'2027-01-02T14:00:00+09:00',expiresAt:'2027-01-02T16:00:00+09:00'
};
function fixture() {
    const map = new Map();
    const calls = [];
    const journal = {
        read:async (key, channel) => structuredClone(map.get(key+channel)),
        async write(key,channel,value,revision) {
            const old = map.get(key+channel);
            if (old?.revision !== revision) throw new Error('journal_conflict');
            const next = (Number(revision ?? 1000000) + 1).toString();
            map.set(key+channel,{value:structuredClone(value),revision:next});
            return next;
        }
    };
    const meta = {
        verifyAccount:async()=>{},
        prepareInstagram:async()=>{calls.push('prepared');return '123450';},
        publish:async (channel,post)=>{
            const record = map.get(post.key+channel);
            assert.equal(record?.value.status,'in_flight');
            calls.push(channel);
            return {id:channel==='instagram'?'123456':'567890_123456',object:channel==='instagram'?'media':'post'};
        },
        verifyPublication:async (channel,receipt)=>'https://www.'+channel+'.com/p/'+receipt.id
    };
    return {meta,journal,calls,now:()=>now,mode:'publish',preflight:async()=>{}};
}
test('approval, allowlist, date window, and unsupported fields fail closed',()=>{
    for (const invalid of [{approved:false},{imageUrl:'https://www.example.com/assets/f.jpg'},
        {imageUrl:'https://www.bardolphin-kanazawa.com/assets/f/../f.jpg'},
        {imageSha256:'lower'},{publishAt:'2027-01-02T10:00:00Z'},
        {publishAt:'2027-02-30T10:00:00+09:00'},{expiresAt:'2027-01-03T16:00:00+09:00'},
        {channels:['instagram','instagram']},{slot:'any-note'}, {comment:'not allowed'}]) {
        assert.throws(()=>validateApproval({...base,...invalid}));
    }
});
test('dry-run has no Graph or journal dependency',async()=>{
    let checks = 0;
    const result=await runApproved(base,{preflight:async()=>{checks++;}});
    assert.equal(result.mode,'dry_run');assert.equal(checks,1);
});
test('image fingerprint and redirect policy are enforced',async()=>{
    const fetcher = async (url,options)=>{
        assert.equal(options.redirect,'error');
        return url === base.eventUrl ?
            new Response('<html><meta property="og:url" content="'+base.eventUrl+'"></html>',{headers:{'content-type':'text/html'}}):
            new Response(JPG,{headers:{'content-type':'image/jpeg'}});
    };
    await preflight(validateApproval(base),fetcher);
    await assert.rejects(preflight(validateApproval({...base,imageSha256:'1'.repeat(64)}),fetcher),/image_changed/);
    await assert.rejects(preflight(validateApproval(base),async()=>{throw Error('redirect');}),/public_asset_unavailable/);
});
test('never publish early or expired',async()=>{
    for(const delta of [-2*3600000,2*3600000]){
        const fx=fixture(); const result=await runApproved(base,{...fx,now:()=>now+delta});
        assert.equal(result.report.instagram.status,delta<0?'not_due':'expired');
        assert.deepEqual(fx.calls,[]);
    }
});
test('publish then replay; each channel publishes at most once',async()=>{
    const fx=fixture();
    const first=await runApproved(base,fx), second=await runApproved(base,fx);
    assert.equal(first.report.instagram.status,'verified');
    assert.equal(first.report.facebook.status,'verified');
    assert.deepEqual(first,second);assert.deepEqual(fx.calls,['prepared','instagram','facebook']);
});
test('payload amendments cannot silently overwrite an existing approval',async()=>{
    const fx=fixture();await runApproved(base,fx);
    const diff=await runApproved({...base,caption:'changed without a new slot'},fx);
    assert.equal(diff.report.facebook.code,'approval_conflict_stop');
    assert.deepEqual(fx.calls,['prepared','instagram','facebook']);
});
test('uncertain Instagram write remains held while Facebook can succeed',async()=>{
    const fx=fixture();const pub=fx.meta.publish;
    fx.meta.publish=async(channel,...args)=>{const result=await pub(channel,...args);if(channel==='instagram')throw new Error('meta_response_unavailable');return result;};
    const first=await runApproved(base,fx), second=await runApproved(base,fx);
    assert.equal(first.report.instagram.status,'check_required');
    assert.equal(second.report.instagram.status,'reconcile_required');
    assert.equal(second.report.facebook.status,'verified');
    assert.deepEqual(fx.calls,['prepared','instagram','facebook']);
});
test('Meta accepted receipt is never resent if verification fails',async()=>{
    const fx=fixture();const real=fx.meta.verifyPublication;
    fx.meta.verifyPublication=async()=>{throw new Error('meta_response_unavailable');};
    const first=await runApproved(base,fx);assert.equal(first.report.instagram.status,'check_required');
    fx.meta.verifyPublication=real;
    const second=await runApproved(base,{...fx,mode:'verify_only'});
    assert.equal(second.report.instagram.status,'verified');assert.equal(second.report.facebook.status,'verified');
    assert.deepEqual(fx.calls,['prepared','instagram','facebook']);
});
test('journal failure forbids public publish',async()=>{
    const fx=fixture();fx.journal.write=async()=>{throw Error('journal_write_failed');};
    const r=await runApproved(base,fx);
    assert.equal(r.report.instagram.code,'journal_write_failed');
    assert.deepEqual(fx.calls,['prepared']);
});
test('concurrent processes do not double-publish',async()=>{
    const fx=fixture();
    await Promise.all([runApproved(base,fx),runApproved(base,fx)]);
    assert.equal(fx.calls.filter(x=>x==='instagram').length,1);
    assert.equal(fx.calls.filter(x=>x==='facebook').length,1);
});
test('real request paths, auth headers, exact caption, and official response IDs',async()=>{
    const requests = [];
    const ig = '55555123456';
    const token = 'TEST_ONLY_NOT_A_REAL_TOKEN_12345';
    const mock = async(url,options)=>{
        assert.equal(options.headers.Authorization,'Bearer '+token);
        assert.equal(url.origin,'https://graph.facebook.com');
        assert.equal(url.searchParams.has('access_token'),false);
        assert.equal(options.redirect,'error');
        requests.push([url.pathname,options.method]);
        const path = url.pathname.replace(/^\/v\d{2}\.0\//, '');
        if (path==='me')return Response.json({id:'586660311198862'});
        if (path==='586660311198862')return Response.json({instagram_business_account:{id:ig}});
        if (path===ig)return Response.json({id:ig,username:'dolphin_kanazawa'});
        if (path===ig+'/media') { assert.equal(options.body.get('caption'),base.caption); return Response.json({id:'123450'}); }
        if (path==='123450')return Response.json({status_code:'FINISHED'});
        if (path===ig+'/media_publish') { assert.equal(options.body.get('creation_id'),'123450');return Response.json({id:'123456'}); }
        if (path==='586660311198862/photos') { assert.equal(options.body.get('caption'),base.caption);return Response.json({id:'999999',post_id:'586660311198862_925143'}); }
        if (path==='123456')return Response.json({id:'123456',permalink:'https://www.instagram.com/p/example/'});
        if (path==='586660311198862_925143')return Response.json({id:'586660311198862_925143',permalink_url:'https://www.facebook.com/example/posts/example'});
        assert.fail('unexpected endpoint '+path);
    };
    const fx=fixture();
    const r=await runApproved(base,{...fx,meta:metaClient({META_GRAPH_VERSION:'v27.0',META_IG_USER_ID:ig,META_PAGE_ACCESS_TOKEN:token},mock)});
    assert.equal(r.report.instagram.status,'verified');assert.equal(r.report.facebook.status,'verified');
    assert.equal(requests.filter(x=>x[1]==='POST').length,3);
});

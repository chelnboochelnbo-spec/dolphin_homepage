const {test}=require('node:test');
const assert=require('node:assert/strict');
const {todayJST,upcoming,chargeEN,reservationURL,emailURL}=require('../reservations.js');
const data=require('../data/events.json');
test('JST day boundary and last day of multi-day events',()=>{
  assert.equal(todayJST(new Date('2026-10-05T14:59:59Z')),'2026-10-05');
  assert.equal(todayJST(new Date('2026-10-05T15:00:00Z')),'2026-10-06');
  assert.deepEqual(upcoming([{id:'multi',status:'published',date:'2026-10-03',end_date:'2026-10-05',title:'x'},{id:'past',status:'published',date:'2026-10-04',title:'x'},{id:'draft',status:'draft',date:'2026-10-06',title:'x'}],'2026-10-05').map(e=>e.id),['multi']);
});
test('correct Suzuki date and both Wakai events are selectable',()=>{
  const events=upcoming(data.events,'2026-10-05');
  assert(events.some(e=>e.id==='2026-10-11_chiaki-suzuki-quartet-live-session'));
  for(const date of ['2026-11-20','2026-11-21']) assert(events.some(e=>e.date===date&&e.title.includes('若井')));
  assert(!events.some(e=>e.date==='2026-10-16'&&e.title.includes('鈴木')));
});
test('fees preserve amounts, unknown does not imply free',()=>{
  assert.match(chargeEN(''),/to be confirmed/);
  assert.equal(chargeEN('Charge 予約 ¥5,000 / 当日 ¥5,500'),'Admission: Advance reservation ¥5,000 / At the door ¥5,500');
  assert.match(chargeEN('Charge ¥1,000 + 投げ銭'),/pay-what-you-wish/);
});
test('English event handoff and email preserve punctuation, no send action',()=>{
  assert.equal(reservationURL('a&b',true),'/en/?event_id=a%26b#reservation');
  const link=emailURL({event:'MIKIKO & GRIGORIS',date:'2026-11-03',name:'Test',email:'test@example.invalid',people:'2',tel:'',message:'a&b'},true);
  assert(link.startsWith('mailto:'));
  const params=new URLSearchParams(link.split('?')[1]);
  assert.match(params.get('subject'),/MIKIKO & GRIGORIS/);
  assert.match(params.get('body'),/Japan time.*2026-11-03/);
});
test('Japanese email draft preserves arrival and optional discovery',()=>{
  const fields={event:'2027-02-26 — 中山とも Birthday Live&Session',date:'2027-02-26',name:'テスト',email:'example@example.invalid',people:'1',tel:'000-0000-0000',message:'',arrival:'19:30',discovery:'Google Search'};
  const url=emailURL(fields);
  const params=new URLSearchParams(url.split('?')[1]);
  assert.equal(url.split('?')[0],'mailto:bardolphinsince2016@gmail.com');
  assert.match(params.get('subject'),/2027-02-26.*中山とも/);
  assert.match(params.get('body'),/人数：1/);
  assert.match(params.get('body'),/入店予定時刻: 19:30/);
  assert.match(params.get('body'),/Dolphinを知ったきっかけ: Google Search/);
  fields.arrival='未定'; fields.discovery='';
  const undecided=new URLSearchParams(emailURL(fields).split('?')[1]).get('body');
  assert.match(undecided,/入店予定時刻: 未定/);
  assert.doesNotMatch(undecided,/Dolphinを知ったきっかけ/);
});
test('discovery options are explicit and no arbitrary source is invented',()=>{
  const fields={event:'event',date:'2027-02-26',name:'Test',email:'test@example.invalid',people:'1',tel:'',message:'',arrival:'Undecided'};
  for(const source of ['Google Maps','Google Search','Instagram','Facebook','Friend','Artist or musician','Travel website or blog','Hotel','Passing by','SNS','Other']){
    const body=new URLSearchParams(emailURL({...fields,discovery:source},true).split('?')[1]).get('body');
    assert(body.includes('How I heard about Dolphin: '+source));
    assert(body.includes('Expected arrival time: Undecided'));
  }
  const body=new URLSearchParams(emailURL({...fields,discovery:'unknown'},true).split('?')[1]).get('body');
  assert.doesNotMatch(body,/How I heard about Dolphin/);
});
test('Japan form has required arrival and optional discovery before unsent mailto handoff',()=>{
  const fs=require('node:fs');
  const html=fs.readFileSync(require('node:path').join(__dirname,'../index.html'),'utf8');
  const form=html.match(/<form class="reservation-form" id="reserveForm">[\s\S]*?<\/form>/)[0];
  assert.match(form,/<input type="text" id="arrival" name="arrival" required/);
  assert.match(form,/<select id="discovery" name="discovery">/);
  assert.match(form,/<option value="">回答しない/);
  assert.match(form,/予約メールを作成/);
  assert.match(form,/返信をもってご予約が確定/);
});

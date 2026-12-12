const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn,execFileSync}=require('node:child_process');
const origin=process.env.CALENDAR_BASE_URL||'http://127.0.0.1:8766';
const output=path.join(process.env.RUNNER_TEMP||process.env.TEMP||'/tmp','dolphin-calendar-previews');
// The same explicit JST date drives the Python renderer and browser clock.
// Include the original date, the first reported regression day, and a new year.
const actualToday=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Tokyo',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const fixtureDates=[...new Set([actualToday,'2026-10-07','2026-10-27','2026-12-12','2027-01-01'])];
const events=JSON.parse(fs.readFileSync('data/events.json','utf8')).events;
const operations=JSON.parse(fs.readFileSync('data/operations.json','utf8'));
const tombstones=JSON.parse(fs.readFileSync('data/publication_tombstones.json','utf8')).events;
const scheduledDates=events.filter(e=>['ready','published','archived'].includes(e.status)&&!e.cancelled&&!e.cancellation
  &&!tombstones.some(t=>t.event_id===e.id||t.date===e.date&&t.title.trim().toLowerCase()===e.title.trim().toLowerCase()))
  .map(e=>e.end_date||e.date).concat(Object.keys(operations.overrides));
(async()=>{
 fs.mkdirSync(output,{recursive:true});
 const server=process.env.CALENDAR_BASE_URL?null:spawn(process.env.PYTHON||'python',['-m','http.server','8766','--bind','127.0.0.1'],{stdio:'ignore'});
 let browser;
 try{
  for(let i=0;i<60;i++){try{if((await fetch(origin)).ok)break;}catch{}await new Promise(r=>setTimeout(r,100));}
  browser=await chromium.launch({headless:true,...(process.env.EDGE_PATH?{executablePath:process.env.EDGE_PATH}:{})});
  for(const fixtureDate of fixtureDates){
   const fixtureHtml=execFileSync(process.env.PYTHON||'python',['-X','utf8','tests/home_calendar_fixture.py',fixtureDate],{encoding:'utf8',maxBuffer:10*1024*1024});
   for(const width of [1440,390,320]){
   const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
   await context.addInitScript(instant=>{const OriginalDate=Date;globalThis.Date=class extends OriginalDate{constructor(...args){super(...(args.length?args:[instant]));}static now(){return new OriginalDate(instant).getTime();}};},fixtureDate+'T00:00:00+09:00');
   await context.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.origin!==new URL(origin).origin)return route.abort();
    if(url.pathname==='/')return route.fulfill({status:200,contentType:'text/html; charset=utf-8',body:fixtureHtml});
    return route.continue();
   });
   const page=await context.newPage();await page.goto(origin,{waitUntil:'networkidle'});
   const active=()=>page.locator('.calendar-month:not([hidden])');
   assert.equal(await active().getAttribute('data-calendar-panel'),fixtureDate.slice(0,7));
   assert.equal(await active().locator('th').count(),7);
   const [year,month]=fixtureDate.slice(0,7).split('-').map(Number);
   const latest=[fixtureDate,...scheduledDates].sort().at(-1);
   const [lastYear,lastMonth]=latest.slice(0,7).split('-').map(Number);
   const count=(lastYear-year)*12+lastMonth-month+1;
   const months=Array.from({length:count},(_,i)=>new Date(Date.UTC(year,month-1+i,1)).toISOString().slice(0,7));
   const tabs=page.locator('[data-calendar-month]');
   assert.deepEqual(await tabs.evaluateAll(links=>links.map(a=>a.dataset.calendarMonth)),months);
   assert.deepEqual(await page.locator('[data-calendar-panel]').evaluateAll(panels=>panels.map(p=>p.dataset.calendarPanel)),months);
   assert(await page.locator('[data-calendar-step="-1"]').isDisabled());
   if(months.length>1){
   await page.locator('[data-calendar-step="1"]').click();
   assert.equal(await active().getAttribute('data-calendar-panel'),months[1]);
   await page.locator('[data-calendar-step="-1"]').click();
   assert.equal(await active().getAttribute('data-calendar-panel'),months[0]);
   const second=tabs.nth(1);await second.focus();await page.keyboard.press('Enter');
   assert.equal(await active().getAttribute('data-calendar-panel'),months[1]);
   await page.keyboard.press('ArrowRight');assert.equal(await active().getAttribute('data-calendar-panel'),months[Math.min(2,months.length-1)]);
   await page.keyboard.press('Home');assert.equal(await active().getAttribute('data-calendar-panel'),months[0]);
   assert(await page.locator('[data-calendar-step="-1"]').isDisabled());
   await page.keyboard.press('End');assert.equal(await active().getAttribute('data-calendar-panel'),months.at(-1));
   }
   assert(await page.locator('[data-calendar-step="1"]').isDisabled());
   await page.locator('[data-calendar-today]').click();assert.equal(await active().getAttribute('data-calendar-panel'),months[0]);
   for(const [m,tests] of Object.entries({
    '2026-10':[['2026-10-14','休業'],['2026-10-26','休業']],
    '2026-11':[['2026-11-17','休業'],['2026-11-18','休業']],
    '2026-12':[['2026-12-14','休業'],['2026-12-21','FREE IMPROVISATION SESSION'],['2026-12-28','通常営業']],
    '2027-01':[['2027-01-02','休業']],
    '2027-05':[['2027-05-03','通常営業'],['2027-05-05','通常営業'],['2027-05-09','通常営業']]
   })){
    if(!months.includes(m))continue;
    await page.locator(`[data-calendar-month="${m}"]`).click();
    for(const [day,label] of tests) assert((await page.locator(`[data-calendar-date="${day}"]`).innerText()).includes(label));
    if(m==='2027-01')assert(!(await page.locator('[data-calendar-date="2027-01-02"]').innerText()).includes('Saturday Jam'));
   }
   const linkFixture=months.includes('2026-11')?['2026-11','2026-11-28_balloon-vine-trio','Balloon vine Trio']:
       months.includes('2026-12')?['2026-12','2026-12-21_free-improvisation-session','FREE IMPROVISATION SESSION']:
       months.includes('2027-01')?['2027-01','2027-01-09_saturday-jam-session','Saturday Jam Session']:null;
   if(linkFixture)await page.locator(`[data-calendar-month="${linkFixture[0]}"]`).click();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   await page.locator('#home-calendar').screenshot({path:path.join(output,`calendar-${fixtureDate}-${width}.png`)});
   if(linkFixture){
    const link=page.locator(`.calendar-event[href="/events/${linkFixture[1]}/"]`);
    await link.scrollIntoViewIfNeeded();await link.focus();await page.keyboard.press('Enter');
    await page.waitForURL(`**/events/${linkFixture[1]}/`);
    assert.equal(await page.locator('h1').innerText(),linkFixture[2]);
   }
   await context.close();
   }
   console.log(`Calendar fixture ${fixtureDate}: desktop/mobile, month click, keyboard, year boundary, operating states, detail links passed.`);
  }
 }finally{await browser?.close();server?.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});

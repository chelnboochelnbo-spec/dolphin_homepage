// Read-only browser QA. Never submit a reservation or contact a customer.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const origin = 'http://127.0.0.1:8765';
const out = process.env.RUNNER_TEMP ? `${process.env.RUNNER_TEMP}/dolphin-theme-previews` : '/tmp/dolphin-theme-previews';
fs.mkdirSync(out, {recursive: true});
function lum(rgb) { return rgb.map(v=>v/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0); }
function ratio(a,b) { const [lo,hi]=[lum(a),lum(b)].sort((x,y)=>x-y); return (hi+.05)/(lo+.05); }
async function checkContrast(locator, label) {
  const c=await locator.evaluate(el=>{
    const foreground=getComputedStyle(el).color.match(/[\d.]+/g).slice(0,3).map(Number);
    let n=el, background;
    while(n) {const s=getComputedStyle(n).backgroundColor.match(/[\d.]+/g).map(Number);if(s.length===3||s[3]===1){background=s.slice(0,3);break;} n=n.parentElement;}
    return {foreground,background:background||[255,255,255]};
  });
  const value=ratio(c.foreground,c.background);
  assert(value>=4.5,`${label}: insufficient contrast ${value.toFixed(2)} ${JSON.stringify(c)}`);
  return {label,ratio:Number(value.toFixed(2))};
}
(async()=>{
  const server=spawn('python',['-m','http.server','8765','--bind','127.0.0.1'],{stdio:'ignore'});
  let browser; const checks=[];
  try {
    for(let i=0;i<50;i++){try{if((await fetch(origin,{method:'HEAD'})).ok)break;}catch{}await new Promise(r=>setTimeout(r,100));}
    browser=await chromium.launch({headless:true});
    for (const width of [1440,390,320]) {
      const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
      await context.route('**/*',route=>{
        const url=new URL(route.request().url());
        if(url.origin===origin||['fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname))return route.continue();
        return route.abort();
      });
      const page=await context.newPage();
      await page.goto(origin,{waitUntil:'networkidle'});
      await page.locator('#tonight-card:not([data-state=loading])').waitFor();
      assert.match(await page.title(), /^Jazz & Bar Dolphin \|/);
      await page.waitForSelector('html[data-site-title-case]', {state:'attached'});
      assert.equal(await page.locator('img[src="/assets/brand/dolphin-white.svg"]').count(),1);
      assert.match(await page.locator('#tonight-date').getAttribute('datetime'),/^\d{4}-\d{2}-\d{2}$/);
      assert(await page.locator('.brand-nav-logo').first().evaluate(el=>el.complete&&el.naturalWidth>0),'Logo failed to load');
      assert.equal(await page.locator('.hero').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(11, 11, 11)');
      checks.push(await checkContrast(page.locator('#tonight-link'),`home CTA ${width}`));
      checks.push(await checkContrast(page.locator('.hero-lead a'),`home lead ${width}`));
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`homepage overflow ${width}`);
      if(width<1100){
        await page.locator('.menu-toggle').click();
        await page.waitForFunction(()=>{
          const box=document.querySelector('.nav-links').getBoundingClientRect();
          return box.x>=-1 && box.right<=innerWidth+1;
        });
        const box=await page.locator('.nav-links').boundingBox();
        assert(box.x>=-1&&box.x+box.width<=width+1,'Mobile navigation overflow');
        await page.locator('.menu-toggle').click();
        await page.waitForFunction(()=>document.querySelector('.nav-links').getBoundingClientRect().x>=innerWidth);
      }
      await page.evaluate(async()=>{
        await document.fonts.ready;
        await Promise.all(document.getAnimations().filter(a=>a.effect.getTiming().iterations!==Infinity).map(a=>a.finished.catch(()=>{})));
      });
      await page.screenshot({path:`${out}/home-${width}.png`});
      await page.goto(`${origin}/schedule.html`,{waitUntil:'networkidle'});
      assert.equal(await page.locator('h1').textContent(),'Schedule');
      const active=page.locator('.month-link.active');
      checks.push(await checkContrast(active,`active month ${width}`));
      const card=page.locator('.lineup-month-group.active .lineup-item:not(.operating-day)').first();
      if(await card.count()){
        await card.scrollIntoViewIfNeeded();
        checks.push(await checkContrast(card.locator('.lineup-artist'),`event title ${width}`));
        await card.hover();
        checks.push(await checkContrast(card.locator('.lineup-artist'),`event hover title ${width}`));
        checks.push(await checkContrast(card.locator('.lineup-reserve-btn'),`event reserve ${width}`));
        checks.push(await checkContrast(card.locator('.weekday'),`event weekday on hover ${width}`));
      }
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`schedule overflow ${width}`);
      await page.screenshot({path:`${out}/schedule-${width}.png`});
      const months = await page.locator('.month-link:visible').evaluateAll(items => items.map(el => el.dataset.month));
      assert(months.every(m => /^\d{4}-\d{2}$/.test(m)));
      assert.deepEqual(months, [...new Set(months)].sort());
      // Verify the owner's reported duplicate month when the schedule spans a year.
      const repeated = months.filter(m => months.some(n => n !== m && n.slice(5) === m.slice(5)));
      for(const month of repeated){
        await page.locator(`.month-link[data-month="${month}"]`).click();
        assert.equal(await page.locator('.lineup-month-group.active').getAttribute('id'),month);
        assert.equal(new URL(page.url()).searchParams.get('month'),month);
        assert(await page.locator('.lineup-month-group.active .lineup-item:visible').evaluateAll((items,target) =>
          items.every(el => target >= el.dataset.date.slice(0,7) &&
            target <= (el.dataset.endDate || el.dataset.date).slice(0,7)),month));
        const detailLink=page.locator('.lineup-month-group.active .lineup-artist a[href*="/events/"]').first();
        if(await detailLink.count()){
          const href=new URL(await detailLink.getAttribute('href'),page.url());
          assert.equal(href.searchParams.get('calendarMonth'),month);
          await detailLink.click();
          await page.waitForURL(url=>url.pathname===href.pathname);
          await page.locator('.event-return-link').click();
          await page.waitForURL(url=>url.pathname==='/schedule.html' && url.searchParams.get('month')===month);
          assert.equal(await page.locator('.lineup-month-group.active').getAttribute('id'),month);
        }
      }
      for(const lang of ['en','zh-tw']){
        await page.goto(`${origin}/${lang}/`,{waitUntil:'networkidle'});
        assert.match(await page.title(), /Jazz & Bar Dolphin/);
        assert.equal(await page.locator('.eyebrow').first().innerText(),'Live Jazz · Katamachi · Kanazawa');
        assert(await page.locator('.brand-nav-logo').first().evaluate(el=>el.complete&&el.naturalWidth>0));
        checks.push(await checkContrast(page.locator('.inbound-hero .btn.primary'),`${lang} CTA ${width}`));
        const reservationHeading=page.locator('#reservation h2').first();
        if(await reservationHeading.count()) checks.push(await checkContrast(reservationHeading,`${lang} reservation heading ${width}`));
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${lang} overflow ${width}`);
      }
      await page.goto(`${origin}/artists/`,{waitUntil:'networkidle'});
      checks.push(await checkContrast(page.locator('.artists-kicker'),`artists kicker ${width}`));
      const cards = page.locator('[data-artist-card]');
      const search = page.locator('[data-artist-search]');
      const filters = page.locator('[data-artist-filter]');
      const empty = page.locator('[data-artists-empty]');
      const countVisible = () => cards.evaluateAll(items => items.filter(item =>
        getComputedStyle(item).display !== 'none' && item.getClientRects().length > 0).length);
      const instruments = await cards.evaluateAll(items => [...new Set(items.map(item => item.dataset.instrument))].sort());
      const filterValues = await filters.evaluateAll(items => items.map(item => item.dataset.artistFilter));
      assert.deepEqual(filterValues.filter(value => value !== 'ALL').sort(), instruments, 'every actual instrument has a filter');
      const allCount = await cards.count();
      assert.equal(await countVisible(), allCount);
      for (const instrument of instruments) {
        const button = page.locator(`[data-artist-filter="${instrument}"]`);
        await button.click();
        assert.equal(await button.getAttribute('aria-pressed'), 'true');
        const expected = await page.locator(`[data-artist-card][data-instrument="${instrument}"]`).count();
        assert.equal(await countVisible(), expected,`filter ${instrument} hides non-matches at ${width}`);
        assert.equal(await cards.evaluateAll(items => items.filter(c => !c.hidden && getComputedStyle(c).display !== 'none').every(c => c.dataset.instrument === document.querySelector('.artist-filter.active').dataset.artistFilter)), true);
      }
      await page.locator('[data-artist-filter="ALL"]').click();
      assert.equal(await countVisible(), allCount);
      for (const query of ['中山 とも','ＴＯＭＯ　ＮＡＫＡＹＡＭＡ','Nakayama Tomo']) {
        await search.fill(query);
        assert.equal(await countVisible(), 1,`name search ${query} at ${width}`);
        assert.equal(await page.locator('[data-artist-card]:visible .artist-card-name').innerText(), '中山とも');
      }
      await search.fill('東保光');
      assert.equal(await countVisible(), 1,'Japanese spacing insensitive');
      await search.fill('すがだいろー');
      assert.equal(await countVisible(), 1,'kana width/script insensitive');
      await search.fill('中山とも');
      await page.locator('[data-artist-filter="PIANO"]').click();
      assert.equal(await countVisible(), 0,'search and filter combine');
      assert.equal(await empty.isVisible(), true);
      await page.locator('[data-artist-filter="BASS"]').click();
      assert.equal(await countVisible(), 1);
      assert.equal(await empty.isVisible(), false);
      await page.locator('[data-artist-filter="ALL"]').click();
      assert.equal(await countVisible(), 1,'All resets instrument without clearing search');
      await search.fill('no-such-artist-987654');
      assert.equal(await countVisible(), 0);
      assert.equal(await empty.isVisible(), true);
      await search.fill('　 ');
      assert.equal(await countVisible(), allCount,'clearing/resetting search restores every card');
      assert.equal(await empty.isVisible(), false);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`artists overflow ${width}`);
      await page.goto(`${origin}/archive/`,{waitUntil:'networkidle'});
      checks.push(await checkContrast(page.locator('.archive-kicker'),`archive kicker ${width}`));
      await context.close();
    }
    fs.writeFileSync(`${out}/checks.json`,JSON.stringify(checks,null,2));
    console.log('MONOCHROME_BROWSER_QA_PASS '+JSON.stringify(checks));
  } finally {if(browser)await browser.close(); server.kill();}
})().catch(error=>{console.error(error);process.exitCode=1;});

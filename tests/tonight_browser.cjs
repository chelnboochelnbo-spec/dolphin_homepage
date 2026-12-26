// Run from repository root. Requests are served from local files or test fixtures only.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const origin = 'https://tonight.test';
const operations = require('../data/operations.json');
const events = require('../data/events.json').events;
const today = '2026-12-26';
const show = events.find(e => e.date === today);
const errors = [];

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
    try {
        const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
        page.setDefaultTimeout(5000);
        page.on('pageerror', e => errors.push(e.message));
        let fixture = {};
        await page.route('**/*', route => {
            const url = new URL(route.request().url());
            if (url.origin !== origin) return route.abort();
            const name = url.pathname;
            if (fixture.fail === name) return route.fulfill({ status: 503, body: '' });
            if (fixture[name]) return route.fulfill({ json: fixture[name] });
            const file = path.join(process.cwd(), name, name.endsWith('/') ? 'index.html' : '');
            if (!fs.existsSync(file)) {
                errors.push(name);
                return route.abort();
            }
            return route.fulfill({ path: file });
        });
        async function check(state, data = {}, date = today) {
            fixture = data;
            await page.clock.setFixedTime(new Date(date + 'T00:01:00+09:00'));
            await page.goto(origin);
            await page.waitForSelector('#tonight-card:not([data-state=loading])');
            assert.equal(await page.locator('#tonight-card').getAttribute('data-state'), state);
            assert.equal(await page.locator('#tonight-date').getAttribute('datetime'), date);
            if (state !== 'event') assert.doesNotMatch(await page.innerText('#tonight'), /予約/);
            if (!['bar','event'].includes(state)) assert.doesNotMatch(await page.innerText('#tonight'), /¥|19:00/);
            assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
            console.log(date, state);
        }
        await check('event');
        assert.match(await page.innerText('#tonight'), /20:30[\s\S]*¥4,000/);
        await page.click('.menu-toggle');
        await page.keyboard.press('Tab');
        assert.equal(await page.evaluate(() => document.activeElement.getAttribute('href')), '#home');
        await page.keyboard.press('Escape');
        assert.equal(await page.locator('.menu-toggle').getAttribute('aria-expanded'), 'false');
        const faq = page.locator('#first-visit details').first();
        const initial = await faq.evaluate(el => el.open);
        await faq.locator('summary').click();
        assert.notEqual(await faq.evaluate(el => el.open), initial);
        await check('event', {}, '2026-12-27');
        await page.click('#tonight-link');
        const id = new URL(page.url()).pathname.split('/')[2];
        await page.locator('a[href^="/?event_id="]').first().click();
        await page.waitForFunction(value => document.querySelector('#event')?.value === value, id);
        assert.match(await page.inputValue('#date'), /2026-12-27/);
        assert.doesNotMatch(await page.textContent('#event'), /中山拓海2DAYS WorkShop/i);
        await check('event', {}, '2026-12-27');
        assert.match(await page.innerText('#tonight'), /那須仁哉/);
        const empty = { '/data/events.json': { events: [] } };
        for (const state of ['closed','private','open']) {
            await check(state === 'open' ? 'bar' : state, { ...empty,
                '/data/operations.json': { ...operations, overrides: { [today]: { state } } } });
        }
        assert.match(await page.innerText('#tonight'), /¥500/);
        await check('coming-soon', empty, '2027-01-29');
        for (const name of ['operations', 'events', 'publication_tombstones']) {
            await check('unknown', { fail: '/data/' + name + '.json' });
        }
        await check('event', { '/data/events.json': { events: [show, { ...show, id: 'early', start: '14:00', title: '公演ABC'.repeat(40), charge: '', reservation_url: '' }] } });
        assert.equal(await page.getAttribute('#tonight-link','href'), '/events/early/');
        assert.equal(await page.getAttribute('.other-shows a','href'), '/events/' + show.id + '/');
        assert.doesNotMatch(await page.innerText('#tonight-link'), /予約/);
        await check('bar', empty, '2027-08-28');
        for (const width of [320,360,390,430,768,901,1024,1200,1280,1440]) {
            await page.setViewportSize({ width, height: 844 });
            assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        }
        assert.deepEqual(errors, []);
        console.log('Tonight QA passed');
    } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });

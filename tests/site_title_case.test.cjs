const assert = require('node:assert/strict');
const test = require('node:test');
const { titleCase } = require('../site-title-case.js');

test('site text applies the same casing to all Latin words, including event titles and abbreviations', () => {
    assert.equal(titleCase('Jazz & Bar DOLPHIN — POP SONG LIVE & SESSION 金沢 J-POP SNS'), 'Jazz & Bar Dolphin — Pop Song Live & Session 金沢 J-Pop Sns');
    assert.equal(titleCase("Tonight at Dolphin: EGO-WRAPPIN’ / don’t miss CAFÉ / ÉTÉ"), "Tonight At Dolphin: Ego-Wrappin’ / Don’t Miss Café / Été");
    assert.equal(titleCase('Jazz at 20:00 JST / ¥2,000'), 'Jazz At 20:00 Jst / ¥2,000');
});
test('display pass preserves case-sensitive URLs and email strings', () => {
    const sample = 'Email BOOKING@example.com or see https://www.example.com/CaseSensitive?a=ID';
    assert.equal(titleCase(sample), 'Email BOOKING@example.com Or See https://www.example.com/CaseSensitive?a=ID');
    assert.equal(titleCase(titleCase(sample)), titleCase(sample));
});

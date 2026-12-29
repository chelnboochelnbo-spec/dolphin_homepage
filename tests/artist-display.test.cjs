const {test}=require('node:test');
const assert=require('node:assert/strict');
const {publicTitle,publicPerformerName}=require('../reservations.js');
const artists=require('../data/artists.json').artists;
const event=require('../data/events.json').events.find(e=>e.id==='2027-01-10_marty-holoubek-shota-watanabe-47-prefecture-tour');
test('approved Marty display name preserves the original event and reservation ID',()=>{
 const before=JSON.stringify(event);
 assert.equal(publicPerformerName(event.performers[0],artists),'Marty Holoubek');
 assert.equal(publicPerformerName(event.performers[1],artists),'渡辺翔太');
 assert.equal(publicTitle(event,artists),'Marty Holoubek&渡辺翔太47都道府県ツアー');
 assert.equal(JSON.stringify(event),before);
 assert.equal(event.id,'2027-01-10_marty-holoubek-shota-watanabe-47-prefecture-tour');
});

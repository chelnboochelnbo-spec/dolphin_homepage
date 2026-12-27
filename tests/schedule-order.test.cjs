const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('fs');const vm=require('vm');
const context={document:{addEventListener(){}},Intl,Date};vm.createContext(context);vm.runInContext(fs.readFileSync(require('path').join(__dirname,'../script.js'),'utf8'),context);
test('calendar order uses full dates, not January-first DOM order',()=>{
 const groups=[{name:'jan',items:[{date:'2027-01-02'}]},{name:'oct',items:[{date:'2026-10-06'}]},{name:'dec',items:[{date:'2026-12-03'}]}];
 groups.sort((a,b)=>context.firstUpcomingDate(a.items,'2026-10-05').localeCompare(context.firstUpcomingDate(b.items,'2026-10-05')));
 assert.deepEqual(groups.map(g=>g.name),['oct','dec','jan']);
 assert.equal(context.firstUpcomingDate(groups[0].items,'2026-12-31'),'9999-12-31');
 assert.equal(context.firstUpcomingDate([{date:'2026-12-31',endDate:'2027-01-02'}],'2027-01-01'),'2026-12-31');
});
test('every rendered schedule tab has a distinct year-month and matching panel',()=>{
 const html=fs.readFileSync(require('path').join(__dirname,'../schedule.html'),'utf8');
 const tabs=[...html.matchAll(/<a href="\?month=(\d{4}-\d{2})#\1" data-month="\1" class="month-link(?: active)?"/g)].map(m=>m[1]);
 const panels=[...html.matchAll(/<section id="(\d{4}-\d{2})" class="lineup-month-group(?: active)?">([\s\S]*?)<\/section>/g)];
 assert(tabs.length>0);
 assert.deepEqual(tabs,panels.map(m=>m[1]));
 assert.deepEqual(tabs,[...new Set(tabs)].sort());
 for(const [,month,body] of panels){
  for(const match of body.matchAll(/<article[^>]*data-date="(\d{4}-\d{2}-\d{2})" data-end-date="(\d{4}-\d{2}-\d{2})"/g)){
   assert(month>=match[1].slice(0,7)&&month<=match[2].slice(0,7),match[0]+' in '+month);
  }
 }
});

// Selected date/shift register: exact context, draft safety and recovery.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const js=fs.readFileSync('app/static/tiom_phase1.js','utf8');
const api=fs.readFileSync('app/routers/webapp.py','utf8');
const begin=js.indexOf('  function restoreMisSelectors('),end=js.indexOf('  function renderMisDesk()',begin);
assert(begin>=0&&end>begin);
const source=js.slice(begin,end);
function run({dirty=false,fail=false,confirmLeave=true,status='',reportId='',editMode=false}={}){
 const T={mis:{date:'2026-12-07',shift:'A'},misReportStatus:status,misReportId:reportId,misEditMode:editMode};
 const dom={tm_date:{value:'2026-12-08'},tm_shift:{value:'B'},tm_driver_panel:{},tiom_mis_body:{},tm_draft_state:{},tm_shift_hours:{}};
 const calls=[],drafts=[],messages=[];
 const q=id=>dom[id]||null,v=id=>q(id)?.value||'';
 const ctx={T,q,v,S:{boot:{today:'2026-12-08',shift:'B'}},hasDirtyMachineSetup:()=>dirty,toast:m=>messages.push(m),confirm:()=>confirmLeave,collectTripRows:()=>[{materialId:'ROM'}],draftSave:()=>drafts.push([v('tm_date'),v('tm_shift')]),draftRestore:()=>drafts.push('restored'),setMisContextLocked:()=>{},resetMisEditState:()=>{},renderMisDesk:()=>{},safe:x=>String(x),html:()=>{},loadMisReport:()=>{},appRun:(success,error)=>({getTiomMisDesk(p){calls.push(p);if(fail)error({message:'server failed'});else success({...p,shiftStart:'14:00',shiftEnd:'22:00',deployments:[]})}})};
 ctx.window=ctx;
 vm.runInNewContext(source+'\nwindow.changeMisContext();',ctx,{timeout:1000});
 return {T,dom,calls,drafts,messages};
}
const good=run();
assert.equal(good.calls[0].date,'2026-12-08');
assert.equal(good.calls[0].shift,'B');
assert.equal(good.calls[0].entryRegister,true);
assert.deepEqual(good.drafts[0],['2026-12-07','A']);
assert.equal(good.T.mis.date,'2026-12-08');
assert.equal(good.dom.tm_shift.value,'B');
const dirty=run({dirty:true});assert.equal(dirty.calls.length,0);assert.equal(dirty.dom.tm_date.value,'2026-12-07');
const failed=run({fail:true});assert.equal(failed.T.mis.date,'2026-12-07');assert.equal(failed.dom.tm_shift.value,'A');assert.equal(failed.dom.tiom_mis_body.inert,false);
const draft=run({status:'DRAFT',reportId:'r1',confirmLeave:false});assert.equal(draft.calls.length,0);assert.equal(draft.dom.tm_shift.value,'A');
assert.equal(run({editMode:true}).calls.length,0);
assert(api.includes("if p.get('entryRegister') is True:"));
assert(api.includes("TiomMisReport.operating_date==day, TiomMisReport.shift==sh"));
console.log('MIS shift register checks passed');

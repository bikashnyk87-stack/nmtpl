// Unified trip entry supersedes the former separate Quick Entry mode.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const js=fs.readFileSync('app/static/tiom_phase1.js','utf8'),api=fs.readFileSync('app/routers/webapp.py','utf8'),css=fs.readFileSync('app/static/tiom_phase1.css','utf8');
const begin=js.indexOf('  function savedPeriods('),end=js.indexOf('  function renderMisRows(existing)',begin);
assert(begin>=0&&end>begin);
const src=js.slice(begin,end);
const manual={materialId:'ROM',sourceLocationId:'PIT1',machineId:'EX01',destinationLocationId:'CRUSHER',deploymentId:'d1',loadingTime:'06:35',unloadingTime:'06:42'};
const wb={...manual,wbMovementKey:'wb1',wbMovementNo:'WB-1',qtyMt:43.2};
const unknown={...manual,materialId:'UNKNOWN'};
const T={mis:{shiftStart:'06:00',shiftEnd:'14:00',deployments:[{deploymentId:'d1',sourceLocationId:'PIT1',machineId:'EX01'},{deploymentId:'d2',sourceLocationId:'PIT1',machineId:'EX01'}]}};
const toggle=[],dom={tm_trip_grid:{classList:{toggle:(...a)=>toggle.push(a)}},tm_show_times:{}};
const ctx={T,q:id=>dom[id]||null,opts:(a,s)=>s,factorForMaterial:id=>id==='ROM'?45:null};
ctx.window=ctx;
vm.runInNewContext(src,ctx,{timeout:1000});
const s=ctx.tripEntryTotals([manual,wb,unknown,{}]);assert.equal(s.manual,2);assert.equal(s.wb,1);assert.equal(s.manualMt,45);assert.equal(s.wbMt,43.2);assert.equal(s.pendingQty,1);
T.misReportStatus='SUBMITTED';const saved=ctx.tripEntryTotals([{...manual,qtyMt:40},wb]);assert.equal(saved.manualMt,40);assert.equal(saved.wbMt,43.2);T.misReportStatus='';
ctx.toggleMisTripTimes(false);assert.equal(toggle[0][0],'tm-hide-trip-times');assert.equal(toggle[0][1],true);assert.equal(dom.tm_show_times.checked,false);
ctx.toggleMisTripTimes(true);assert.equal(toggle[1][1],false);assert.equal(dom.tm_show_times.checked,true);
assert.equal(ctx.periodOptions('PIT1','EX01',''),'');assert.equal(ctx.periodOptions('PIT1','EX01','d2'),'d2');
const copy=js.slice(js.indexOf('  window.copyPreviousMisRow='),js.indexOf('  function resetMisEditState()'));
function copies(rows,count){let out=null;const T={};const ctx={T,collectTripRows:()=>rows,renderMisRows:r=>out=r,draftSave:()=>{},toast:()=>{}};ctx.window=ctx;vm.runInNewContext(copy,ctx);ctx.copyPreviousMisRow(count);return out;}
const out=copies([manual,wb],5);assert.equal(out.length,7);assert.equal(out[1],wb);assert(out.slice(2).every(r=>!r.wbMovementKey&&!r.loadingTime&&!r.unloadingTime&&r.deploymentId==='d1'));
assert.equal(copies([wb],1),null);assert.equal(copies(Array.from({length:79},()=>manual),5),null);
assert(!js.includes('id="tm_quick_mode"'));assert(!js.includes('id="tm_detail_mode"'));assert(js.includes('wbMovementNo:v('));assert(css.includes('.tm-hide-trip-times .tm-trip-time{display:none!important}'));
assert(api.includes("elif not loading and len(dep_matches)>1:"));assert(api.includes("d.deployment_id==deployment_id"));assert(api.includes("if len(rows_payload)>80:"));
console.log('Unified trip entry checks passed');

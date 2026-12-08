// Quick Entry expands validated manual counts into individual rows without fabricated times.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const js=fs.readFileSync('app/static/tiom_phase1.js','utf8'),api=fs.readFileSync('app/routers/webapp.py','utf8');
const begin=js.indexOf('  function savedPeriods('),end=js.indexOf('  function renderMisRows(existing)',begin);
assert(begin>=0&&end>begin);
const src=js.slice(begin,end);
function run({count=8,source='PIT1',machine='EX01',period='d1',existing=[],dirty=false,locked=false}={}){
 const T={mis:{shiftStart:'06:00',shiftEnd:'14:00',machines:[{id:'EX01',label:'Excavator'}],deployments:[{deploymentId:'d1',sourceLocationId:'PIT1',machineId:'EX01',fromTime:'06:00',toTime:'09:30'},{deploymentId:'d2',sourceLocationId:'PIT2',machineId:'EX01',fromTime:'09:45',toTime:'12:00'},{deploymentId:'d3',sourceLocationId:'PIT1',machineId:'EX01',fromTime:'12:00',toTime:'14:00'}]},misReportStatus:locked?'SUBMITTED':''};
 const values={tm_qmat:'ROM',tm_qsrc:source,tm_qmac:machine,tm_qdep:period,tm_qdst:'CRUSHER',tm_qcount:String(count)},messages=[];
 let output=null,saves=0;
 const ctx={T,v:id=>values[id]||'',q:()=>null,opts:()=>'',hasDirtyMachineSetup:()=>dirty,collectTripRows:()=>existing.slice(),renderMisRows:r=>output=r,draftSave:()=>saves++,toast:m=>messages.push(m),safe:String,n:String,factorForMaterial:()=>45};
 ctx.window=ctx;vm.runInNewContext(src+'\nwindow.addQuickTrips();',ctx,{timeout:1000});
 return {T,output,saves,messages};
}
const good=run();assert.equal(good.output.length,8);assert(good.output.every(r=>r.deploymentId==='d1'&&!r.loadingTime&&!r.unloadingTime&&!r.wbMovementKey));assert.equal(good.saves,1);
const wb={wbMovementKey:'wb-1',materialId:'ROM',qtyMt:43.2};const mixed=run({existing:[wb],count:3});assert.equal(mixed.output.length,4);assert.equal(mixed.output[0],wb);
assert.equal(run({period:'d2'}).output,null);assert.equal(run({period:''}).output,null);assert.equal(run({count:81}).output,null);assert.equal(run({count:1.5}).output,null);assert.equal(run({count:0}).output,null);assert.equal(run({dirty:true}).output,null);assert.equal(run({locked:true}).output,null);
assert(api.includes("elif not loading and len(dep_matches)>1:"));
assert(api.includes("d.deployment_id==deployment_id"));
assert(api.includes("remarks=_tiom_trip_deployment_remark(deployment_id,item.get('remarks'))"));
assert(api.includes("if len(rows_payload)>80:"));
assert(!api.includes("if multiple_locations and not loading:"));
console.log('Quick Entry expansion and deployment validation checks passed');

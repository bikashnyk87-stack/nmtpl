// Single Save and Save & Next use the same validated production save.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const js=fs.readFileSync('app/static/tiom_phase1.js','utf8');
const begin=js.indexOf('  window.saveMis=function('),end=js.indexOf('  window.clearMisForm=',begin);
assert(begin>=0&&end>begin);
const source=js.slice(begin,end);
function run({next=false,correction=false,dirty=false,error=null,verifiedVersion=1,verifiedStatus='SUBMITTED',existingDraft=false}={}){
 const version=correction||existingDraft?4:0;
 const T={misReportId:version?'existing':'',misReportStatus:correction?'SUBMITTED':existingDraft?'DRAFT':'',misEditMode:correction,currentMisReport:version?{reportId:'existing',version}:null,misEditKey:'test-key',misEditReason:'Test correction'};
 const payload={date:'2026-12-08',shift:'A',vehicleId:'DT01',reportId:T.misReportId,rows:[{materialId:'ROM'}]};
 const calls=[],loads=[],messages=[],dom={tiom_mis_body:{},tm_draft_state:{},mis_status_badge:{}};
 const ctx={T,q:id=>dom[id]||null,hasDirtyMachineSetup:()=>dirty,toast:m=>messages.push(m),collectMis:()=>payload,tiomNewMisReportId:()=>'new-uuid',misSaveButtonsBusy:b=>{T.savingMis=b},setMisLocked:()=>{},safe:String,resetMisEditState:()=>{T.misEditMode=false},localStorage:{removeItem(){}},misDraftKey:()=>'local',loadTiomMis:p=>loads.push(p),appRun:(success,failure)=>({submitTiomMisReport(p){calls.push(['save',{...p}]);if(error)failure(error);else success({reportId:p.reportId,version:version+1,status:'SUBMITTED'})},getTiomMisReport(p){calls.push(['verify',p]);success({reportId:p.reportId,date:payload.date,shift:payload.shift,vehicleId:payload.vehicleId,status:verifiedStatus,version:verifiedVersion})}})};
 ctx.window=ctx;vm.runInNewContext(source,ctx,{timeout:1000});ctx.saveMis(true,next);return {T,calls,loads,messages,payload};
}
const saved=run();assert.equal(saved.calls[0][0],'save');assert.equal(saved.T.openReportAfterLoad,'new-uuid');assert.equal(saved.T.misReportStatus,'SUBMITTED');
const next=run({next:true});assert.equal(next.T.openReportAfterLoad,'');assert.equal(next.T.focusNextVehicle,true);assert.equal(next.loads.length,1);
const correction=run({next:true,correction:true});assert.equal(correction.payload.expectedVersion,4);assert.equal(correction.payload.editKey,'test-key');assert.equal(correction.T.openReportAfterLoad,'existing');assert.equal(correction.T.focusNextVehicle,false);
const draft=run({existingDraft:true});assert.equal(draft.payload.expectedVersion,4);assert.equal(draft.T.openReportAfterLoad,'existing');
assert.equal(run({dirty:true}).calls.length,0);
const rejected=run({error:{status:422,message:'Invalid trip'}});assert.equal(rejected.loads.length,0);assert.equal(rejected.T.pendingMisReportId,'new-uuid');
const recovered=run({error:{code:'CLIENT_TIMEOUT'},next:true});assert.equal(recovered.calls[1][0],'verify');assert.equal(recovered.T.focusNextVehicle,true);
const stale=run({correction:true,error:{code:'CLIENT_TIMEOUT'},verifiedVersion:4});assert.equal(stale.loads.length,0);assert.equal(stale.T.misEditMode,true);
const oldDraft=run({existingDraft:true,error:{code:'CLIENT_TIMEOUT'},verifiedVersion:5,verifiedStatus:'DRAFT'});assert.equal(oldDraft.loads.length,0);
assert(!js.includes('onclick="saveMis(false)"'));assert(js.includes('Save &amp; Next Vehicle'));assert(js.includes('manual trip completion cannot be inferred'));
console.log('MIS single save checks passed');

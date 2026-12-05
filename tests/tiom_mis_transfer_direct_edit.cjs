// Regression tests for TIOM same-screen transfer and shift report editing.
const fs=require('fs'),assert=require('assert'),path=require('path');
const js=fs.readFileSync(path.join(__dirname,'../app/static/tiom_phase1.js'),'utf8');
const api=fs.readFileSync(path.join(__dirname,'../app/routers/webapp.py'),'utf8');
new Function(js);
const source=js.slice(js.indexOf('  function machinesForSource('),js.indexOf('  // Transfer is intentionally'));
function list(shift,day,shiftStart,rows,loc,time,selected=''){
  const f=new Function('T','deploymentRows','v',source+';return machinesForSource;');
  return f({mis:{shiftStart,machines:[{id:'EX1'},{id:'EX2'},{id:'EX3'}],deployments:rows}},()=>[],k=>k==='tm_shift'?shift:day)(loc,selected,time).map(x=>x.id);
}
const rows=[
{deploymentId:'d1',machineId:'EX1',sourceLocationId:'R1',fromTime:'14:00',toTime:'17:00'},
{deploymentId:'d2',machineId:'EX1',sourceLocationId:'R2',fromTime:'17:15',toTime:'20:00'},
{deploymentId:'d3',machineId:'EX1',sourceLocationId:'R1',fromTime:'20:00',toTime:''},
{deploymentId:'d4',machineId:'EX2',sourceLocationId:'R2',fromTime:'',toTime:''}
];
const b=(loc,time,selected='')=>list('B','2026-12-05','14:00',rows,loc,time,selected);
assert(b('R1','16:59').includes('EX1'));
assert(!b('R1','17:00').includes('EX1'));
assert(!b('R2','17:10').includes('EX1'));
assert.equal(b('R2','17:15')[0],'EX1');
assert.equal(b('R1','20:00')[0],'EX1');
assert(b('R1','20:00').includes('EX3'));
assert(b('R1','18:00','EX1').includes('EX1'));
assert.equal(list('C','2026-12-05','22:00',[
{deploymentId:'c1',machineId:'EX1',sourceLocationId:'R1',fromTime:'22:00',toTime:'01:00'},
{deploymentId:'c2',machineId:'EX1',sourceLocationId:'R2',fromTime:'01:15',toTime:'06:00'}],'R2','02:00')[0],'EX1');
assert.equal(list('A','2026-09-30','05:00',[{deploymentId:'a1',machineId:'EX1',sourceLocationId:'R1',fromTime:'05:00',toTime:'07:00'}],'R1','05:30')[0],'EX1');
const shiftSource=js.slice(js.indexOf('  function renderShiftEntries()'),js.indexOf('  function deploymentMachineIds('));
const calls=[];let body='';
const t={mis:{date:'2026-12-05',shift:'B',reports:[
{reportId:'same',date:'2026-12-05',shift:'B',vehicleId:'DT1',status:'SUBMITTED'},
{reportId:'other',date:'2026-12-05',shift:'A',vehicleId:'DT2',status:'DRAFT'}]},misReportStatus:'SUBMITTED'};
const win={};
new Function('T','window','safe','n','html','v','q','collectTripRows','localStorage','misDraftKey','loadMisReport','confirm',shiftSource+';renderShiftEntries();')(t,win,x=>String(x??''),x=>String(x??''),(id,s)=>body=s,()=>'',()=>null,()=>[],{removeItem(){}},()=>'draft',(id,edit)=>calls.push([id,edit]),()=>true);
win.openShiftEntry(0,true);
assert.equal(t.shiftEntries.length,1);
assert.deepEqual(calls,[['same',true]]);
assert(body.includes('Edit (Key)'));
assert(api.includes("p.get('expectedVersion')"));
assert(api.includes('with_for_update()'));
assert(api.includes("'TIOM_SOURCE_TRANSFER'"));
assert(api.includes('_require_tiom_mis_edit_key(db,p.get(\'editKey\'))'));
console.log('TIOM timeline and direct edit checks passed');

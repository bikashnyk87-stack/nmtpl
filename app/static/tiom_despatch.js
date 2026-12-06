/* TIOM Despatch: standalone Production sub-tab; does not change WB. */
(function(){
'use strict';
const $=id=>document.getElementById(id);
const v=id=>$(id)?.value||'';
const h=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const f=(n,d=3)=>Number(n||0).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const base=window.renderProduction, oldTab=window.tiomProdTab;
function latestCompletedDespatchDate(){
  // Despatch reporting follows the Asia/Kolkata CALENDAR DAY, independent of
  // the TIOM mine shift date. After midnight on 28 Oct, C shift still belongs
  // to the 27th, but the Despatch report must default to the 27th (not 26th).
  const parts=new Intl.DateTimeFormat('en-GB',{
    timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'
  }).formatToParts(new Date());
  const value=type=>Number(parts.find(p=>p.type===type)?.value);
  const last=new Date(Date.UTC(value('year'),value('month')-1,value('day')-1));
  return last.toISOString().slice(0,10);
}

let tab='dashboard',last={},page=1,search='';
async function api(path,body){
  const options={credentials:'same-origin',headers:{'X-NMTPL-Request':'webapp'}};
  if(body!==undefined){options.method='POST';options.body=body;if(typeof body==='string')options.headers['Content-Type']='application/json';}
  const r=await fetch('/api/tiom/despatch/'+path,options);
  if(!r.ok){let data={};try{data=await r.json()}catch(_){};throw Error(data.detail||('HTTP '+r.status));}
  return r.json();
}
window.tiomDDEditMaterial=function(i){
  const row=last.materialMaster?.items?.[i];
  if(!row||!last.materialMaster.canEdit)return;
  $('dd_mm_key').value=row.key;
  $('dd_mm_name').value=row.name;
  $('dd_mm_low').value=row.fe_low;
  $('dd_mm_high').value=row.fe_high;
  $('dd_mm_date').value=row.effective_from;
  $('dd_mm_save').textContent='Update material';
  $('dd_mm_cancel').hidden=false;
  $('dd_mm_name').focus();
  $('dd_mm_name').scrollIntoView({block:'center'});
};
window.tiomDDResetMaterial=function(){
  $('dd_mm_key').value='';
  $('dd_mm_name').value='';
  $('dd_mm_low').value='';
  $('dd_mm_high').value='';
  $('dd_mm_date').value=v('dd_to');
  $('dd_mm_save').textContent='+ Add material';
  $('dd_mm_cancel').hidden=true;
};
window.tiomDDAddMaterial=async function(){
  const name=v('dd_mm_name').trim(), low=v('dd_mm_low'), high=v('dd_mm_high'), effective=v('dd_mm_date'), edit_key=v('dd_mm_key')||null;
  if(!name||!low||!high||!effective||Number(low)>=Number(high))return say('Enter material, valid Fe grade limits and effective date.',true);
  $('dd_mm_save').disabled=true;
  try{
    const result=await api('material-master',JSON.stringify({name,fe_low:Number(low),fe_high:Number(high),effective_from:effective,edit_key}));
    await window.tiomDDPanel('materials');
    say('Material grade '+(edit_key?'updated: ':'saved: ')+result.code);
  }catch(e){say(e.message,true);}
  finally{if($('dd_mm_save'))$('dd_mm_save').disabled=false;}
};
const dates=()=>new URLSearchParams({from_date:v('dd_from'),to_date:v('dd_to')}).toString();
function say(s,error=false){if($('dd_notice')){$('dd_notice').textContent=s;$('dd_notice').style.color=error?'#b42318':'#187463';}}
window.renderProduction=function(){
  const reopen=sessionStorage.getItem('TIOM_DESPATCH_TAB')==='YES';
  base();
  const nav=document.querySelector('.tiom-prod-tabs');
  if(nav&&!$('tp_despatch')){
    const b=document.createElement('button');b.id='tp_despatch';b.textContent='Despatch Report';
    b.onclick=()=>window.tiomProdTab('DESPATCH');nav.appendChild(b);
  }
  if(reopen)window.tiomProdTab('DESPATCH');
};
window.tiomProdTab=function(name){
  if(name!=='DESPATCH'){sessionStorage.removeItem('TIOM_DESPATCH_TAB');return oldTab(name);}
  sessionStorage.setItem('TIOM_DESPATCH_TAB','YES');
  document.querySelectorAll('.tiom-prod-tabs button').forEach(b=>b.classList.remove('active'));
  $('tp_despatch')?.classList.add('active');
  const today=latestCompletedDespatchDate();
  $('tiom_prod_body').innerHTML='<div class="dd-root"><div class="dd-header"><div><h2>Despatch Dashboard</h2><p>Last completed despatch day (report date defaults to the previous day) · Mail and AMNS verification</p></div>'+
   '<label>From <input type="date" id="dd_from" value="'+h(today.slice(0,7)+'-01')+'"></label>'+
   '<label>To <input type="date" id="dd_to" value="'+h(today)+'"></label><button class="btn primary small" onclick="tiomDDPanel()">Apply</button></div>'+
   '<div id="dd_notice" role="status"></div><nav class="dd-tabs">'+
   [['dashboard','Dashboard'],['trips','Trips & Cancellations'],['permits','MIS Permit Entry'],['imports','Gmail & Evidence'],['reports','Five Reports'],['materials','Material Master'],['senders','Sender Settings']].map(p=>
   '<button data-tab="'+p[0]+'" onclick="tiomDDPanel(\''+p[0]+'\')">'+p[1]+'</button>').join('')+
   '</nav><div id="dd_body">Loading…</div></div>';
  window.tiomDDPanel('dashboard');
};
const bars=(title,rows)=>'<section class="dd-box"><b>'+h(title)+'</b>'+((rows||[]).slice(0,10).map(x=>
  '<div class="dd-bar"><span title="'+h(x.name)+'">'+h(x.name)+'</span><i><em style="width:'+Math.max(2,Math.min(100,+x.tonnes*100/Math.max(...rows.map(a=>+a.tonnes),1)))+'%"></em></i><strong>'+f(x.tonnes)+' MT</strong></div>'
).join('')||'<p>No records for period</p>')+'</section>';
window.tiomDDPanel=async function(which){
  tab=which||tab;
  document.querySelectorAll('.dd-tabs button').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
  $('dd_body').innerHTML='<div class="loading">Loading…</div>';
  try {
    if(tab==='dashboard'){
      const data=await api('dashboard?'+dates()),total=data.totals;last.dashboard=data;
      if(total.trips===0){
        $('dd_body').innerHTML='<div class="dd-empty"><h3>No despatch records imported yet</h3>'+
          '<p>The Despatch module is installed and working, but the October E-Pass ledger has not been loaded into its database. The production/WB ledger is separate and is not automatically the Despatch ledger.</p>'+
          '<button class="btn primary small" onclick="tiomDDPanel(\'imports\')">Import October Trip Summary / CSV</button>'+
          '<p class="dd-note">Once imported, return to Dashboard to see trips, tonnage, daily trend and breakdowns. Existing E-passes are not duplicated on re-import.</p></div>';
        return;
      }
      const max=Math.max(...data.daily.map(x=>+x.tonnes),1);
      $('dd_body').innerHTML='<div class="dd-kpis">'+[['Active trips',f(total.trips,0)],['Dispatch MT',f(total.tonnes)],['Cancelled trips',f(total.cancelled,0)],['Images pending',f(total.imagesReview,0)]]
       .map(x=>'<div><span>'+x[0]+'</span><strong>'+x[1]+'</strong></div>').join('')+'</div>'+
       '<section class="dd-box"><b>Daily dispatch trend</b><div class="dd-trend">'+data.daily.map(x=>
       '<div title="'+h(x.date)+' · '+f(x.tonnes)+' MT · '+x.trips+' trips"><i style="height:'+Math.max(2,(+x.tonnes/max*100))+'%"></i><small>'+h(x.date.slice(8))+'</small></div>').join('')+'</div></section>'+
       '<div class="dd-grid">'+bars('Destination',data.destination)+bars('Material / Grade',data.material)+bars('Transporter',data.transporter)+bars('Buyer',data.buyer)+'</div>';
    } else if(tab==='trips'){
      const data=await api('trips?'+dates()+'&page='+page+'&show_cancelled=true&q='+encodeURIComponent(search));last.trips=data;
      $('dd_body').innerHTML='<div class="dd-tools"><input id="dd_search" placeholder="E-Pass / vehicle / permit / transporter" value="'+h(search)+'"><button class="btn secondary small" onclick="tiomDDSearch()">Search</button>'+
       '<span>'+f(data.count,0)+' records · Page '+page+'</span><button class="btn secondary small" onclick="tiomDDPage(-1)">Previous</button><button class="btn secondary small" onclick="tiomDDPage(1)">Next</button></div>'+
       '<div class="dd-scroll"><table><thead><tr>'+['Date','E-Pass','Permit','Vehicle','Transporter','Destination','Grade','Net MT','Status','Edit'].map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+
       data.rows.map((x,i)=>'<tr><td>'+h(x.report_date)+'</td><td>'+h(x.epass_no)+'</td><td>'+h(x.permit_no)+'</td><td>'+h(x.vehicle_no)+'</td><td>'+h(x.transporter)+'</td><td>'+h(x.destination)+'</td><td>'+h(x.material_grade)+'</td><td>'+f(x.net_mt)+'</td><td>'+h(x.status)+'</td><td><button class="btn secondary tiny" onclick="tiomDDEdit('+i+')">Edit</button></td></tr>').join('')+'</tbody></table></div><div id="dd_editor"></div>';
    } else if(tab==='imports'){
      const [imgs,mail,attachments]=await Promise.all([api('images'),api('mail-status'),api('mail-attachments')]);
      const lastSuccess=mail.lastSuccess?new Date(mail.lastSuccess).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}):'Not yet confirmed';
      const lastAttempt=mail.lastAttempt?new Date(mail.lastAttempt).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}):'Not yet recorded';
      $('dd_body').innerHTML='<section class="dd-box"><b>MIS Gmail Automatic Import Status</b>'+
        '<p>Mailbox: '+h(mail.configuredMailbox)+' · Gmail authorization: <strong>'+h(mail.gmailTokenConfigured?'Configured':'Not configured on this server')+'</strong></p>'+
        (mail.localSetupAvailable?
         '<p><strong>Gmail connection (this PC only)</strong> · Choose an authorized OAuth token JSON for mistiom@nmtpl.com. Credentials are accepted only on 127.0.0.1 and never displayed.'+
         '<div class="dd-tools"><input type="file" id="dd_gmailtoken" accept=".json,application/json">'+
         '<button class="btn secondary small" onclick="tiomDDGmailConnect()">Connect MIS Gmail</button></div>'+
         '<small>This requires an authorized OAuth token (with refresh token), not a Google Cloud client-secret JSON file.</small></p>':'')+
        '<p>Last successful scan: <strong>'+h(lastSuccess)+'</strong> · Last attempted: '+h(lastAttempt)+'</p>'+
        '<p>Checked emails: '+f(mail.messagesProcessed,0)+' · Mail messages imported: '+f(mail.messagesWithDespatchData,0)+
        ' · Most recent scan trips: '+f((mail.lastResult||{}).tripsInserted||0,0)+
        ' · Emails needing review: '+f(mail.emailsNeedingReview||0,0)+
        ' · Excel attachments for review: '+f(mail.attachmentsNeedingReview||0,0)+'</p>'+
        (mail.lastError?'<p class="dd-warning">Gmail error: '+h(mail.lastError)+'</p>':
         (!mail.lastSuccess?'<p class="dd-warning">Automatic sync has not yet been verified. Use Sync Approved Gmail Now to check the connection.</p>':''))+
        '<p>AMNS image is optional supporting evidence. MIS permit entry works without an image.</p></section>'+
        '<div class="dd-grid"><section class="dd-box"><b>Upload E-Pass data</b><p>Auto-detects E-Pass weighment and transporter report layouts from XLS, XLSX or CSV. Select both Date Wise and Transporter Wise together for verified merging. Existing trips are never overwritten.</p>'+
       '<input id="dd_importfile" type="file" accept=".xls,.xlsx,.csv" multiple><button class="btn primary small" onclick="tiomDDImport()">Import</button><button class="btn secondary small" onclick="tiomDDMail()">Sync Approved Gmail Now</button>'+
       '<hr><b>AMNS image (optional, if not received by Gmail)</b><label>Report date <input type="date" id="dd_imgdate" value="'+h(v('dd_to'))+'"></label>'+
       '<input id="dd_imgfile" type="file" accept="image/jpeg,image/png,image/webp">'+
       '<button class="btn secondary small" onclick="tiomDDImage()">Attach evidence (optional)</button><p>Original image is archived for audit; no image recognition runs on the TIOM server.</p></section>'+
       '<section class="dd-box"><b>AMNS source evidence</b>'+
       '<p>Use the MIS Permit Entry tab for date-wise manual AMNS details. Images here are optional originals, not a processing requirement.</p>'+
       (imgs.filter(x=>!x.report_date||x.report_date>='2026-10-27').map(x=>'<div class="dd-image"><a target="_blank" href="/api/tiom/despatch/image/'+encodeURIComponent(x.id)+'">'+h(x.filename)+'</a><small>'+h(x.report_date||'Date pending')+' · '+h(x.review_status)+'</small>'+
       (x.review_status==='EVIDENCE_ONLY'?'<small>Archived as supporting evidence (no OCR)</small>':
         x.review_status==='NEEDS_REVIEW'?'<small>Legacy pending image — use MIS Permit Entry</small>':
         x.review_status==='VERIFIED'?'<small>Previously verified against E-Passes</small>':
         '<small>Previously failed automated OCR — use MIS Permit Entry</small>')+'</div>').join('')||'No active AMNS images to verify (older images remain archived)')+'</section></div>'+
       '<section class="dd-box"><b>New Despatch exceptions · 27 Oct onward</b> · '+f(mail.attachmentsNeedingReview||0,0)+' pending'+
       '<p>Records through 26 Oct are already accepted and excluded from this list. Only verified E-Pass rows are imported; old files and trips are preserved.</p>'+
       '<button class="btn secondary small" onclick="tiomDDReconcileArchives()">Retry new exceptions</button>'+
       '<p><small>New approved Gmail is checked automatically. Retry only when a new report needs correction.</small></p>'+
       (attachments.map(x=>'<div class="dd-image"><a download href="/api/tiom/despatch/mail-attachment/'+encodeURIComponent(x.id)+'">'+h(x.filename)+'</a>'+
        '<small>'+h(x.reportDate||'Date unverified')+' · '+h(x.reason)+'</small></div>').join('')||'<p>No pending Excel exceptions. Existing imported records are preserved.</p>')+
       ((mail.attachmentsNeedingReview||0)>attachments.length?'<p><small>Showing the latest '+attachments.length+' unresolved files; the total appears above.</small></p>':'')+
       '</section><div id="dd_editor"></div>';
    } else if(tab==='materials'){
      const master=await api('material-master');
      last.materialMaster=master;
      $('dd_body').innerHTML='<section class="dd-box"><h3>Despatch Material Master</h3>'+
        '<p>Add the exact AMNS material family, approved Fe grade band and first applicable date.</p>'+
        (master.canEdit?'<div class="dd-tools"><input type="hidden" id="dd_mm_key"><label>Material family <input id="dd_mm_name" placeholder="10-40mm" maxlength="80"></label>'+
         '<label>Fe from % <input id="dd_mm_low" type="number" min="1" max="98" step="1"></label>'+
         '<label>Fe to % (exclusive) <input id="dd_mm_high" type="number" min="2" max="99" step="1"></label>'+
         '<label>Effective date <input id="dd_mm_date" type="date" min="2026-12-01" value="'+h(v('dd_to'))+'"></label>'+
         '<button id="dd_mm_save" class="btn primary small" onclick="tiomDDAddMaterial()">+ Add material</button>'+
         '<button id="dd_mm_cancel" class="btn secondary small" hidden onclick="tiomDDResetMaterial()">Cancel edit</button></div>':'<p>TIOM Production entry/edit or Despatch review access is required to maintain materials.</p>')+
        '<div class="dd-scroll"><table><thead><tr><th>Material / Grade</th><th>Effective from</th><th>Action</th></tr></thead><tbody>'+
        (master.items||[]).map((x,i)=>'<tr><td>'+h(x.code)+'</td><td>'+h(x.effective_from)+'</td><td>'+
          (master.canEdit?'<button class="btn secondary small" onclick="tiomDDEditMaterial('+i+')">Edit</button>':'—')+'</td></tr>').join('')+
        (master.legacy||[]).map(x=>'<tr><td>'+h(x)+'</td><td>Existing</td><td>Historical</td></tr>').join('')+
        '</tbody></table></div><p class="dd-note">New material bands can be edited before they are used. Historical and referenced bands are protected to preserve saved reports.</p></section>';
    } else if(tab==='permits'){
      const reportDate=v('dd_to');
      const data=await api('permit-entry-prefill?report_date='+encodeURIComponent(reportDate));
      last.permitEntry=data;
      $('dd_body').innerHTML='<section class="dd-box"><h3>MIS · Date-wise AMNS permit entry</h3>'+
        '<p>Enter AMNS buyer, actual destination, material and grade as printed. Trip and MT totals are verified against Gmail E-Passes. Image evidence is optional.</p>'+
        '<div class="dd-tools"><b>Date: '+h(reportDate)+'</b><span>'+data.totalTrips+' active E-Passes · '+f(data.totalMt)+' MT</span>'+
        '<button class="btn secondary small" onclick="tiomDDPanel(\'permits\')">Refresh Gmail permits</button></div>'+
        (data.permits.some(p=>p.sourceCorrection)?'<p style="color:#995000;font-weight:600">Approved AMNS 28-Oct source prefilled '+data.permits.filter(p=>p.sourceCorrection).length+' legacy permits. Review and click Save All & Reconcile once. Original Gmail E-Passes are unchanged.</p>':'')+
        '<datalist id="dd_pe_buyers">'+Array.from(new Set(['AMNS','DNA MINERALS','SNN MINERALS',...(data.buyerOptions||[])])).map(x=>'<option value="'+h(x)+'">').join('')+'</datalist>'+
        '<datalist id="dd_pe_destinations">'+Array.from(new Set(['DABUNA','TUIDUNGRI (SARAIKELA)',...(data.destinationOptions||[])])).map(x=>'<option value="'+h(x)+'">').join('')+'</datalist>'+
        '<datalist id="dd_pe_materials"><option value="SCREENED FINES"><option value="5X18">'+(data.materialOptions||[]).map(x=>'<option value="'+h(x)+'">').join('')+'</datalist>'+
        (last.repairTarget?.date===reportDate&&!last.repairTarget?.qtyOnly?'<div id="dd_repair_panel"></div>':'')+
        (last.repairTarget?.date===reportDate&&last.repairTarget?.qtyOnly?'<p class="dd-warning"><b>Permit Qty correction:</b> enter the authorised full Permit MT for the highlighted permit below, then click Save permit on that same row. Do not enter despatch MT as permit quantity.</p>':'')+
        '<div class="dd-scroll"><table><thead><tr><th>Permit No.</th><th>Buyer (AMNS)</th><th>Destination (AMNS)</th><th>Material / Grade</th><th>Grade % (optional if band selected)</th><th>Permit MT</th><th>AMNS Trips</th><th>Dispatch MT</th><th>Balance MT</th><th>Gmail E-Pass Reference</th><th>Action</th></tr></thead>'+
        '<tbody id="dd_pe_rows"></tbody></table></div>'+
        '<div class="dd-tools"><button class="btn secondary small" onclick="tiomDDAddPermitRow()">+ Add permit</button>'+
        '<button class="btn primary small" onclick="tiomDDSavePermitBatch()">Save All & Reconcile</button></div>'+
        '<p class="dd-note">New buyers and destinations can be typed directly and are added to report headings after saving. For old permits, select the approved material/grade code (e.g. S.Fines(60-62)) and save only that permit. Numerical Grade % is optional when the material code already has the verified band. Original E-Passes remain unchanged.</p>'+
        '</section>';
      const body=$('dd_pe_rows');
      const field=(id,value,placeholder,width,other='')=>
        '<input style="min-width:'+width+'px;width:'+width+'px" id="'+id+'" value="'+h(value??'')+'" placeholder="'+placeholder+'" '+other+'>';
      const rowHtml=(p,i)=>'<tr>'+
        '<td>'+field('dd_pe_no_'+i,p.permit_no,'Permit no.',125,p.permit_no?'readonly':'')+'</td>'+
        '<td>'+field('dd_pe_buyer_'+i,p.buyer,'AMNS buyer',140,'list="dd_pe_buyers"')+'</td>'+
        '<td>'+field('dd_pe_dest_'+i,p.destination,'Actual destination',200,'list="dd_pe_destinations"')+'</td>'+
        '<td>'+field('dd_pe_mat_'+i,p.material,'Material',125,'list="dd_pe_materials"')+'</td>'+
        '<td>'+field('dd_pe_grade_'+i,p.grade_percent,'60.79',70)+'</td>'+
        '<td>'+field('dd_pe_qty_'+i,p.permit_qty,'0.000',100,'type="number" step="0.001" min="0"')+'</td>'+
        '<td>'+field('dd_pe_trips_'+i,p.amns_trips,'Trips',72,'type="number" step="1" min="0"')+'</td>'+
        '<td>'+field('dd_pe_mt_'+i,p.amns_mt,'MT',105,'type="number" step="0.001" min="0"')+'</td>'+
        '<td>'+field('dd_pe_bal_'+i,p.balance_mt,'Balance',95,'type="number" step="0.001" min="0"')+'</td>'+
        '<td><small>'+f(p.reported_trips||0,0)+' trips / '+f(p.reported_mt||0)+' MT</small><br><small>'+h(p.entry_status||'PENDING')+'</small>'+
        (p.sourceCorrection?'<br><small>Approved AMNS report</small>':'')+'</td>'+
        '<td><button class="btn secondary tiny" onclick="tiomDDSavePermitOne('+i+')">Save permit</button></td></tr>';
      data.permits.forEach((p,i)=>body.insertAdjacentHTML('beforeend',rowHtml(p,i)));
      window.tiomDDAddPermitRow=()=>{
        const i=data.permits.length;
        data.permits.push({permit_no:'',reported_trips:0,reported_mt:0,entry_status:'NEW'});
        body.insertAdjacentHTML('beforeend',rowHtml(data.permits[i],i));
      };
      const entry=(p,i)=>({
        permit_no:v('dd_pe_no_'+i).trim(),buyer:v('dd_pe_buyer_'+i).trim(),
        destination:v('dd_pe_dest_'+i).trim(),material:v('dd_pe_mat_'+i).trim(),
        grade_percent:v('dd_pe_grade_'+i).trim(),
        permit_qty:v('dd_pe_qty_'+i)===''?null:v('dd_pe_qty_'+i),
        amns_trips:v('dd_pe_trips_'+i)===''?Number(p.reported_trips):Number(v('dd_pe_trips_'+i)),
        amns_mt:v('dd_pe_mt_'+i)===''?String(p.reported_mt):v('dd_pe_mt_'+i),
        balance_mt:v('dd_pe_bal_'+i)===''?null:v('dd_pe_bal_'+i)
      });
      const target=last.repairTarget;
      const ix=target&&target.date===reportDate?
        data.permits.findIndex(x=>x.permit_no.toUpperCase()===target.permit.toUpperCase()):-1;
      if(ix>=0&&!target.qtyOnly){
        const p=data.permits[ix];
        const options=(data.materialOptions||[]).map(x=>
          '<option value="'+h(x)+'"'+(x===p.material?' selected':'')+'>'+h(x)+'</option>').join('');
        $('dd_repair_panel').innerHTML='<section class="dd-box" style="border:2px solid #b26d1c;margin:12px 0;padding:14px">'+
          '<h3>Fix permit '+h(p.permit_no)+' · '+h(reportDate)+'</h3>'+
          '<p>Only this permit needs attention. Choose its correct grade from the company AMNS report. Gmail trips and MT appear below for checking.</p>'+
          '<div class="dd-tools"><label>Buyer <input id="dd_fix_buyer" value="'+h(p.buyer)+'"></label>'+
          '<label>Destination <input id="dd_fix_dest" value="'+h(p.destination)+'"></label>'+
          '<label>Material / Grade <select id="dd_fix_material">'+
          '<option value="">Choose material and grade</option>'+options+'</select></label>'+
          '<label>Grade % (optional when band selected) <input id="dd_fix_grade" value="'+h(p.grade_percent||'')+'" placeholder="Optional"></label></div>'+
          '<p><b>Gmail:</b> '+f(p.reported_trips,0)+' trips · '+f(p.reported_mt)+' MT. Other permits will not change.</p>'+
          '<button class="btn primary small" onclick="tiomDDSavePermitOne('+ix+',true)">Save this permit</button></section>';
      }
      window.tiomDDSavePermitOne=async(i,fromRepair=false)=>{
        const p=data.permits[i];
        if(!p)return say('Permit row not found. Refresh.',true);
        const row=entry(p,i);
        if(fromRepair){
          row.buyer=v('dd_fix_buyer').trim();
          row.destination=v('dd_fix_dest').trim();
          row.material=v('dd_fix_material').trim();
          row.grade_percent=v('dd_fix_grade').trim();
        }
        if(!row.permit_no||!row.buyer||!row.destination||!row.material)
          return say('Enter buyer and destination and choose the approved material / grade.',true);
        if(!Number.isInteger(row.amns_trips)||!Number.isFinite(Number(row.amns_mt)))
          return say('Check trips and MT against the company report.',true);
        try{
          const saved=await api('permit-entry-one',JSON.stringify({report_date:reportDate,permit:row}));
          if((fromRepair||last.repairTarget?.qtyOnly)&&last.repairTarget){
            const returnTo=last.repairTarget.returnTo;
            last.repairTarget=null;
            if(returnTo)$('dd_to').value=returnTo;
            await window.tiomDDPanel('reports');
          }else await window.tiomDDPanel('permits');
          say('Saved '+saved.permit+' · '+saved.tripsVerified+' trips / '+f(saved.mtVerified)+
              ' MT. No other permit changed.');
        }catch(e){say('Not saved — '+e.message,true);}
      };
      window.tiomDDSavePermitBatch=async()=>{
        const rows=data.permits.map((p,i)=>({
          permit_no:v('dd_pe_no_'+i).trim(),
          buyer:v('dd_pe_buyer_'+i).trim(),
          destination:v('dd_pe_dest_'+i).trim(),
          material:v('dd_pe_mat_'+i).trim(),
          grade_percent:v('dd_pe_grade_'+i).trim(),
          permit_qty:v('dd_pe_qty_'+i)===''?null:v('dd_pe_qty_'+i),
          amns_trips:v('dd_pe_trips_'+i)===''?null:Number(v('dd_pe_trips_'+i)),
          amns_mt:v('dd_pe_mt_'+i)===''?null:v('dd_pe_mt_'+i),
          balance_mt:v('dd_pe_bal_'+i)===''?null:v('dd_pe_bal_'+i)
        }));
        if(!rows.length||rows.some(x=>!x.permit_no||!x.buyer||!x.destination||!x.material||x.amns_trips===null||x.amns_mt===null))
          return say('Each permit needs buyer, destination, material, trips and MT; Grade % can be blank if the material includes an approved grade band.',true);
        try{
          const result=await api('permit-entry-batch',JSON.stringify({report_date:reportDate,permits:rows}));
          await window.tiomDDPanel('permits');
          say('Saved '+result.verifiedPermits+' permits; reconciled '+result.verifiedTrips+
              ' E-Passes / '+f(result.verifiedMt)+' MT. All entries audited.');
        }catch(e){say('Not saved — '+e.message,true);}
      };
    } else if(tab==='reports'){
      // Reports read the MIS permit master. Classification is never edited here:
      // a missing permit opens its actual date in MIS Permit Entry.
      const issues=await api('mapping-issues?to_date='+encodeURIComponent(v('dd_to')));
      last.mappingIssues=issues;
      const pending=issues.items||[];
      const summary='<section class="dd-box"><h3>Report source status · '+h(issues.fromDate)+' to '+h(issues.toDate)+'</h3>'+
        '<p><b>'+f(issues.reusedTrips||0,0)+' E-Passes across '+f(issues.reusedPermits||0,0)+
        ' permit/date groups</b> automatically use already-confirmed MIS permit classifications. No duplicate entry required.</p>'+
        (pending.length?
          '<p class="dd-warning"><b>'+f(issues.totalMissingTrips,0)+' trips in '+f(issues.totalMissingPermits,0)+
          ' permit/date groups need MIS verification.</b> Only permits without a consistent confirmed source are listed below.</p>':
          '<p><b>All month-to-date source classifications are ready.</b> Nothing needs to be entered again.</p>')+
        pending.map(p=>
          '<div class="dd-report"><div><strong>'+h(p.reportDate)+' · '+h(p.permitNo)+'</strong>'+
          '<p>'+f(p.tripCount,0)+' E-Passes · '+f(p.netMt)+' MT · '+h(p.reason||'Missing source classification')+'</p></div>'+
          (p.editable?'<button class="btn primary small" onclick="tiomDDOpenPermitFix(\''+
            h(p.reportDate)+'\',\''+h(p.permitNo)+'\')">Open in MIS Permit Entry</button>':
            '<small>Protected historical permit</small>')+'</div>').join('')+
        '<p class="dd-note">MIS Permit Entry is the single source for buyer, destination, material/grade and approved Permit Qty. Original E-Pass weights, dates and trip counts remain unchanged.</p>'+
        (issues.tripFields?.trips===0?
          '<p class="dd-warning">No E-Pass trips have been imported for '+h(issues.tripFields.reportDate)+
          '. Latest imported date: <b>'+h(issues.latestImportedDate||'none')+
          '</b>. Select a date with imported data before downloading.</p>':'')+
        (issues.tripFields?'<div class="dd-tools" style="padding-top:10px"><b>Trip Summary source fields · '+h(issues.tripFields.reportDate)+'</b>'+
          '<span>Permit Qty: '+f(issues.tripFields.permitQty||0,0)+' / '+f(issues.tripFields.trips||0,0)+' trips</span>'+
          '<span>WB Time: '+f(issues.tripFields.wbTime||0,0)+' / '+f(issues.tripFields.trips||0,0)+' trips</span></div>'+
          ((issues.tripFields.permitQty||0)<(issues.tripFields.trips||0)?
            '<p class="dd-note">Only an approved full Permit Qty may be used. Do not substitute dispatched MT or a daily total. Enter it once in MIS for the actual permit; consistent continuing permits will reuse it automatically.</p>'+
            '<div class="dd-tools" style="flex-wrap:wrap"><b>Missing Permit Qty · '+h(issues.tripFields.reportDate)+':</b>'+
            (issues.tripFields.missingQtyPermits||[]).map(p=>
              '<button type="button" class="btn secondary small" onclick="tiomDDOpenPermitQty(\''+
              h(issues.tripFields.reportDate)+'\',\''+h(p)+'\')">'+h(p)+' · Enter approved Qty</button>'
            ).join('')+'</div>':'')+
          ((issues.tripFields.wbTime||0)<(issues.tripFields.trips||0)?
            '<p class="dd-note">Missing WB Time must come from a detailed Date Wise / Trip Summary source with a real time. You can re-import a verified source through Gmail & Evidence; the importer fills missing values only after matching E-Pass, date, vehicle and net MT.</p>':''):'')+
        '</section>';
      $('dd_body').innerHTML=summary+'<section class="dd-box"><b>Five Client-Format Reports</b>'+
       '<p>Client report headings expand automatically for new verified buyers, destinations and transporters. Daily and monthly cumulative totals include every added category. FTM totals exclude cancelled trips.</p>'+
       '<div class="dd-tools"><label>Export basis <select id="dd_reportbasis"><option value="daily">Daily submission (To date + MTD)</option><option value="month">Month-to-date workbook (all daily sheets)</option></select></label>'+
       '<span>Reporting date: '+h(v('dd_to'))+' · Client submission next day</span></div>'+
       [['trip','Trip Summary · Daily, Cumulative, Cancellation'],['transporter','Transporter-wise Dispatch · FTD / FTM'],['material','Material-wise Dispatch · Date & Total'],['destination','Destination-wise · Buyers, Trips, Quantity'],['despatch','Captive / Non-captive · Date & Cumulative']].map(x=>
       '<div class="dd-report"><strong>'+x[1]+'</strong><a class="btn primary small" href="#" target="_blank" rel="noopener noreferrer" onclick="return tiomDDNativeLink(this,\''+x[0]+'\')">Download Client XLSX</a></div>').join('')+
       '<p class="dd-note"><b>Trip Summary:</b> Date is in column O and WB Time is in column P of each daily, cumulative and cancellation sheet. There is no separate WB-time tab. If P is blank, the matching E-Pass has no source time saved; re-import a verified detailed source through Gmail & Evidence.</p>'+
       '<p class="dd-note">If a remaining source field needs verification, use Open in MIS Permit Entry above. Five Reports does not accept duplicate classifications.</p></section>';
    } else {
      const users=await api('senders');last.senders=users;
      $('dd_body').innerHTML='<section class="dd-box"><b>Authorized dispatch mail senders</b><p>Only management can change this list; WB sender rules are separate.</p>'+
       '<div class="dd-scroll"><table><thead><tr><th>Sender</th><th>Email</th><th>Status</th><th>Action</th></tr></thead><tbody>'+
       users.map((x,i)=>'<tr><td>'+h(x.name)+'</td><td>'+h(x.email)+'</td><td>'+(x.active?'Enabled':'Disabled')+'</td><td><button class="btn secondary tiny" onclick="tiomDDToggle('+i+')">'+(x.active?'Disable':'Enable')+'</button></td></tr>').join('')+'</tbody></table></div>'+
       '<div class="dd-tools"><input id="dd_newname" placeholder="New sender name"><input id="dd_newemail" placeholder="new@example.com" type="email"><button class="btn primary small" onclick="tiomDDAddSender()">Add sender</button></div></section>';
    }
  } catch(e){$('dd_body').innerHTML='<div class="panel bad">'+h(e.message)+'</div>';}
};
window.tiomDDSearch=()=>{search=v('dd_search');page=1;window.tiomDDPanel('trips');};
window.tiomDDPage=delta=>{page=Math.max(1,page+delta);window.tiomDDPanel('trips');};
window.tiomDDRepairCategories=async()=>{
  const date=v('dd_to');if(!date)return say('Choose a Despatch reporting date',true);
  say('Reconciling categories against exact, previously verified permits…');
  try{
    const x=await api('mapping-reconcile',JSON.stringify({report_date:date}));
    await window.tiomDDPanel('reports');
    say('Verified permit categories filled for '+f(x.updatedTrips,0)+' trips. '+
        f(x.mapping?.unmappedTrips||0,0)+' trips still need confirmed permit classification.');
  }catch(e){say(e.message,true);}
};
window.tiomDDEvidencePreview=i=>{
  const id=v('dd_amns_'+i),img=last.sourceMapping?.images?.find(x=>x.id===id);
  const box=$('dd_amns_preview_'+i);
  if(!box)return;
  box.innerHTML=img
    ? '<a target="_blank" rel="noopener noreferrer" href="/api/tiom/despatch/image/'+encodeURIComponent(img.id)+'">View original '+h(img.name)+'</a>'+
      ' · AMNS report date '+h(img.reportDate)+(img.earlierEvidence?' · Earlier evidence for continuing permit':' · Same-date evidence')+
      ' · '+h(img.status||'EVIDENCE_ONLY')
    : 'Choose an image to view its original report before confirming this permit.';
};
window.tiomDDConfirmCategory=async i=>{
  const item=last.sourceMapping?.permits?.[i];
  if(!item)return say('Refresh source mappings before confirming.',true);
  const category=v('dd_bucket_'+i),image=v('dd_amns_'+i);
  if(category==='')return say('Select the matching buyer, destination and material from AMNS.',true);
  if(!image)return say('Choose AMNS supporting evidence. Earlier dates are allowed for the same continuing permit.',true);
  const selected=last.sourceMapping.categories.find(c=>c.index===Number(category));
  const doc=last.sourceMapping.images.find(x=>x.id===image);
  if(!selected||!doc)return say('Invalid category or evidence selection. Refresh the report.',true);
  const applyRelatedDates=$('dd_all_dates_'+i)?.checked!==false;
  const samePermitDates=(applyRelatedDates?(item.relatedDates||[]):[last.sourceMapping.reportDate])
    .filter(d=>d>=doc.reportDate&&d<=last.sourceMapping.reportDate);
  if(!window.confirm('Open the original image to verify first.\\n\\n'+
    'Does '+doc.name+' (AMNS report '+doc.reportDate+') SHOW permit '+item.permit_no+
    ' as '+selected.buyer+' / '+selected.destination+' / '+selected.material+
    '?\\n\\nThe confirmed category will fill only missing source classifications for this exact permit'+
    (samePermitDates.length?' on '+samePermitDates.join(', '):' for the selected E-Pass date')+
    '. Existing E-Pass dates, weights, trip counts and cancelled rows will remain unchanged.'))return;
  try{
    const r=await api('mapping-confirm',JSON.stringify({
      report_date:last.sourceMapping.reportDate,permit_no:item.permit_no,
      category_index:Number(category),document_id:image,
      expected_trips:item.tripCount,confirmed_against_amns:true,
      apply_to_related_dates:applyRelatedDates
    }));
    await window.tiomDDPanel('reports');
    say('Confirmed permit '+r.permit+' using AMNS '+r.imageDate+'. Updated '+
      (r.changedTripCount||0)+' E-Pass classifications across '+(r.changedDates||[]).join(', ')+
      '. All E-Pass trips and quantities preserved.');
  }catch(e){say(e.message,true);}
};
window.tiomDDOpenPermitQty=async(date,permit)=>{
  const returnTo=v('dd_to');
  last.repairTarget={date,permit,returnTo,qtyOnly:true};
  $('dd_to').value=date;
  await window.tiomDDPanel('permits');
  const i=last.permitEntry?.permits?.findIndex(p=>p.permit_no.toUpperCase()===permit.toUpperCase());
  if(i===undefined||i<0){
    say('Permit '+permit+' not found on '+date+' in MIS. Refresh Gmail permits.',true);
    return;
  }
  const input=$('dd_pe_qty_'+i);
  if(input){
    input.scrollIntoView({block:'center',inline:'center',behavior:'smooth'});
    input.focus();
    input.select();
    say('Enter verified full Permit Qty for '+permit+'; click Save permit on this row.');
  }
};
window.tiomDDOpenPermitFix=async(date,permit)=>{
  const returnTo=v('dd_to');
  last.repairTarget={date,permit,returnTo};
  $('dd_to').value=date;
  await window.tiomDDPanel('permits');
  $('dd_fix_material')?.focus();
  $('dd_repair_panel')?.scrollIntoView({block:'start',behavior:'smooth'});
};
// A real anchor click keeps the browser's user activation for Excel downloads.
// The previous fetch-check -> a.click() sequence could silently be blocked by
// Chrome even if the server returned HTTP 200.
window.tiomDDNativeLink=(anchor,type)=>{
  // HTML date inputs display DD-MM-YYYY in some browsers but their .value is YYYY-MM-DD.
  // Single backslashes are essential: /\\d/ in a regex literal matches a literal slash + d.
  const to=v('dd_to');
  if(!/^\d{4}-\d{2}-\d{2}$/.test(to)){
    say('Choose a valid Despatch reporting date.',true);
    return false;
  }
  const info=last.mappingIssues;
  if(info?.tripFields?.reportDate===to && info.tripFields.trips===0){
    say('No Despatch E-Pass trips imported for '+to+'. Latest imported day: '+
        (info.latestImportedDate||'none')+'. Select a date with imported trips.',true);
    return false;
  }
  if(type!=='trip'&&last.mappingIssues?.items?.length){
    say('Some permits still need MIS classification. Open them in MIS Permit Entry above before downloading this report.',true);
    return false;
  }
  const mode=v('dd_reportbasis')||'daily';
  const from=mode==='daily'?to:to.slice(0,7)+'-01';
  anchor.href='/api/tiom/despatch/export/'+encodeURIComponent(type)+'?'+new URLSearchParams({
    from_date:from,to_date:to
  });
  say('Opening the '+type+' Excel download for '+to+' in your browser. If a source error occurs, the opened tab will show the reason.');
  return true;
};
window.tiomDDExport=async type=>{
  const to=v('dd_to');
  if(!to)return say('Select a reporting date first',true);
  const mode=v('dd_reportbasis')||'daily';
  const from=mode==='daily'?to:to.slice(0,7)+'-01';
  const p=new URLSearchParams({from_date:from,to_date:to});
  say('Checking despatch data for '+to+'…');
  try{
    const ready=await api('export-check/'+encodeURIComponent(type)+'?'+p.toString());
    if(!ready.ready){
      if(ready.fixPermit&&ready.fixDate){
        say('Permit '+ready.fixPermit+' needs a material/grade correction.',true);
        const fix=document.createElement('button');
        fix.className='btn primary small';
        fix.textContent='Fix permit '+ready.fixPermit;
        fix.style.marginLeft='12px';
        fix.onclick=()=>window.tiomDDOpenPermitFix(ready.fixDate,ready.fixPermit);
        $('dd_notice')?.appendChild(fix);
        return;
      }
      if(last.mappingIssues?.items?.length){
        say((ready.message||'Source classification required')+
            ' — use Open in MIS Permit Entry in the report source status above.',true);
        $('dd_body')?.scrollIntoView({block:'start',behavior:'smooth'});
        return;
      }
      throw Error(ready.message||'Source data not ready');
    }
    // Let Chrome handle the Excel download directly. Buffering a large
    // workbook in fetch(blob) caused a long apparently frozen spinner.
    const link=document.createElement('a');
    link.href='/api/tiom/despatch/export/'+encodeURIComponent(type)+'?'+p.toString();
    link.rel='nofollow';
    document.body.appendChild(link);
    link.click();
    link.remove();
    say('Download started: '+type+' · '+ready.activeTrips+
        ' MTD E-passes / '+f(ready.activeMt)+' MT. Date '+to+'.');
  }catch(err){say(err.message,true);}
};
window.tiomDDGmailConnect=async()=>{
  const file=$('dd_gmailtoken')?.files?.[0];
  if(!file)return say('Select an authorized MIS Gmail OAuth token JSON first.',true);
  if(file.size>65536)return say('Gmail token file exceeds the 64 KB limit.',true);
  say('Checking the authorized MIS mailbox with Google…');
  const fd=new FormData();fd.append('file',file);
  try{
    const result=await api('gmail-connect-local',fd);
    say('MIS Gmail authorized on this PC for '+result.mailbox+'. Verify using Sync Approved Gmail Now.');
    await window.tiomDDPanel('imports');
  }catch(err){say(err.message,true);}
};
window.tiomDDReconcileArchives=async()=>{
  let cursor='',messages=0,resolved=0,inserted=0,enriched=0,historical=0,remaining=0;
  say('Checking only Despatch files dated 27 Oct onward…');
  try{
    for(let batch=0;batch<25;batch++){
      const r=await api('mail-review-reconcile',JSON.stringify({after:cursor,force:true}));
      if(!r.ok){say(r.busy?'Another Gmail reconciliation is running.':'Archive reconciliation did not complete.',true);return;}
      messages+=r.processedMessages||0;resolved+=r.resolvedFiles||0;
      inserted+=r.tripsInserted||0;enriched+=r.transporterEntriesEnriched||0;
      historical+=r.historicalFilesArchived||0;remaining=r.remainingFiles||0;
      say('Checking saved files: '+messages+' email(s), '+resolved+' verified, '+remaining+' requiring review…');
      if(!r.nextCursor)break;
      cursor=r.nextCursor;
    }
    await window.tiomDDPanel('imports');
    say('New Despatch files checked: '+messages+' email(s); '+resolved+' source files verified; '+
        inserted+' new E-Passes; '+enriched+' transporter details enriched; '+
        historical+' out-of-scope files archived; '+remaining+' actual exceptions remain.');
  }catch(e){say('Saved Gmail reconciliation failed: '+e.message,true);}
};
window.tiomDDMail=async()=>{
  say('Checking MIS Gmail mailbox…');
  try{const d=await api('mail-sync',JSON.stringify({}));say('Mailbox '+d.mailbox+': '+d.messagesScanned+' scanned, '+d.tripsInserted+' trips, '+(d.tripsEnriched||0)+' transporter details enriched, '+d.imagesSaved+' images.');}
  catch(e){say(e.message,true);}
};
window.tiomDDImport=async()=>{
  const files=[...($('dd_importfile')?.files||[])];
  if(!files.length)return say('Choose one or more XLS, XLSX or CSV E-Pass sources.',true);
  if(files.length>8)return say('Choose at most 8 source files per batch.',true);
  const fd=new FormData();files.forEach(file=>fd.append('files',file));
  say('Detecting source layouts and reconciling '+files.length+' file(s)…');
  try{
    const r=await api('upload-batch',fd);
    if(!r.ok){say('Review required: '+(r.errors||[]).slice(0,3).map(x=>x.error).join('; ')+
      (r.partial?' · Earlier validated files were committed.':''),true);return;}
    say('Import verified: '+r.inserted+' new E-Passes, '+r.enriched+
      ' transporter details enriched, '+r.skippedExisting+' existing records preserved.');
    await window.tiomDDPanel('dashboard');
  }catch(e){say(e.message,true);}
};
window.tiomDDAmnsIssue=async id=>{
  try{
    const status=await api('amns-reconciliation/'+encodeURIComponent(id));
    say(status.reason?'AMNS reconciliation exception: '+status.reason:
        'AMNS '+status.status+' · '+status.verifiedPermits+' verified permits · '+
        status.verifiedTrips+' trips · '+f(status.verifiedMt)+' MT',!!status.reason);
  }catch(e){say(e.message,true);}
};
window.tiomDDImage=async()=>{
  const file=$('dd_imgfile')?.files?.[0];if(!file)return say('Choose the AMNS image',true);
  const fd=new FormData();fd.append('file',file);fd.append('report_date',v('dd_imgdate'));
  try{const r=await api('image',fd);say('Image saved for verification: '+r.id);window.tiomDDPanel('imports');}
  catch(e){say(e.message,true);}
};
window.tiomDDEdit=i=>{
  const x=last.trips?.rows?.[i];if(!x)return;
  $('dd_editor').innerHTML='<section class="dd-box"><b>Edit / Cancel '+h(x.epass_no)+'</b><div class="dd-tools">'+
    '<label>Status <select id="dd_status"><option>ACTIVE</option><option>CANCELLED</option></select></label>'+
    '<label>Tare MT <input id="dd_tare" type="number" step="0.001" value="'+h(x.tare_mt)+'"></label>'+
    '<label>Gross MT <input id="dd_gross" type="number" step="0.001" value="'+h(x.gross_mt)+'"></label>'+
    '<label>Net MT <input id="dd_net" type="number" step="0.001" value="'+h(x.net_mt)+'"></label>'+
    '<label>Reason <input id="dd_reason" placeholder="Reason is mandatory" maxlength="500"></label>'+
    '<button class="btn primary small" onclick="tiomDDSave('+i+')">Save change</button></div></section>';
  $('dd_status').value=x.status;$('dd_editor').scrollIntoView({block:'nearest'});
};
window.tiomDDSave=async i=>{
  const x=last.trips?.rows?.[i];if(!x||v('dd_reason').trim().length<5)return say('Provide a reason (at least 5 characters)',true);
  try{await api('trip/'+encodeURIComponent(x.epass_no)+'/edit',JSON.stringify({
    status:v('dd_status'),tare_mt:v('dd_tare'),gross_mt:v('dd_gross'),net_mt:v('dd_net'),reason:v('dd_reason')}));
    say('Trip updated; audit recorded.');window.tiomDDPanel('trips');
  }catch(e){say(e.message,true);}
};
window.tiomDDToggle=async i=>{
  const x=last.senders?.[i];if(!x)return;
  try{await api('senders',JSON.stringify({email:x.email,name:x.name,active:!x.active}));window.tiomDDPanel('senders');}
  catch(e){say(e.message,true);}
};
window.tiomDDAddSender=async()=>{
  try{await api('senders',JSON.stringify({email:v('dd_newemail'),name:v('dd_newname'),active:true}));window.tiomDDPanel('senders');}
  catch(e){say(e.message,true);}
};
let activePermitPrefill=null;

window.tiomDDReview=async doc=>{
  say('Fetching permit details and despatch figures from the E-Pass ledger…');
  try{
    const source=await api('permit-prefill/'+encodeURIComponent(doc));
    activePermitPrefill=source;
    const permits=source.permits||[];
    const heading='<section class="dd-box"><b>AMNS permit verification — ledger prefilled</b>'+
      '<p>Report date: <strong>'+h(source.reportDate||'unverified')+'</strong> · '+f(source.totalTrips||0,0)+
      ' active E-Passes · '+f(source.totalMt||0)+' MT. No trip records are edited by this form.</p>';
    const select=permits.length?
      '<label>Permit number (from E-Pass records) <select id="dd_permitselect" onchange="tiomDDPickPermit()">'+
      permits.map((p,i)=>'<option value="'+i+'">'+h(p.permit_no)+' · '+p.reported_trips+' trips · '+f(p.reported_mt)+' MT</option>').join('')+
      '</select></label>':'<p class="dd-warning">No matching E-Pass permit found for the image date. Image cannot be marked verified without source records.</p>';
    const fields='<div class="dd-tools">'+
      [['rdate','Date','date'],['permit','Permit','text'],['buyer','Buyer','text'],
       ['dest','Destination','text'],['mat','Material / grade','text'],['grade','Grade % (image)','text'],
       ['qty','Permit MT (image)','number'],['trips','E-Pass trips','number'],
       ['tonnes','E-Pass despatch MT','number'],['balance','Balance MT (image)','number']]
       .map(x=>'<label>'+x[1]+' <input id="dd_'+x[0]+'" type="'+x[2]+'" '+
        (x[0]==='rdate'||x[0]==='permit'||x[0]==='trips'||x[0]==='tonnes'?'readonly ':'')+
        (x[2]==='number'?'step="0.001" ':'')+'></label>').join('')+'</div>';
    const foot='<p id="dd_permitnotice" class="dd-note"></p>'+
      '<p>Fields unavailable from E-Pass source remain blank for comparison with the AMNS image. Do not guess material grade, permit quantity or balance.</p>'+
      '<a target="_blank" rel="noopener" href="/api/tiom/despatch/image/'+encodeURIComponent(doc)+'">Open original AMNS image</a> · '+
      '<button class="btn primary small" '+(!permits.length?'disabled ':'')+'onclick="tiomDDSaveReview(\''+h(doc)+'\')">Confirm checked permit</button></section>';
    $('dd_editor').innerHTML=heading+select+fields+foot;
    if(permits.length)window.tiomDDPickPermit();
    else $('dd_rdate').value=source.reportDate||'';
    $('dd_editor').scrollIntoView({block:'nearest'});
  }catch(err){say('Could not fetch permit details: '+err.message,true);}
};
window.tiomDDPickPermit=()=>{
  const permits=activePermitPrefill?.permits||[];
  const p=permits[Number(v('dd_permitselect'))];
  if(!p)return;
  const vals={rdate:p.report_date,permit:p.permit_no,buyer:p.buyer,dest:p.destination,
    mat:p.material,grade:p.grade_percent,qty:p.permit_qty,trips:p.reported_trips,
    tonnes:p.reported_mt,balance:p.balance_mt};
  Object.keys(vals).forEach(k=>{const element=$('dd_'+k);
    if(element)element.value=(vals[k]===null||vals[k]===undefined)?'':String(vals[k]);});
  $('dd_permitnotice').textContent=p.issues?.length?
    'Requires image verification: '+p.issues.join('; '):
    'Date, buyer, destination, material, permit quantity, trip count and MT fetched from E-Pass source. Image-only fields still require checking.';
};
window.tiomDDSaveReview=async doc=>{
  const body={report_date:v('dd_rdate'),permit_no:v('dd_permit'),buyer:v('dd_buyer'),destination:v('dd_dest'),
    material:v('dd_mat'),grade_percent:v('dd_grade'),permit_qty:v('dd_qty')||null,
    reported_trips:v('dd_trips')?Number(v('dd_trips')):null,reported_mt:v('dd_tonnes')||null,
    balance_mt:v('dd_balance')||null,document_id:doc};
  if(!body.permit_no||!body.report_date)return say('Select a verified E-Pass permit first.',true);
  try{
    await api('permit-review',JSON.stringify(body));
    say('Permit reconciled and original AMNS image marked VERIFIED; E-Pass trips unchanged.');
    $('dd_editor').innerHTML='';
    await window.tiomDDPanel('imports');
  }catch(e){say(e.message,true);}
};
})();

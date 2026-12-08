/* TIOM Phase 1.6 — ERP hardening, compact software UI and deployment-owned HMR. */
(function(){
  const legacyLoadProduction = window.loadProduction;
  const T={prodTab:'SITE',mis:null,misReportId:'',misReportStatus:'',misRows:15,depRows:20,faceRows:4,wbSuggestions:[],openReportAfterLoad:'',unlockAfterLoad:false,misEditMode:false,misEditKey:'',misEditReason:'',currentMisReport:null,pendingMisReportId:'',savingMis:false,drill:null,shiftProd:null,shiftProdRows:6,hsdTab:'FILL',hsd:null,hsdRows:10};
  function uiStateKey(kind){const u=NMTPLNet.safeUser(S.boot?.user?.loginId||S.boot?.user?.name||'anonymous');return `NMTPL_TIOM_UI:${u}:${kind}`}
  function getUiState(kind,fallback){try{return sessionStorage.getItem(uiStateKey(kind))||fallback}catch(_){return fallback}}
  function setUiState(kind,value){try{sessionStorage.setItem(uiStateKey(kind),String(value||''))}catch(_){}}
  const C={};
  const q=id=>document.getElementById(id);
  const v=id=>q(id)?q(id).value:'';
  const n=x=>x==null||x===''?'—':Number(x).toLocaleString('en-IN',{maximumFractionDigits:2});
  const safe=window.esc||function(x){return String(x??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]))};
  const opts=(rows,selected='')=>'<option value="">-- Select --</option>'+rows.map(x=>`<option value="${safe(x.id)}" ${String(x.id)===String(selected)?'selected':''}>${safe(x.label||x.id)}</option>`).join('');
  const shiftOpts=selected=>(S.boot.masters.shifts||[]).map(x=>`<option ${x===selected?'selected':''}>${safe(x)}</option>`).join('');
  const rid=p=>`${p}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2,10)}`;
  function combo(id,rows,selected='',handler='',placeholder='Search / select'){
    rows=rows||[]; C[id]=rows;
    const hit=rows.find(x=>String(x.id)===String(selected));
    const shown=hit?String(hit.label||hit.id):'';
    const events=`comboSync('${id}');${handler||''}`;
    return `<div class="tiom-combo"><input class="combo-text" id="${id}_text" list="${id}_list" value="${safe(shown)}" placeholder="${safe(placeholder)}" autocomplete="off" oninput="${events}" onchange="comboResolve('${id}');${handler||''}" onblur="comboResolve('${id}')" onkeydown="if(event.key==='Enter'||event.key==='Tab'){if(event.key==='Enter')event.preventDefault();comboResolve('${id}');${handler||''}}"><input type="hidden" id="${id}" value="${safe(selected||'')}"><datalist id="${id}_list">${rows.map(x=>`<option value="${safe(x.label||x.id)}">${safe(x.id)}</option>`).join('')}</datalist></div>`;
  }
  function normCombo(x){return String(x||'').trim().toLowerCase().replace(/[^a-z0-9]+/g,' ')}
  window.comboSync=function(id){const txt=normCombo(v(id+'_text'));const list=C[id]||[];const hit=list.find(x=>normCombo(x.label||x.id)===txt||normCombo(x.id)===txt);if(q(id))q(id).value=hit?hit.id:'';return hit||null};
  window.comboResolve=function(id){const exact=comboSync(id);if(exact)return exact;const txt=normCombo(v(id+'_text'));if(!txt)return null;const list=C[id]||[];const matches=list.filter(x=>normCombo(x.label||x.id).includes(txt)||normCombo(x.id).includes(txt));if(matches.length===1){comboSet(id,matches[0].id);return matches[0]}if(q(id))q(id).value='';
    if(q(id+'_text')&&txt)q(id+'_text').title=matches.length>1?'Multiple matches; select one exact master item.':'No matching master; select a valid item.';
    return null};
  function comboSet(id,value){const list=C[id]||[];const hit=list.find(x=>String(x.id)===String(value));if(q(id))q(id).value=hit?hit.id:(value||'');if(q(id+'_text'))q(id+'_text').value=hit?String(hit.label||hit.id):(value||'')}
  function comboReplace(id,rows,selected=''){C[id]=rows||[];const dl=q(id+'_list');if(dl)dl.innerHTML=(rows||[]).map(x=>`<option value="${safe(x.label||x.id)}">${safe(x.id)}</option>`).join('');const hit=(rows||[]).find(x=>String(x.id)===String(selected));if(q(id))q(id).value=hit?hit.id:'';if(q(id+'_text'))q(id+'_text').value=hit?String(hit.label||hit.id):''}

  window.NMTPLClearTiomDrafts=function(){NMTPLNet.clearUserDrafts(tiomDraftUser())};

  window.buildNav=function(){
    const items=[];
    if(S.boot.user.modules.includes('DASHBOARD'))items.push(['DASHBOARD','Dashboard']);
    for(const [id,label] of [['PRODUCTION','Production'],['WB','WB Upload'],['HSD','HSD'],['MASTERS','Masters']]) if(S.boot.user.modules.includes(id))items.push([id,label]);
    if(S.boot.user.isManagement||S.boot.user.modules.includes('DASHBOARD'))items.push(['VOLVO','VOLVO / GPS']);
    if(S.boot.user.isManagement||S.boot.user.modules.includes('MECHANICAL'))items.push(['MECHANICAL','Mechanical']);
    items.push(['HOME','Overview']);
    if(S.boot.user.isManagement)items.push(['USERS','Users']);
    const nav=q('nav'); nav.hidden=false; nav.innerHTML=items.map(([id,label])=>`<button id="nav_${id}" onclick="render('${id}')">${label}</button>`).join('');
  };
  // Overview is owned by workspace.js / management UI. Do not replace it with
  // this legacy splash screen after those modules initialize.

  window.renderProduction=function(){
    html('app',`<div class="tiom-sap-head"><div><b>TIOM / PRODUCTION</b><span>Site Entry + MIS Driver Shift Reports</span></div><div class="tiom-sap-context">Thakurani Iron Ore Mine</div></div>
      <div class="tiom-tabs tiom-prod-tabs"><button id="tp_site" onclick="tiomProdTab('SITE')">Site Entry</button><button id="tp_mis" onclick="tiomProdTab('MIS')">MIS Entry</button><button id="tp_drill" onclick="tiomProdTab('DRILL')">Drilling</button><button id="tp_shift" onclick="tiomProdTab('SHIFT')">Exceptions / Plant Output</button><button id="tp_saved" onclick="tiomProdTab('SAVED')">Saved Reports</button></div><div id="tiom_prod_body"></div>`);
    T.prodTab=getUiState('PROD_TAB',T.prodTab||'SITE');
    tiomProdTab(T.prodTab);
  };
  window.tiomProdTab=function(tab){
    T.prodTab=tab;setUiState('PROD_TAB',tab);
    ['tp_site','tp_mis','tp_drill','tp_shift','tp_saved'].forEach(id=>q(id)&&q(id).classList.remove('active'));
    q(tab==='SITE'?'tp_site':tab==='MIS'?'tp_mis':tab==='DRILL'?'tp_drill':tab==='SHIFT'?'tp_shift':'tp_saved')?.classList.add('active');
    if(tab==='SITE'){html('tiom_prod_body','<div id="prod_body"><div class="loading">Loading Site Entry…</div></div>');legacyLoadProduction();}
    else if(tab==='SAVED') renderSavedReports();
    else if(tab==='SHIFT') renderShiftProduction();
    else if(tab==='DRILL') renderDrilling();
    else renderMisEntry();
  };

  function tiomDraftUser(){return NMTPLNet.safeUser(S.boot?.user?.loginId||S.boot?.user?.name||'anonymous')}
  function misDraftKey(){return `NMTPL_TIOM_DRAFT:${tiomDraftUser()}:MIS:${T.mis?.date||v('tm_date')||S.boot.today}:${T.mis?.shift||v('tm_shift')||S.boot.shift}`}
  function draftSave(){if(T.misEditMode||T.misReportStatus==='SUBMITTED'||T.misReportStatus==='VOID')return;if(T.misReportId){if(q('tm_draft_state'))q('tm_draft_state').textContent='Unsaved report changes — use Save.';return}try{localStorage.setItem(misDraftKey(),JSON.stringify(collectMis(false)));const x=q('tm_draft_state');if(x)x.textContent='Local draft saved';}catch(_){}}
  function draftRestore(){
    try{
      const raw=localStorage.getItem(misDraftKey());if(!raw)return;
      fillMisForm(JSON.parse(raw),true);
      // A local driver draft is not evidence that its WB links still belong
      // to the selected vehicle, or that they remain unclaimed by other MIS.
      T.lastVehicleId=v('tm_vehicle');
      if(collectTripRows().some(r=>r.wbMovementKey))loadTiomWbSuggestions(false);
    }catch(e){console.warn('TIOM local MIS draft restore failed',e)}
  }
  function renderMisEntry(){
    const d=T.openMisContext||T.lastMisContext||T.mis;
    T.openMisContext=null;
    html('tiom_prod_body',`<div class="tiom-mis-toolbar"><b>MIS DRIVER SHIFT ENTRY</b><button type="button" class="btn secondary tiny" id="tm_prev_day" onclick="stepMisDate(-1)" title="Previous day">‹</button><label>Date<input id="tm_date" type="date" value="${safe(d?.date||S.boot.today)}" onchange="changeMisContext()"></label><button type="button" class="btn secondary tiny" id="tm_next_day" onclick="stepMisDate(1)" title="Next day">›</button><label>Shift<select id="tm_shift" onchange="changeMisContext()">${shiftOpts(d?.shift||S.boot.shift)}</select></label><button id="tm_load" class="btn secondary small" onclick="changeMisContext()">Refresh</button><span id="tm_shift_hours" class="note"></span><span id="tm_draft_state" class="tiom-state"></span></div><div id="tiom_mis_body"><div class="loading">Loading MIS entry…</div></div>`);
    loadTiomMis();
  }
  function restoreMisSelectors(context){if(!context)return;if(q('tm_date'))q('tm_date').value=context.date;if(q('tm_shift'))q('tm_shift').value=context.shift}
  window.stepMisDate=function(delta){
    if(T.savingMis||T.loadingMis||T.misEditMode)return;
    const date=new Date((v('tm_date')||S.boot.today)+'T12:00:00Z');if(!Number.isFinite(date.getTime()))return;
    date.setUTCDate(date.getUTCDate()+delta);q('tm_date').value=date.toISOString().slice(0,10);changeMisContext();
  };
  window.changeMisContext=function(){
    const target={date:v('tm_date'),shift:v('tm_shift')},previous=T.mis;
    if(!target.date||!target.shift||T.savingMis||T.loadingMis||T.loadingMisReport||T.misEditMode){restoreMisSelectors(previous);return}
    if(q('tm_driver_panel')&&previous){
      restoreMisSelectors(previous);
      if(hasDirtyMachineSetup()){toast('Save pending Machine Setup changes before changing date or shift.',true);return}
      if(T.misReportId&&!['SUBMITTED','VOID'].includes(T.misReportStatus)){
        if(!confirm('Leave this existing draft? Use Save first if you want to keep changes. Continue without saving?'))return;
      }else if(!T.misReportId&&(v('tm_vehicle')||v('tm_ref')||v('tm_notes')||collectTripRows().some(r=>r.materialId||r.sourceLocationId||r.machineId||r.destinationLocationId||r.wbMovementKey||r.loadingTime||r.unloadingTime))){
        draftSave(); // Preserve the unsaved new report under the OLD date/shift.
      }
    }
    loadTiomMis(target);
  };
  window.loadTiomMis=function(target){
    if(T.loadingMis||T.savingMis||T.loadingMisReport)return;
    const request=target||{date:v('tm_date')||S.boot.today,shift:v('tm_shift')||S.boot.shift};
    const body=q('tiom_mis_body'),previous=q('tm_driver_panel')?T.mis:null;
    if(!body)return;
    T.loadingMis=true;setMisContextLocked(true);body.inert=true;
    if(q('tm_draft_state'))q('tm_draft_state').textContent='Loading selected date / shift…';
    appRun(function(d){
      T.loadingMis=false;if(q('tiom_mis_body')!==body)return;body.inert=false;
      resetMisEditState();T.mis=d;T.lastMisContext={date:d.date,shift:d.shift};restoreMisSelectors(d);
      T.misReportId='';T.pendingMisReportId='';T.misReportStatus='';T.currentMisReport=null;T.lastVehicleId='';
      T.depRows=Math.max(1,(d.deployments||[]).length);T.misRows=15;renderMisDesk();setMisContextLocked(false);
      if(q('tm_shift_hours'))q('tm_shift_hours').textContent=(d.shiftStart||'')+' – '+(d.shiftEnd||'');
      if(q('tm_draft_state'))q('tm_draft_state').textContent='';
      if(T.openReportAfterLoad){const id=T.openReportAfterLoad,unlock=T.unlockAfterLoad;T.openReportAfterLoad='';T.unlockAfterLoad=false;loadMisReport(id,unlock)}
      else if(T.focusNextVehicle){T.focusNextVehicle=false;q('tm_vehicle_text')?.focus();q('tm_driver_panel')?.scrollIntoView({block:'nearest'})}
      else draftRestore();
    },function(e){
      T.loadingMis=false;if(q('tiom_mis_body')!==body)return;body.inert=false;setMisContextLocked(false);
      if(previous){restoreMisSelectors(previous);toast(e.message,true);if(q('tm_draft_state'))q('tm_draft_state').textContent='Load failed — previous shift retained.'}
      else html('tiom_mis_body','<div class="bad">'+safe(e.message)+'</div>');
    }).getTiomMisDesk({date:request.date,shift:request.shift,entryRegister:true})
  };

  function renderMisDesk(){
    const d=T.mis;if(!d)return;
    const factors=(d.factors||[]).map(x=>`<span class="rule-chip"><b>${safe(x.materialCode==='ROM_LUMPS'?'ROM_LUMPS / Lumps':x.materialCode)}</b> ${n(x.factor)} MT/trip</span>`).join('');
    html('tiom_mis_body',`
      <div class="tiom-mini-rule"><span><b>Simple entry:</b> RL comes from Source Location automatically. WB-linked rows use WB weight; manual trips use the approved material factors (including Sub-grade, Lumps and Boulder).</span>${factors}${S.boot.user.isManagement?'<button class="link-btn" onclick="toggleFactorEditor()">Edit rules</button>':''}</div><div id="factor_editor"></div>

      <div class="panel tiom-sap-card" id="tm_driver_panel">
        <div class="tiom-card-title"><div><b>TRUCK / DRIVER</b><span>Enter a new report or reopen a saved shift entry below.</span></div><span id="mis_status_badge" class="status ok">NEW</span></div>
        <div class="tiom-driver-grid">
          <label>Tripper / Dumper${combo('tm_vehicle',d.vehicles||[],'','misVehicleChanged();draftSave()','Truck / door / registration')}</label>
          <label>Driver / Operator${combo('tm_operator',d.operators||[],'','draftSave()','Driver name / ID')}</label>
          <label>Report Ref<input id="tm_ref" oninput="draftSave()" placeholder="Paper ref"></label>
          <label>Opening KMR<input id="tm_open_kmr" type="number" inputmode="decimal" step="0.01" oninput="draftSave()"></label>
          <label>Closing KMR<input id="tm_close_kmr" type="number" inputmode="decimal" step="0.01" oninput="draftSave()"></label>
          <label>KM Run<input id="tm_km_run" readonly placeholder="Auto"></label>
          <label class="tiom-note-field">Shift Note<input id="tm_notes" oninput="draftSave()" placeholder="Breakdown / remark"></label>
        </div>
        <details class="erp-full-report tiom-meter-extra"><summary>HMR (only if this truck uses HMR)</summary><div class="tiom-driver-grid">
          <label>Opening HMR<input id="tm_open_hmr" type="number" inputmode="decimal" step="0.01" oninput="draftSave()"></label>
          <label>Closing HMR<input id="tm_close_hmr" type="number" inputmode="decimal" step="0.01" oninput="draftSave()"></label>
          <label>HMR Run<input id="tm_hmr_run" readonly placeholder="Auto"></label>
        </div></details>
      </div>

      <div class="panel tiom-sap-card" id="tm_trip_panel">
        <div class="tiom-card-title"><div><b>TRIPS</b><span>Source already contains RL. Lead KM is automatic from Source + Destination + Route Master.</span></div><div><button class="btn secondary tiny" onclick="loadTiomWbSuggestions(true)">Load WB Rows</button><button class="btn secondary tiny" onclick="addMisRows(5)">+5</button><button class="btn secondary tiny" onclick="copyPreviousMisRow(1)">Copy Last</button><button class="btn secondary tiny" onclick="copyPreviousMisRow(5)">Copy ×5</button><button class="btn secondary tiny" onclick="copyPreviousMisRow(10)">Copy ×10</button></div></div>
        <div class="tiom-mis-toolbar" style="margin:6px 0"><button type="button" class="btn primary tiny" id="tm_quick_mode" onclick="setMisTripMode(true)">Quick Entry</button><button type="button" class="btn secondary tiny" id="tm_detail_mode" onclick="setMisTripMode(false)">Detailed Entry</button><span class="note">Quick entry adds identical manual trips together. WB rows stay individual.</span></div>
        <div id="tm_quick_panel" class="panel"><div class="tiom-driver-grid">
          <label>Material<select id="tm_qmat">${opts(d.products||[],'')}</select></label>
          <label>Source / RL<select id="tm_qsrc" onchange="quickSourceChanged()">${opts(d.sourceLocations||[],'')}</select></label>
          <label>Machine<select id="tm_qmac" onchange="quickPeriodChanged()"><option value="">Select source first</option></select></label>
          <label>Working period<select id="tm_qdep"><option value="">Select machine first</option></select></label>
          <label>Destination<select id="tm_qdst">${opts(d.destinationLocations||[],'')}</select></label>
          <label>No. of trips<input id="tm_qcount" type="number" min="1" max="80" step="1" value="1"></label>
          <button type="button" class="btn primary small" onclick="addQuickTrips()">Add Trips</button>
        </div><div class="note" id="tm_quick_summary"></div></div>
        <div id="tm_wb_state" class="tiom-wb-state"></div>
        <div id="tm_wb_linked" class="tiom-wb-linked" aria-live="polite"></div>
        <div id="tm_wb_available" class="tiom-wb-linked" aria-live="polite"></div>
        <div class="table-wrap tiom-trip-scroll" id="tm_trip_grid"><table class="tiom-entry-table tiom-trip-table erp-trip-table"><thead><tr><th>#</th><th>WB</th><th>Material</th><th>Source / RL</th><th>Loader / Excavator</th><th>Load</th><th>Destination</th><th>Lead</th><th>Unload</th><th>Qty</th></tr></thead><tbody id="tm_trip_rows"></tbody></table></div>
      </div>

      <div class="tiom-actionbar"><button class="btn ghost" onclick="clearMisForm()">Clear Form</button><span class="spacer"></span><button id="tm_submit" class="btn primary" onclick="saveMis(true)">Save</button><button id="tm_save_next" class="btn secondary" onclick="saveMis(true,true)">Save &amp; Next Vehicle</button><button class="btn secondary" onclick="newMisReport()">New Report</button></div>

      <div class="panel tiom-sap-card" id="tm_shift_entries"></div>
      <details open id="tm_dep_panel" class="panel tiom-sap-card tiom-deployment-card">
        <summary><b>EXCAVATOR / LOADER / PLANT / CRUSHER HMR</b> <span class="note">One HMR per machine per shift. Transfer from its row; location history stays below.</span></summary>
        <div class="tiom-card-title"><div><span>Wrong source? Select the correct Source and Save (reason required). For a real move, use Transfer Equipment.</span></div><div><button class="btn secondary tiny" onclick="addDeploymentRow()">+ Machine</button><button type="button" class="btn secondary tiny" onclick="openMachineTransfer()">↪ Transfer Equipment</button><button class="btn primary tiny" onclick="saveDeployments()">Save Machine Setup</button><button class="btn secondary tiny" onclick="render('MECHANICAL')">Record Breakdown →</button></div></div>
        <div id="tm_transfer_panel" class="tm-transfer-panel panel" hidden></div><div id="tm_machine_history"></div><div class="table-wrap tiom-deploy-scroll"><table class="tiom-entry-table tiom-deploy-table"><thead><tr><th>#</th><th>Source / RL</th><th>Equipment / Machine</th><th>Operator Name</th><th>Activity</th><th>HMR Open</th><th>HMR Close</th><th>Run</th><th>Reset</th><th>Note</th></tr></thead><tbody id="tm_dep_rows"></tbody></table></div>
      </details>

      <details class="panel tiom-sap-card">
        <summary><b>EXCAVATOR / LOADER PRODUCTIVITY REPORT</b> <span class="note">Open only when reporting is required.</span></summary>
        <div class="tiom-card-title"><div><span>Today + cumulative range · central ERP HMR.</span></div><div class="report-buttons"><button class="btn secondary tiny" onclick="downloadMisReportImage()">Download Image</button><button class="btn secondary tiny" onclick="shareMisReportImage()">Share Image</button><button class="btn primary tiny" onclick="emailMisReportImage()">Email Management</button></div></div>
        <div class="tiom-mis-toolbar productivity-toolbar"><label>From<input id="tm_prod_from" type="date" value="${safe(d.reportFrom||d.date)}"></label><label>To<input id="tm_prod_to" type="date" value="${safe(d.reportTo||d.date)}"></label><label>Shift<select id="tm_prod_shift"><option value="ALL">All shifts</option>${shiftOpts(d.reportShift==='ALL'?'':d.reportShift)}</select></label><button class="btn primary small" onclick="loadMisProductivity()">Load Range</button></div>
        <div id="tm_summary"></div>${recipientEditor('tm_recipients',d.managementRecipients||[])}
      </details>`);
    q('tm_driver_panel')?.before(q('tm_dep_panel'));
    q('tm_dep_panel')?.before(q('tm_shift_entries'));
    renderDeploymentRows();renderMachineHistory();renderShiftEntries();deploymentChanged();renderMisRows();setMisTripMode(T.misQuick!==false);for(let i=0;i<T.misRows;i++){updateMisQty(i);updateLead(i)}renderMisSummaryCompare(d.summaryToday||d.summary,d.summaryRange||d.summary);wireKmrCalc();
  }

  function faceRows(){const rows=[];for(let i=0;i<T.faceRows;i++)rows.push({sourceLocationId:v('tf_src_'+i),benchRl:v('tf_rl_'+i),notes:v('tf_note_'+i)});return rows}
  function renderFaceRows(existing){const d=T.mis,rows=existing||d?.sourceContexts||[];let h='';for(let i=0;i<T.faceRows;i++){const r=rows[i]||{};h+=`<tr><td>${i+1}</td><td>${combo('tf_src_'+i,d.sourceLocations||[],r.sourceLocationId,'','Source / Face')}</td><td><input id="tf_rl_${i}" type="number" inputmode="numeric" step="1" value="${r.benchRl??''}" placeholder="RL"></td><td><input id="tf_note_${i}" value="${safe(r.notes||'')}" placeholder="Optional"></td></tr>`}html('tm_face_rows',h)}
  window.addFaceRow=function(){const old=faceRows();T.faceRows=Math.min(30,T.faceRows+1);renderFaceRows(old)};

  // General HMR entry has no From/To controls. Keep the saved assignment
  // boundaries as hidden metadata so the separate Transfer Equipment action
  // can close/open assignments without losing the original time history.
  function deploymentRows(){const rows=[];for(let i=0;i<T.depRows;i++)rows.push({deploymentId:v('td_id_'+i),sourceLocationId:v('td_src_'+i),machineId:v('td_mac_'+i),operatorId:v('td_op_'+i),activity:v('td_act_'+i),fromTime:v('td_from_'+i),toTime:v('td_to_'+i),openingHmr:v('td_hopen_'+i),closingHmr:v('td_hclose_'+i),meterReset:q('td_reset_'+i)?.checked||false,meterNote:v('td_note_'+i),notes:v('td_note_'+i)});return rows}
  function deploymentHmrCalc(i){const a=parseFloat(v('td_hopen_'+i)),b=parseFloat(v('td_hclose_'+i)),reset=q('td_reset_'+i)?.checked;const el=q('td_hrun_'+i);if(el)el.textContent=Number.isFinite(a)&&Number.isFinite(b)&&b>=a&&!reset?n(b-a):(reset?'RESET':'—')}
  window.deploymentMachineChanged=function(i){const x=((T.mis?.deploymentMachines||T.mis?.machines)||[]).find(a=>a.id===v('td_mac_'+i));if(x&&x.previousHmr!=null&&!v('td_hopen_'+i)){q('td_hopen_'+i).value=x.previousHmr;deploymentHmrCalc(i)}deploymentChanged()};
  function renderDeploymentRows(existing){const d=T.mis,rows=existing||d?.deployments||[];let h='';const acts=d?.activities||[],meterSeen=new Set();for(let i=0;i<T.depRows;i++){const r=rows[i]||{},repeat=!!r.machineId&&meterSeen.has(r.machineId);if(r.machineId)meterSeen.add(r.machineId);const act=r.activity||acts[0]?.id||'';const aopts='<option value="">Activity…</option>'+acts.map(x=>`<option value="${safe(x.id)}" ${x.id===act?'selected':''}>${safe(x.label||x.id)}</option>`).join('');h+=`<tr><td>${i+1}<input type="hidden" id="td_id_${i}" value="${safe(r.deploymentId||'')}"><input type="hidden" id="td_from_${i}" value="${safe(r.fromTime||'')}"><input type="hidden" id="td_to_${i}" value="${safe(r.toTime||'')}"><button type="button" class="btn secondary tiny" onclick="transferDeploymentRow(${i})" title="Transfer this machine">↪</button></td><td>${combo('td_src_'+i,d.deploymentLocations||d.sourceLocations||[],r.sourceLocationId,'deploymentChanged()','Source')}</td><td>${combo('td_mac_'+i,d.deploymentMachines||d.machines||[],r.machineId,`deploymentMachineChanged(${i})`,'Equipment / Machine')}</td><td>${combo('td_op_'+i,d.operators||[],r.operatorId||'','deploymentChanged()','Operator name / ID')}</td><td><select id="td_act_${i}" onchange="deploymentChanged()">${aopts}</select></td><td><input id="td_hopen_${i}" class="hmr-input" type="number" inputmode="decimal" step="0.01" value="${repeat?'':r.openingHmr??''}" ${repeat?'disabled title="Shift HMR is on the first machine row"':''} oninput="deploymentHmrCalc(${i})"></td><td><input id="td_hclose_${i}" class="hmr-input" type="number" inputmode="decimal" step="0.01" value="${repeat?'':r.closingHmr??''}" ${repeat?'disabled title="Shift HMR is on the first machine row"':''} oninput="deploymentHmrCalc(${i})"></td><td id="td_hrun_${i}" class="hmr-run">${r.hrsRun!=null?n(r.hrsRun):(r.meterReset?'RESET':'—')}</td><td class="hmr-reset"><input id="td_reset_${i}" type="checkbox" ${!repeat&&r.meterReset?'checked':''} ${repeat?'disabled':''} onchange="deploymentHmrCalc(${i})" title="Meter reset / rollover"></td><td><input id="td_note_${i}" value="${safe(repeat?(r.notes||''):(r.meterNote||r.notes||''))}" placeholder="Remark / reset reason"></td></tr>`}html('tm_dep_rows',h);for(let i=0;i<T.depRows;i++)deploymentHmrCalc(i)}
  window.addDeploymentRow=function(){const old=deploymentRows();T.depRows=Math.min(50,T.depRows+1);renderDeploymentRows(old);deploymentChanged()};
  window.deploymentChanged=function(){
    const rows=deploymentRows();
    for(let i=0;i<T.depRows;i++){
      const id='td_mac_'+i,selected=rows[i].machineId;
      const used=new Set(rows.filter((r,j)=>j!==i&&r.machineId&&!r.toTime).map(r=>r.machineId));
      const all=(T.mis?.deploymentMachines||T.mis?.machines||[]).filter(x=>!used.has(x.id)||x.id===selected);
      const current=C[id]||[];
      if(current.length!==all.length||current.some(x=>!all.some(y=>y.id===x.id)))comboReplace(id,all,selected);
    }
    for(let i=0;i<T.misRows;i++){
      const id='tm_mac_'+i,source=v('tm_src_'+i),selected=v(id);
      const all=machinesForSource(source,selected,v('tm_lt_'+i));
      const current=C[id]||[];
      if(current.length!==all.length||current.some(x=>!all.some(y=>y.id===x.id)))comboReplace(id,all,selected);
    }
  };
  window.saveDeployments=function(){
    const afterSave=arguments[0];
    const rows=deploymentRows().filter(r=>r.sourceLocationId||r.machineId);
    const previous=new Map((T.mis?.deployments||[]).map(r=>[r.deploymentId,r]));
    const changed=rows.map(r=>({row:r,old:previous.get(r.deploymentId)})).filter(x=>x.old&&x.row.sourceLocationId&&x.row.sourceLocationId!==x.old.sourceLocationId);
    const sourceCorrections=[];
    if(changed.length){
      const summary=changed.map(x=>x.row.machineId+': '+x.old.sourceLocationId+' → '+x.row.sourceLocationId).join('\n');
      const reason=window.prompt('Correct wrong Source for '+changed.length+' saved machine assignment(s)?\n'+summary+'\n\nThis corrects the original entry; for an actual machine move use Transfer Equipment.\nEnter correction reason:','');
      if(reason===null)return;
      if(reason.trim().length<5||reason.trim().length>250){toast('Enter a source correction reason (5–250 characters).',true);return}
      changed.forEach(x=>sourceCorrections.push({deploymentId:x.old.deploymentId,previousSourceLocationId:x.old.sourceLocationId,newSourceLocationId:x.row.sourceLocationId,reason:reason.trim()}));
    }
    appRun(function(r){toast(r.message);if(r.warning)toast(r.warning,true);refreshDeploymentGrid(r.rows);if(typeof afterSave==='function')afterSave(r)},function(e){toast(e.message,true)}).saveTiomSourceDeployments({date:v('tm_date'),shift:v('tm_shift'),rows,sourceCorrections});
  };

  function refreshDeploymentGrid(rows){
    if(!Array.isArray(rows))return;
    T.mis.deployments=rows;
    T.depRows=Math.max(1,rows.length);
    renderDeploymentRows(rows);renderMachineHistory();deploymentChanged();quickSourceChanged();
  }
  function renderMachineHistory(){
    const rows=T.mis?.deployments||[], groups=new Map();
    const start=T.mis?.shiftStart||'06:00';
    const minute=t=>{if(!t)return -1;const [h,m]=t.split(':').map(Number);return h*60+m+(t<start?1440:0)};
    for(const r of rows){if(!groups.has(r.machineId))groups.set(r.machineId,[]);groups.get(r.machineId).push(r)}
    const body=[...groups.entries()].map(([id,rs])=>{rs.sort((a,b)=>minute(a.fromTime)-minute(b.fromTime));return '<tr><td><b>'+safe(rs[0].machineLabel||id)+'</b></td><td>'+rs.map(r=>safe(r.sourceLabel||r.sourceLocationId)+' ('+safe(r.fromTime||T.mis.shiftStart||'shift start')+'–'+safe(r.toTime||T.mis.shiftEnd||'shift end')+')').join(' → ')+'</td><td>'+safe(rs[0].hrsRun??'—')+'</td></tr>'}).join('');
    html('tm_machine_history',body?'<details open><summary><b>Machine location history · '+groups.size+' machines</b></summary><div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Machine</th><th>Location / effective time</th><th>Shift HMR</th></tr></thead><tbody>'+body+'</tbody></table></div></details>':'');
  }
  function hasDirtyMachineSetup(){
    const normalize=x=>String(x??'');
    const fields=['sourceLocationId','machineId','operatorId','activity','fromTime','toTime','openingHmr','closingHmr','meterReset'];
    const seen=new Set();
    return deploymentRows().filter(r=>r.machineId||r.sourceLocationId).some(r=>{
      const old=(T.mis?.deployments||[]).find(x=>x.deploymentId===r.deploymentId);
      const repeated=seen.has(r.machineId);seen.add(r.machineId);
      return !old||fields.some(k=>!(repeated&&['openingHmr','closingHmr','meterReset'].includes(k))&&normalize(r[k])!==normalize(old[k]))||normalize(r.notes)!==normalize(repeated?old.notes:(old.meterNote||old.notes||''));
    });
  }
  window.transferDeploymentRow=function(i){
    const row=deploymentRows()[i];
    if(!row?.machineId||!row.sourceLocationId){toast('Select machine and source first.',true);return}
    const saved=(T.mis?.deployments||[]).find(r=>r.deploymentId===row.deploymentId);
    if(!saved||hasDirtyMachineSetup()){
      if(!confirm('Save pending Machine Setup changes before transferring? For a real move keep the original Source until the transfer.'))return;
      window.saveDeployments(result=>{
        const match=(result.rows||[]).find(r=>r.deploymentId===row.deploymentId)||(result.rows||[]).find(r=>r.machineId===row.machineId&&r.sourceLocationId===row.sourceLocationId&&!r.toTime);
        if(match)window.openMachineTransfer(match.deploymentId);else toast('Saved. Select the latest machine assignment to transfer.',true);
      });
    }else window.openMachineTransfer(saved.deploymentId);
  };
  function renderShiftEntries(){
    const d=T.mis;if(!d)return;
    const reports=(d.reports||[]).filter(r=>r.date===d.date&&r.shift===d.shift);
    const canVoid=typeof S!=='undefined'&&!!S.boot?.user?.isManagement;
    const body=reports.map((r,i)=>{
      const vehicle=(d.vehicles||[]).find(x=>x.id===r.vehicleId)?.label||r.vehicleId;
      const driver=(d.operators||[]).find(x=>x.id===r.operatorId)?.label||r.operatorId||'—';
      const status=safe(r.status),displayStatus=r.status==='SUBMITTED'?'SAVED':r.status==='DRAFT'?'LEGACY DRAFT':status,search=safe([vehicle,driver,r.paperRef,r.status,displayStatus].join(' ').toLowerCase());
      const action=r.status==='VOID'?'View':r.status==='SUBMITTED'?'Edit (Key)':'Edit';
      return '<tr data-status="'+status+'" data-search="'+search+'"><td>'+safe(vehicle)+'</td><td>'+safe(driver)+'</td><td>'+safe(r.paperRef||'—')+'</td><td>'+n(r.tripCount||0)+'</td><td>'+n(r.totalQtyMt||0)+'</td><td>'+displayStatus+' · v'+safe(r.version||1)+'</td><td><button class="btn secondary tiny" type="button" onclick="openShiftEntry('+i+',false)">View</button> '+(r.status==='VOID'?'':'<button class="btn primary tiny" type="button" onclick="openShiftEntry('+i+',true)">'+action+'</button>')+(r.status==='DRAFT'?'<button class="btn danger tiny" type="button" onclick="removeShiftEntry('+i+')">Delete</button>':r.status==='SUBMITTED'&&canVoid?'<button class="btn danger tiny" type="button" onclick="removeShiftEntry('+i+')">Void</button>':'')+'</td></tr>';
    }).join('');
    T.shiftEntries=reports;
    const submitted=reports.filter(r=>r.status==='SUBMITTED').length,drafts=reports.filter(r=>r.status==='DRAFT').length;
    html('tm_shift_entries','<div class="tiom-card-title"><div><b>SAVED SHIFT ENTRIES · '+reports.length+'</b><span>'+safe(d.date)+' · Shift '+safe(d.shift)+' · '+submitted+' saved · '+drafts+' existing drafts</span></div><div class="report-buttons"><button class="btn primary tiny" onclick="newMisReport();document.getElementById(&quot;tm_driver_panel&quot;)?.scrollIntoView({block:&quot;nearest&quot;})">+ New Report</button></div></div><div class="tiom-mis-toolbar"><input id="tm_shift_search" placeholder="Search truck / driver / ref" oninput="filterShiftEntries()"><select id="tm_shift_status" onchange="filterShiftEntries()"><option value="">All statuses</option><option value="DRAFT">Existing drafts</option><option value="SUBMITTED">Saved</option><option value="VOID">Void</option></select></div><div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Vehicle</th><th>Driver</th><th>Ref</th><th>Trips</th><th>MT</th><th>Status</th><th>Action</th></tr></thead><tbody id="tm_shift_entry_rows">'+(body||'<tr><td colspan="7">No entries saved for this shift.</td></tr>')+'</tbody></table></div>');
  }
  window.filterShiftEntries=function(){const term=v('tm_shift_search').trim().toLowerCase(),status=v('tm_shift_status');q('tm_shift_entry_rows')?.querySelectorAll('tr[data-search]').forEach(r=>{r.hidden=!r.dataset.search.includes(term)||(status&&r.dataset.status!==status)})};
  window.openShiftEntry=function(i,edit){
    const r=T.shiftEntries?.[i];if(!r||T.savingMis||T.loadingMis||T.loadingMisReport)return;
    if(typeof hasDirtyMachineSetup==='function'&&hasDirtyMachineSetup()){toast('Save pending Machine Setup changes before switching reports.',true);return}
    if(T.misEditMode||(!['SUBMITTED','VOID'].includes(T.misReportStatus)&&(v('tm_vehicle')||collectTripRows().some(r=>r.materialId||r.sourceLocationId||r.destinationLocationId||r.machineId||r.wbMovementKey||r.loadingTime||r.unloadingTime)))){
      if(!confirm('Switch report? Unsaved changes in the current report will be discarded. Save first if needed.'))return;
    }
    loadMisReport(r.reportId,!!edit,true);
    q('tm_driver_panel')?.scrollIntoView({block:'nearest'});
  };

  window.removeShiftEntry=function(i){
    const report=T.shiftEntries?.[i];if(!report||report.status==='VOID'||T.savingMis||T.loadingMis||T.loadingMisReport||T.misEditMode)return;
    if(report.status==='SUBMITTED'&&!S.boot.user.isManagement)return;
    if(hasDirtyMachineSetup()){toast('Save pending Machine Setup changes first.',true);return}
    if(!confirm(report.status==='DRAFT'?'Delete this existing draft?':'Mark this saved report VOID? The historical record will be retained.'))return;
    const reason=report.status==='DRAFT'?'':prompt('Enter reason for VOID:','');
    if(report.status==='SUBMITTED'&&(!reason||reason.trim().length<5)){toast('Enter a clear VOID reason.',true);return}
    const context={date:T.mis.date,shift:T.mis.shift},body=q('tiom_mis_body');
    // Preserve unsaved new entry; do not reload away from unrelated saved-draft edits.
    if(T.misReportId&&T.misReportId!==report.reportId&&T.misReportStatus==='DRAFT'){toast('Save or close the current existing draft first.',true);return}
    if(!T.misReportId)draftSave();
    T.loadingMisReport=true;setMisContextLocked(true);if(body)body.inert=true;
    appRun(function(result){
      T.loadingMisReport=false;if(q('tiom_mis_body')!==body)return;if(body)body.inert=false;
      T.openReportAfterLoad=T.misReportId===report.reportId?'':T.misReportId;T.unlockAfterLoad=false;
      toast(result.message);loadTiomMis(context);
    },function(e){T.loadingMisReport=false;if(q('tiom_mis_body')!==body)return;if(body)body.inert=false;setMisContextLocked(false);toast(e.message,true)}).removeTiomMisReport({reportId:report.reportId,reason:reason||''});
  };

  function deploymentMachineIds(sourceId){const ids=new Set();for(const r of (T.mis?.deployments||[]))if(r.sourceLocationId===sourceId&&r.machineId)ids.add(r.machineId);for(const r of deploymentRows())if(r.sourceLocationId===sourceId&&r.machineId)ids.add(r.machineId);return ids}
  function machinesForSource(sourceId,selected,loadingTime=''){
  const all=[...(T.mis?.machines||[])];
  if(!sourceId)return selected?all.filter(x=>x.id===selected):[];
  const edited=deploymentRows().filter(r=>r.machineId&&r.sourceLocationId);
  const ids=new Set(edited.map(r=>r.deploymentId).filter(Boolean));
  const current=[...(T.mis?.deployments||[]).filter(r=>!ids.has(r.deploymentId)),...edited];
  const startHour=Number((T.mis?.shiftStart||((v('tm_date')||'')<'2026-10-01'?({A:'05:00',B:'13:00',C:'21:00'}):({A:'06:00',B:'14:00',C:'22:00'}))[v('tm_shift')]||'06:00').split(':')[0]);
  const minute=t=>{if(!t)return null;const p=t.split(':').map(Number);if(p.length<2||p.some(x=>!Number.isFinite(x)))return null;let m=p[0]*60+p[1];if(m<startHour*60)m+=1440;return m};
  const at=minute(loadingTime);
  const during=r=>at===null||((!r.fromTime||minute(r.fromTime)<=at)&&(!r.toTime||at<minute(r.toTime)));
  const assignedHere=new Set(current.filter(r=>r.sourceLocationId===sourceId&&during(r)).map(r=>r.machineId).filter(Boolean));
  const assignedElsewhere=new Set(current.filter(r=>r.sourceLocationId&&r.sourceLocationId!==sourceId&&during(r)&&(at!==null||!r.toTime)).map(r=>r.machineId).filter(Boolean));
  const registered=new Set(current.map(r=>r.machineId));
  const available=all.filter(x=>x.id===selected||assignedHere.has(x.id)||(!assignedElsewhere.has(x.id)&&!(at!==null&&registered.has(x.id))));
  available.sort((a,b)=>(assignedHere.has(b.id)?1:0)-(assignedHere.has(a.id)?1:0)||String(a.label||a.id).localeCompare(String(b.label||b.id)));
  return available;
}
  // Transfer is intentionally loaded from the saved database, not the HMR
  // grid's hidden IDs (or a restored local driver draft). A machine entered
  // 06:00–14:00 is still eligible for an earlier audited changeover.
  window.openMachineTransfer=function(preselect='',setupSaved=false){
    if(!preselect&&!setupSaved&&hasDirtyMachineSetup()){
      if(!confirm('Save pending Machine Setup changes before transferring?'))return;
      window.saveDeployments(()=>window.openMachineTransfer('',true));return;
    }
    const panel=q('tm_transfer_panel'),date=v('tm_date'),shift=v('tm_shift');
    if(!panel)return;
    panel.hidden=false;
    panel.dataset.deploymentId='';
    panel.innerHTML='<div class="tiom-card-title"><b>Transfer equipment</b><button type="button" class="btn secondary tiny" onclick="cancelMachineTransfer()">Cancel</button></div><p class="note">Loading saved machine assignments…</p>';
    appRun(function(result){
      // Ignore stale responses if date/shift was changed while loading.
      if(v('tm_date')!==date||v('tm_shift')!==shift||panel.hidden)return;
      T.transferRows=(result.rows||[]).filter(r=>r.deploymentId&&r.machineId&&r.sourceLocationId);
      T.transferLocations=result.locations||[];
      if(!T.transferRows.length){
        const saved=Number(result.savedCount||0);
        panel.innerHTML='<div class="tiom-card-title"><b>Transfer equipment</b><button type="button" class="btn secondary tiny" onclick="cancelMachineTransfer()">Close</button></div><p class="note">'+(saved
          ? 'Found '+saved+' saved assignment(s), but all are finished before shift end. Select the latest unfinished machine assignment or check the operating date and shift.'
          : 'No equipment assignments saved for this date and shift. Save Machine Setup first.')+'</p>';
        return;
      }
      panel.innerHTML=`<div class="tiom-card-title"><b>Transfer equipment to another location</b><button type="button" class="btn secondary tiny" onclick="cancelMachineTransfer()">Cancel</button></div>
        <label class="tm-transfer-picker">Choose saved equipment / current location
          <select id="tm_transfer_choice" onchange="chooseMachineTransfer()">
            <option value="">-- Select equipment to transfer --</option>
            ${T.transferRows.map(r=>`<option value="${safe(r.deploymentId)}">${safe((r.machineLabel||r.machineId)+' — '+(r.sourceLabel||r.sourceLocationId))}</option>`).join('')}
          </select>
        </label><span class="note">Finish the work at the current location and select where the machine moves. Full-shift end times are allowed.</span>`;
      if(preselect){const chosen=T.transferRows.find(r=>r.deploymentId===preselect);if(chosen){window.startMachineTransfer(preselect);return}toast('This location assignment has ended. Choose the machine’s latest location.',true)}
      panel.scrollIntoView({block:'nearest',behavior:'smooth'});
    },function(e){
      if(panel.hidden)return;
      panel.innerHTML='<div class="tiom-card-title"><b>Transfer equipment</b><button type="button" class="btn secondary tiny" onclick="cancelMachineTransfer()">Close</button></div><p class="bad">'+safe(e.message||'Could not load saved assignments')+'</p>';
    }).getTiomTransferOptions({date,shift});
  };
  window.chooseMachineTransfer=function(){
    const deploymentId=v('tm_transfer_choice');
    if(deploymentId)window.startMachineTransfer(deploymentId);
  };
  window.startMachineTransfer=function startMachineTransfer(deploymentId){
    const r=(T.transferRows||[]).find(x=>x.deploymentId===deploymentId);
    const panel=q('tm_transfer_panel');
    if(!r||!panel){toast('Saved machine assignment is unavailable. Reload Transfer Equipment.',true);return}
    const destinations=(T.transferLocations||[]).filter(x=>x.id!==r.sourceLocationId);
    if(!destinations.length){toast('No other active locations are configured.',true);return}
    panel.hidden=false;
    panel.dataset.deploymentId=r.deploymentId;
    panel.innerHTML=`<div class="tiom-card-title"><b>Transfer ${safe(r.machineLabel||r.machineId)} from ${safe(r.sourceLabel||r.sourceLocationId)}</b><button type="button" class="btn secondary tiny" onclick="cancelMachineTransfer()">Cancel</button></div>
      <div class="tm-transfer-fields">
        <label>Finish at current location<input type="time" id="tm_transfer_end" required></label>
        <label>Start at new location<input type="time" id="tm_transfer_start" required></label>
        <label>New source / location<select id="tm_transfer_destination">${opts(destinations)}</select></label>
        <label>Operator at new location<select id="tm_transfer_operator">${opts(T.mis?.operators||[],r.operatorId)}</select></label><label>Activity at new location<select id="tm_transfer_activity">${opts(T.mis?.activities||[],r.activity)}</select></label><label>Remark (optional)<input id="tm_transfer_notes" maxlength="250" placeholder="Work completed, moving location"></label>
      </div>
      <button type="button" id="tm_transfer_confirm" class="btn primary small" onclick="confirmMachineTransfer()">Confirm Transfer</button>
      <span class="note">Existing trips and HMR are preserved. The previous assignment ends at the verified transfer time.</span>`;
    if(q('tm_transfer_operator'))q('tm_transfer_operator').value=r.operatorId||'';
    if(q('tm_transfer_activity'))q('tm_transfer_activity').value=r.activity||'';
    q('tm_transfer_end')?.addEventListener('change',()=>{if(!v('tm_transfer_start'))q('tm_transfer_start').value=v('tm_transfer_end')});
    panel.scrollIntoView({block:'nearest',behavior:'smooth'});
  };
  window.cancelMachineTransfer=function cancelMachineTransfer(){const el=q('tm_transfer_panel');if(el){el.hidden=true;el.innerHTML='';el.dataset.deploymentId=''}};
  window.confirmMachineTransfer=function confirmMachineTransfer(){
  const panel=q('tm_transfer_panel'),deploymentId=panel?.dataset.deploymentId||'';
  const endTime=v('tm_transfer_end'),startTime=v('tm_transfer_start'),destinationLocationId=v('tm_transfer_destination');
  if(!deploymentId||!endTime||!startTime||!destinationLocationId){toast('Enter both times and choose the new location.',true);return}
  const btn=q('tm_transfer_confirm');if(btn)btn.disabled=true;
  appRun(function(r){toast(r.message);cancelMachineTransfer();refreshDeploymentGrid(r.rows)},function(e){toast(e.message,true);if(btn)btn.disabled=false}).transferTiomSourceDeployment({
    date:v('tm_date'),shift:v('tm_shift'),deploymentId,destinationLocationId,endTime,startTime,notes:v('tm_transfer_notes'),operatorId:v('tm_transfer_operator'),activity:v('tm_transfer_activity')
  });
};
  window.tripLoadTimeChanged=function tripLoadTimeChanged(i){
  const id='tm_mac_'+i,selected=v(id);
  const source=v('tm_src_'+i),loading=v('tm_lt_'+i),available=machinesForSource(source,selected,loading);
  const sh=String(T.mis?.shiftStart||'06:00').slice(0,5), minute=t=>{const [h,m]=String(t).split(':').map(Number);const n=h*60+m;return String(t).slice(0,5)<sh?n+1440:n};
  const at=minute(loading);
  const assigned=new Set((T.mis?.deployments||[]).filter(r=>r.sourceLocationId===source&&(!r.fromTime||minute(r.fromTime)<=at)&&(!r.toTime||at<minute(r.toTime))).map(r=>r.machineId));
  const candidates=available.filter(x=>assigned.has(x.id));
  // Do not replace an explicit operator selection or guess among several machines.
  comboReplace(id,available,selected||((loading&&candidates.length===1)?candidates[0].id:''));
  draftSave();
};

  function leadPreview(i){const src=v('tm_src_'+i),dst=v('tm_dst_'+i),wb=!!v('tm_wb_'+i),source=(T.mis?.sourceLocations||[]).find(x=>x.id===src),rl=source&&source.benchRl!=null?Number(source.benchRl):NaN,mode=wb?'WITH_WB':'WITHOUT_WB';if(!src||!dst)return{leadKm:null,routeMode:mode,status:'Select destination'};if(!Number.isFinite(rl))return{leadKm:null,routeMode:mode,status:'RL missing in Source Master'};const exact=(T.mis?.leadRules||[]).filter(x=>x.sourceLocationId===src&&x.destinationLocationId===dst&&Number(x.benchRl)===rl&&x.routeMode===mode);if(exact.length===1)return{leadKm:Number(exact[0].leadKm),routeMode:mode,status:'OK',benchRl:rl};if(exact.length>1)return{leadKm:null,routeMode:mode,status:'Lead Master conflict'};const route=(T.mis?.routes||[]).find(x=>x.sourceLocationId===src&&x.destinationLocationId===dst&&x.routeMode===mode);return{leadKm:null,routeMode:mode,status:route?'Lead not configured':'Route not configured',benchRl:rl}}
  // Keep the LEAD preview to a single compact line. The full diagnosis stays
  // in the tooltip; its value (and all saved master/route logic) is unchanged.
  const compactLeadStatus={
    'Select destination':'—',
    'RL missing in Source Master':'No RL',
    'Lead Master conflict':'Conflict',
    'Lead not configured':'No lead',
    'Route not configured':'No route'
  };
  window.updateLead=function(i){const out=leadPreview(i),el=q('tm_lead_'+i);if(el){
    el.dataset.lead=out.leadKm==null?'':String(out.leadKm);
    el.title=[out.leadKm==null?out.status:'Lead calculated from Route Master',out.routeMode||'',out.benchRl!=null?'RL '+out.benchRl:''].filter(Boolean).join(' · ');
    el.textContent=out.leadKm==null?(compactLeadStatus[out.status]||'—'):(n(out.leadKm,3)+' km');
  }return out};

  window.tripSourceChanged=function(i){const selected=v('tm_mac_'+i),rows=machinesForSource(v('tm_src_'+i),selected,v('tm_lt_'+i));comboReplace('tm_mac_'+i,rows,selected);if(!selected&&rows.length===1)comboSet('tm_mac_'+i,rows[0].id);tripPeriodChanged(i);updateLead(i);draftSave()};

  function savedPeriods(source,machine){return (T.mis?.deployments||[]).filter(r=>r.deploymentId&&r.sourceLocationId===source&&r.machineId===machine)}
  function periodLabel(r){return (r.fromTime||T.mis?.shiftStart||'Shift start')+' – '+(r.toTime||T.mis?.shiftEnd||'Shift end')}
  function periodOptions(source,machine,selected){const rows=savedPeriods(source,machine);return opts(rows.map(r=>({id:r.deploymentId,label:periodLabel(r)})),rows.some(r=>r.deploymentId===selected)?selected:(rows.length===1?rows[0].deploymentId:''))}
  window.quickSourceChanged=function(){
    const source=v('tm_qsrc'),el=q('tm_qmac');if(!el)return;
    const ids=new Set((T.mis?.deployments||[]).filter(r=>r.sourceLocationId===source&&r.deploymentId).map(r=>r.machineId));
    const choices=(T.mis?.machines||[]).filter(m=>ids.has(m.id));
    const old=el.value;el.innerHTML=opts(choices,choices.some(x=>x.id===old)?old:choices.length===1?choices[0].id:'');
    quickPeriodChanged();
  };
  window.quickPeriodChanged=function(){const el=q('tm_qdep');if(el)el.innerHTML=periodOptions(v('tm_qsrc'),v('tm_qmac'),el.value)};
  window.tripPeriodChanged=function(i,clear=false){const el=q('tm_dep_'+i);if(!el)return;el.innerHTML=periodOptions(v('tm_src_'+i),v('tm_mac_'+i),clear?'':el.value);el.hidden=savedPeriods(v('tm_src_'+i),v('tm_mac_'+i)).length<=1;draftSave()};
  function manualGroupRows(rows){const groups=new Map();for(const r of rows){
    if(r.wbMovementKey||!r.materialId||!r.sourceLocationId||!r.machineId||!r.destinationLocationId||r.loadingTime||r.unloadingTime)continue;
    const key=JSON.stringify([r.materialId,r.sourceLocationId,r.machineId,r.destinationLocationId,r.deploymentId||'',r.remarks||'']);
    const g=groups.get(key)||{...r,count:0};g.count++;groups.set(key,g)
  }return [...groups.values()]}
  function renderQuickSummary(){const el=q('tm_quick_summary');if(!el)return;const rows=collectTripRows();const filled=rows.filter(r=>r.wbMovementKey||r.materialId||r.sourceLocationId||r.machineId||r.destinationLocationId||r.loadingTime||r.unloadingTime);const groups=manualGroupRows(filled);
    el.innerHTML='<b>'+filled.length+' / 80 trip rows</b> · '+filled.filter(r=>r.wbMovementKey).length+' WB · '+filled.filter(r=>!r.wbMovementKey).length+' manual'+(groups.length?'<div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Material</th><th>Source</th><th>Machine</th><th>Destination</th><th>Period</th><th>Trips</th><th>MT (factor)</th></tr></thead><tbody>'+groups.map(g=>{const period=savedPeriods(g.sourceLocationId,g.machineId).find(p=>p.deploymentId===g.deploymentId),f=factorForMaterial(g.materialId);return '<tr><td>'+safe(g.materialId)+'</td><td>'+safe(g.sourceLocationId)+'</td><td>'+safe(g.machineId)+'</td><td>'+safe(g.destinationLocationId)+'</td><td>'+safe(period?periodLabel(period):'—')+'</td><td>'+g.count+'</td><td>'+(f==null?'Pending factor':n(f*g.count))+'</td></tr>'}).join('')+'</tbody></table></div>':'')+'<small>Use Detailed Entry to inspect or correct individual trips, including WB-linked trips.</small>';
  }
  window.setMisTripMode=function(quick){T.misQuick=!!quick;const panel=q('tm_quick_panel'),grid=q('tm_trip_grid');if(panel)panel.hidden=!quick;if(grid){grid.hidden=!!quick;grid.style.display=quick?'none':'';}if(q('tm_quick_mode'))q('tm_quick_mode').className='btn '+(quick?'primary':'secondary')+' tiny';if(q('tm_detail_mode'))q('tm_detail_mode').className='btn '+(!quick?'primary':'secondary')+' tiny';if(quick){quickSourceChanged();renderQuickSummary()}};
  window.addQuickTrips=function(){
    if(T.savingMis||T.loadingMis||T.loadingMisReport||(['SUBMITTED','VOID'].includes(T.misReportStatus)&&!T.misEditMode))return;
    if(hasDirtyMachineSetup()){toast('Save pending Machine Setup before adding trips.',true);return}
    const materialId=v('tm_qmat'),sourceLocationId=v('tm_qsrc'),machineId=v('tm_qmac'),destinationLocationId=v('tm_qdst'),deploymentId=v('tm_qdep'),count=Number(v('tm_qcount'));
    if(!materialId||!sourceLocationId||!machineId||!destinationLocationId||!deploymentId||!Number.isInteger(count)||count<1){toast('Select material, source, machine, working period, destination and a positive whole trip count.',true);return}
    if(!savedPeriods(sourceLocationId,machineId).some(r=>r.deploymentId===deploymentId)){toast('Working period changed. Reload Machine Setup.',true);return}
    const rows=collectTripRows().filter(r=>r.wbMovementKey||r.materialId||r.sourceLocationId||r.machineId||r.destinationLocationId||r.loadingTime||r.unloadingTime);
    if(rows.length+count>80){toast('Maximum 80 trips per report. '+(80-rows.length)+' spaces remaining. No trips were added.',true);return}
    const trip={materialId,sourceLocationId,machineId,destinationLocationId,deploymentId,loadingTime:'',unloadingTime:'',wbMovementKey:''};
    rows.push(...Array.from({length:count},()=>({...trip})));
    T.misRows=Math.max(15,rows.length);renderMisRows(rows);renderQuickSummary();draftSave();toast(count+' manual trip(s) added.');
  };
  function renderMisRows(existing){const d=T.mis,rows=existing||[];let h='';for(let i=0;i<T.misRows;i++){const r=rows[i]||{};const machines=machinesForSource(r.sourceLocationId||'',r.machineId||'',r.loadingTime||'');const wb=r.wbMovementKey?`<span class="wb-chip" title="${safe(r.wbMovementKey)}">${safe(r.wbMovementNo||'WB')}</span>`:'<span class="manual-chip">Manual</span>';const qtxt=r.qtyMt!=null?`${r.wbMovementKey?'WB ':'Trip '}${n(r.qtyMt)}`:'Auto';h+=`<tr class="${r.wbMovementKey?'wb-linked-row':''}"><td>${i+1}<input type="hidden" id="tm_wb_${i}" value="${safe(r.wbMovementKey||'')}"><input type="hidden" id="tm_rem_${i}" value="${safe(r.remarks||'')}"></td><td>${wb}</td><td>${combo('tm_mat_'+i,d.products||[],r.materialId,`updateMisQty(${i});draftSave()`,'Material')}</td><td>${combo('tm_src_'+i,d.sourceLocations||[],r.sourceLocationId,`tripSourceChanged(${i})`,'Source')}</td><td>${combo('tm_mac_'+i,machines,r.machineId,`tripPeriodChanged(${i})`,'Source first')}<select id="tm_dep_${i}" title="Working period (required when source was revisited without loading time)" onchange="draftSave()" ${savedPeriods(r.sourceLocationId,r.machineId).length<=1?'hidden':''}>${periodOptions(r.sourceLocationId,r.machineId,r.deploymentId)}</select></td><td><input id="tm_lt_${i}" type="time" value="${safe(r.loadingTime||'')}" onchange="tripLoadTimeChanged(${i})"></td><td>${combo('tm_dst_'+i,d.destinationLocations||[],r.destinationLocationId,`updateLead(${i});draftSave()`,'Destination')}</td><td class="qty-preview" id="tm_lead_${i}" data-lead="${r.leadKm??''}">${r.leadKm!=null?n(r.leadKm,3)+' km':'—'}</td><td><input id="tm_ut_${i}" type="time" value="${safe(r.unloadingTime||'')}" onchange="draftSave()"></td><td class="qty-preview" id="tm_qty_${i}" data-qty="${r.qtyMt??''}">${qtxt}</td></tr>`}html('tm_trip_rows',h);for(let i=0;i<T.misRows;i++){updateLead(i);if(v('tm_wb_'+i)){for(const prefix of ['tm_mat_','tm_src_','tm_dst_']){const field=q(prefix+i+'_text');if(field){field.readOnly=true;field.classList.add('wb-truth-locked');field.title='Authoritative WB field — cannot edit. Change the WB master mapping if incorrect.';field.removeAttribute('list');}}}}renderQuickSummary()}

  window.addMisRows=function(c){setMisTripMode(false);const old=collectTripRows();T.misRows=Math.min(80,T.misRows+c);renderMisRows(old)};
  window.misVehicleChanged=function(){
    const vehicleId=v('tm_vehicle'),x=(T.mis?.vehicles||[]).find(a=>a.id===vehicleId);
    const switching=!!T.lastVehicleId&&T.lastVehicleId!==vehicleId;
    if(switching&&q('tm_wb_linked'))q('tm_wb_linked').innerHTML='';
    if(switching){
      for(const id of ['tm_open_kmr','tm_open_hmr']){
        const el=q(id);if(el&&el.dataset.autofill==='1'){el.value='';el.dataset.autofill='0';}
      }
      // WB movements belong to a specific truck. Never leave previous truck
      // WB chips visible after switching to a different truck. Preserve
      // unsaved manual entries instead of silently deleting user work.
      const rows=collectTripRows(),oldWb=rows.filter(r=>r.wbMovementKey);
      if(oldWb.length){
        const retained=rows.filter(r=>!r.wbMovementKey);
        T.misRows=Math.max(15,retained.length);
        renderMisRows(retained);
        if(q('tm_wb_state'))q('tm_wb_state').textContent=
          'Cleared '+oldWb.length+' WB row(s) from the previous truck. Checking confirmed WB movements for '+vehicleId+'…';
      }
    }
    T.lastVehicleId=vehicleId;
    for(const [id,key] of [['tm_open_kmr','previousKmr'],['tm_open_hmr','previousHmr']]){
      const el=q(id);if(el&&x&&x[key]!=null&&!el.value){el.value=x[key];el.dataset.autofill='1';}
    }
    wireDriverMeterCalc();draftSave();loadTiomWbSuggestions(!T.misReportId)
  };
  function factorForMaterial(id){
    if(!id)return null;
    const p=(T.mis?.products||[]).find(x=>x.id===id);
    const txt=((p?.label||'')+' '+id).toUpperCase().replace(/[^A-Z0-9]+/g,' ').trim();
    const factors=T.mis?.factors||[];
    const aliases=[['SUBGRADE',/\bSUB\s*GRADE\b/],['BOULDER',/\bBOULDERS?\b/],['ROM_LUMPS',/\bLUMPS?\b/]];
    const canonical=aliases.find(x=>x[1].test(txt));
    if(canonical){
      const matched=factors.filter(f=>String(f.materialCode||'').toUpperCase()===canonical[0])
        .sort((a,b)=>String(b.effectiveFrom||'').localeCompare(String(a.effectiveFrom||'')))[0];
      return matched?matched.factor:null;
    }
    const matched=factors.find(f=>{
      const c=String(f.materialCode||'').toUpperCase().replace(/[^A-Z0-9]+/g,' ').trim();
      return c&&(id.toUpperCase()===String(f.materialCode||'').toUpperCase()||(' '+txt+' ').includes(' '+c+' '));
    });
    return matched?matched.factor:null;
  }
  window.updateMisQty=function(i){
    const el=q('tm_qty_'+i);if(!el)return;
    // A linked WB row must continue to show its actual weighed tonnage.
    if(v('tm_wb_'+i)){el.textContent=el.dataset.qty!==''&&el.dataset.qty!=null?'WB '+n(el.dataset.qty):'WB weight';return}
    const f=factorForMaterial(v('tm_mat_'+i));
    el.textContent=f==null?'Qty pending':n(f)+' MT';
  };
  function wireDriverMeterCalc(){const ka=parseFloat(v('tm_open_kmr')),kb=parseFloat(v('tm_close_kmr')),ha=parseFloat(v('tm_open_hmr')),hb=parseFloat(v('tm_close_hmr'));if(q('tm_km_run'))q('tm_km_run').value=Number.isFinite(ka)&&Number.isFinite(kb)&&kb>=ka?(kb-ka).toFixed(2):'';if(q('tm_hmr_run'))q('tm_hmr_run').value=Number.isFinite(ha)&&Number.isFinite(hb)&&hb>=ha?(hb-ha).toFixed(2):''}
  function wireKmrCalc(){['tm_open_kmr','tm_close_kmr','tm_open_hmr','tm_close_hmr'].forEach(id=>q(id)?.addEventListener('input',()=>{q(id).dataset.autofill='0';wireDriverMeterCalc();draftSave()}));wireDriverMeterCalc()}
  function collectTripRows(){const rows=[];for(let i=0;i<T.misRows;i++){const qty=q('tm_qty_'+i)?.dataset?.qty||'',lead=q('tm_lead_'+i)?.dataset?.lead||'';rows.push({wbMovementKey:v('tm_wb_'+i),materialId:v('tm_mat_'+i),sourceLocationId:v('tm_src_'+i),leadKm:lead,machineId:v('tm_mac_'+i),deploymentId:v('tm_dep_'+i),remarks:v('tm_rem_'+i),loadingTime:v('tm_lt_'+i),destinationLocationId:v('tm_dst_'+i),unloadingTime:v('tm_ut_'+i),qtyMt:qty})}return rows}
  function collectMis(includeId=true){return {reportId:includeId?T.misReportId:'',date:v('tm_date'),shift:v('tm_shift'),vehicleId:v('tm_vehicle'),operatorId:v('tm_operator'),paperRef:v('tm_ref'),openingKmr:v('tm_open_kmr'),closingKmr:v('tm_close_kmr'),openingHmr:v('tm_open_hmr'),closingHmr:v('tm_close_hmr'),notes:v('tm_notes'),rows:collectTripRows()}}
  window.draftSave=draftSave;
  // Already reconciled WB movements are shown for reference, never copied
  // into a new trip report. This avoids duplicate links while keeping WB
  // facts visible when all of a truck's movements are already allocated.
  function renderMisLinkedWb(rows){
    const panel=q('tm_wb_linked');if(!panel)return;
    const links=Array.isArray(rows)?rows:[];
    if(!links.length){panel.innerHTML='';return}
    panel.innerHTML=`<div class="tiom-wb-linked-title"><b>${links.length} WB movement(s) already linked to MIS</b><span>View only — cannot add again</span></div>
      <div class="table-wrap"><table class="tiom-wb-linked-table">
      <thead><tr><th>WB No.</th><th>Material</th><th>Net MT</th><th>Existing MIS</th></tr></thead>
      <tbody>${links.map(r=>`<tr><td>${safe(r.movementNo||'—')}</td><td>${safe(r.material||'—')}</td>
      <td>${n(r.netMt??0,2)}</td><td>${r.linkState==='SAVED_REPORT'&&r.reportId
        ?'<button type="button" class="btn secondary tiny" onclick="openLinkedWbReport(\''+safe(r.reportId)+'\')">Open report · '+safe(r.reportStatus||'Saved')+'</button>'
        :'<span title="The saved MIS link could not be verified for this vehicle/date/shift">Check linked report</span>'}</td></tr>`).join('')}</tbody>
      </table></div>`;
  }
  function renderMisAvailableWb(rows){
    const panel=q('tm_wb_available');if(!panel)return;
    const available=(Array.isArray(rows)?rows:[]).filter(w=>!w.linkedToThisReport);
    if(!available.length){panel.innerHTML='';return;}
    const shown=available.slice(0,30);
    const note=T.misReportStatus==='SUBMITTED'
      ?'Read only — unlock Edit (Key), verify the trip and destination, then use Load WB Rows.'
      :'WB pending linkage only. Use Load WB Rows to add confirmed movements; manual trip completion cannot be inferred.';
    panel.innerHTML='<div class="tiom-wb-linked-title"><b>'+available.length+
      ' confirmed WB movement(s) not linked to a saved MIS report for this vehicle</b><span>'+
      safe(note)+'</span></div><div class="table-wrap"><table class="tiom-entry-table"><thead>'+
      '<tr><th>WB No</th><th>Material</th><th>Source</th><th>Destination</th><th>Net MT</th><th>Mapping</th></tr></thead><tbody>'+
      shown.map(w=>'<tr><td>'+safe(w.movementNo||'—')+'</td><td>'+safe(w.materialLabel||w.materialRaw||'—')+
        '</td><td>'+safe(w.sourceRaw||'—')+'</td><td>'+safe(w.destinationRaw||'—')+
        '</td><td>'+n(w.netMt??0,2)+'</td><td>'+(
        w.materialId&&w.sourceLocationId&&w.destinationLocationId?'Mapped':'Master mapping required'
        )+'</td></tr>').join('')+'</tbody></table></div>'+
      (available.length>shown.length?'<small>Showing first '+shown.length+' of '+available.length+' movements.</small>':'');
  }
  window.openLinkedWbReport=function(reportId){
    if(!reportId)return;
    if(!T.misReportId)draftSave();
    if(q('tm_wb_linked'))q('tm_wb_linked').innerHTML='';
    loadMisReport(reportId,false);
  };
  window.loadTiomWbSuggestions=function(autoFill){
    const vehicleId=v('tm_vehicle'),date=v('tm_date'),shift=v('tm_shift'),reportId=T.misReportId||'';
    const requestNo=T.wbRequestNo=(T.wbRequestNo||0)+1;
    if(!vehicleId){
      T.wbSuggestions=[];renderMisLinkedWb([]);
      if(q('tm_wb_state'))q('tm_wb_state').textContent='Select a tripper to load confirmed WB rows.';
      return;
    }
    const isCurrent=()=>requestNo===T.wbRequestNo &&
      vehicleId===v('tm_vehicle')&&date===v('tm_date')&&shift===v('tm_shift')&&
      reportId===(T.misReportId||'');
    appRun(function(d){
      if(!isCurrent())return; // Prevent a slow response from another truck adding wrong WB rows.
      T.wbSuggestions=d.rows||[];
      renderMisLinkedWb(d.linkedRows||[]);
      renderMisAvailableWb(T.wbSuggestions);
      if(d.state==='AWAITING_WB_CONFIRMATION'){
        if(q('tm_wb_state'))q('tm_wb_state').textContent=
          (d.message||'WB confirmation pending.')+
          ' Existing WB-linked and manual entries have not been cleared.';
        return;
      }
      for(const w of T.wbSuggestions){
        if(w.materialId&&!((T.mis?.products||[]).some(p=>p.id===w.materialId)))
          (T.mis.products||(T.mis.products=[])).push({
            id:w.materialId,label:(w.materialLabel||w.materialRaw||w.materialId)+' · '+w.materialId
          });
      }
      // The server returns only WB keys eligible for this exact truck and
      // MIS report. Recheck even a restored browser draft against those keys.
      const allowed=new Map(T.wbSuggestions.map(w=>[w.movementKey,w]));
      const current=collectTripRows();
      const invalid=current.filter(r=>r.wbMovementKey&&!allowed.has(r.wbMovementKey));
      const clean=current.filter(r=>!r.wbMovementKey||allowed.has(r.wbMovementKey));
      const used=new Set(clean.map(r=>r.wbMovementKey).filter(Boolean));
      const incoming=autoFill?T.wbSuggestions.filter(w=>!used.has(w.movementKey)).map(w=>({
        wbMovementKey:w.movementKey,wbMovementNo:w.movementNo,
        materialId:w.materialId||'',sourceLocationId:w.sourceLocationId||'',
        destinationLocationId:w.destinationLocationId||'',
        machineId:w.machineId||'',loadingTime:'',unloadingTime:'',qtyMt:w.netMt
      })):[];
      const message=(d.message||'')+(invalid.length?
        ' Removed '+invalid.length+' stale or already-linked WB row(s) from this form.':'');
      if(q('tm_wb_state'))q('tm_wb_state').textContent=
        message+' WB material, source, destination and weight are locked to the confirmed movement.';
      if(!invalid.length&&!incoming.length)return;
      // Keep manual rows intact. Only remove invalid WB links and add eligible
      // current-truck movements; NEVER change saved reports or the WB ledger.
      const filled=clean.filter(r=>r.wbMovementKey||r.materialId||r.sourceLocationId||
        r.destinationLocationId||r.machineId||r.loadingTime||r.unloadingTime);
      const merged=[...filled,...incoming.slice(0,Math.max(0,80-filled.length))];
      if(incoming.length+filled.length>80&&q('tm_wb_state'))
        q('tm_wb_state').textContent='More eligible WB movements exist than the 80-row limit. Use another report for remaining rows.';
      T.misRows=Math.max(15,merged.length);
      renderMisRows(merged);
      if(incoming.length)window.setMisTripMode?.(false);
      for(let i=0;i<merged.length;i++)if(merged[i].sourceLocationId)tripSourceChanged(i);
      draftSave();
    },function(e){
      if(isCurrent()&&q('tm_wb_state'))q('tm_wb_state').textContent=e.message;
    }).getTiomWbSuggestions({date,shift,vehicleId,reportId});
  };
  window.copyPreviousMisRow=function(count=1){
    setMisTripMode(false);const rows=collectTripRows();let idx=-1;
    for(let i=rows.length-1;i>=0;i--)if(rows[i].materialId||rows[i].machineId){idx=i;break}
    if(idx<0){toast('Enter a source trip before copying.');return}
    const original=rows[idx],filled=rows.filter((x,i)=>i!==idx&&(x.wbMovementKey||x.materialId||x.sourceLocationId||x.destinationLocationId||x.machineId||x.loadingTime||x.unloadingTime));
    const copies=Math.min(Number(count)||1,80-filled.length-1);
    if(copies<=0){toast('Maximum 80 trips per report.');return}
    const safeCopy={materialId:original.materialId,sourceLocationId:original.sourceLocationId,destinationLocationId:original.destinationLocationId,machineId:original.machineId,deploymentId:original.deploymentId||'',loadingTime:'',unloadingTime:'',wbMovementKey:'',qtyMt:null,leadKm:null};
    const output=[...filled,original,...Array.from({length:copies},()=>({...safeCopy}))];
    T.misRows=Math.max(15,output.length);renderMisRows(output);draftSave();
  };
  function resetMisEditState(){T.misEditMode=false;T.misEditKey='';T.misEditReason=''}
  function setMisContextLocked(locked){['tm_date','tm_shift','tm_load','tm_prev_day','tm_next_day'].forEach(id=>{if(q(id))q(id).disabled=!!locked})}
  function renderMisEditBanner(){
    var old=q('mis_edit_banner');if(old)old.remove();
    if(!T.misEditMode||!T.currentMisReport)return;
    var el=document.createElement('div');el.id='mis_edit_banner';el.className='panel tiom-sap-card';
    el.innerHTML='<div class="tiom-card-title"><div><b>AUTHORIZED CORRECTION MODE</b><span>Submitted report · version '+safe(T.currentMisReport.version||1)+' → '+safe(Number(T.currentMisReport.version||1)+1)+'</span></div><button class="btn secondary tiny" onclick="cancelMisEdit()">Cancel Edit</button></div><div class="tiom-help"><b>Reason:</b> '+safe(T.misEditReason)+' · The original submitted version remains in the audit trail.</div>';
    if(q('tm_driver_panel'))q('tm_driver_panel').before(el);
    if(q('tm_save_next'))q('tm_save_next').disabled=true;
    if(q('tm_submit')){q('tm_submit').disabled=false;q('tm_submit').textContent='Save Corrected Version'}
    if(q('tm_draft_state'))q('tm_draft_state').textContent='Correction mode — changes are audit logged.';
  }
  function tiomNewMisReportId(){
    if(window.crypto&&typeof window.crypto.randomUUID==='function')return window.crypto.randomUUID();
    const bytes=window.crypto.getRandomValues(new Uint8Array(16));
    bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
    const hex=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('');
    return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
  }
  function misSaveButtonsBusy(busy){
    T.savingMis=!!busy;
    setMisContextLocked(!!busy||T.misEditMode);
    if(q('tm_save_next'))q('tm_save_next').disabled=!!busy||T.misEditMode;
    if(q('tm_submit'))q('tm_submit').disabled=!!busy;
    if(q('tm_draft_state'))q('tm_draft_state').textContent=busy?'Saving; checking server confirmation…':'';
  }
  window.saveMis=function(submit=true,next=false){
    if(T.savingMis||T.loadingMis||T.loadingMisReport)return;
    if(['SUBMITTED','VOID'].includes(T.misReportStatus)&&!T.misEditMode){toast('Use Edit (Key) to correct a saved report.',true);return}
    if(hasDirtyMachineSetup()){toast('Save pending Machine Setup changes first.',true);return}
    // Regular MIS saves always use the validated production submission path.
    // The legacy draft endpoint remains available for older clients and historical drafts.
    submit=true;
    if(T.misEditMode)next=false;
    const payload=collectMis(true),wasCorrection=!!T.misEditMode;
    if(!payload.reportId){
      if(!T.pendingMisReportId)T.pendingMisReportId=tiomNewMisReportId();
      payload.reportId=T.pendingMisReportId;
    }
    if(payload.reportId&&T.currentMisReport?.reportId===payload.reportId)payload.expectedVersion=T.currentMisReport.version;
    if(wasCorrection){
      payload.editKey=T.misEditKey;payload.editReason=T.misEditReason;
    }
    const expectedSavedVersion=Number(payload.expectedVersion||0)+1;
    const context={date:payload.date,shift:payload.shift};
    const body=q('tiom_mis_body');
    const active=()=>q('tiom_mis_body')===body;
    const finishSaved=result=>{
      misSaveButtonsBusy(false);
      if(!active())return;
      T.pendingMisReportId='';T.misReportId=result.reportId;
      try{localStorage.removeItem(misDraftKey())}catch(_){}
      resetMisEditState();T.misReportStatus='SUBMITTED';setMisLocked(true);
      if(q('mis_status_badge'))q('mis_status_badge').textContent='SAVED · v'+safe(result.version||expectedSavedVersion);
      T.openReportAfterLoad=next?'':result.reportId;if(next)T.misQuick=true;
      T.unlockAfterLoad=false;T.focusNextVehicle=!!next;
      toast(next?'Saved. Ready for the next vehicle.':(result.message||'MIS report saved.'));
      loadTiomMis(context);
    };
    misSaveButtonsBusy(true);
    appRun(finishSaved,function(error){
      if(!active()){T.savingMis=false;return}
      if(error.code==='CLIENT_TIMEOUT'||error.status===0){
        // Keep the same UUID and require the expected committed version/status.
        // Merely finding an older draft or submitted version is not confirmation.
        if(q('tm_draft_state'))q('tm_draft_state').textContent='Server response delayed; verifying saved report…';
        const uncertain=()=>{
          misSaveButtonsBusy(false);
          if(!active())return;
          if(q('tm_draft_state'))q('tm_draft_state').textContent='Save not confirmed. Check Saved Shift Entries before retrying.';
          toast('Save not confirmed. Current entry retained; check the saved version before retrying.',true);
        };
        appRun(function(saved){
          if(saved.reportId===payload.reportId&&saved.date===payload.date&&saved.shift===payload.shift&&saved.vehicleId===payload.vehicleId&&saved.status==='SUBMITTED'&&Number(saved.version)===expectedSavedVersion)finishSaved(saved);
          else uncertain();
        },uncertain).getTiomMisReport({reportId:payload.reportId});
      }else{
        misSaveButtonsBusy(false);toast(error.message,true);
      }
    }).submitTiomMisReport(payload);
  };
  window.clearMisForm=function(){if(!confirm('Clear this driver shift form? Unsaved entries in this form will be removed.'))return;try{localStorage.removeItem(misDraftKey())}catch(_){}resetMisEditState();T.misReportId='';T.pendingMisReportId='';T.misReportStatus='';T.currentMisReport=null;T.depRows=Math.max(1,(T.mis?.deployments||[]).length);T.misRows=15;T.lastVehicleId='';T.misQuick=true;setMisContextLocked(false);renderMisDesk()};
  window.newMisReport=function(){if(T.savingMis||T.loadingMis||T.loadingMisReport)return;if(hasDirtyMachineSetup()){toast('Save pending Machine Setup changes before starting a new report.',true);return}if((T.misEditMode||T.misReportStatus==='DRAFT'||(!T.misReportId&&(v('tm_vehicle')||v('tm_ref')||v('tm_notes'))))&&!confirm('Start a new report? Unsaved changes in this report will be discarded.'))return;try{localStorage.removeItem(misDraftKey())}catch(_){}resetMisEditState();T.misReportId='';T.pendingMisReportId='';T.misReportStatus='';T.currentMisReport=null;T.depRows=Math.max(1,(T.mis?.deployments||[]).length);T.misRows=15;T.lastVehicleId='';setMisContextLocked(false);renderMisDesk()};
  window.loadMisReport=function(id,unlockAfter,clearLocalDraft=false){
    if(T.loadingMisReport||T.loadingMis||T.savingMis)return;
    T.loadingMisReport=true;setMisContextLocked(true);const body=q('tiom_mis_body');if(body)body.inert=true;
    appRun(function(r){T.loadingMisReport=false;if(q('tiom_mis_body')!==body)return;if(body)body.inert=false;resetMisEditState();if(clearLocalDraft){try{localStorage.removeItem(misDraftKey())}catch(_){}}T.misReportId=id;T.misReportStatus=r.status||'';T.currentMisReport=r;fillMisForm(r,false);const b=q('mis_status_badge');if(b)b.textContent=r.status+(r.version?' · v'+r.version:'');loadTiomWbSuggestions(false);if(unlockAfter&&r.status==='SUBMITTED')setTimeout(requestMisEdit,0)},function(e){T.loadingMisReport=false;if(q('tiom_mis_body')!==body)return;if(body)body.inert=false;setMisContextLocked(!!T.misEditMode);toast(e.message,true)}).getTiomMisReport({reportId:id})
  };
  function renderMisViewNav(r){
    var old=q('mis_view_nav');if(old)old.remove();
    if(!r||!r.reportId||!Array.isArray(r.siblingReports))return;
    var options=r.siblingReports.map(function(x){
      return '<option value="'+safe(x.reportId)+'" '+(x.reportId===r.reportId?'selected':'')+'>'+safe(x.vehicle||x.vehicleId)+' · '+safe(x.operator||x.operatorId||'No driver')+' · '+safe(x.paperRef||'No ref')+' · '+safe(x.status)+'</option>';
    }).join('');
    var editButton=r.status==='SUBMITTED'?'<button class="btn primary tiny" onclick="requestMisEdit()">Edit (Key)</button>':'';
    var corrected=r.correctedBy?'<span>Last corrected by '+safe(r.correctedBy)+(r.correctedAt?' · '+safe(r.correctedAt):'')+'</span>':'';
    var el=document.createElement('div');el.id='mis_view_nav';el.className='panel tiom-sap-card tiom-report-switcher';
    el.innerHTML='<div class="tiom-card-title"><div><b>VIEWING SAVED TRIPPER REPORT</b><span>'+safe(r.date)+' · Shift '+safe(r.shift)+' · version '+safe(r.version||1)+'</span>'+corrected+'</div><div class="report-buttons">'+editButton+'<button class="btn secondary tiny" onclick="document.getElementById(&quot;tm_shift_entries&quot;)?.scrollIntoView({block:&quot;nearest&quot;})">↑ Saved Shift Entries</button><button class="btn primary tiny" onclick="newMisReport()">New Report</button></div></div><div class="tiom-driver-grid"><label>Select another Tripper / Report<select id="tm_report_switch" onchange="viewSiblingMisReport(this.value)">'+options+'</select></label><label>Current status<input readonly value="'+safe(r.status)+' · v'+safe(r.version||1)+'"></label></div>';
    if(q('tm_driver_panel'))q('tm_driver_panel').before(el);
  }
  window.viewSiblingMisReport=function(id){if(!id||id===T.misReportId)return;const i=(T.shiftEntries||[]).findIndex(r=>r.reportId===id);if(i>=0)openShiftEntry(i,false);else if(!T.misEditMode)loadMisReport(id,false);if(q('tm_report_switch'))q('tm_report_switch').value=T.misReportId};
  window.backToSavedReports=function(){resetMisEditState();T.prodTab='SAVED';tiomProdTab('SAVED')};
  function setMisLocked(locked){
    ['tm_driver_panel','tm_trip_panel'].forEach(id=>q(id)?.querySelectorAll('input,select,button').forEach(el=>el.disabled=!!locked));
    if(q('tm_save_next'))q('tm_save_next').disabled=!!locked||T.misEditMode;
    if(q('tm_submit')){q('tm_submit').disabled=!!locked;q('tm_submit').textContent='Save'}
    if(locked&&q('tm_draft_state'))q('tm_draft_state').textContent=T.misReportStatus==='VOID'?'VOID report is permanently read-only.':'Saved report is read-only. Use Edit (Key) for an authorized correction.';
  }
  function fillMisForm(r,local){
    if(!r)return;
    T.misReportStatus=r.status||'';T.currentMisReport=local?null:r;
    if(r.date&&q('tm_date'))q('tm_date').value=r.date;if(r.shift&&q('tm_shift'))q('tm_shift').value=r.shift;
    comboSet('tm_vehicle',r.vehicleId||'');comboSet('tm_operator',r.operatorId||'');if(q('tm_ref'))q('tm_ref').value=r.paperRef||'';
    if(q('tm_open_kmr'))q('tm_open_kmr').value=r.openingKmr??'';if(q('tm_close_kmr'))q('tm_close_kmr').value=r.closingKmr??'';
    if(q('tm_open_hmr'))q('tm_open_hmr').value=r.openingHmr??'';if(q('tm_close_hmr'))q('tm_close_hmr').value=r.closingHmr??'';
    if(q('tm_notes'))q('tm_notes').value=r.notes||'';
    T.misRows=Math.max(15,Math.min(80,(r.rows||[]).length||15));renderMisRows(r.rows||[]);if(!local)setMisTripMode(false);wireKmrCalc();wireDriverMeterCalc();
    if(q('tm_wb_linked'))q('tm_wb_linked').innerHTML='';
    if(q('tm_wb_available'))q('tm_wb_available').innerHTML='';
    setMisContextLocked(!!T.misEditMode);
    setMisLocked(r.status==='SUBMITTED'||r.status==='VOID');
    renderMisViewNav(local?null:r);
    if(local&&q('tm_draft_state'))q('tm_draft_state').textContent='Local draft restored'
  }
  window.requestMisEdit=function(){
    var r=T.currentMisReport;if(!r||r.status!=='SUBMITTED'){toast('Open a submitted report first.',true);return}
    if(!r.editKeyConfigured){toast('Submitted-report Edit Key is not configured. Management must set it first.',true);return}
    var dlg=q('option_dialog');if(!dlg)return;
    dlg.innerHTML='<form method="dialog" class="panel" onsubmit="event.preventDefault();confirmMisEditUnlock()"><h3>Unlock Submitted Report Edit</h3><p class="note">Report '+safe(r.vehicleId)+' · '+safe(r.date)+' · Shift '+safe(r.shift)+' · version '+safe(r.version||1)+'</p><label>Edit Key<input id="tm_edit_key" type="password" autocomplete="off" minlength="8" maxlength="64" required></label><label>Edit Reason<textarea id="tm_edit_reason" minlength="5" maxlength="300" required placeholder="Why is this submitted entry being corrected?"></textarea></label><div id="tm_edit_error" class="bad-text"></div><div class="btnrow"><button type="button" class="btn secondary" onclick="option_dialog.close()">Cancel</button><button type="submit" class="btn primary">Unlock Edit</button></div></form>';
    dlg.showModal();setTimeout(()=>q('tm_edit_key')?.focus(),0)
  };
  window.confirmMisEditUnlock=function(){
    var key=v('tm_edit_key'),reason=v('tm_edit_reason').trim();
    if(key.length<8){if(q('tm_edit_error'))q('tm_edit_error').textContent='Enter the Edit Key.';return}
    if(reason.length<5){if(q('tm_edit_error'))q('tm_edit_error').textContent='Enter a clear Edit Reason.';return}
    appRun(function(){T.misEditMode=true;T.misEditKey=key;T.misEditReason=reason;q('option_dialog')?.close();setMisLocked(false);setMisContextLocked(true);renderMisEditBanner();toast('Submitted report unlocked for this correction only.')},function(e){if(q('tm_edit_error'))q('tm_edit_error').textContent=e.message}).verifyTiomMisEditKey({key:key})
  };
  window.cancelMisEdit=function(){var id=T.misReportId;resetMisEditState();if(id)loadMisReport(id,false)};
  function renderMisSummary(s){
  const entries=s?.rows||[],total=s?.totals||{},vehicles=s?.vehicleRows||[];
  const cards=entries.map(x=>'<div class="erp-machine-card"><div><b>'+safe(x.label)+'</b><small>'+n(x.hrsRun)+' Hrs</small></div><div><span>Trips</span><b>'+n(x.totalTrips)+'</b></div><div><span>Qty</span><b>'+n(x.totalQty)+' MT</b></div><div><span>MT/Hr</span><b>'+(x.productivity==null?'—':n(x.productivity))+'</b></div></div>').join('');
  const rows=entries.map(x=>[x.label,x.openingHmr,x.closingHmr,x.hrsRun,x.romTrips,x.romQty,x.obTrips,x.obQty,x.totalTrips,x.totalQty,x.productivity].map((v,i)=>'<td>'+(i===0?safe(v):n(v))+'</td>').join('')).join('');
  const vehicleRows=vehicles.map(x=>'<tr><td>'+safe(x.label)+'</td><td>'+n(x.trips)+'</td><td>'+n(x.tonnes)+' MT</td><td>'+n(x.unweighedTrips)+'</td><td>'+n(x.kmRun)+' km</td><td>'+n(x.averagePayloadMt)+'</td><td>'+safe((x.operatorIds||[]).join(', ')||'—')+'</td></tr>').join('');
  html('tm_summary','<div class="erp-kpi-row"><div><span>Loader/Excavator Trips</span><b>'+n(total.totalTrips||0)+'</b></div><div><span>Handled Qty</span><b>'+n(total.totalQty||0)+' MT</b></div><div><span>Machine HMR</span><b>'+n(total.hrsRun||0)+'</b></div><div><span>Productivity</span><b>'+(total.productivity==null?'—':n(total.productivity))+' MT/Hr</b></div></div>'+
    '<div class="erp-machine-grid">'+(cards||'<div class="note">No loader or excavator activity recorded.</div>')+'</div>'+
    '<details class="erp-full-report"><summary>View detailed loader / excavator productivity</summary><div class="table-wrap erp-compact-table-wrap"><table class="tiom-report-table"><thead><tr><th>Machine</th><th>Open HMR</th><th>Close HMR</th><th>Hrs</th><th>ROM Trips</th><th>ROM t</th><th>OB Trips</th><th>OB t</th><th>Trips</th><th>Handled t</th><th>t/Hr</th></tr></thead><tbody>'+ (rows||'<tr><td colspan="11">No matching entries.</td></tr>')+'</tbody></table></div></details>'+
    '<details class="erp-full-report" open><summary>Tripper / vehicle performance ('+vehicles.length+' vehicles)</summary><div class="table-wrap erp-compact-table-wrap"><table class="tiom-report-table"><thead><tr><th>Vehicle</th><th>Trips</th><th>Weighed / Estimated t</th><th>Tonnage pending trips</th><th>KMR run</th><th>Payload t</th><th>Driver</th></tr></thead><tbody>'+(vehicleRows||'<tr><td colspan="7">No submitted tripper reports.</td></tr>')+'</tbody></table></div></details>');
}
  function renderMisSummaryCompare(today,range){renderMisSummary(today);const a=q('tm_summary')?.innerHTML||'';renderMisSummary(range);const b=q('tm_summary')?.innerHTML||'';const tl=(today?.fromDate||T.mis?.date||'')+' · Shift '+(today?.shift||T.mis?.shift||'');const rl=(range?.fromDate||'')+' → '+(range?.toDate||'')+' · '+(range?.shift==='ALL'?'All shifts':'Shift '+(range?.shift||''));html('tm_summary','<div class="prod-period-title"><b>TODAY / SELECTED SHIFT</b><span>'+safe(tl)+'</span></div>'+a+'<div class="prod-period-title cumulative"><b>CUMULATIVE RANGE</b><span>'+safe(rl)+'</span></div>'+b)}
  window.loadMisProductivity=function(){const from=v('tm_prod_from'),to=v('tm_prod_to'),reportShift=v('tm_prod_shift')||'ALL';appRun(function(d){if(!T.mis)return;T.mis.summaryRange=d.summaryRange;T.mis.reportFrom=d.reportFrom;T.mis.reportTo=d.reportTo;T.mis.reportShift=d.reportShift;renderMisSummaryCompare(T.mis.summaryToday||T.mis.summary,d.summaryRange)},function(e){toast(e.message,true)}).getTiomMisDesk({date:v('tm_date')||S.boot.today,shift:v('tm_shift')||S.boot.shift,reportFrom:from,reportTo:to,reportShift})};

  function drillingDefaultDate(){const d=new Date((S.boot.today||new Date().toISOString().slice(0,10))+'T12:00:00');d.setDate(d.getDate()-1);return d.toISOString().slice(0,10)}
  function drillingRange(){const to=v('dr_to')||T.drill?.reportTo||drillingDefaultDate(),from=v('dr_from')||T.drill?.reportFrom||to.slice(0,7)+'-01';if(from>to){toast('Select a valid report From and To date.',true);return null}return {from,to}}
  function drillingReportControls(d){return `<div class="tiom-mis-toolbar drill-report-controls"><b>DRILLING PRODUCTIVITY REPORT</b><label>From<input id="dr_from" type="date" value="${safe(d.reportFrom||drillingDefaultDate().slice(0,7)+'-01')}"></label><label>To<input id="dr_to" type="date" value="${safe(d.reportTo||drillingDefaultDate())}"></label><label>Shift<select id="dr_rshift"><option value="ALL">All shifts</option>${shiftOpts(d.reportShift==='ALL'?'':d.reportShift)}</select></label><button class="btn primary small" onclick="loadDrillingReport()">View report</button><button class="btn secondary small" onclick="downloadAllDrillingReports()">Excel</button><button class="btn secondary small" onclick="downloadDrillingImage()">Image</button></div>`}
  function renderDrilling(){const entry=T.drill?.date||drillingDefaultDate();html('tiom_prod_body',`<div class="tiom-mis-toolbar drill-toolbar"><b>DRILLING ENTRY</b><label>Entry date<input id="dr_date" type="date" value="${safe(entry)}"></label><label>Shift<select id="dr_shift">${shiftOpts(T.drill?.shift||S.boot.shift)}</select></label><button class="btn primary small" onclick="loadDrilling()">Load entry</button></div><div id="dr_body"><div class="loading">Loading drilling…</div></div>`);loadDrilling()}
  window.loadDrilling=function(){const range=drillingRange();if(!range)return;appRun(function(d){T.drill=d;renderDrillingDesk()},function(e){html('dr_body',`<div class="bad">${safe(e.message)}</div>`)}).getTiomDrillingDesk({date:v('dr_date')||drillingDefaultDate(),shift:v('dr_shift')||S.boot.shift,reportFrom:range.from,reportTo:range.to,reportShift:v('dr_rshift')||T.drill?.reportShift||'ALL'})};
  window.loadDrillingReport=function(){const range=drillingRange();if(!range)return;appRun(function(d){T.drill.reportFrom=d.reportFrom;T.drill.reportTo=d.reportTo;T.drill.reportShift=d.reportShift;T.drill.reportTable=d.reportTable;T.drill.summaryRange=d.summaryRange;html('dr_report_panel',renderDrillingReportPanel(T.drill))},function(e){toast(e.message,true)}).getTiomDrillingDesk({date:v('dr_date')||drillingDefaultDate(),shift:v('dr_shift')||S.boot.shift,reportFrom:range.from,reportTo:range.to,reportShift:v('dr_rshift')||'ALL'})};
  function drillingCalc(i){for(const prefix of ['d','c']){const open=v('dr_'+prefix+'o_'+i).trim(),close=v('dr_'+prefix+'c_'+i).trim(),hours=Number(close)-Number(open),out=q('dr_'+prefix+'run_'+i);if(out){out.textContent=open&&close&&Number.isFinite(hours)&&Number(open)>=0&&hours>=0?n(hours)+' hrs':'—';out.title=open&&close&&hours>8?'Verify reading: exceeds 8-hour shift':'';out.classList.toggle('drill-hmr-warning',!!open&&!!close&&hours>8)}}const m=Number(v('dr_rom_'+i)||0)+Number(v('dr_bhj_'+i)||0);q('dr_total_'+i).textContent=n(m);const r=T.drill?.rows?.[i],a=Number(v('dr_rholes_'+i)||0),b=Number(v('dr_bholes_'+i)||0);q('dr_holes_total_'+i).textContent=n(r?.romObHoles==null&&r?.bhjBhqHoles==null&&Number(r?.holes)>0&&a===0&&b===0?r.holes:a+b)}
  window.drillingCalc=drillingCalc;
  function renderDrillingPublishedReport(report){
    const d=report||{},rr=d.rows||[],day=d.dayTotals||{},month=d.monthTotals||{};
    const metric=(key,title,value,suffix='')=>'<div><span>'+safe(title)+'</span><b>'+(value==null?'—':n(value)+suffix)+'</b></div>';
    const cells=x=>'<td>'+(x.hmr==null?'—':n(x.hmr))+'</td><td>'+(x.holes==null?'—':n(x.holes))+'</td><td>'+(x.meterage==null?'—':n(x.meterage))+'</td><td>'+(x.metersPerHour==null?'—':n(x.metersPerHour))+'</td>';
    const tableRows=rr.map((x,i)=>'<tr><td>'+(i+1)+'</td><td>'+safe(x.label)+'</td>'+cells(x.day||{})+cells(x.month||{})+'</tr>').join('');
    const notes=rr.map(x=>'<tr><th scope="row">'+safe(x.label)+'</th><td colspan="9">'+((x.remarks||[]).length?x.remarks.map(z=>'<div><b>Shift '+safe(z.shift)+'</b> '+safe(z.text)+'</div>').join(''):'—')+'</td></tr>').join('');
    return '<section class="drill-report-sheet">'+
      '<div class="tiom-card-title"><div><b>DRILLING REPORT — SELECTED DAY</b><span>Selected date '+safe(d.date||'')+' · '+safe(d.shift==='ALL'?'All shifts':'Shift '+d.shift)+' · Period '+safe(d.monthFrom||'')+' → '+safe(d.date||'')+'</span></div>'+
      '</div>'+
      '<div class="erp-kpi-row drill-report-kpis">'+
      metric('dh','Day HMR (hrs)',day.hmr)+metric('ho','Day Holes',day.holes)+metric('m','Day Meterage (m)',day.meterage)+metric('r','Day m/hr',day.metersPerHour)+
      metric('mh','Period HMR (hrs)',month.hmr)+metric('mho','Period Holes',month.holes)+metric('mm','Period Meterage (m)',month.meterage)+metric('mr','Period m/hr',month.metersPerHour)+
      '</div><div class="table-wrap erp-compact-table-wrap"><table class="drill-month-table"><thead><tr class="drill-head-group"><th rowspan="2">Sl.No</th><th rowspan="2">Equipment name</th><th colspan="4">For The Day</th><th colspan="4">For The Period</th></tr><tr><th>HMR</th><th>Holes</th><th>Meterage</th><th>Meters/hr.</th><th>HMR</th><th>Holes</th><th>Meterage</th><th>Meters/hr.</th></tr></thead><tbody>'+
      (tableRows||'<tr><td colspan="10">No Drill Set master is configured.</td></tr>')+
      '<tr class="drill-total"><th colspan="2" scope="row">Total</th>'+cells(day)+cells(month)+'</tr>'+
      '<tr class="drill-remarks-title"><th colspan="10">Remarks — for the selected day, by drill set and shift</th></tr>'+
      (notes?notes:'<tr><td colspan="10">No remarks recorded.</td></tr>')+
      '</tbody></table></div><p class="note">HMR = closing minus opening. Meters/hr = total meterage ÷ drill HMR hours. Missing HMR is shown as —, not zero; if meterage has missing HMR, its productivity is left blank. Remarks are saved shift-wise.</p></section>';
  }
  window.downloadDrillingImage=function(){const range=drillingRange();if(!range)return;window.location.assign('/api/web/tiom/drilling-report.svg?'+new URLSearchParams({date:range.to,fromDate:range.from,shift:v('dr_rshift')||'ALL'}).toString())};
  window.downloadAllDrillingReports=function(){const range=drillingRange();if(!range)return;const qs=new URLSearchParams({date:range.to,fromDate:range.from,toDate:range.to,shift:v('dr_rshift')||'ALL'});window.location.assign('/api/web/tiom/drilling-report.xlsx?'+qs.toString())};
  function renderDrillingSummaryBlock(summary,title){const t=summary?.totals||{},rows=(summary?.rows||[]).map(x=>`<tr><td>${safe(x.label)}</td><td>${n(x.drillHours)}</td><td>${n(x.compressorHours)}</td><td>${n(x.holes)}</td><td>${n(x.romObHoles)}</td><td>${n(x.bhjBhqHoles)}</td><td>${n(x.unclassifiedHoles)}</td><td>${n(x.romObMeterage)}</td><td>${n(x.bhjBhqMeterage)}</td><td>${n(x.totalMeterage)}</td><td>${x.meterPerHour==null?'—':n(x.meterPerHour)}</td><td>${n(x.hsdLitres)}</td><td>${x.litrePerMeter==null?'—':n(x.litrePerMeter)}</td><td>${n(x.breakdownHours)}</td></tr>`).join('')||'<tr><td colspan="14" class="note">No drilling data.</td></tr>';return `<div class="prod-period-title"><b>${safe(title)}</b><span>${safe(summary?.fromDate||'')} → ${safe(summary?.toDate||'')} · ${summary?.shift==='ALL'?'All shifts':'Shift '+safe(summary?.shift||'')}</span></div><div class="erp-kpi-row"><div><span>Holes</span><b>${n(t.holes)}</b></div><div><span>ROM/OB Holes</span><b>${n(t.romObHoles)}</b></div><div><span>BHJ/BHQ Holes</span><b>${n(t.bhjBhqHoles)}</b></div><div><span>Unclassified Holes</span><b>${n(t.unclassifiedHoles)}</b></div><div><span>ROM/OB m</span><b>${n(t.romObMeterage)} m</b></div><div><span>BHJ/BHQ m</span><b>${n(t.bhjBhqMeterage)} m</b></div><div><span>Total Meterage</span><b>${n(t.totalMeterage)} m</b></div><div><span>Meter / Hr</span><b>${t.meterPerHour==null?'—':n(t.meterPerHour)}</b></div><div><span>HSD</span><b>${n(t.hsdLitres)} L</b></div><div><span>BD Hours</span><b>${n(t.breakdownHours)}</b></div></div><div class="table-wrap erp-compact-table-wrap"><table class="tiom-report-table wide"><thead><tr><th>Drill Set</th><th>Drill Hrs</th><th>Comp Hrs</th><th>Total Holes</th><th>ROM/OB Holes</th><th>BHJ/BHQ Holes</th><th>Unclassified</th><th>ROM/OB m</th><th>BHJ/BHQ m</th><th>Total m</th><th>m/Hr</th><th>HSD L</th><th>L/m</th><th>BD Hr</th></tr></thead><tbody>${rows}</tbody></table></div>`}
  function renderDrillingReportPanel(d){return `<div class="panel tiom-sap-card drill-report-panel">${drillingReportControls(d)}<div class="tiom-tabs drill-view-tabs"><button type="button" class="active" onclick="drillingReportView('day')">Date: ${safe(d.reportTo)}</button><button type="button" onclick="drillingReportView('cumulative')">Cumulative: ${safe(d.reportFrom)} → ${safe(d.reportTo)}</button></div><div id="dr_report_day">${renderDrillingPublishedReport(d.reportTable)}</div><div id="dr_report_cumulative" hidden>${renderDrillingSummaryBlock(d.summaryRange,'CUMULATIVE RANGE')}</div><details class="erp-full-report"><summary>Entry shift detail</summary>${renderDrillingSummaryBlock(d.summaryToday,'ENTRY DATE / SELECTED SHIFT')}</details></div>`}
  function renderDrillingDesk(){const d=T.drill||{},rows=d.rows||[];if(!rows.length){html('dr_body','<div class="panel note"><b>No Drill Set Master configured.</b> Open Masters → Drill Sets and pair each drill machine with its compressor.</div>');return}
    const meter=(prefix,i,open,close,label)=>`<div class="drill-meter drill-meter-edit"><label>Open<input id="dr_${prefix}o_${i}" aria-label="${label} opening HMR" type="text" inputmode="decimal" value="${safe(open??'')}" oninput="drillingCalc(${i})"></label><label>Close<input id="dr_${prefix}c_${i}" aria-label="${label} closing HMR" type="text" inputmode="decimal" value="${safe(close??'')}" oninput="drillingCalc(${i})"></label><b id="dr_${prefix}run_${i}">—</b></div>`;
    const input=(id,value,step='decimal')=>`<input id="${id}" type="text" inputmode="${step}" pattern="[0-9]*[.]?[0-9]*" value="${safe(value??0)}" oninput="drillingCalc(${id.split('_').at(-1)})">`;
    const body=rows.map((r,i)=>`<tr><th scope="row">${safe(r.label)}</th><td>${combo('dr_src_'+i,d.sourceLocations||[],r.sourceLocationId,'','Search / select source')}</td><td>${meter('d',i,r.drillOpenHmr,r.drillCloseHmr,'Drill')}</td><td>${meter('c',i,r.compressorOpenHmr,r.compressorCloseHmr,'Compressor')}</td><td>${input('dr_rholes_'+i,r.romObHoles,'numeric')}</td><td>${input('dr_bholes_'+i,r.bhjBhqHoles,'numeric')}</td><td id="dr_holes_total_${i}">${n(r.holes??0)}</td><td>${input('dr_rom_'+i,r.romObMeterage)}</td><td>${input('dr_bhj_'+i,r.bhjBhqMeterage)}</td><td id="dr_total_${i}">—</td><td>${input('dr_bd_'+i,r.breakdownHours)}</td><td><textarea id="dr_note_${i}" rows="2" maxlength="500" placeholder="Enter shift remarks">${safe(r.remarks||'')}</textarea></td></tr>`).join('');
    html('dr_body',`<div class="panel tiom-sap-card"><div class="tiom-card-title"><div><b>DRILLING SHIFT ENTRY</b><span>Enter opening and closing HMR; running hours calculate automatically.</span></div><button class="btn primary tiny" onclick="saveDrilling()">Save Drilling</button></div><div class="table-wrap drill-entry-scroll"><table class="tiom-entry-table drill-entry-table"><thead><tr><th>Drill set</th><th>Source</th><th>Drill HMR</th><th>Comp HMR</th><th>ROM holes</th><th>BHQ holes</th><th>Holes</th><th>ROM m</th><th>BHQ m</th><th>Total m</th><th>BD hrs</th><th>Shift remarks</th></tr></thead><tbody>${body}</tbody></table></div></div><div id="dr_report_panel">${renderDrillingReportPanel(d)}</div>`);rows.forEach((_,i)=>drillingCalc(i))}
  window.drillingReportView=function(view){const day=view==='day';q('dr_report_day').hidden=!day;q('dr_report_cumulative').hidden=day;q('dr_body').querySelectorAll('.drill-view-tabs button').forEach((button,i)=>button.classList.toggle('active',day?i===0:i===1))};
  function collectDrilling(){return (T.drill?.rows||[]).map((r,i)=>{const rom=v('dr_rholes_'+i),bhq=v('dr_bholes_'+i),unclassified=r.romObHoles==null&&r.bhjBhqHoles==null&&Number(r.holes)>0&&Number(rom)===0&&Number(bhq)===0;return {drillSetId:r.drillSetId,sourceLocationId:v('dr_src_'+i),drillOpenHmr:v('dr_do_'+i).trim(),drillCloseHmr:v('dr_dc_'+i).trim(),compressorOpenHmr:v('dr_co_'+i).trim(),compressorCloseHmr:v('dr_cc_'+i).trim(),holes:unclassified?r.holes:Number(rom||0)+Number(bhq||0),romObHoles:unclassified?'':rom,bhjBhqHoles:unclassified?'':bhq,romObMeterage:v('dr_rom_'+i),bhjBhqMeterage:v('dr_bhj_'+i),breakdownHours:v('dr_bd_'+i),remarks:v('dr_note_'+i)}})}
  window.saveDrilling=function(){for(let i=0;i<(T.drill?.rows||[]).length;i++){const id='dr_src_'+i;if(!comboResolve(id)&&v(id+'_text').trim()){toast('Select a valid Source from the master list in row '+(i+1)+'.',true);q(id+'_text')?.focus();return}}appRun(function(r){toast(r.message);loadDrilling()},function(e){toast(e.message,true)}).saveTiomDrillingShift({date:v('dr_date'),shift:v('dr_shift'),rows:collectDrilling()})};

  function savedSectionBar(active){
    return '<div class="tiom-tabs tiom-saved-tabs" role="tablist" aria-label="Saved Reports view">'+
      '<button type="button" class="'+(active==='ENTRIES'?'active':'')+'" onclick="tiomSavedSection(&quot;ENTRIES&quot;)">Saved Driver Reports</button>'+
      '<button type="button" class="'+(active==='DPR'?'active':'')+'" onclick="tiomSavedSection(&quot;DPR&quot;)">Daily Production Report (DPR)</button>'+
      '</div>';
  }
  window.tiomSavedSection=function(section){
    T.savedSection=section==='DPR'?'DPR':'ENTRIES';
    setUiState('SAVED_SECTION',T.savedSection);
    renderSavedReports();
  };
  function renderSavedDpr(){
    const previous=T.dprFilter||{},today=S.boot.today||'';
    const from=previous.from||today.slice(0,7)+'-01',to=previous.to||today,shift=previous.shift||'ALL';
    html('tiom_prod_body',savedSectionBar('DPR')+
      '<div class="panel tiom-sap-card">'+
      '<div class="tiom-card-title"><div><b>THAKURANI • DAILY PRODUCTION REPORT</b>'+
      '<span>Daily DPR sheets + Summary + Stack Summary + Stacking + Drilling Detail + Source Data + Data Quality</span></div></div>'+
      '<div class="tiom-mis-toolbar dpr-toolbar">'+
      '<label>From<input type="date" id="dpr_from" value="'+safe(from)+'"></label>'+
      '<label>To<input type="date" id="dpr_to" value="'+safe(to)+'"></label>'+
      '<label>Shift<select id="dpr_shift"><option value="ALL">All shifts (A + B + C)</option>'+shiftOpts(shift==='ALL'?'':shift)+'</select></label>'+
      '<div class="dpr-actions"><button type="button" class="btn secondary small" onclick="setDprMtd()">MTD (1st → selected date)</button>'+
      '<button type="button" class="btn primary small" onclick="loadSavedDprPreview()">View DPR</button>'+
      '<button type="button" class="btn primary small" onclick="downloadSavedDpr()">Download DPR Excel</button></div>'+
      '</div><div class="tiom-help"><b>Report basis:</b> latest confirmed VALID WB + submitted MIS manual trips + submitted shift exceptions. WB REVIEW excluded. Blank means not recorded. The attached DPR structure is reproduced as shift panels; dispatch and closing stock remain pending verified data sources.</div>'+
      '</div><div id="dpr_preview"><div class="loading">Loading DPR summary…</div></div>');
    if(q('dpr_shift'))q('dpr_shift').value=shift;
    loadSavedDprPreview();
  }
  function dprSelection(){
    const from=v('dpr_from')||'',to=v('dpr_to')||'',shift=v('dpr_shift')||'ALL';
    if(!from||!to||to<from){toast('Select a valid From / To date range.',true);return null}
    const delta=Math.round((Date.parse(to+'T12:00:00')-Date.parse(from+'T12:00:00'))/86400000);
    if(delta>61){toast('Select 62 days or fewer per DPR download.',true);return null}
    T.dprFilter={from,to,shift};
    return {fromDate:from,toDate:to,shift};
  }
  window.setDprMtd=function(){
    const to=v('dpr_to')||S.boot.today;
    if(q('dpr_from'))q('dpr_from').value=to.slice(0,7)+'-01';
    if(q('dpr_to'))q('dpr_to').value=to;
    loadSavedDprPreview();
  };
  window.loadSavedDprPreview=function(){
    const selected=dprSelection();if(!selected)return;
    html('dpr_preview','<div class="panel tiom-sap-card"><div class="loading">Calculating the selected DPR from saved records…</div></div>');
    appRun(function(d){
      const rows=(d.rows||[]).map(function(x){
        return '<tr><td>'+safe(x.date)+'</td><td>'+safe(x.shift)+'</td>'+
          '<td>'+n(x.romMt)+'</td><td>'+n(x.obMt)+'</td><td>'+n(x.excavationMt)+'</td>'+
          '<td>'+n(x.finalMt)+'</td><td>'+n(x.drillMetres)+'</td>'+
          '<td>'+n(x.wbValid)+'</td><td>'+n(x.wbReview)+'</td>'+
          '<td>'+n(x.qualityCount)+'</td></tr>';
      }).join('');
      html('dpr_preview','<div class="panel tiom-sap-card">'+
        '<div class="tiom-card-title"><div><b>DPR PREVIEW · '+safe(d.fromDate)+' → '+safe(d.toDate)+'</b>'+
        '<span>'+safe(d.shift==='ALL'?'All permitted shifts':('Shift '+d.shift))+' · '+(d.rows||[]).length+' shift records</span></div>'+
        '<span class="tiom-state">'+n(d.qualityCount)+' source warnings</span></div>'+
        '<div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Date</th><th>Shift</th>'+
        '<th>ROM MT</th><th>OB MT</th><th>Excavation MT</th><th>Final MT</th>'+
        '<th>Drill Metres</th><th>WB Valid</th><th>WB Review</th><th>Warnings</th>'+
        '</tr></thead><tbody>'+(rows||'<tr><td colspan="10">No reports for this range.</td></tr>')+'</tbody></table></div>'+
        '<div class="tiom-help">Download the Excel for individual date sheets, month-to-date totals, source data and the missing-input checklist. Dispatch and closing stock are left blank until linked to their official source.</div></div>');
    },function(e){
      html('dpr_preview','<div class="panel bad">'+safe(e.message||'Unable to load DPR')+'</div>');
    }).getTiomDprPreview(selected);
  };
  window.downloadSavedDpr=function(){
    const selected=dprSelection();if(!selected)return;
    const qs=new URLSearchParams(selected);
    window.location.assign('/api/web/tiom/dpr.xlsx?'+qs.toString());
  };
  function renderSavedReports(){
    const section=T.savedSection||getUiState('SAVED_SECTION','ENTRIES');
    T.savedSection=section==='DPR'?'DPR':'ENTRIES';
    if(T.savedSection==='DPR'){renderSavedDpr();return;}
    var d=T.mis||{},remember=T.savedFilter||{};
    var from=remember.from||d.reportFrom||d.date||S.boot.today,to=remember.to||d.reportTo||d.date||S.boot.today,shift=remember.shift||d.reportShift||'ALL';
    var keyCtl=S.boot.user.isManagement?'<button id="ts_key_btn" class="btn secondary small" onclick="configureMisEditKey()">'+(d.editKeyConfigured?'Change Edit Key':'Set Edit Key')+'</button>':'';
    html('tiom_prod_body',savedSectionBar('ENTRIES')+'<div class="tiom-mis-toolbar"><b>SAVED DRIVER SHIFT REPORTS</b><label>From<input id="ts_from" type="date" value="'+safe(from)+'"></label><label>To<input id="ts_to" type="date" value="'+safe(to)+'"></label><label>Shift<select id="ts_shift"><option value="ALL">All shifts</option>'+shiftOpts(shift==='ALL'?'':shift)+'</select></label><label>Search<input id="ts_search" value="'+safe(remember.search||'')+'" placeholder="Date / tripper / driver / ref / status" oninput="filterSavedReports()"></label><button class="btn primary small" onclick="loadSavedReports()">Load Range</button><button class="btn secondary small" onclick="downloadSavedEntryReport()">Download Detailed Entry Report</button>'+keyCtl+'<span id="ts_key_state" class="tiom-state">Submitted edit: '+(d.editKeyConfigured?'Key protected':'Key not configured')+'</span></div><div id="ts_body"><div class="loading">Loading saved reports…</div></div>');
    if(q('ts_shift'))q('ts_shift').value=shift;
    loadSavedReports();
  }
  window.loadSavedReports=function(){
    var from=v('ts_from')||S.boot.today,to=v('ts_to')||S.boot.today,reportShift=v('ts_shift')||'ALL',search=v('ts_search')||'';
    T.savedFilter={from:from,to:to,shift:reportShift,search:search};
    appRun(function(d){
      T.mis=d;T.savedReports=d.reports||[];
      if(q('ts_key_btn'))q('ts_key_btn').textContent=d.editKeyConfigured?'Change Edit Key':'Set Edit Key';
      if(q('ts_key_state'))q('ts_key_state').textContent='Submitted edit: '+(d.editKeyConfigured?'Key protected':'Key not configured');
      renderSavedTable(T.savedReports);filterSavedReports();
    },function(e){html('ts_body','<div class="bad">'+safe(e.message)+'</div>')}).getTiomMisDesk({date:to,shift:S.boot.shift,reportFrom:from,reportTo:to,reportShift:reportShift});
  };
  function renderSavedTable(rows){
    var body=(rows||[]).map(function(x){
      var actions='';
      if(x.status==='DRAFT'){
        actions='<button class="btn secondary tiny" onclick="editSavedReport(\''+safe(x.reportId)+'\',false)">Edit</button><button class="btn danger tiny" onclick="removeMisReport(\''+safe(x.reportId)+'\',\'DRAFT\')">Delete Draft</button>';
      }else if(x.status==='SUBMITTED'){
        actions='<button class="btn secondary tiny" onclick="editSavedReport(\''+safe(x.reportId)+'\',false)">View</button><button class="btn primary tiny" onclick="editSavedReport(\''+safe(x.reportId)+'\',true)">Edit (Key)</button>'+(S.boot.user.isManagement?'<button class="btn danger tiny" onclick="removeMisReport(\''+safe(x.reportId)+'\',\'SUBMITTED\')">Void</button>':'');
      }else{
        actions='<button class="btn secondary tiny" onclick="editSavedReport(\''+safe(x.reportId)+'\',false)">View</button>';
      }
      var h=(x.openingHmr!=null&&x.closingHmr!=null)?n(Number(x.closingHmr)-Number(x.openingHmr)):'—';
      var corrected=x.correctedBy?safe(x.correctedBy)+(x.correctedAt?' · '+safe(x.correctedAt):''):'—';
      return '<tr data-search="'+safe((x.date+' '+x.shift+' '+x.vehicleId+' '+(x.paperRef||'')+' '+x.status+' '+(x.operatorId||'')+' '+(x.correctedBy||'')).toLowerCase())+'"><td>'+safe(x.date)+'</td><td>'+safe(x.shift)+'</td><td>'+safe(x.vehicleId)+'</td><td>'+safe(x.operatorId||'—')+'</td><td>'+safe(x.paperRef||'—')+'</td><td><b>'+n(x.tripCount||0)+'</b></td><td><b>'+n(x.totalQtyMt||0)+' MT</b></td><td>'+h+'</td><td>'+safe(x.status)+'</td><td><b>v'+safe(x.version||1)+'</b></td><td>'+safe(x.enteredAt)+'</td><td>'+corrected+'</td><td><div class="report-buttons">'+actions+'</div></td></tr>';
    }).join('')||'<tr><td colspan="13" class="note">No saved reports in this date range.</td></tr>';
    html('ts_body','<div class="panel tiom-sap-card"><div class="tiom-card-title"><div><b>SAVED TRIPPER REPORTS</b><span>Submitted reports are read-only unless unlocked with the Edit Key. Every correction creates a new version and audit trail.</span></div><span class="tiom-state">'+(rows||[]).length+' reports</span></div><div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Date</th><th>Shift</th><th>Tripper</th><th>Driver</th><th>Report Ref</th><th>Trips</th><th>Qty</th><th>HMR Hrs</th><th>Status</th><th>Ver</th><th>Entered</th><th>Last Corrected</th><th>Action</th></tr></thead><tbody id="ts_rows">'+body+'</tbody></table></div><div class="tiom-help"><b>Control:</b> View never unlocks editing. Edit (Key) requires the protected key + a correction reason. The original values remain in the server audit history.</div></div>');
  }
  window.filterSavedReports=function(){
    var term=String(v('ts_search')||'').trim().toLowerCase();
    if(T.savedFilter)T.savedFilter.search=v('ts_search')||'';
    var tableBody=q('ts_rows');if(tableBody)tableBody.querySelectorAll('tr').forEach(function(r){r.hidden=!!(term&&!String(r.dataset.search||'').includes(term))});
  };
  window.downloadSavedEntryReport=function(){
    var from=v('ts_from')||(T.savedFilter&&T.savedFilter.from)||S.boot.today,to=v('ts_to')||(T.savedFilter&&T.savedFilter.to)||S.boot.today,shift=v('ts_shift')||(T.savedFilter&&T.savedFilter.shift)||'ALL';
    var qs=new URLSearchParams({fromDate:from,toDate:to,shift:shift});window.location.assign('/api/web/tiom/mis-entry-export.xlsx?'+qs.toString());
  };
  window.editSavedReport=function(id,unlock){
    T.savedFilter={from:v('ts_from')||(T.savedFilter&&T.savedFilter.from)||S.boot.today,to:v('ts_to')||(T.savedFilter&&T.savedFilter.to)||S.boot.today,shift:v('ts_shift')||(T.savedFilter&&T.savedFilter.shift)||'ALL',search:v('ts_search')||(T.savedFilter&&T.savedFilter.search)||''};
    const report=(T.savedReports||[]).find(r=>r.reportId===id);if(report)T.openMisContext={date:report.date,shift:report.shift};
    T.openReportAfterLoad=id;T.unlockAfterLoad=!!unlock;T.prodTab='MIS';tiomProdTab('MIS');
  };
  window.configureMisEditKey=function(){
    if(!S.boot.user.isManagement){toast('Management access required.',true);return}
    var dlg=q('option_dialog');if(!dlg)return;
    dlg.innerHTML='<form method="dialog" class="panel" onsubmit="event.preventDefault();saveConfiguredMisEditKey()"><h3>Set Submitted Report Edit Key</h3><p class="note">Use the key you want authorized staff to enter before changing an already submitted report. The server stores only a one-way hash.</p><label>New Edit Key<input id="tm_new_edit_key" type="password" minlength="8" maxlength="64" autocomplete="new-password" required></label><label>Confirm Edit Key<input id="tm_new_edit_key2" type="password" minlength="8" maxlength="64" autocomplete="new-password" required></label><div id="tm_key_error" class="bad-text"></div><div class="btnrow"><button type="button" class="btn secondary" onclick="option_dialog.close()">Cancel</button><button type="submit" class="btn primary">Save Edit Key</button></div></form>';
    dlg.showModal();setTimeout(()=>q('tm_new_edit_key')?.focus(),0)
  };
  window.saveConfiguredMisEditKey=function(){
    var a=v('tm_new_edit_key'),b=v('tm_new_edit_key2');
    if(a.length<8){if(q('tm_key_error'))q('tm_key_error').textContent='Use at least 8 characters.';return}
    if(a!==b){if(q('tm_key_error'))q('tm_key_error').textContent='The two keys do not match.';return}
    appRun(function(r){q('option_dialog')?.close();if(T.mis)T.mis.editKeyConfigured=true;toast(r.message);renderSavedReports()},function(e){if(q('tm_key_error'))q('tm_key_error').textContent=e.message}).saveTiomMisEditKey({key:a})
  };
  window.removeMisReport=function(id,status){var action=status==='DRAFT'?'delete this draft':'mark this submitted report VOID';if(!confirm('Are you sure you want to '+action+'?'))return;var reason=status==='DRAFT'?'':prompt('Reason for VOID:','Incorrect submitted report')||'Incorrect submitted report';appRun(function(r){toast(r.message);loadSavedReports()},function(e){toast(e.message,true)}).removeTiomMisReport({reportId:id,reason:reason})};

  window.toggleFactorEditor=function(){const el=q('factor_editor');if(!el)return;if(el.innerHTML){el.innerHTML='';return}el.innerHTML=`<div class="panel compact-factor"><div class="grid3"><label>Material code<input id="tf_code" placeholder="OB / ROM"></label><label>MT per trip<input id="tf_value" type="number" inputmode="decimal" step="0.01"></label><label>Effective from<input id="tf_date" type="date" value="${safe(v('tm_date'))}"></label></div><label>Note<input id="tf_note"></label><button class="btn primary small" onclick="saveTripFactor()">Save Rule</button></div>`};
  window.saveTripFactor=function(){appRun(function(r){toast(r.message);loadTiomMis()},function(e){toast(e.message,true)}).saveTiomTripFactor({materialCode:v('tf_code'),factorMtPerTrip:v('tf_value'),effectiveFrom:v('tf_date'),notes:v('tf_note')})};

  /* Management report image rendering / sharing */
  function recipientEditor(id,recipients){if(!S.boot.user.isManagement)return `<div class="tiom-recipient-view">Management email: ${safe((recipients||[]).join(', ')||'not configured')}</div>`;return `<div class="tiom-recipient-editor"><label>Management emails<input id="${id}" value="${safe((recipients||[]).join(', '))}" placeholder="manager@company.com, ..."></label><button class="btn secondary tiny" onclick="saveManagementRecipients('${id}')">Save Emails</button></div>`}
  window.saveManagementRecipients=function(id){const raw=v(id);appRun(function(r){toast(r.message);if(T.mis)T.mis.managementRecipients=r.recipients||[];if(T.hsd)T.hsd.managementRecipients=r.recipients||[];if(T.shiftProd)T.shiftProd.managementRecipients=r.recipients||[]},function(e){toast(e.message,true)}).saveTiomManagementRecipients({recipients:raw})};
  function drawCell(ctx,text,x,y,w,h,opt={}){ctx.fillStyle=opt.bg||'#fff';ctx.fillRect(x,y,w,h);ctx.strokeStyle='#8094a6';ctx.strokeRect(x,y,w,h);ctx.fillStyle=opt.fg||'#102a43';ctx.font=`${opt.bold?'700':'400'} ${opt.size||18}px Arial`;ctx.textAlign=opt.align||'center';ctx.textBaseline='middle';const pad=8;let t=String(text??'');const max=w-pad*2;if(ctx.measureText(t).width>max){while(t.length>3&&ctx.measureText(t+'…').width>max)t=t.slice(0,-1);t+='…'}ctx.fillText(t,opt.align==='left'?x+pad:x+w/2,y+h/2)}
  function tableCanvas(title,subtitle,headers,rows,totalRow,widths){const margin=24,rowH=34,titleH=86,width=widths.reduce((a,b)=>a+b,0)+margin*2,height=titleH+rowH*(2+rows.length+(totalRow?1:0))+margin*2;const c=document.createElement('canvas');c.width=width;c.height=height;const ctx=c.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);ctx.fillStyle='#0f2538';ctx.font='700 26px Arial';ctx.textAlign='center';ctx.fillText(title,width/2,34);ctx.font='600 16px Arial';ctx.fillText(subtitle,width/2,60);let y=titleH;let x=margin;headers.forEach((h,i)=>{drawCell(ctx,h,x,y,widths[i],rowH,{bg:'#cfe4ef',bold:true,size:15});x+=widths[i]});y+=rowH;rows.forEach(r=>{if(r&&r.group){drawCell(ctx,r.group,margin,y,width-margin*2,rowH,{bg:'#b9dce8',bold:true,align:'left',size:16});y+=rowH;return}x=margin;(r||[]).forEach((cell,i)=>{drawCell(ctx,cell,x,y,widths[i],rowH,{size:14,align:i===0?'left':'center'});x+=widths[i]});y+=rowH});if(totalRow){x=margin;totalRow.forEach((cell,i)=>{drawCell(ctx,cell,x,y,widths[i],rowH,{bg:'#fff19d',bold:true,size:14,align:i===0?'left':'center'});x+=widths[i]})}return c}
  async function canvasBlob(c){return await new Promise((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(new Error('Could not create report image.')),'image/png'))}
  async function downloadCanvas(c,name){const b=await canvasBlob(c),u=URL.createObjectURL(b),a=document.createElement('a');a.href=u;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),1000)}
  async function shareCanvas(c,name,title){const b=await canvasBlob(c),file=new File([b],name,{type:'image/png'});if(navigator.share&&(!navigator.canShare||navigator.canShare({files:[file]}))){await navigator.share({title,files:[file]});return}await downloadCanvas(c,name);toast('Native sharing is not available here. The PNG was downloaded instead.')}
  async function emailCanvas(c,name,title,kind){try{const data=c.toDataURL('image/png').split(',')[1];appRun(function(r){toast(r.message)},function(e){toast(e.message,true)}).sendTiomManagementImage({imageBase64:data,fileName:name,subject:title,kind,message:`${title} attached as PNG from NMTPL TIOM.`})}catch(e){toast(e.message||String(e),true)}}
  function misReportCanvas(){const s=T.mis?.summary||{},rows=(s.rows||[]).map(x=>[x.label,n(x.openingHmr),n(x.closingHmr),n(x.hrsRun),n(x.romTrips),n(x.romQty),n(x.obTrips),n(x.obQty),n(x.totalTrips),n(x.totalQty),x.productivity==null?'—':n(x.productivity)]),t=s.totals||{};return tableCanvas('NIRUPAMA MINING & TRANSPORTING PVT. LTD.','TIOM EQUIPMENT / MACHINE SHIFT PRODUCTIVITY · '+(T.mis?.date||v('tm_date'))+' · SHIFT '+(T.mis?.shift||v('tm_shift')),['Equipment / Machine','Start HMR','End HMR','Hrs','ROM Trips','ROM Qty','OB Trips','OB Qty','Trips','Qty','Productivity'],rows,['TOTAL','','',n(t.hrsRun),n(t.romTrips),n(t.romQty),n(t.obTrips),n(t.obQty),n(t.totalTrips),n(t.totalQty),t.productivity==null?'—':n(t.productivity)],[300,105,105,80,90,105,90,105,85,105,120])}
  window.downloadMisReportImage=()=>downloadCanvas(misReportCanvas(),`TIOM_Productivity_${T.mis?.date||v('tm_date')}_${T.mis?.shift||v('tm_shift')}.png`);
  window.shareMisReportImage=()=>shareCanvas(misReportCanvas(),`TIOM_Productivity_${T.mis?.date||v('tm_date')}_${T.mis?.shift||v('tm_shift')}.png`,'TIOM Shift Productivity');
  window.emailMisReportImage=()=>emailCanvas(misReportCanvas(),`TIOM_Productivity_${T.mis?.date||v('tm_date')}_${T.mis?.shift||v('tm_shift')}.png`,`TIOM Shift Productivity - ${T.mis?.date||v('tm_date')} Shift ${T.mis?.shift||v('tm_shift')}`,'MIS_PRODUCTIVITY');

  /* HSD */

  /* TIOM Phase 1.5 — ERP-linked WB/MIS management reporting + exception entry */
  function shiftProdDraftKey(){return `NMTPL_TIOM_DRAFT:${tiomDraftUser()}:SHIFT_PROD:${v('sp_date')||S.boot.today}:${v('sp_shift')||S.boot.shift}`}
  function renderShiftProduction(){
    const d=T.shiftProd||{},from=d.reportFrom||d.date||S.boot.today,to=d.reportTo||d.date||S.boot.today;
    html('tiom_prod_body',`<div class="tiom-mis-toolbar"><b>REPORT / EXCEPTION CONTROL</b><label>Entry Date<input id="sp_date" type="date" value="${safe(d.date||S.boot.today)}"></label><label>Entry Shift<select id="sp_shift">${shiftOpts(d.shift||S.boot.shift)}</select></label><label>Report From<input id="sp_report_from" type="date" value="${safe(from)}"></label><label>Report To<input id="sp_report_to" type="date" value="${safe(to)}"></label><label>Report Shift<select id="sp_report_shift"><option value="ALL">All shifts</option>${shiftOpts(d.reportShift==='ALL'?'':d.reportShift)}</select></label><button class="btn primary small" onclick="loadShiftProduction()">Load</button><span id="sp_state" class="tiom-state"></span></div><div id="sp_body"><div class="loading">Loading shift production…</div></div>`);
    loadShiftProduction();
  }
  window.loadShiftProduction=function(){appRun(function(d){T.shiftProd=d;T.shiftProdRows=Math.max(8,(d.movements||[]).length||8);renderShiftProductionDesk();restoreShiftProdDraft()},function(e){html('sp_body',`<div class="bad">${safe(e.message)}</div>`)}).getTiomShiftProductionDesk({date:v('sp_date')||S.boot.today,shift:v('sp_shift')||S.boot.shift,reportFrom:v('sp_report_from')||v('sp_date')||S.boot.today,reportTo:v('sp_report_to')||v('sp_date')||S.boot.today,reportShift:v('sp_report_shift')||'ALL'})};
  function shiftMovementOptions(selected=''){const rows=T.shiftProd?.movementOptions||[];return '<option value="">-- Exception / Plant Output --</option>'+rows.map(x=>`<option value="${safe(x.code)}" ${x.code===selected?'selected':''} ${x.autoManaged&&x.code!==selected?'disabled':''}>${safe(x.label)}${x.autoManaged?' · AUTO '+safe(x.autoSource)+' '+n(x.autoQty)+' MT':(x.factor!=null?' · '+n(x.factor)+' MT/trip':'')}</option>`).join('')}
  function renderShiftProductionDesk(){const d=T.shiftProd;if(!d)return;const auto=(d.movementOptions||[]).filter(x=>x.autoManaged);const autoText=auto.length?auto.map(x=>`<span class="erp-source-pill">${safe(x.label)} <b>${n(x.autoQty)}</b> · ${safe(x.autoSource)}</span>`).join(''):'<span class="note">No automatic WB/MIS report facts found for this shift yet.</span>';html('sp_body',`
    <div class="panel tiom-sap-card erp-report-shell"><div class="tiom-card-title"><div><b>MANAGEMENT SHIFT REPORT</b><span>One report engine · WB + MIS + calculated totals. Manual entry is only for missing exceptions.</span></div><div class="report-buttons"><button class="btn secondary tiny" onclick="downloadShiftProductionImage()">Image</button><button class="btn secondary tiny" onclick="shareShiftProductionImage()">Share</button><button class="btn primary tiny" onclick="emailShiftProductionImage()">Email</button></div></div><div class="erp-source-strip">${autoText}</div><div id="sp_report"></div><div id="sp_range_report"></div>${recipientEditor('sp_recipients',d.managementRecipients||[])}</div>
    <details class="panel tiom-sap-card tiom-details erp-exception-box"><summary><b>Exception / Plant Output Entry</b><span>Use only when WB or MIS does not already supply the quantity.</span></summary><div class="tiom-card-title"><span>Automatic report lines are locked to prevent double entry.</span><div><button class="btn secondary tiny" onclick="addShiftProdRows(3)">+3 Rows</button><button class="btn ghost tiny" onclick="clearShiftProdDraft()">Clear Draft</button></div></div>
      <div class="table-wrap tiom-shift-prod-scroll"><table class="tiom-entry-table tiom-shift-prod-entry"><thead><tr><th>#</th><th>Exception / Output</th><th>Source</th><th>Destination</th><th>Trips</th><th>Qty MT</th><th>Remark</th></tr></thead><tbody id="sp_rows"></tbody></table></div>
      <div class="tiom-shift-remarks"><label>Shift Remarks / Breakdown<input id="sp_remarks" value="${safe(d.remarks||'')}" oninput="saveShiftProdDraft()" placeholder="Power failure, breakdown, rain, road issue, etc."></label></div>
      <div class="tiom-actionbar"><span class="tiom-state">Status: <b id="sp_status">${safe(d.status||'NEW')}</b></span><span class="spacer"></span><button class="btn secondary" onclick="saveShiftProduction(false)">Save Draft</button><button class="btn primary" onclick="saveShiftProduction(true)">Submit Report</button></div>
    </details>
    ${S.boot.user.isManagement?`<details class="panel tiom-sap-card tiom-details"><summary><b>Opening Cumulative Setup</b><span>Admin only · change only when official opening figures are revised.</span></summary><div class="tiom-baseline-date"><label>Effective Date<input id="sp_base_date" type="date" value="${safe(d.report?.baselineDate||'2026-09-28')}"></label></div><div id="sp_baselines" class="tiom-baseline-grid"></div><div class="tiom-actionbar"><span class="spacer"></span><button class="btn primary" onclick="saveShiftBaselines()">Save Opening Cumulative</button></div></details>`:''}
  `);renderShiftProdRows(d.movements||[]);renderShiftProductionReport(d.report||{});renderShiftProductionRange(d.rangeReport||{});renderShiftBaselines()}
  function renderShiftProdRows(existing){const d=T.shiftProd||{},locs=d.locations||[],rows=existing||[];let h='';for(let i=0;i<T.shiftProdRows;i++){const r=rows[i]||{};h+=`<tr><td>${i+1}</td><td><select id="sp_move_${i}" onchange="shiftProdRowCalc(${i});saveShiftProdDraft()">${shiftMovementOptions(r.movementCode||'')}</select></td><td>${combo('sp_src_'+i,locs,r.sourceLocationId||'','saveShiftProdDraft()','Search source')}</td><td>${combo('sp_dst_'+i,locs,r.destinationLocationId||'','saveShiftProdDraft()','Search destination')}</td><td><input id="sp_trips_${i}" type="number" inputmode="decimal" min="0" step="1" value="${r.trips??''}" oninput="shiftProdRowCalc(${i});saveShiftProdDraft()"></td><td><input id="sp_qty_${i}" type="number" inputmode="decimal" min="0" step="0.01" value="${r.qtyMt??''}" oninput="saveShiftProdDraft()"></td><td><input id="sp_note_${i}" value="${safe(r.remarks||'')}" oninput="saveShiftProdDraft()"></td></tr>`}html('sp_rows',h);for(let i=0;i<T.shiftProdRows;i++)shiftProdRowCalc(i)}
  window.addShiftProdRows=function(count){const rows=collectShiftProdRows();T.shiftProdRows=Math.min(60,T.shiftProdRows+(count||5));renderShiftProdRows(rows);saveShiftProdDraft()};
  window.shiftProdRowCalc=function(i){const code=v('sp_move_'+i),opt=(T.shiftProd?.movementOptions||[]).find(x=>x.code===code),tr=Number(v('sp_trips_'+i));if(opt&&opt.factor!=null&&v('sp_qty_'+i)===''&&Number.isFinite(tr)&&tr>0)q('sp_qty_'+i).placeholder=`Auto ${n(tr*Number(opt.factor))}`;else if(q('sp_qty_'+i))q('sp_qty_'+i).placeholder='Qty MT'};
  function collectShiftProdRows(){const rows=[];for(let i=0;i<T.shiftProdRows;i++)rows.push({movementCode:v('sp_move_'+i),sourceLocationId:v('sp_src_'+i),destinationLocationId:v('sp_dst_'+i),trips:v('sp_trips_'+i),qtyMt:v('sp_qty_'+i),remarks:v('sp_note_'+i)});return rows}
  window.saveShiftProdDraft=function(){try{localStorage.setItem(shiftProdDraftKey(),JSON.stringify({rows:collectShiftProdRows(),remarks:v('sp_remarks')}));if(q('sp_state'))q('sp_state').textContent='Local draft saved'}catch(_){}};
  function restoreShiftProdDraft(){try{const raw=localStorage.getItem(shiftProdDraftKey());if(!raw)return;const d=JSON.parse(raw);if(!(T.shiftProd?.movements||[]).length){T.shiftProdRows=Math.max(8,(d.rows||[]).length||8);renderShiftProdRows(d.rows||[]);if(q('sp_remarks'))q('sp_remarks').value=d.remarks||'';if(q('sp_state'))q('sp_state').textContent='Local draft restored'}}catch(_){}}
  window.clearShiftProdDraft=function(){if(!confirm('Clear the local Exception / Plant Output draft?'))return;try{localStorage.removeItem(shiftProdDraftKey())}catch(_){}T.shiftProdRows=8;renderShiftProdRows([]);if(q('sp_remarks'))q('sp_remarks').value='';if(q('sp_state'))q('sp_state').textContent='Draft cleared'};
  window.saveShiftProduction=function(submit){const rows=collectShiftProdRows().filter(r=>r.movementCode||r.sourceLocationId||r.destinationLocationId||r.trips||r.qtyMt||r.remarks);const method=submit?'submitTiomShiftProduction':'saveTiomShiftProductionDraft';appRun(function(r){toast(r.message);try{localStorage.removeItem(shiftProdDraftKey())}catch(_){}if(T.shiftProd){T.shiftProd.report=r.report;T.shiftProd.status=r.status}if(q('sp_status'))q('sp_status').textContent=r.status;renderShiftProductionReport(r.report||{});loadShiftProduction()},function(e){toast(e.message,true)})[method]({date:v('sp_date'),shift:v('sp_shift'),remarks:v('sp_remarks'),rows})};
  function renderShiftProductionRange(r){const lines=(r.lines||[]).filter(x=>Number(x.qty||0)!==0),by={};lines.forEach(x=>(by[x.section]||(by[x.section]=[])).push(x));let sections='';Object.keys(by).forEach(sec=>{sections+=`<div class="erp-report-section"><h4>${safe(sec)}</h4>${by[sec].map(x=>`<div class="erp-report-line ${x.derived?'derived':''}"><span>${safe(x.label)}</span><b>${n(x.qty)} MT</b><small>${safe(x.source||'—')}</small></div>`).join('')}</div>`});const get=code=>Number((r.lines||[]).find(x=>x.code===code)?.qty||0);const k=[['Excavation',get('TOTAL_EXCAVATION')],['ROM',get('ROM')],['OB / Waste',get('WASTE')],['Processed Ore',get('TOTAL_PRODUCTION')]];html('sp_range_report',`<div class="prod-period-title cumulative"><b>CUMULATIVE DATE RANGE</b><span>${safe(r.fromDate||'')} → ${safe(r.toDate||'')} · ${r.shift==='ALL'?'All shifts':'Shift '+safe(r.shift||'')}</span></div><div class="erp-kpi-row">${k.map(x=>`<div><span>${x[0]}</span><b>${n(x[1])} MT</b></div>`).join('')}</div><div class="erp-report-grid">${sections||'<div class="note">No quantities found in selected date range.</div>'}</div>`)}
  function renderShiftProductionReport(r){const lines=r.lines||[],by={};lines.forEach(x=>(by[x.section]||(by[x.section]=[])).push(x));const get=code=>lines.find(x=>x.code===code)||{};const k=[['Excavation',get('TOTAL_EXCAVATION').ftd],['ROM',get('ROM').ftd],['OB / Waste',get('WASTE').ftd],['Processed Ore',get('TOTAL_PRODUCTION').ftd]];let sections='';Object.keys(by).forEach(sec=>{const show=by[sec].filter(x=>x.ftd||x.derived);if(!show.length)return;sections+=`<div class="erp-report-section"><h4>${safe(sec)}</h4>${show.map(x=>`<div class="erp-report-line ${x.derived?'derived':''}"><span>${safe(x.label)}</span><b>${x.ftd?n(x.ftd):'—'}</b><small>${safe(x.source||'—')}</small></div>`).join('')}</div>`});let last='',full='';lines.forEach(x=>{if(x.section!==last){last=x.section;full+=`<tr class="shift-report-section"><th colspan="5">${safe(last)}</th></tr>`}full+=`<tr class="${x.derived?'derived':''}"><td>${safe(x.label)}</td><td>${x.previous?n(x.previous):'—'}</td><td>${x.ftd?n(x.ftd):'—'}</td><td>${x.cumulative?n(x.cumulative):'—'}</td><td>${safe(x.source||'—')}</td></tr>`});const warns=(r.warnings||[]).map(x=>`<div class="erp-warning">${safe(x)}</div>`).join('');html('sp_report',`<div class="erp-report-meta"><b>${safe(r.date||v('sp_date'))} · Shift ${safe(r.shift||v('sp_shift'))}</b><span>WB rows: ${safe(r.wbRows||0)} · Status: ${safe(r.status||'NEW')}</span></div><div class="erp-kpi-row">${k.map(x=>`<div><span>${x[0]}</span><b>${n(x[1]||0)} MT</b></div>`).join('')}</div>${warns}<div class="erp-report-grid">${sections||'<div class="note">No report quantities yet.</div>'}</div><details class="erp-full-report"><summary>View full management report</summary><div class="shift-report-title"><b>SHIFT PRODUCTION REPORT</b><span>DATE ${safe(r.date||v('sp_date'))} · SHIFT-${safe(r.shift||v('sp_shift'))}</span></div><div class="table-wrap"><table class="tiom-report-table shift-production-table"><thead><tr><th>Particular</th><th>Prev. Cumm.</th><th>FTD</th><th>Cumm. FTM</th><th>Source</th></tr></thead><tbody>${full}</tbody></table></div><div class="shift-report-remarks"><b>Remarks:</b> ${safe(r.remarks||v('sp_remarks')||'—')}</div></details>`)}
  function renderShiftBaselines(){if(!S.boot.user.isManagement||!q('sp_baselines'))return;const rows=T.shiftProd?.baselineRows||[];q('sp_baselines').innerHTML=rows.map((x,i)=>`<label>${safe(x.label)}<input id="sp_base_${i}" data-code="${safe(x.code)}" type="number" inputmode="decimal" step="0.01" value="${x.value??0}"></label>`).join('')}
  window.saveShiftBaselines=function(){const rows=[...document.querySelectorAll('#sp_baselines input[data-code]')].map(x=>({code:x.dataset.code,value:x.value}));appRun(function(r){toast(r.message);loadShiftProduction()},function(e){toast(e.message,true)}).saveTiomShiftBaselines({effectiveDate:v('sp_base_date'),rows})};
  function shiftProductionCanvas(){const r=T.shiftProd?.report||{},lines=r.lines||[],margin=18,col=[430,155,155,170],rowH=32,titleH=90,remarksH=100,sectionCount=[...new Set(lines.map(x=>x.section))].length,w=col.reduce((a,b)=>a+b,0)+margin*2,h=titleH+(lines.length+sectionCount+1)*rowH+remarksH+margin*2,c=document.createElement('canvas');c.width=w;c.height=h;const ctx=c.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,w,h);ctx.fillStyle='#000';ctx.fillRect(margin,margin,w-margin*2,42);ctx.fillStyle='#fff';ctx.font='700 25px Arial';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('SHIFT PRODUCTION REPORT',w/2,margin+21);ctx.fillStyle='#102a43';ctx.font='700 15px Arial';ctx.textAlign='left';ctx.fillText('DATE- '+String(r.date||v('sp_date')),margin+4,margin+64);ctx.textAlign='right';ctx.fillText('SHIFT-'+String(r.shift||v('sp_shift')),w-margin-4,margin+64);let y=margin+titleH,x=margin;['','Prev. Cumm.','FTD','Cumm. FTM'].forEach((a,i)=>{drawCell(ctx,a,x,y,col[i],rowH,{bg:'#cfe4ef',bold:true,size:14});x+=col[i]});y+=rowH;let sec='';lines.forEach(line=>{if(line.section!==sec){sec=line.section;drawCell(ctx,sec,margin,y,w-margin*2,rowH,{bg:'#000',fg:'#fff',bold:true,size:15});y+=rowH}x=margin;[line.label,line.previous? n(line.previous):'-',line.ftd? n(line.ftd):'-',line.cumulative? n(line.cumulative):'-'].forEach((a,i)=>{drawCell(ctx,a,x,y,col[i],rowH,{bg:line.derived?'#ffe89b':'#fff',bold:!!line.derived,size:13,align:i===0?'center':'center'});x+=col[i]});y+=rowH});ctx.fillStyle='#102a43';ctx.font='700 14px Arial';ctx.textAlign='left';ctx.fillText('Remarks:',margin+4,y+24);ctx.font='400 13px Arial';const txt=String(r.remarks||v('sp_remarks')||'');const words=txt.split(/\s+/);let line='',yy=y+50;for(const word of words){const test=(line+' '+word).trim();if(ctx.measureText(test).width>w-margin*2-20){ctx.fillText(line,margin+4,yy);yy+=19;line=word}else line=test}if(line)ctx.fillText(line,margin+4,yy);return c}
  window.downloadShiftProductionImage=()=>downloadCanvas(shiftProductionCanvas(),`TIOM_Shift_Production_${T.shiftProd?.report?.date||v('sp_date')}_${T.shiftProd?.report?.shift||v('sp_shift')}.png`);
  window.shareShiftProductionImage=()=>shareCanvas(shiftProductionCanvas(),`TIOM_Shift_Production_${T.shiftProd?.report?.date||v('sp_date')}_${T.shiftProd?.report?.shift||v('sp_shift')}.png`,'TIOM Shift Production Report');
  window.emailShiftProductionImage=()=>emailCanvas(shiftProductionCanvas(),`TIOM_Shift_Production_${T.shiftProd?.report?.date||v('sp_date')}_${T.shiftProd?.report?.shift||v('sp_shift')}.png`,`TIOM Shift Production Report - ${T.shiftProd?.report?.date||v('sp_date')} Shift ${T.shiftProd?.report?.shift||v('sp_shift')}`,'SHIFT_PRODUCTION');

  window.renderHsd=function(){html('app',`<div class="tiom-sap-head"><div><b>TIOM / HSD</b><span>Office MIS + Field Supervisor Fuel Control</span></div><div class="tiom-sap-context">Thakurani Iron Ore Mine</div></div><div class="tiom-mis-toolbar"><label>Entry Date<input id="th_date" type="date" value="${safe((T.hsd&&T.hsd.date)||S.boot.today)}"></label><label>Shift<select id="th_shift">${shiftOpts((T.hsd&&T.hsd.shift)||S.boot.shift)}</select></label><label>Report From<input id="th_report_from" type="date" value="${safe((T.hsd&&T.hsd.reportFrom)||S.boot.today)}"></label><label>Report To<input id="th_report_to" type="date" value="${safe((T.hsd&&T.hsd.reportTo)||S.boot.today)}"></label><button class="btn primary small" onclick="loadTiomHsd()">Load</button><span class="tiom-state">Previous date / shift entry is allowed and remains audit-stamped with actual user + entry time.</span></div><div id="th_tokens"></div><div class="tiom-tabs"><button id="th_office" onclick="tiomHsdTab('OFFICE')">Office MIS Entry</button><button id="th_field" onclick="tiomHsdTab('FIELD')">Field Supervisor Entry</button><button id="th_receive" onclick="tiomHsdTab('RECEIVE')">Receive / Opening</button><button id="th_stock" onclick="tiomHsdTab('STOCK')">Stock / Closing</button><button id="th_report" onclick="tiomHsdTab('REPORT')">Management Report</button></div><div id="tiom_hsd_body"><div class="loading">Loading HSD…</div></div>`);loadTiomHsd()};
  window.loadTiomHsd=function(){appRun(function(d){T.hsd=d;T.hsdTab=getUiState('HSD_TAB',(!T.hsdTab||T.hsdTab==='FILL')?'OFFICE':T.hsdTab);renderHsdTokens();renderHsdTab()},function(e){html('tiom_hsd_body',`<div class="bad">${safe(e.message)}</div>`)}).getTiomHsdDesk({date:v('th_date')||S.boot.today,shift:v('th_shift')||S.boot.shift,reportFrom:v('th_report_from')||v('th_date')||S.boot.today,reportTo:v('th_report_to')||v('th_date')||S.boot.today})};
  window.tiomHsdTab=function(tab){T.hsdTab=tab;setUiState('HSD_TAB',tab);renderHsdTab()};
  function renderHsdTokens(){const d=T.hsd||{},x=d.entrySummary||{},tankers=d.tankers||[];const tankerMini=tankers.map(t=>`<span><b>${safe(t.id)}</b> ${n(t.stock)} L</span>`).join('');html('th_tokens',`<div class="hsd-token-strip"><div><span>Opening Book</span><b>${n(x.openingBook||0)} L</b></div><div><span>Opening Set</span><b>${n(x.openingSet||0)} L</b></div><div><span>Received · Date</span><b>+${n(x.received||0)} L</b></div><div><span>Issued · Shift ${safe(d.shift||'')}</span><b>−${n(x.issuedShift||0)} L</b></div><div class="available"><span>Fuel Available Now</span><b>${n(x.availableNow||0)} L</b></div><div><span>Book Closing · Date</span><b>${n(x.closingBook||0)} L</b></div></div><div class="hsd-tanker-mini">${tankerMini||'<span>No active HSD tanker.</span>'}</div>`)}
  function renderHsdTab(){const d=T.hsd;if(!d)return;['office','field','receive','stock','report'].forEach(x=>q('th_'+x)?.classList.toggle('active',T.hsdTab===x.toUpperCase()));if(T.hsdTab==='FIELD')renderHsdField();else if(T.hsdTab==='RECEIVE')renderHsdReceive();else if(T.hsdTab==='STOCK')renderHsdStock();else if(T.hsdTab==='REPORT')renderHsdReport();else renderHsdFill()}
  function tankerOptions(){return opts((T.hsd?.tankers||[]).map(x=>({id:x.id,label:`${x.label} · Available ${n(x.stock)} L`})))}

  function renderHsdReceive(){html('tiom_hsd_body',`<div class="panel tiom-narrow tiom-sap-card"><div class="tiom-card-title"><div><b>RECEIVE HSD / SET OPENING BALANCE</b><span>Opening Stock is for system cut-over / approved balance setup. Do not enter a new opening every day.</span></div></div><div class="tiom-driver-grid"><label>Type<select id="hr_type"><option value="RECEIPT">Purchase / Receipt</option><option value="OPENING">Opening Balance / Stock</option></select></label><label>Receiving Tanker<select id="hr_tanker">${tankerOptions()}</select></label><label>Quantity L<input id="hr_qty" type="number" inputmode="decimal" step="0.01"></label><label>Rate ₹/L<input id="hr_rate" type="number" inputmode="decimal" step="0.01"></label><label>Discount ₹/L<input id="hr_disc" type="number" inputmode="decimal" step="0.01" value="0"></label><label>Bill / Challan<input id="hr_bill"></label><label>Supplier<input id="hr_supplier"></label><label>Pump / Source<input id="hr_pump"></label><label>Time<input id="hr_time" type="time"></label><label class="tiom-note-field">Remarks<input id="hr_rem" placeholder="Mandatory explanation recommended for Opening Balance"></label></div><div class="tiom-help">Stock formula: Opening + Receipts − Issues = Book Balance. All receipts and issues use the same FIFO fuel ledger for Office and Field entries.</div><div class="tiom-actionbar"><span class="spacer"></span><button class="btn primary" onclick="saveTiomReceipt()">Save HSD Receipt / Opening</button></div></div>`)}
  window.saveTiomReceipt=function(){appRun(function(r){toast(r.message);loadTiomHsd()},function(e){toast(e.message,true)}).saveTiomHsdReceipt({requestId:rid('hsdr'),date:v('th_date'),shift:v('th_shift'),receiptType:v('hr_type'),tankerId:v('hr_tanker'),litres:v('hr_qty'),ratePerL:v('hr_rate'),discountPerL:v('hr_disc'),invoiceNo:v('hr_bill'),supplier:v('hr_supplier'),pumpLocation:v('hr_pump'),time:v('hr_time'),remarks:v('hr_rem')})};

  function hsdFillDraftKey(){return `NMTPL_TIOM_DRAFT:${tiomDraftUser()}:HSD_FILL:${v('th_date')||S.boot.today}:${v('th_shift')||S.boot.shift}`}
  function renderHsdFill(){html('tiom_hsd_body',`<div class="panel tiom-sap-card"><div class="tiom-card-title"><div><b>OFFICE MIS — EQUIPMENT HSD BATCH ENTRY</b><span>Previous HMR/KMR is fetched from the immediately preceding saved HSD entry and is read-only.</span></div><div><button class="btn secondary tiny" onclick="addHsdRows(5)">+5</button><button class="btn ghost tiny" onclick="clearHsdFillDraft()">Clear</button></div></div><div class="tiom-hsd-head"><label>Supplying Tanker<select id="hi_tanker" onchange="saveHsdFillDraft()">${tankerOptions()}</select></label><span id="hi_draft_state" class="tiom-state">Draft kept in this browser until saved.</span></div><div class="table-wrap tiom-trip-scroll"><table class="tiom-entry-table hsd-fill-table"><thead><tr><th>#</th><th>Equipment</th><th>Type</th><th>Previous HMR/KMR</th><th>Current HMR/KMR</th><th>Run KM/Hr</th><th>HSD L</th><th>KMPL / HSD-HR</th><th>Reference</th><th>Time</th></tr></thead><tbody id="hi_rows"></tbody></table></div><div class="tiom-help">For backdated entries select the correct Entry Date + Shift above. The backend recalculates Previous HMR/KMR from history at the exact filling time before saving.</div><div class="tiom-actionbar"><span class="spacer"></span><button class="btn primary" onclick="saveTiomFillBatch()">Save Office MIS Rows</button></div></div>`);renderHsdFillRows();restoreHsdFillDraft()}
  function renderHsdFillRows(existing){const eq=T.hsd?.equipment||[],rows=existing||[];let h='';for(let i=0;i<T.hsdRows;i++){const r=rows[i]||{};h+=`<tr><td>${i+1}</td><td>${combo('hi_machine_'+i,eq,r.machineId,`hsdRowMachineChanged(${i});saveHsdFillDraft()`,'Search equipment')}</td><td id="hi_type_${i}">${safe(r.meterType||'—')}</td><td><input id="hi_prev_${i}" class="hsd-prev-readonly" type="number" step="0.01" value="${r.previousMeter??''}" readonly tabindex="-1"></td><td><input id="hi_current_${i}" type="number" inputmode="decimal" step="0.01" value="${r.currentMeter??''}" oninput="hsdRowCalc(${i});saveHsdFillDraft()"></td><td id="hi_run_${i}">—</td><td><input id="hi_litres_${i}" type="number" inputmode="decimal" step="0.01" value="${r.litres??''}" oninput="hsdRowCalc(${i});saveHsdFillDraft()"></td><td id="hi_eff_${i}">—</td><td><input id="hi_ref_${i}" value="${safe(r.reference||'')}" oninput="saveHsdFillDraft()"></td><td><input id="hi_time_${i}" type="time" value="${safe(r.time||'')}" onchange="refreshHsdRowPrevious(${i});saveHsdFillDraft()"></td></tr>`}html('hi_rows',h);for(let i=0;i<T.hsdRows;i++){if(v('hi_machine_'+i))hsdRowMachineChanged(i);else hsdRowCalc(i)}}
  window.addHsdRows=function(nr){const rows=collectHsdFillRows();T.hsdRows=Math.min(60,T.hsdRows+(nr||5));renderHsdFillRows(rows);saveHsdFillDraft()};
  window.hsdRowMachineChanged=function(i){const e=(T.hsd?.equipment||[]).find(x=>x.id===v('hi_machine_'+i));if(!e){if(q('hi_type_'+i))q('hi_type_'+i).textContent='—';if(q('hi_prev_'+i))q('hi_prev_'+i).value='';return}q('hi_type_'+i).textContent=e.meterType||'—';if(q('hi_prev_'+i))q('hi_prev_'+i).value=e.previousMeter??'';hsdRowCalc(i);refreshHsdRowPrevious(i)};
  window.refreshHsdRowPrevious=function(i){const machineId=v('hi_machine_'+i);if(!machineId)return;appRun(function(d){if(q('hi_prev_'+i))q('hi_prev_'+i).value=d.previousMeter??'';hsdRowCalc(i)},function(){}).getTiomHsdPreviousMeter({date:v('th_date'),shift:v('th_shift'),machineId,time:v('hi_time_'+i)})};
  window.hsdRowCalc=function(i){const e=(T.hsd?.equipment||[]).find(x=>x.id===v('hi_machine_'+i));const prev=Number(v('hi_prev_'+i)),cur=Number(v('hi_current_'+i)),litres=Number(v('hi_litres_'+i));let run=null,eff=null;if(v('hi_prev_'+i)!==''&&v('hi_current_'+i)!==''&&Number.isFinite(prev)&&Number.isFinite(cur)&&cur>=prev)run=cur-prev;if(run!=null&&run>0&&Number.isFinite(litres)&&litres>0)eff=(e?.meterType==='KMR')?run/litres:litres/run;if(q('hi_run_'+i))q('hi_run_'+i).textContent=run==null?'—':n(run);if(q('hi_eff_'+i))q('hi_eff_'+i).textContent=eff==null?'—':`${n(eff)} ${e?.meterType==='KMR'?'KMPL':'HSD/HR'}`};
  function collectHsdFillRows(){const rows=[];for(let i=0;i<T.hsdRows;i++)rows.push({machineId:v('hi_machine_'+i),currentMeter:v('hi_current_'+i),litres:v('hi_litres_'+i),reference:v('hi_ref_'+i),time:v('hi_time_'+i)});return rows}
  window.saveHsdFillDraft=function(){try{localStorage.setItem(hsdFillDraftKey(),JSON.stringify({tankerId:v('hi_tanker'),rows:collectHsdFillRows()}));if(q('hi_draft_state'))q('hi_draft_state').textContent='Local draft saved'}catch(_){}};
  function restoreHsdFillDraft(){try{const raw=localStorage.getItem(hsdFillDraftKey());if(!raw)return;const d=JSON.parse(raw);T.hsdRows=Math.max(10,Math.min(60,(d.rows||[]).length||10));if(T.hsdRows!==q('hi_rows')?.children.length)renderHsdFillRows(d.rows||[]);if(q('hi_tanker'))q('hi_tanker').value=d.tankerId||'';if(q('hi_draft_state'))q('hi_draft_state').textContent='Local draft restored'}catch(_){}}
  window.clearHsdFillDraft=function(){try{localStorage.removeItem(hsdFillDraftKey())}catch(_){}T.hsdRows=10;renderHsdFillRows();if(q('hi_draft_state'))q('hi_draft_state').textContent='Draft cleared'};
  window.saveTiomFillBatch=function(){const rows=collectHsdFillRows().filter(r=>r.machineId||r.currentMeter||r.litres);appRun(function(r){toast(r.message);try{localStorage.removeItem(hsdFillDraftKey())}catch(_){}T.hsdRows=10;loadTiomHsd()},function(e){toast(e.message,true)}).saveTiomHsdIssueBatch({requestId:rid('hsdb'),date:v('th_date'),shift:v('th_shift'),tankerId:v('hi_tanker'),entrySource:'OFFICE_MIS',rows})};

  function renderHsdField(){const d=T.hsd||{},recent=d.recentIssues||[];const recentRows=recent.map(x=>`<tr><td>${safe(x.time||'—')}</td><td>${safe(x.machineId)}</td><td>${n(x.previousMeter)}</td><td>${n(x.meter)}</td><td>${n(x.litres)} L</td><td>${safe(x.enteredBy||'—')}</td></tr>`).join('')||'<tr><td colspan="6" class="note">No HSD entries saved for this date / shift yet.</td></tr>';html('tiom_hsd_body',`<div class="hsd-field-layout"><div class="panel tiom-sap-card hsd-field-card"><div class="tiom-card-title"><div><b>FIELD SUPERVISOR — QUICK HSD ENTRY</b><span>One filling at a time. Uses the same central HSD stock ledger as Office MIS.</span></div></div><div class="hsd-field-grid"><label>Supplying Tanker<select id="hf_tanker">${tankerOptions()}</select></label><label>Equipment${combo('hf_machine',d.equipment||[],'','hsdFieldMachineChanged()','Search equipment')}</label><label>Meter Type<input id="hf_type" readonly value=""></label><label>Previous HMR / KMR<input id="hf_prev" class="hsd-prev-readonly" type="number" step="0.01" readonly></label><label>Current HMR / KMR<input id="hf_current" type="number" inputmode="decimal" step="0.01" oninput="hsdFieldCalc()"></label><label>Run KM / Hr<input id="hf_run" readonly></label><label>HSD Litres<input id="hf_litres" type="number" inputmode="decimal" step="0.01" oninput="hsdFieldCalc()"></label><label>Efficiency<input id="hf_eff" readonly></label><label>Filling Time<input id="hf_time" type="time" onchange="hsdFieldRefreshPrevious()"></label><label>Reference / Slip<input id="hf_ref" placeholder="Optional"></label></div><div id="hf_prev_note" class="tiom-help">Select equipment to fetch its immediately previous HMR/KMR.</div><div class="tiom-actionbar"><span class="spacer"></span><button class="btn primary" onclick="saveHsdFieldEntry()">Save Field Entry</button></div></div><div class="panel tiom-sap-card"><div class="tiom-card-title"><div><b>THIS SHIFT — RECENT HSD ENTRIES</b><span>Immediate visibility for the field supervisor.</span></div></div><div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Time</th><th>Equipment</th><th>Previous</th><th>Current</th><th>HSD</th><th>Entered By</th></tr></thead><tbody>${recentRows}</tbody></table></div></div></div>`)}
  window.hsdFieldMachineChanged=function(){const e=(T.hsd?.equipment||[]).find(x=>x.id===v('hf_machine'));if(q('hf_type'))q('hf_type').value=e?.meterType||'';if(q('hf_prev'))q('hf_prev').value=e?.previousMeter??'';hsdFieldCalc();hsdFieldRefreshPrevious()};
  window.hsdFieldRefreshPrevious=function(){const machineId=v('hf_machine');if(!machineId)return;appRun(function(d){if(q('hf_prev'))q('hf_prev').value=d.previousMeter??'';if(q('hf_type'))q('hf_type').value=d.meterType||'';if(q('hf_prev_note'))q('hf_prev_note').textContent=d.previousMeter==null?'No previous HMR/KMR found — first HSD meter entry for this equipment.':`Previous entry: ${d.previousDate||'—'} · Shift ${d.previousShift||'—'} · ${d.previousTime||'—'} · ${n(d.previousLitres)} L`;hsdFieldCalc()},function(e){if(q('hf_prev_note'))q('hf_prev_note').textContent=e.message}).getTiomHsdPreviousMeter({date:v('th_date'),shift:v('th_shift'),machineId,time:v('hf_time')})};
  window.hsdFieldCalc=function(){const e=(T.hsd?.equipment||[]).find(x=>x.id===v('hf_machine'));const prev=Number(v('hf_prev')),cur=Number(v('hf_current')),litres=Number(v('hf_litres'));let run=null,eff=null;if(v('hf_prev')!==''&&v('hf_current')!==''&&Number.isFinite(prev)&&Number.isFinite(cur)&&cur>=prev)run=cur-prev;if(run!=null&&run>0&&Number.isFinite(litres)&&litres>0)eff=(e?.meterType==='KMR')?run/litres:litres/run;if(q('hf_run'))q('hf_run').value=run==null?'':n(run);if(q('hf_eff'))q('hf_eff').value=eff==null?'':`${n(eff)} ${e?.meterType==='KMR'?'KMPL':'HSD/HR'}`};
  window.saveHsdFieldEntry=function(){const machineId=v('hf_machine');if(!machineId){toast('Select equipment.',true);return}appRun(function(r){toast(r.message);loadTiomHsd()},function(e){toast(e.message,true)}).saveTiomHsdIssue({requestId:rid('hsdf'),date:v('th_date'),shift:v('th_shift'),tankerId:v('hf_tanker'),machineId,currentMeter:v('hf_current'),litres:v('hf_litres'),reference:v('hf_ref'),time:v('hf_time'),entrySource:'FIELD_SUPERVISOR'})};


  function renderHsdStock(){const d=T.hsd||{},checks=d.stockChecks||[],by={};checks.forEach(x=>by[x.tankerId]=x);const rows=(d.tankers||[]).map((t,i)=>{const c=by[t.id]||{};return `<tr><td>${safe(t.label)}</td><td><b>${n(t.stock)} L</b><small>Available now</small></td><td>${c.bookLitres==null?'—':n(c.bookLitres)+' L'}</td><td><input id="hs_phys_${i}" type="number" inputmode="decimal" step="0.01" min="0" value="${c.physicalLitres??''}" placeholder="Dip / physical litres"></td><td class="${Number(c.varianceLitres||0)<0?'bad-text':''}">${c.varianceLitres==null?'—':n(c.varianceLitres)+' L'}</td><td><input id="hs_time_${i}" type="time" value="${safe(c.time||'')}"></td><td><input id="hs_rem_${i}" value="${safe(c.remarks||'')}" placeholder="Reason / note"></td><td><button class="btn primary tiny" onclick="saveHsdStockCheck(${i},'${safe(t.id)}')">Save</button></td></tr>`}).join('')||'<tr><td colspan="8" class="note">No active HSD tanker.</td></tr>';html('tiom_hsd_body',`<div class="panel tiom-sap-card"><div class="tiom-card-title"><div><b>PHYSICAL / DIP STOCK & SHIFT CLOSING</b><span>Reconciliation only — physical stock does not overwrite the FIFO book ledger.</span></div></div><div class="table-wrap"><table class="tiom-entry-table"><thead><tr><th>Tanker</th><th>Current Available</th><th>Book @ Check</th><th>Physical / Dip</th><th>Variance</th><th>Check Time</th><th>Remarks</th><th>Action</th></tr></thead><tbody>${rows}</tbody></table></div><div class="tiom-help">For a previous date/shift, enter the actual stock-check time. Negative variance means physical stock is below book stock. Save the variance first; do not manually overwrite fuel balance.</div></div>`)}
  window.saveHsdStockCheck=function(i,tankerId){appRun(function(r){toast(`${r.message} Variance ${n(r.varianceLitres)} L`);loadTiomHsd()},function(e){toast(e.message,true)}).saveTiomHsdStockCheck({date:v('th_date'),shift:v('th_shift'),tankerId,physicalLitres:v('hs_phys_'+i),time:v('hs_time_'+i),remarks:v('hs_rem_'+i)})};

  function hsdIssueCanvas(){const r=T.hsd?.report||{},rows=[];const groups={};(r.rows||[]).forEach(x=>(groups[x.category]||(groups[x.category]=[])).push(x));Object.keys(groups).forEach(cat=>{rows.push({group:cat});groups[cat].forEach(x=>{const a=x.shifts.A||{},b=x.shifts.B||{},c=x.shifts.C||{},m=x.mtd||{};rows.push([x.label,n(x.previous),n(a.meter),n(a.hsd),n(a.efficiency),n(b.meter),n(b.hsd),n(b.efficiency),n(c.meter),n(c.hsd),n(c.efficiency),n(m.usage),n(m.hsd),n(m.efficiency)])})});return tableCanvas('NIRUPAMA MINING & TRANSPORTING PVT. LTD.','TIOM HSD ISSUE REPORT · '+(r.date||v('th_date')),['Equipment','Prev','A Meter','A HSD','A Eff','B Meter','B HSD','B Eff','C Meter','C HSD','C Eff','MTD Run','MTD HSD','MTD Eff'],rows,['TOTAL','','','','','','','','','','','',n(r.totalHsd),''],[360,100,100,85,90,100,85,90,100,85,90,105,105,100])}
  function hsdProcCanvas(){const r=T.hsd?.report||{},rows=(r.procurement||[]).map(x=>[x.date,x.billNo||'',n(x.received),n(x.grossAmount),n(x.discountAmount),n(x.netAmount),n(x.issued),n(x.balance)]);return tableCanvas('NIRUPAMA MINING & TRANSPORTING PVT. LTD.','TIOM HSD PROCUREMENT & STOCK · '+(r.date||v('th_date')),['Date','Bill No.','Received L','Gross ₹','Discount ₹','Net ₹','Issued L','Balance L'],rows,null,[140,180,150,180,160,180,150,160])}
  window.downloadHsdIssueImage=()=>downloadCanvas(hsdIssueCanvas(),`TIOM_HSD_Issue_${T.hsd?.report?.date||v('th_date')}.png`);
  window.shareHsdIssueImage=()=>shareCanvas(hsdIssueCanvas(),`TIOM_HSD_Issue_${T.hsd?.report?.date||v('th_date')}.png`,'TIOM HSD Issue Report');
  window.emailHsdIssueImage=()=>emailCanvas(hsdIssueCanvas(),`TIOM_HSD_Issue_${T.hsd?.report?.date||v('th_date')}.png`,`TIOM HSD Issue Report - ${T.hsd?.report?.date||v('th_date')}`,'HSD_ISSUE');
  window.downloadHsdProcImage=()=>downloadCanvas(hsdProcCanvas(),`TIOM_HSD_Procurement_${T.hsd?.report?.date||v('th_date')}.png`);
  window.shareHsdProcImage=()=>shareCanvas(hsdProcCanvas(),`TIOM_HSD_Procurement_${T.hsd?.report?.date||v('th_date')}.png`,'TIOM HSD Procurement Report');
  window.emailHsdProcImage=()=>emailCanvas(hsdProcCanvas(),`TIOM_HSD_Procurement_${T.hsd?.report?.date||v('th_date')}.png`,`TIOM HSD Procurement Report - ${T.hsd?.report?.date||v('th_date')}`,'HSD_PROCUREMENT');

  function renderHsdReport(){const r=T.hsd.report||{},groups={};(r.rows||[]).forEach(x=>(groups[x.category]||(groups[x.category]=[])).push(x));let body='';const catCards=[];Object.keys(groups).forEach(cat=>{let catHsd=0;groups[cat].forEach(x=>{const a=x.shifts.A||{},b=x.shifts.B||{},c=x.shifts.C||{},m=x.mtd||{};catHsd+=Number(a.hsd||0)+Number(b.hsd||0)+Number(c.hsd||0);body+=`<tr><td>${safe(x.label)}</td><td>${n(x.previous)}</td><td>${n(a.meter)}</td><td>${n(a.hsd)}</td><td>${n(a.efficiency)}</td><td>${n(b.meter)}</td><td>${n(b.hsd)}</td><td>${n(b.efficiency)}</td><td>${n(c.meter)}</td><td>${n(c.hsd)}</td><td>${n(c.efficiency)}</td><td>${n(m.usage)}</td><td>${n(m.hsd)}</td><td>${n(m.efficiency)}</td><td>${safe(m.unit||'')}</td></tr>`});catCards.push(`<div class="erp-hsd-cat"><span>${safe(cat)}</span><b>${n(catHsd)} L</b><small>${groups[cat].length} equipment</small></div>`)});const proc=(r.procurement||[]).map(x=>`<tr><td>${safe(x.date)}</td><td>${safe(x.billNo||'')}</td><td>${n(x.received)}</td><td>${n(x.netAmount)}</td><td>${n(x.issued)}</td><td>${n(x.balance)}</td></tr>`).join('');html('tiom_hsd_body',`<div class="panel tiom-sap-card erp-report-shell"><div class="tiom-card-title"><div><b>HSD MANAGEMENT — ${safe(r.fromDate||r.date||v('th_date'))} → ${safe(r.toDate||r.date||v('th_date'))}</b><span>Date-range equipment consumption and efficiency.</span></div><div class="report-buttons"><button class="btn secondary tiny" onclick="downloadHsdIssueImage()">Image</button><button class="btn secondary tiny" onclick="shareHsdIssueImage()">Share</button><button class="btn primary tiny" onclick="emailHsdIssueImage()">Email</button></div></div><div class="erp-kpi-row"><div><span>Total HSD</span><b>${n(r.totalHsd)} L</b></div><div><span>Mines HSD</span><b>${n(r.minesTotalHsd)} L</b></div><div><span>Light Vehicle</span><b>${n(r.lightVehicleHsd)} L</b></div><div><span>Categories</span><b>${Object.keys(groups).length}</b></div></div><div class="erp-hsd-grid">${catCards.join('')||'<div class="note">No HSD fillings found.</div>'}</div><details class="erp-full-report"><summary>View detailed equipment HSD report</summary><div class="table-wrap erp-compact-table-wrap"><table class="tiom-report-table wide"><thead><tr><th>Equipment</th><th>Prev</th><th>A Meter</th><th>A HSD</th><th>A Eff</th><th>B Meter</th><th>B HSD</th><th>B Eff</th><th>C Meter</th><th>C HSD</th><th>C Eff</th><th>Range Run</th><th>Range HSD</th><th>Range Eff</th><th>Unit</th></tr></thead><tbody>${body||'<tr><td colspan="15" class="note">No data.</td></tr>'}</tbody></table></div></details></div><div class="panel tiom-sap-card erp-report-shell"><div class="tiom-card-title"><div><b>HSD PROCUREMENT & STOCK — ${safe(r.fromDate||r.date)} → ${safe(r.toDate||r.date)}</b></div><div class="report-buttons"><button class="btn secondary tiny" onclick="downloadHsdProcImage()">Image</button><button class="btn secondary tiny" onclick="shareHsdProcImage()">Share</button><button class="btn primary tiny" onclick="emailHsdProcImage()">Email</button></div></div><div class="table-wrap erp-compact-table-wrap"><table class="tiom-report-table"><thead><tr><th>Date</th><th>Bill</th><th>Received L</th><th>Net ₹</th><th>Issued L</th><th>Balance L</th></tr></thead><tbody>${proc}</tbody></table></div>${recipientEditor('th_recipients',T.hsd.managementRecipients||[])}</div>`)}

})();

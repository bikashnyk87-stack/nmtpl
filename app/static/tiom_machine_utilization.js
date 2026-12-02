/* Dedicated TIOM Machine Utilization; shared authenticated read/export. */
(function(){
  const kinds=['Tripper','Loader','Excavator','Dozer'];
  const fields={
    Tripper:[['trips','Trips'],['tonnes','MT'],['hours','Hrs'],['tph','TPH'],['payload','Payload'],['utilization','Util %']],
    Loader:[['trips','Trips'],['tonnes','MT'],['hours','Hrs'],['tph','TPH'],['utilization','Util %']],
    Excavator:[['trips','Trips'],['tonnes','MT'],['hours','Hrs'],['tph','TPH'],['utilization','Util %']],
    Dozer:[['hours','Hrs'],['reportedBreakdownHours','BD hrs'],['utilization','Util %']]
  };
  const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const $=id=>document.getElementById(id);
  const state={from:'',to:'',shift:'ALL',search:'',queries:{},data:null,token:0};
  const fmt=(v,k)=>v==null?'—':Number(v).toLocaleString('en-IN',{minimumFractionDigits:k==='trips'?0:2,maximumFractionDigits:k==='trips'?0:2});
  function metricCells(m,kind){
    return fields[kind].map(([k])=>{const partial=(k==='hours'&&m.hourStatus!=='Recorded')||(['trips','tonnes','payload'].includes(k)&&!m.productionComplete);return '<td class="mu-num'+(m[k]==null||partial?' mu-pending':'')+'" title="'+E(k==='hours'?'HMR '+m.hourStatus:m.status)+'">'+fmt(m[k],k)+(partial&&m[k]!=null?' *':'')+'</td>'}).join('');
  }
  function charts(d){
    const colors={A:'#2563eb',B:'#15803d',C:'#b45309'};
    const t=d.summary.Tripper;
    const bars=(title,field,unit)=>{
      const max=Math.max(1,...d.shifts.map(sh=>t.shifts[sh][field]||0));
      return '<div class="mu-chart"><h3>'+title+'</h3>'+d.shifts.map(sh=>{const v=t.shifts[sh][field];return '<div class="mu-bar-line"><b>'+sh+'</b><div class="mu-bar-track"><div style="width:'+((v||0)/max*100)+'%;background:'+colors[sh]+'"></div></div><strong>'+fmt(v,field)+' '+unit+'</strong></div>'}).join('')+'</div>';
    };
    return '<div class="mu-cards">'+kinds.map((k,i)=>{const m=d.summary[k];return '<div class="mu-card mu-card-'+i+'"><span>'+E(k)+' fleet</span><strong>'+m.fleet+'</strong><small>'+fmt(m.total.hours,'hours')+' recorded hrs · '+E(m.total.hourStatus)+'</small></div>'}).join('')+'</div><div class="mu-charts">'+bars('Tripper trips by shift','trips','')+bars('WB tonnage by shift','tonnes','MT')+'<div class="mu-chart"><h3>Working hours recorded</h3>'+kinds.map((k,i)=>{const m=d.summary[k].total,p=m.hmrExpected?100*m.hmrKnown/m.hmrExpected:0;return '<div class="mu-bar-line"><b>'+E(k)+'</b><div class="mu-bar-track"><div style="width:'+p+'%;background:#0f766e"></div></div><strong>'+p.toFixed(0)+'%</strong></div>'}).join('')+'</div></div>';
  }
  function section(kind,d){
    const columns=[...d.shifts,'Total'];
    const q=(state.search+' '+(state.queries[kind]||'')).trim().toLowerCase().split(/\s+/).filter(Boolean);
    const rows=d.groups[kind].filter(r=>q.every(x=>(r.searchLabel||r.label+' '+r.type).toLowerCase().includes(x)));
    const total=d.summary[kind];
    const row=(r,isTotal)=>'<tr class="'+(isTotal?'mu-total':'')+'"><th class="mu-sticky" scope="row">'+E(r.label)+(isTotal?'':'<small>'+E(r.type)+'</small>')+'</th>'+columns.map(s=>metricCells(s==='Total'?r.total:r.shifts[s],kind)).join('')+'<td class="mu-status-cell">'+E(d.shifts.map(sh=>{const m=r.shifts[sh];return m.hourStatus!=='Recorded'?sh+': HMR '+m.hourStatus.toLowerCase():!m.productionComplete&&kind!=='Dozer'?sh+': production pending':''}).filter(Boolean).join('; ')||'Recorded')+'</td><td>'+E((r.siteStatus||'')+(kind==='Dozer'?' · '+r.total.activities.join('; '):''))+'</td></tr>';
    return '<section class="panel mu-section"><div class="mu-section-head"><h3>'+kind+(kind==='Tripper'?'s':'s')+' <span>'+rows.length+' / '+d.groups[kind].length+'</span></h3><input class="mu-search" aria-label="Search '+kind+'" placeholder="Search '+kind+'..." data-kind="'+kind+'" value="'+E(state.queries[kind]||'')+'"></div><div class="mu-scroll"><table class="mu-table"><thead><tr><th rowspan="2" class="mu-sticky">Machine</th>'+columns.map(s=>'<th colspan="'+fields[kind].length+'" class="mu-shift mu-'+s.toLowerCase()+'">'+E(s==='Total'?'Total':s+' Shift')+'</th>').join('')+'<th rowspan="2">Data status</th><th rowspan="2">Site / Activity</th>'+'</tr><tr>'+columns.map(()=>fields[kind].map(([,v])=>'<th>'+E(v)+'</th>').join('')).join('')+'</tr></thead><tbody>'+rows.map(r=>row(r,false)).join('')+(!rows.length?'<tr><td colspan="99">No matching machines.</td></tr>':'')+'</tbody><tfoot>'+row({label:'Category total',...total},true)+'</tfoot></table></div><p class="note">Category totals cover the complete selected fleet. Amber / * = incomplete evidence; — = pending or not applicable.</p></section>';
  }
  function summary(d){
    const columns=[...d.shifts,'Total'];
    return '<section class="panel"><h3>Fleet Summary</h3><div class="mu-scroll"><table class="mu-table"><thead><tr><th rowspan="2" class="mu-sticky">Equipment</th><th rowspan="2">Fleet</th>'+columns.map(s=>'<th colspan="7" class="mu-shift mu-'+s.toLowerCase()+'">'+E(s)+'</th>').join('')+'</tr><tr>'+columns.map(()=>'<th>Available*</th><th>Working*</th><th>Idle*</th><th>BD*</th><th>Trips</th><th>MT</th><th>Recorded Hrs</th>').join('')+'</tr></thead><tbody>'+kinds.map(k=>{const x=d.summary[k];return '<tr><th class="mu-sticky">'+E(k)+'</th><td>'+x.fleet+'</td>'+columns.map(s=>{const m=s==='Total'?x.total:x.shifts[s];return ['availableShifts','workingShifts','idleShifts','breakdownShifts','trips','tonnes','hours'].map(f=>'<td class="mu-num">'+fmt(m[f],f.endsWith('Shifts')?'trips':f)+'</td>').join('')}).join('')+'</tr>'}).join('')+'</tbody></table></div></section>';
  }
  function paint(){
    if(!$('mu_results')||!state.data)return;
    const d=state.data;
    $('mu_summary').innerHTML=charts(d)+summary(d);
    $('mu_results').innerHTML=kinds.map(k=>section(k,d)).join('')+
      '<section class="panel"><h3>Coverage &amp; calculation notes</h3><p>Confirmed WB shifts: '+d.confirmedSlots+' / '+d.expectedSlots+'</p>'+
      Object.entries(d.issues).map(([k,v])=>'<p class="mu-pending">'+E(k)+': '+v+'</p>').join('')+
      d.notes.map(n=>'<p class="note">'+E(n)+'</p>').join('')+'</section>';
    document.querySelectorAll('.mu-search').forEach(el=>el.addEventListener('input',e=>{
      const kind=e.target.dataset.kind,pos=e.target.selectionStart;state.queries[kind]=e.target.value;
      const parent=e.target.closest('.mu-section');const scroll=parent.querySelector('.mu-scroll');const left=scroll.scrollLeft,top=scroll.scrollTop;
      parent.outerHTML=section(kind,d);
      const next=document.querySelector('.mu-search[data-kind="'+kind+'"]');next.focus();next.setSelectionRange(pos,pos);
      next.closest('.mu-section').querySelector('.mu-scroll').scrollLeft=left;
      next.closest('.mu-section').querySelector('.mu-scroll').scrollTop=top;
      next.addEventListener('input',function handler(){state.queries[kind]=this.value;const p=this.selectionStart;paint();const t=document.querySelector('.mu-search[data-kind="'+kind+'"]');t.focus();t.setSelectionRange(p,p)});
    }));
  }
  function params(){return new URLSearchParams({fromDate:state.from,toDate:state.to,shift:state.shift})}
  function apply(){state.from=$('mu_from').value;state.to=$('mu_to').value;state.shift=$('mu_shift').value;load()}
  async function load(){
    const token=++state.token;
    $('mu_status').textContent='Loading machine utilization…';
    $('mu_download').disabled=true;
    try{
      const res=await fetch('/api/web/tiom/machine-utilization?'+params(),{credentials:'same-origin',cache:'no-store'});
      const data=await res.json();
      if(!res.ok)throw Error(data.detail||'Unable to load report.');
      if(token!==state.token||S.screen!=='MACHINE_UTILIZATION'||!$('mu_results'))return;
      state.data=data;
      $('mu_status').textContent=data.fromDate+' to '+data.toDate+' · '+data.shifts.join(' / ')+' · HMR gaps shown as pending';
      $('mu_download').disabled=false;paint();
    }catch(e){if(token===state.token&&$('mu_status'))$('mu_status').textContent='Unable to load: '+e.message}
  }
  window.renderMachineUtilization=function(){
    const today=S.boot.today;
    state.from=state.from||today;state.to=state.to||today;
    const permitted=S.boot.masters?.shifts||['A','B','C'];
    if(state.shift!=='ALL'&&!permitted.includes(state.shift))state.shift='ALL';
    html('app','<div class="page-heading"><div><h1>Machine Utilization &amp; Productivity</h1><p class="note">Trippers · Loaders · Excavators · Dozers</p></div><button id="mu_download" class="btn primary" disabled>Download Complete Excel</button></div>'+
      '<section class="panel mu-filter"><label>From date<input type="date" id="mu_from" value="'+E(state.from)+'"></label><label>To date<input type="date" id="mu_to" value="'+E(state.to)+'"></label><label>Shift<select id="mu_shift">'+['ALL',...permitted].map(s=>'<option value="'+E(s)+'" '+(s===state.shift?'selected':'')+'>'+E(s==='ALL'?'All shifts':s)+'</option>').join('')+'</select></label><label>Search all machines<input id="mu_search" placeholder="Machine ID, vehicle no, type..." value="'+E(state.search)+'"></label><button id="mu_apply" class="btn primary">Apply</button><button id="mu_reset" class="btn secondary">Reset</button></section><p id="mu_status" class="note"></p><div id="mu_summary"></div><div id="mu_results"></div>');
    $('mu_apply').onclick=apply;
    $('mu_reset').onclick=()=>{state.from=today;state.to=today;state.shift='ALL';state.search='';state.queries={};window.renderMachineUtilization()};
    $('mu_search').oninput=e=>{state.search=e.target.value;paint()};
    $('mu_download').onclick=()=>{location.href='/api/web/tiom/machine-utilization.xlsx?'+params()};
    load();
  };
})();

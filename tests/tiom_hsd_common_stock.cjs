// Site HSD ledger regression guard: no physical tanker needed for stock operations.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const js=fs.readFileSync('app/static/tiom_phase1.js','utf8'),api=fs.readFileSync('app/routers/webapp.py','utf8'),fifo=fs.readFileSync('app/services/hsd_fifo.py','utf8'),legacy=fs.readFileSync('app/routers/hsd.py','utf8');
const receive=js.slice(js.indexOf('  function renderHsdReceive()'),js.indexOf('  function hsdFillDraftKey()'));
const stock=js.slice(js.indexOf('  function renderHsdStock()'),js.indexOf('  function hsdIssueCanvas()'));
const calls=[],messages=[];const values={th_date:'2026-12-01',th_shift:'A',hr_type:'OPENING',hr_qty:'5000',hs_phys_0:'5000'};
const ctx={T:{hsd:{entrySummary:{availableNow:7165.21}}},v:id=>values[id]||'',n:String,rid:()=> 'request',prompt:()=> 'Approved cutover',confirm:()=>true,toast:m=>messages.push(m),loadTiomHsd:()=>{},appRun:()=>({saveTiomHsdReceipt:p=>calls.push(p),saveTiomHsdStockCheck:p=>calls.push(p)})};ctx.window=ctx;
vm.runInNewContext(receive+'\n'+stock,ctx);ctx.resetHsdOpening();ctx.saveTiomReceipt();ctx.saveHsdStockCheck(0);
assert.equal(calls.length,3);assert.equal(calls[0].expectedBalance,7165.21);assert.equal(calls[0].receiptType,'RESET');assert.equal(calls[1].litres,'5000');assert(calls.every(p=>!('tankerId' in p)));
assert(!receive.includes('hr_tanker'));assert(!stock.includes('tankerId'));
assert(js.includes("tankerId:v('hi_tanker')"));assert(js.includes("tankerId:v('hf_tanker')"));
assert(fifo.includes("filters=[HsdPurchaseLot.litres_remaining>0]"));assert(fifo.includes("before=issue.issued_at"));assert(fifo.includes("pg_advisory_xact_lock"));assert(fifo.includes("issue.tanker_id==SITE_STOCK_ID"));
assert(api.includes("lots=list(db.scalars(select(HsdPurchaseLot).with_for_update()))"));assert(api.includes("Opening reset was already recorded for the site"));assert(api.includes("opening_book+=reset_adjustment"));assert(api.includes("siteStockCheck"));assert(api.includes("tankerUsage"));assert(legacy.includes("account=site_stock_account(db)"));
console.log('Common HSD stock guard and no-tanker UI payload checks passed');

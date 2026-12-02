"""Read-only TIOM fleet utilization; single source for screen and workbook."""
from collections import defaultdict, Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from sqlalchemy import select, or_
from app.models import Equipment, VehicleAlias, WbMovement, WbImportBatch, EquipmentAttendance
from app.site_models import (EquipmentSiteAssignment, SiteAssetMeter, TiomMisReport,
    TiomMisTripRow, TiomMisTripDetail, TiomMisReconciliation, TiomSourceDeployment, TiomWbCanonical)
from app.maintenance_models import MaintenanceBreakdown
from app.services.wb_mapping import norm_vehicle
from app.services.tiom_shift_schedule import times_for_day
from app.services.time_context import TZ, now_local

CATEGORIES=("Tripper","Loader","Excavator","Dozer")
SHIFTS=("A","B","C")
ZERO=Decimal(0)

def category(e):
    t=str(e.type or "").upper()
    g=str(e.group or "").upper()
    if "DOZER" in t or "DOZAR" in t:return "Dozer"
    if "EXCAV" in t:return "Excavator"
    if "LOADER" in t or "LOADING"==g:return "Loader"
    if "TANKER" in t or "TANKER" in g:return None
    if any(k in t for k in ("TIPPER","TRIPPER","DUMPER","DUMP TRUCK")) or (g=="TRANSPORT" and str(e.machine_id).upper().startswith(("DT","DTV","DTE"))):return "Tripper"
    return None

def aware(t):
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t

def bounds(day,shift):
    start,end=times_for_day(day,shift)
    a=datetime.combine(day,start,TZ)
    b=datetime.combine(day+timedelta(days=int(end<=start)),end,TZ)
    return a,b

def number(x):
    return round(float(x),2) if x is not None else None

def usage(m,limit):
    if not m:return None
    value=m.usage
    if value is None and m.opening_reading is not None and m.closing_reading is not None:
        value=m.closing_reading-m.opening_reading
    if value is None:return None
    v=Decimal(str(value))
    return v if v.is_finite() and ZERO<=v<=limit else None

def union_hours(intervals):
    merged=[]
    for a,b in sorted(intervals):
        if b<=a:continue
        if merged and a<=merged[-1][1]:
            merged[-1]=(merged[-1][0],max(merged[-1][1],b))
        else:merged.append((a,b))
    return sum((Decimal(str((b-a).total_seconds()))/Decimal(3600) for a,b in merged),ZERO)

def summarize(slots,kind):
    known=[s for s in slots if s["hours"] is not None]
    complete=bool(slots) and len(known)==len(slots)
    hrs=sum((s["hours"] for s in known),ZERO)
    scheduled=sum((s["scheduled"] for s in slots),ZERO)
    trips=sum(s["trips"] for s in slots)
    mt=sum((s["mt"] for s in slots),ZERO)
    coverage=bool(slots) and (kind=="Dozer" or all(s["wb_complete"] and s.get("attribution_complete",True) for s in slots))
    production_ok=kind!="Dozer" and coverage
    observed=bool(slots) and kind!="Dozer" and (coverage or trips>0)
    hour_status="Not recorded" if not known else ("Recorded" if complete else "Partial")
    bd=sum((s["bd"] for s in slots),ZERO)
    # No inferred zero hours, idle hours, or TPH on a partial HMR denominator.
    return {"trips":trips if observed else None,
        "tonnes":number(mt) if observed else None,
        "hours":number(hrs) if known else None,"knownHours":number(hrs) if known else None,
        "hourStatus":hour_status,"productionComplete":coverage,
        "scheduledHours":number(scheduled),"hmrKnown":len(known),"hmrExpected":len(slots),
        "tph":number(mt/hrs) if complete and production_ok and hrs>0 else None,
        "payload":number(mt/trips) if kind!="Dozer" and trips else None,
        "utilization":number(100*hrs/scheduled) if complete and scheduled>0 else None,
        "reportedBreakdownHours":number(bd) if slots else None,
        "workingShifts":sum(1 for s in slots if (s["hours"] is not None and s["hours"]>0) or s["trips"]>0 or s["working"]),
        "availableShifts":sum(1 for s in slots if s.get("available",False)),
        "idleShifts":sum(1 for s in slots if s.get("idle",False)),
        "breakdownShifts":sum(1 for s in slots if s.get("breakdown",False)),
        "activities":sorted({v for s in slots for v in s["activities"]}),
        "status":"No shift due" if not slots else ("HMR pending" if not complete else ("WB coverage pending" if kind!="Dozer" and not coverage else "Recorded"))}

def snapshot(db,start,end,shifts,search="",now=None):
    if end<start or (end-start).days>92:raise ValueError("Select up to 93 days.")
    now=now or now_local()
    if now.tzinfo is None:now=now.replace(tzinfo=TZ)
    shifts=tuple(s for s in SHIFTS if s in shifts)
    if not shifts:raise ValueError("No permitted shifts.")
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    windows={(d,s):bounds(d,s) for d in days for s in shifts}
    windows={k:v for k,v in windows.items() if v[0]<now}
    def scope(model):
        return select(model).where(model.operating_date>=start,model.operating_date<=end,model.shift.in_(shifts))
    # Use TIOM site assignment when present; legacy unassigned equipment is
    # included only with TIOM operational evidence in this period.
    equipment={e.machine_id:e for e in db.scalars(select(Equipment)) if category(e)}
    assignments=defaultdict(list)
    for a in db.scalars(select(EquipmentSiteAssignment).where(
            EquipmentSiteAssignment.active.is_(True),EquipmentSiteAssignment.effective_from<=end,
            or_(EquipmentSiteAssignment.effective_to.is_(None),EquipmentSiteAssignment.effective_to>=start))):
        assignments[a.machine_id].append(a)
    def assigned(mid,day):
        return any(a.site_id=="TIOM" and a.effective_from<=day and (a.effective_to is None or day<=a.effective_to) for a in assignments[mid])
    def elsewhere(mid,day):
        return any(a.site_id!="TIOM" and a.effective_from<=day and (a.effective_to is None or day<=a.effective_to) for a in assignments[mid])
    # Active legacy equipment without a site assignment must remain visible;
    # mark it unassigned rather than inventing a site master record.
    def legacy(mid,day):
        return equipment[mid].active and not assigned(mid,day) and not elsewhere(mid,day)
    meters={}
    evidence=set()
    for m in db.scalars(scope(SiteAssetMeter).where(SiteAssetMeter.site_id=="TIOM",SiteAssetMeter.meter_type=="HMR")):
        key=(m.asset_id,m.operating_date,m.shift)
        meters[key]=m;evidence.add(key)
    attendance={}
    for a in db.scalars(scope(EquipmentAttendance)):
        key=(a.machine_id,a.operating_date,a.shift)
        attendance[key]=a
        if a.machine_id in equipment and not elsewhere(a.machine_id,a.operating_date):evidence.add(key)
    reports=defaultdict(set)
    for rep in db.scalars(scope(TiomMisReport).where(TiomMisReport.status=="SUBMITTED")):
        key=(rep.vehicle_id,rep.operating_date,rep.shift);evidence.add(key)
        if rep.opening_hmr is not None and rep.closing_hmr is not None:
            reports[key].add((rep.opening_hmr,rep.closing_hmr))
    activities=defaultdict(set)
    deployments=defaultdict(list)
    for a in db.scalars(scope(TiomSourceDeployment).where(TiomSourceDeployment.active.is_(True))):
        key=(a.machine_id,a.operating_date,a.shift)
        activities[key].add(str(a.activity or "Deployment")+" · "+str(a.source_location_id or ""))
        evidence.add(key)
        deployments[(a.operating_date,a.shift,a.source_location_id)].append(a)
    batches=defaultdict(list)
    for b in db.scalars(scope(WbImportBatch).where(WbImportBatch.status=="CONFIRMED",WbImportBatch.confirmed_at.is_not(None))):
        batches[(b.operating_date,b.shift)].append(b)
    active={k:bs[0] for k,bs in batches.items() if len(bs)==1 and k in windows}
    alias=defaultdict(set)
    for e in equipment.values():
        if category(e)=="Tripper":
            for v in (e.machine_id,e.vehicle_no,e.door_no):
                if norm_vehicle(v):alias[norm_vehicle(v)].add(e.machine_id)
    for a in db.scalars(select(VehicleAlias).where(VehicleAlias.active.is_(True))):
        if a.machine_id in equipment and category(equipment[a.machine_id])=="Tripper":
            alias[norm_vehicle(a.alias)].add(a.machine_id)
    wb={}
    by_number=defaultdict(list)
    batch_ids=[b.batch_id for b in active.values()]
    if batch_ids:
        for w in db.scalars(select(WbMovement).where(WbMovement.batch_id.in_(batch_ids),WbMovement.row_status=="VALID")):
            by_number[str(w.movement_no or "").strip()].append(w)
    issues=Counter()
    production=defaultdict(lambda:{"trips":0,"mt":ZERO})
    def add(mid,w):
        key=(mid,w.operating_date,w.shift)
        production[key]["trips"]+=1;production[key]["mt"]+=Decimal(w.net_kg)/1000
        evidence.add(key)
    for n,rows in by_number.items():
        if not n or len(rows)!=1:
            issues["Duplicate or missing WB identity"]+=len(rows);continue
        w=rows[0]
        if (w.operating_date,w.shift) not in active or w.net_kg is None or w.net_kg<=0:
            issues["Invalid WB movement"]+=1;continue
        wb[w.movement_key]=w
        candidates=alias[norm_vehicle(w.vehicle_raw)]
        mid=w.vehicle_id if w.vehicle_id in equipment and category(equipment[w.vehicle_id])=="Tripper" else None
        if mid and candidates and mid not in candidates:mid=None
        if not mid and len(candidates)==1:mid=next(iter(candidates))
        if mid and not elsewhere(mid,w.operating_date):add(mid,w)
        else:issues["WB vehicle unmapped"]+=1
    # Loader/excavator quantities are actual WB tonnes attributed once via an
    # exact submitted, same-shift MIS link. No arbitrary source allocation.
    linked=defaultdict(list)
    for rec,row,rep,detail in db.execute(select(TiomMisReconciliation,TiomMisTripRow,TiomMisReport,TiomMisTripDetail)
        .join(TiomMisTripRow,TiomMisTripRow.row_id==TiomMisReconciliation.row_id)
        .join(TiomMisReport,TiomMisReport.report_id==TiomMisTripRow.report_id)
        .join(TiomMisTripDetail,TiomMisTripDetail.row_id==TiomMisTripRow.row_id)
        .where(TiomMisReport.operating_date>=start,TiomMisReport.operating_date<=end,
            TiomMisReport.shift.in_(shifts),TiomMisReport.status=="SUBMITTED",
            TiomMisReconciliation.wb_movement_key.is_not(None))):
        if rec.wb_movement_key in wb:linked[rec.wb_movement_key].append((rec,rep,detail))
    canon={}
    keys=list(wb)
    for i in range(0,len(keys),5000):
        for c in db.scalars(select(TiomWbCanonical).where(TiomWbCanonical.movement_key.in_(keys[i:i+5000]))):
            canon[c.movement_key]=c
    pending_slots=set()
    for key,w in wb.items():
        links=linked[key];mid=None
        if len(links)==1:
            rec,rep,detail=links[0];candidate=detail.machine_id
            if ((rep.operating_date,rep.shift)==(w.operating_date,w.shift)
                    and rec.match_status=="MATCHED" and candidate in equipment
                    and category(equipment[candidate]) in ("Loader","Excavator")
                    and not elsewhere(candidate,w.operating_date)
                    and (rep.vehicle_id==w.vehicle_id or rep.vehicle_id in alias[norm_vehicle(w.vehicle_raw)])):
                mid=candidate
        # Only use unambiguous whole-shift source deployment when no MIS link
        # exists; never overwrite a conflicting MIS link or infer from gross time.
        if mid is None and not links and key in canon:
            ds=deployments[(w.operating_date,w.shift,canon[key].source_location_id)]
            a,b=windows[(w.operating_date,w.shift)]
            possible={d.machine_id for d in ds if d.machine_id in equipment
                and category(equipment[d.machine_id]) in ("Loader","Excavator")
                and not elsewhere(d.machine_id,w.operating_date)
                and str(d.activity or "").upper() in ("LOADING","EXCAVATION")}
            whole={d.machine_id for d in ds if d.machine_id in possible
                and (d.from_at is None or aware(d.from_at)<=a)
                and (d.to_at is None or aware(d.to_at)>=b)}
            if len(possible)==1 and possible==whole:
                mid=next(iter(whole));issues["WB attributed by unique source deployment"]+=1
        if mid is None:
            issues["WB loading attribution pending"]+=1
            pending_slots.add((w.operating_date,w.shift))
        else:add(mid,w)
    # Clip and union overlapping reported mechanical intervals per shift.
    breakdown=defaultdict(list)
    if windows:
        low=min(v[0] for v in windows.values());high=min(now,max(v[1] for v in windows.values()))
        for b in db.scalars(select(MaintenanceBreakdown).where(MaintenanceBreakdown.site_id=="TIOM",
            MaintenanceBreakdown.reported_at<high,
            or_(MaintenanceBreakdown.released_at.is_(None),MaintenanceBreakdown.released_at>low))):
            a=aware(b.reported_at);z=aware(b.released_at) if b.released_at else now
            for (day,sh),(left,right) in windows.items():
                lo=max(a,left);hi=min(z,right,now)
                if hi>lo:
                    key=(b.asset_id,day,sh);breakdown[key].append((lo,hi));evidence.add(key)
    groups={kind:[] for kind in CATEGORIES}
    all_slots=defaultdict(lambda:defaultdict(list))
    query=str(search or "").strip().casefold()
    for mid,e in sorted(equipment.items()):
        kind=category(e)
        eligible=any(assigned(mid,d) or legacy(mid,d) for d in days) or any(key[0]==mid for key in evidence)
        if not eligible:continue
        label=str(e.door_no or mid)
        search_label=" ".join(str(v or "") for v in (mid,e.door_no,e.vehicle_no,e.type))
        if query and query not in search_label.casefold():continue
        per=defaultdict(list)
        for (d,sh),(a,b) in windows.items():
            key=(mid,d,sh)
            if elsewhere(mid,d) and not assigned(mid,d):continue
            if not assigned(mid,d) and not legacy(mid,d) and key not in evidence:continue
            if not e.active and key not in evidence:continue
            scheduled=Decimal(str((b-a).total_seconds()))/3600
            hours=usage(meters.get(key),scheduled)
            att=attendance.get(key)
            if hours is None and att and str(att.meter_type or "").upper()=="HMR":
                class Meter:pass
                mm=Meter();mm.usage=att.run_meter;mm.opening_reading=att.opening_meter;mm.closing_reading=att.closing_meter
                hours=usage(mm,scheduled)
            if hours is None and len(reports[key])==1:
                op,cl=next(iter(reports[key]));delta=Decimal(cl)-Decimal(op)
                if ZERO<=delta<=scheduled:hours=delta
            if len(reports[key])>1:issues["Conflicting MIS HMR readings"]+=1
            p=production[key]
            slot={"hours":hours,"scheduled":scheduled,"trips":p["trips"],"mt":p["mt"],
                  "bd":union_hours(breakdown[key]),"activities":activities[key],
                  "working":bool(att and att.status=="PRESENT" and att.condition=="WORKING"),
                  "available":bool(att and att.status=="PRESENT" and att.condition=="WORKING"),
                  "idle":bool(att and att.status=="PRESENT" and str(att.condition or "").upper() in ("IDLE","STANDBY")),
                  "breakdown":bool(breakdown[key] or (att and str(att.condition or "").upper() in ("BREAKDOWN","BD"))),
                  "attribution_complete":kind=="Tripper" or (d,sh) not in pending_slots,
                  "wb_complete":(d,sh) in active and b<=now}
            per[sh].append(slot);all_slots[kind][sh].append(slot)
        flat=[s for sh in shifts for s in per[sh]]
        if not flat and (not e.active or not any(assigned(mid,d) or legacy(mid,d) for d in days)):continue
        groups[kind].append({"machineId":mid,"label":label,"type":e.type,"searchLabel":search_label,
            "siteStatus":"TIOM" if any(assigned(mid,d) for d in days) else ("TIOM activity" if any(k[0]==mid for k in evidence) else "Site unassigned"),
            "shifts":{sh:summarize(per[sh],kind) for sh in shifts},"total":summarize(flat,kind)})
    summary={kind:{"fleet":len(groups[kind]),
        "shifts":{sh:summarize(all_slots[kind][sh],kind) for sh in shifts},
        "total":summarize([s for sh in shifts for s in all_slots[kind][sh]],kind)} for kind in CATEGORIES}
    return {"fromDate":str(start),"toDate":str(end),"shifts":list(shifts),"groups":groups,
        "summary":summary,"issues":dict(issues),"confirmedSlots":len(active),
        "expectedSlots":len(windows),"notes":[
        "Tripper trips/MT: valid confirmed WB only. Loader/excavator: actual WB MT from exact submitted MIS links or a unique whole-shift source deployment. Pending attribution is not zero production.",
        "Working hours: central HMR, explicit attendance HMR, then consistent submitted MIS HMR. Recorded partial hours are shown; TPH and utilization require complete evidence.",
        "Utilization = verified HMR hours / selected scheduled shift hours. Reported breakdown is recorded interval overlap; unrecorded downtime and idle time are not inferred.",
        "Fleet includes TIOM assignments, TIOM period evidence and active unassigned legacy assets, marked Site unassigned; other-site machines excluded. Available/idle/breakdown counts are recorded machine-shifts, not inferred."]}

METRICS={"Tripper":[("trips","Trips"),("tonnes","MT"),("hours","Hrs"),("tph","TPH"),("payload","Payload MT"),("utilization","Util %")],
         "Loader":[("trips","Trips"),("tonnes","MT"),("hours","Hrs"),("tph","TPH"),("utilization","Util %")],
         "Excavator":[("trips","Trips"),("tonnes","MT"),("hours","Hrs"),("tph","TPH"),("utilization","Util %")],
         "Dozer":[("hours","Hrs"),("reportedBreakdownHours","BD hrs"),("utilization","Util %")]}
def workbook(data,book=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
    from openpyxl.utils import get_column_letter
    if book is None:
        book=Workbook();ws=book.active;ws.title="Machine Utilization"
    else:ws=book.create_sheet("Machine Utilization")
    ws.sheet_view.showGridLines=False
    palette={"A":"2563EB","B":"15803D","C":"B45309","Total":"334155"}
    shades={"A":"EFF6FF","B":"F0FDF4","C":"FFFBEB","Total":"F1F5F9"}
    colors={"Tripper":"087F8C","Loader":"2563EB","Excavator":"7C3AED","Dozer":"B45309"}
    def safe(v):
        return "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
    def write(values,fill=None,bold=False,fg="172B4D"):
        ws.append([safe(v) for v in values])
        for c in ws[ws.max_row]:
            c.font=Font(name="Calibri",size=11,color=fg,bold=bold)
            c.alignment=Alignment(vertical="center",horizontal="right" if isinstance(c.value,(float,int)) else "left")
            if fill:c.fill=PatternFill("solid",fgColor=fill)
            if isinstance(c.value,float):c.number_format="#,##0.00"
        ws.row_dimensions[ws.max_row].height=19
    def band(title,color,width):
        write([title]+[None]*(width-1),color,True,"FFFFFF")
        ws.merge_cells(start_row=ws.max_row,start_column=1,end_row=ws.max_row,end_column=width)
        ws.row_dimensions[ws.max_row].height=25
    def status(row):
        if not row["hmrExpected"]:return "Not due"
        if row["hourStatus"]!="Recorded":return "HMR "+row["hourStatus"].lower()
        if not row["productionComplete"]:return "Production pending"
        return "Recorded"
    def mark(c,color="FFF1C2",fg="92400E"):
        c.fill=PatternFill("solid",fgColor=color);c.font=Font(name="Calibri",size=11,color=fg)
    band("TIOM  |  MACHINE UTILIZATION & PRODUCTIVITY","133548",12)
    band(data["fromDate"]+" to "+data["toDate"]+"  |  "+" / ".join(data["shifts"]),"087F8C",12)
    write(["Category","Fleet","Shift","Trips","MT","Recorded Hrs","TPH","Payload MT","Util %","Available*","Working*","Idle*","BD*"],"334155",True,"FFFFFF")
    for kind in CATEGORIES:
        summary=data["summary"][kind]
        for sh in data["shifts"]+["Total"]:
            m=summary["total"] if sh=="Total" else summary["shifts"][sh]
            write([kind,summary["fleet"],sh]+[m[k] for k in ("trips","tonnes","hours","tph","payload","utilization","availableShifts","workingShifts","idleShifts","breakdownShifts")],shades[sh],sh=="Total")
            if m["hourStatus"]!="Recorded":mark(ws.cell(ws.max_row,6))
            if not m["productionComplete"]:
                mark(ws.cell(ws.max_row,4));mark(ws.cell(ws.max_row,5))
    columns=data["shifts"]+["Total"]
    for kind in CATEGORIES:
        ws.append([])
        fields=METRICS[kind]
        width=1+len(fields)*len(columns)+2
        band(kind.upper()+"  |  MACHINE-WISE SHIFT PERFORMANCE",colors[kind],width)
        write(["Machine"]+[None]*(len(fields)*len(columns))+["Data status","Site / Activity"],"334155",True,"FFFFFF")
        hr=ws.max_row
        for i,sh in enumerate(columns):
            first=2+i*len(fields);last=first+len(fields)-1
            ws.merge_cells(start_row=hr,start_column=first,end_row=hr,end_column=last)
            cell=ws.cell(hr,first,sh+" SHIFT" if sh!="Total" else "TOTAL")
            cell.fill=PatternFill("solid",fgColor=palette[sh]);cell.font=Font(bold=True,color="FFFFFF")
            cell.alignment=Alignment(horizontal="center",vertical="center")
        write(["Machine"]+[label for sh in columns for _,label in fields]+["Status","Remarks"],"E2E8F0",True)
        rows=data["groups"][kind]+[{"label":"CATEGORY TOTAL","type":"","shifts":data["summary"][kind]["shifts"],"total":data["summary"][kind]["total"]}]
        for i,row in enumerate(rows):
            total=i==len(rows)-1
            values=[row["label"]]
            for sh in columns:
                m=row["total"] if sh=="Total" else row["shifts"][sh]
                values.extend(m[k] for k,_ in fields)
            m=row["total"]
            notes=[sh+": "+status(row["shifts"][sh]) for sh in data["shifts"] if status(row["shifts"][sh])!="Recorded"]
            values+=["; ".join(notes) or "Recorded", " · ".join([row.get("siteStatus",""),"; ".join(m["activities"]) if kind=="Dozer" else row.get("type","")]).strip(" ·")]
            write(values,"D9E8EE" if total else ("F8FAFC" if i%2 else "FFFFFF"),total)
            rr=ws.max_row
            for j,sh in enumerate(columns):
                m=row["total"] if sh=="Total" else row["shifts"][sh]
                for k,(key,_) in enumerate(fields):
                    c=ws.cell(rr,2+j*len(fields)+k)
                    if c.value is None or (key=="hours" and m["hourStatus"]!="Recorded") or (key in ("trips","tonnes","payload") and not m["productionComplete"]):
                        mark(c)
                    elif not total and sh=="Total":c.fill=PatternFill("solid",fgColor="EAF1F5")
            if notes:mark(ws.cell(rr,width-1))
    ws.append([]);band("DATA QUALITY  |  INTERPRETATION","334155",12)
    write(["Confirmed WB shifts",data["confirmedSlots"],"Started shifts",data["expectedSlots"]])
    for k,v in data["issues"].items():write([k,v],"FFF1C2")
    for note in data["notes"]+["* Fleet status counts are recorded machine-shifts. Blank metric means pending or not applicable; amber means incomplete evidence. Recorded partial HMR hours are not used to inflate TPH or utilization."]:
        write([note]);ws.merge_cells(start_row=ws.max_row,start_column=1,end_row=ws.max_row,end_column=12)
        ws.cell(ws.max_row,1).alignment=Alignment(wrap_text=True,vertical="center");ws.row_dimensions[ws.max_row].height=30
    ws.freeze_panes="B4"
    for i in range(1,ws.max_column+1):ws.column_dimensions[get_column_letter(i)].width=24 if i==1 else 14
    ws.column_dimensions[get_column_letter(ws.max_column-1)].width=36
    ws.column_dimensions[get_column_letter(ws.max_column)].width=30
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation="landscape";ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
    return book

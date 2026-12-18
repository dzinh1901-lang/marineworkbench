#!/usr/bin/env python3
"""Reconcile an M130 documentary inventory. Never grant physical or engineering release.

python3 inventory_join.py live_inventory_intake.json --evidence-root . --out results/live_join_receipt.json
Evidence files are local, relative to --evidence-root, and checked against SHA-256.
All output masses are subtotals for one declared case, never whole-vessel displacement.
"""
import frame_review
import argparse
import copy
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

CASE_KEYS = {
    'geared_pti_pto-port': ('geared_pti_pto', 'port'),
    'geared_pti_pto-starboard': ('geared_pti_pto', 'starboard'),
    'inline_pm-port': ('inline_pm', 'port'),
    'inline_pm-starboard': ('inline_pm', 'starboard'),
}
PHYSICAL = ('structural_floor_support', 'finished_floor', 'foundations_reactions',
            'installed_services', 'opening_obstruction_path')
PLACEHOLDERS = {'unknown','tbd','n/a','unselected','missing','none','placeholder'}

def text_ok(v):
    return isinstance(v,str) and bool(v.strip()) and v.strip().lower() not in PLACEHOLDERS

def number(v):
    if v is None:
        return None
    if isinstance(v,bool) or not isinstance(v,(str,int,float,Decimal)):
        raise ValueError('finite decimal required')
    try:
        x = Decimal(str(v))
    except InvalidOperation as e:
        raise ValueError('finite decimal required') from e
    if not x.is_finite():
        raise ValueError('finite decimal required')
    return x

def reconcile(doc, root):
    root = Path(root).resolve()
    errors, missing, verified = [], [], {}
    if not isinstance(doc,dict):
        return {'status':'REJECTED','errors':['document must be an object'], 'G0':'HOLD','physical_release':False}
    if (doc.get('schema') != 'M130-physical-inventory-join/1' or doc.get('project') != 'M130'
        or doc.get('scope') != 'DOCUMENTARY_REVIEW_ONLY' or doc.get('G0') != 'HOLD'
        or doc.get('physical_release') is not False):
        errors.append('Project/schema/review scope and explicit HOLD must be preserved')
    evidence = doc.get('evidence_files')
    if not isinstance(evidence,dict):
        evidence = {}; errors.append('evidence_files must be an object')
    for key, rec in evidence.items():
        if not text_ok(key) or not isinstance(rec,dict):
            errors.append('invalid evidence record'); continue
        if not all(text_ok(rec.get(k)) for k in ['path','revision','role']):
            errors.append(f'evidence {key}: path/revision/role required'); continue
        rel=Path(rec['path'])
        if rel.is_absolute() or '..' in rel.parts:
            errors.append(f'evidence {key}: relative contained path required'); continue
        path=(root/rel).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            errors.append(f'evidence {key}: missing or out-of-root file'); continue
        expected=rec.get('sha256')
        if not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):
            errors.append(f'evidence {key}: SHA-256 required'); continue
        actual=hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            errors.append(f'evidence {key}: SHA-256 mismatch'); continue
        verified[key]=copy.deepcopy(rec)

    def need_text(v,path):
        if v is None:
            missing.append(path); return False
        if not text_ok(v):
            errors.append(path+': non-placeholder text required'); return False
        return True

    def ev_ref(ref,path):
        if ref is None:
            missing.append(path); return False
        if not isinstance(ref,dict):
            errors.append(path+': reference object required'); return False
        ok=True
        for field in ['file_id','object_or_record','reviewer']:
            ok=need_text(ref.get(field),path+'.'+field) and ok
        fid=ref.get('file_id')
        if not text_ok(fid) or fid not in verified:
            errors.append(path+': evidence bytes not verified'); ok=False
        return ok

    def qty(v,path,nonnegative=False):
        if v is None:
            missing.append(path); return None
        try:
            x=number(v)
            if nonnegative and x<0: raise ValueError('nonnegative number required')
            return x
        except ValueError as e:
            errors.append(path+': '+str(e)); return None

    cases=doc.get('cases')
    if not isinstance(cases,list):
        cases=[]; errors.append('cases must be a list')
    seen=set(); outputs=[]; receiving_frames={}
    for row in cases:
        if not isinstance(row,dict):
            errors.append('case must be an object'); continue
        cid=row.get('case_id')
        if not isinstance(cid,str) or cid not in CASE_KEYS or cid in seen:
            errors.append('unknown or duplicated case'); continue
        seen.add(cid); start_e,start_m=len(errors),len(missing)
        if (row.get('topology'),row.get('side')) != CASE_KEYS[cid]:
            errors.append(cid+': topology/side mismatch')
        if row.get('physical_release') is not False:
            errors.append(cid+': explicit no-release flag required')
        for k in ['loading_case_id','support_condition_id','selected_package_revision']:
            need_text(row.get(k),cid+'.'+k)
        frame=row.get('frame')
        if frame is None:
            missing.append(cid+'.frame'); frame={}
        elif not isinstance(frame,dict):
            errors.append(cid+'.frame: object required'); frame={}
        for k in ['frame_id','axes','origin_and_vertical_datum']:
            need_text(frame.get(k),cid+'.frame.'+k)
        if frame.get('units') is None:
            missing.append(cid+'.frame.units')
        elif frame.get('units') != 'm':
            errors.append(cid+'.frame.units: metre frame required')
        ev_ref(frame.get('signed_frame_evidence'),cid+'.frame.signed_frame_evidence')
        ev_ref(frame.get('geometry_evidence'),cid+'.frame.geometry_evidence')
        extra = set(frame).difference(frame_review.FIELDS)
        if extra:
            errors.append(cid+'.frame: unrecognized fields require schema review')
        receiving_frames[cid] = frame_review.project(frame, verified, text_ok)
        physical=row.get('physical_interfaces')
        if not isinstance(physical,dict):
            errors.append(cid+'.physical_interfaces: object required'); physical={}
        for k in PHYSICAL:
            ev_ref(physical.get(k),cid+'.physical_interfaces.'+k)
        schedule=row.get('account_schedule')
        if schedule is None:
            missing.append(cid+'.account_schedule'); schedule={}
        elif not isinstance(schedule,dict):
            errors.append(cid+'.account_schedule: object required'); schedule={}
        ev_ref(schedule.get('evidence'),cid+'.account_schedule.evidence')
        accounts=schedule.get('account_ids')
        if accounts is None:
            missing.append(cid+'.account_schedule.account_ids'); accounts=[]
        elif (not isinstance(accounts,list) or not accounts or not all(text_ok(x) for x in accounts)
              or len(accounts)!=len(set(accounts))):
            errors.append(cid+'.account_schedule.account_ids: unique explicit IDs required'); accounts=[]
        inventory=row.get('component_inventory')
        if inventory is None:
            missing.append(cid+'.component_inventory'); inventory=[]
        elif (not isinstance(inventory,list) or not inventory or not all(text_ok(x) for x in inventory)
              or len(inventory)!=len(set(inventory))):
            errors.append(cid+'.component_inventory: nonempty unique physical component IDs required'); inventory=[]
        ev_ref(row.get('component_inventory_evidence'),cid+'.component_inventory_evidence')
        mass_rows=row.get('mass_items'); tank_rows=row.get('tank_contents')
        if not isinstance(mass_rows,list):
            errors.append(cid+'.mass_items: list required'); mass_rows=[]
        if not isinstance(tank_rows,list):
            errors.append(cid+'.tank_contents: list required'); tank_rows=[]
        if not mass_rows and not tank_rows:
            missing.append(cid+'.physical_mass_rows')
        ids=set(); tank_ids=set(); covered={}; components=[]
        for kind,rows in [('mass_item',mass_rows),('tank_content',tank_rows)]:
            for idx,item in enumerate(rows):
                path=f'{cid}.{kind}[{idx}]'
                if not isinstance(item,dict):
                    errors.append(path+': object required'); continue
                iid=item.get('item_id')
                if not need_text(iid,path+'.item_id'): continue
                if iid in ids:errors.append(path+': duplicate physical item_id')
                ids.add(iid)
                if item.get('basis')!='SOURCE_DOCUMENTED_ITEM':
                    errors.append(path+': allowance/token/framework rows cannot enter physical subtotal')
                if item.get('frame_id')!=frame.get('frame_id') or item.get('loading_case_id')!=row.get('loading_case_id'):
                    errors.append(path+': frame/loading case mismatch')
                if not text_ok(item.get('account_id')) or item.get('account_id') not in accounts:
                    errors.append(path+': unresolved account')
                ev_ref(item.get('evidence'),path+'.evidence')
                scope=item.get('component_ids')
                if not isinstance(scope,list) or not scope or not all(text_ok(x) for x in scope):
                    errors.append(path+': explicit component boundary required'); scope=[]
                for comp in scope:
                    if comp not in inventory: errors.append(path+': component outside declared inventory: '+comp)
                    if comp in covered:errors.append(path+': component counted twice: '+comp)
                    covered[comp]=iid
                xyz=item.get('centre_m')
                if not isinstance(xyz,list) or len(xyz)!=3:
                    errors.append(path+'.centre_m: signed X,Y,Z required'); xyz=[None]*3
                coords=[qty(v,path+'.centre_m.'+axis) for v,axis in zip(xyz,'XYZ')]
                if kind=='tank_content':
                    tank_id=item.get('tank_id')
                    if need_text(tank_id,path+'.tank_id'):
                        if tank_id in tank_ids: errors.append(path+': duplicate tank_id in loading case')
                        tank_ids.add(tank_id)
                    vol=qty(item.get('filled_volume_m3'),path+'.filled_volume_m3',True)
                    cap=qty(item.get('usable_volume_m3'),path+'.usable_volume_m3',True)
                    density=qty(item.get('density_t_m3'),path+'.density_t_m3',True)
                    ev_ref(item.get('tank_state_evidence'),path+'.tank_state_evidence')
                    if vol is not None and cap is not None and vol>cap:errors.append(path+': contents exceed usable volume')
                    if density is not None and density<=0:errors.append(path+': positive density required')
                    mass=vol*density if vol is not None and density is not None else None
                else:
                    count=qty(item.get('quantity'),path+'.quantity',True)
                    unit=qty(item.get('unit_mass_t'),path+'.unit_mass_t',True)
                    if count is not None and (count<=0 or count!=count.to_integral_value()):errors.append(path+': positive integral quantity required')
                    mass=count*unit if count is not None and unit is not None else None
                    if count is not None and count>1 and len(scope)<int(count):
                        errors.append(path+': each counted physical item requires a component identity')
                if mass is not None and all(v is not None for v in coords):
                    components.append((mass,coords))
        uncovered=sorted(set(inventory)-set(covered))
        if uncovered:missing.append(cid+'.unallocated_components: '+','.join(uncovered))
        # Explicit allowances remain visible but never mix with physical item accounting.
        allowances=row.get('allowances')
        if not isinstance(allowances,list):errors.append(cid+'.allowances: list required'); allowances=[]
        ready=(len(errors)==start_e and len(missing)==start_m)
        total=sum((m for m,p in components),Decimal(0)) if ready else None
        moments=[sum((m*p[a] for m,p in components),Decimal(0)) for a in range(3)] if ready else None
        centre=[m/total for m in moments] if ready and total>0 else None
        outputs.append({'case_id':cid,'status':'READY_FOR_INDEPENDENT_DOCUMENT_REVIEW' if ready else 'INCOMPLETE_OR_REJECTED',
                        'declared_components':len(inventory),'assigned_components':len(covered),'unallocated_components':uncovered,
                        'physical_inventory_subtotal_t':total,'signed_moments_tm':moments,'subtotal_centre_m':centre,
                        'allowance_rows_excluded':len(allowances),'physical_release':False,
                        'errors':errors[start_e:],'missing':missing[start_m:]})
    if seen != set(CASE_KEYS):errors.append('four independent topology/side cases required')
    conflicts = frame_review.conflicts(receiving_frames)
    for conflict in conflicts:
        errors.append('receiving frame conflict at '+conflict['field']+' across '+
                      ' versus '.join(', '.join(group) for group in conflict['case_groups']))
    # A global source or scope failure invalidates all packet subtotals.
    if errors:
        for out in outputs:
            out['physical_inventory_subtotal_t']=None
            out['signed_moments_tm']=None
            out['subtotal_centre_m']=None
            if out['status']=='READY_FOR_INDEPENDENT_DOCUMENT_REVIEW':out['status']='REJECTED_BY_PACKET_ERROR'
    return {**({'frame_conflicts': conflicts} if conflicts else {}),
            'status':'REJECTED' if errors else 'INCOMPLETE' if missing else 'READY_FOR_INDEPENDENT_DOCUMENT_REVIEW',
            'errors':errors,'missing':missing,'verified_evidence_files':list(verified),'cases':outputs,
            'G0':'HOLD','physical_release':False,'fit_verified':False,'whole_vessel_mass_t':None,
            'note':'Hash and accounting checks cannot certify evidence meaning, installed geometry, signed authority, mass acceptance, fit or engineering release.'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('intake',type=Path)
    p.add_argument('--evidence-root',type=Path,default=Path('.'))
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    result=reconcile(json.loads(a.intake.read_text()),a.evidence_root)
    encoded=json.dumps(result,indent=2,default=str)+'\n'
    if a.out:a.out.write_text(encoded)
    else:print(encoded,end='')

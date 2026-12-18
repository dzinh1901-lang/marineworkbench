"""Blank, explicitly synthetic demonstration. No customer data or approvals."""
from inventory_join import CASE_KEYS, PHYSICAL

def blank():
    doc = dict(schema='M130-physical-inventory-join/1', project='M130',
               scope='DOCUMENTARY_REVIEW_ONLY', G0='HOLD', physical_release=False,
               evidence_files={}, source_pins={'fixture':'SYNTHETIC'}, cases=[])
    paths = {
        'W':['loading_case_id','account_schedule','account_schedule.evidence',
             'account_schedule.account_ids','physical_mass_rows'],
        'G':['frame','frame.frame_id','frame.axes','frame.origin_and_vertical_datum',
             'frame.units','frame.signed_frame_evidence','frame.geometry_evidence'],
        'S':['support_condition_id','physical_interfaces.structural_floor_support',
             'physical_interfaces.foundations_reactions','physical_interfaces.opening_obstruction_path'],
        'M':['selected_package_revision','component_inventory','component_inventory_evidence'],
        'O':['physical_interfaces.finished_floor','physical_interfaces.installed_services']
    }
    rows=[]
    for cid,(topology,side) in CASE_KEYS.items():
        doc['cases'].append(dict(case_id=cid,topology=topology,side=side,frame=None,
            loading_case_id=None,support_condition_id=None,selected_package_revision=None,
            account_schedule=None,component_inventory=None,component_inventory_evidence=None,
            physical_interfaces=dict.fromkeys(PHYSICAL),mass_items=[],tank_contents=[],
            allowances=[],status='SYNTHETIC',physical_release=False))
        for owner,fields in paths.items():
            for field in fields:
                rows.append(dict(packet=owner,case=cid,path=cid+'.'+field,
                    kind='aggregate' if field=='physical_mass_rows' else 'field',
                    proposed_lead='Synthetic',unit_or_record_type='Fixture',blocks='Review'))
    return doc,rows

def render(report):
    from html import escape
    body=['<!doctype html><html lang="en"><meta charset="utf-8"><title>MarineWorkbench • synthetic</title>',
          '<meta name="viewport" content="width=device-width,initial-scale=1">',
          '<style>body{font:16px/1.6 system-ui;color:#13394c;max-width:850px;margin:4% auto;padding:1em;overflow-wrap:anywhere}h2{color:#075d61}summary{cursor:pointer}</style>',
          '<h1>MarineWorkbench · Synthetic review</h1><p>HOLD · No engineering or execution authority.</p>']
    body.append('<h2>'+escape(report['status'])+'</h2>')
    body.append('<p>Inventory · '+escape(report['inventory_status'])+'</p>')
    from coverage_review import table
    body.append(table(report['coverage']))
    for conflict in report['frame_conflicts']:
        groups=' versus '.join(', '.join(cases) for cases in conflict['case_groups'])
        body.append('<p>Conflicting '+escape(conflict['field'])+' — '+escape(groups)+'</p>')
    for item in report['cases']:
        body.append('<details><summary>'+escape(item['case'])+' · '+str(item['missing'])+' gaps</summary>')
        for x in item['fields']:
            body.append('<p>'+escape(x['path'])+' — '+escape(x['state'])+' · '+escape(x['alignment'])+'</p>')
        body.append('</details>')
    for lane in report['returns']['runners']:
        body.append('<p>'+escape(lane['lane'])+' · '+escape(lane['record']['status'])+' · '+escape(lane['record'].get('scope','NO_USABLE_RECORD'))+' · qualification held</p>')
    return ''.join(body).encode()

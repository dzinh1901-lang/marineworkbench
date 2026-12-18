"""Independent documentary cross-checks. No credential, job or signature authority."""
from intake import HOLD, local, readjson, require, sha, streamhash
from review_records import source_set, runner, text_ok
from history import audit, verified_bundle
from frozen import REQUEST
from observations import read_record


def pinned(path, digest):
    require(path.is_file() and not path.is_symlink(), 'Expected regular evidence')
    raw = path.read_bytes()
    require(sha(raw)==digest, 'Evidence pin mismatch')
    return readjson(raw)


def check_delivery(folder, plan, digest):
    spec = pinned(plan,digest)
    require(spec['schema']=='mwb-delivery-comparison/1', 'Unknown comparison profile')

    def artifact(key):
        row = spec[key]
        return local(folder,row['path']),row['sha256']

    index = source_set(folder,*artifact('index'))
    core = spec['core']
    require(index['controlling_ref']==core['ref'], 'Index points to a different controlling ref')
    history = audit(*artifact('core'),core['ref'],local(folder,spec['request_path']),
                    REQUEST,local(folder,spec['snapshot_path']))
    require(history['tip']==core['tip'], 'Controlling tip drift')
    successor = spec['successor']
    # Compare actual supporting bytes too, so a renamed file cannot fill two roles.
    roles = [digest, spec['index']['sha256'], core['sha256'], successor['sha256'],
             spec['delivered_bytes']['sha256']]
    roles.extend(r['sha256'] for r in index['files'].values())
    for key in ('request_path', 'snapshot_path'):
        with local(folder,spec[key]).open('rb') as f:
            roles.append(streamhash(f))
    require(len(set(roles))==len(roles), 'Repeated source evidence requires manual review')
    with verified_bundle(*artifact('successor'),successor['ref']) as (git, tip):
        require(tip==index['successor'], 'Successor tip differs from index')
        tree = git('rev-parse',tip+'^{tree}').decode().strip()
    delivered, expected = artifact('delivered_bytes')
    with delivered.open('rb') as f:
        require(delivered.stat().st_size and streamhash(f)==expected,'Delivered bytes mismatch')
    return dict(HOLD, status='REJECTED' if history['status']=='REJECTED' else 'DELIVERY_REVIEW_REQUIRED',
                historical_discrepancy='UNVERIFIED',history_authenticated=False,
                signatory_authenticated=False,plan_sha256=digest,core=history,index=index,
                successor=dict(ref=successor['ref'],tip=tip,tree=tree,bundle_sha256=successor['sha256'],
                               delivered_sha256=expected,build_correspondence='UNVERIFIED'))


def check_job(folder,lane,assignment,digest):
    """Check a structured observation against an independently retained assignment."""
    require(lane in ('CI','OCI'),'Unsupported lane')
    info=pinned(assignment,digest)
    keys={'job','runner','operator','reviewer','authorization_ref'}
    expected=keys | ({'regression_identity'} if lane=='CI' else {'image','engine','requested'})
    require(set(info)==expected and all(text_ok(info[k]) for k in keys),'Assignment fields differ')
    receipt=runner(folder,lane)
    require(receipt.get('scope')=='OBSERVATIONS_CONSISTENT','Structured observations required')
    record=pinned(local(folder,lane+'.json'),receipt['record_sha256'])
    require(all(info[k]==record[k] for k in expected),'Assignment differs from record')
    trace=read_record(folder,record['log'])
    require(trace['assignment_sha256']==digest,'Trace assignment mismatch')
    if lane=='OCI':
        require(all(type(v) is int and v>0 for v in info['requested'].values()) and
                set(info['requested'])=={'cpu_quota_us','cpu_period_us','memory_bytes'},
                'Expected exact resource assignment')
        limits=read_record(folder,record['enforcement_log'])
        require(limits['assignment_sha256']==digest,'Enforcement assignment mismatch')
    else:
        require([e['bytes'] for e in trace['events'][4:8]]==[32,32,35,35],
                'Unexpected capture protocol')
    return dict(HOLD,status='ASSIGNMENT_REVIEW_REQUIRED',qualified=False,lane=lane,
                assignment_sha256=digest,record=receipt,job_authenticated=False)

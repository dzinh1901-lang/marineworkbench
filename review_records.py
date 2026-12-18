"""Optional, offline, declared observations for review. Never run a job or grant access."""
from datetime import datetime, timedelta
from intake import HOLD, local, readjson, require, sha, text_ok, streamhash

IMAGE = 'sha256:dc781ae4adfbcd758f81bcee4d43c37aefdcd46c9502825120d20745982e0c8e'
PYTHON = 'fa67443527ed9647f760d807e2a38f26340757123e643c4639cf273ed15d5ea7'
COMMAND = ['docker-entrypoint.sh','node','scripts/container-start.mjs']
OPS = ['bind','listen','connect','accept','send','receive','ack','receive-ack']
FREEZE = '88fa82333897880e9805bf9f4f7783391ce4c38c'


def evidence(folder, item):
    require(isinstance(item, dict), 'Expected file record')
    path = local(folder, item['path'])
    require(path.stat().st_size > 0, 'Empty evidence')
    with path.open('rb') as f:
        digest = streamhash(f)
    require(digest == item['sha256'], 'Evidence digest mismatch')
    return digest


def identity_maps(rows):
    """Input triples are container start, parent start and length."""
    require(type(rows) is list and rows, 'Expected ID maps')
    for row in rows:
        require(type(row) is list and len(row)==3 and
                all(type(i) is int and i>=0 for i in row) and row[2]>0 and
                max(row[:2])+row[2]<=2**32-1, 'Invalid ID range')
    for col in (0,1):
        spans = sorted((r[col], r[col]+r[2]) for r in rows)
        require(all(a[1]<=b[0] for a,b in zip(spans, spans[1:])), 'Overlapping ID ranges')
    require(all(any(start<=i<start+n for start,_,n in rows) for i in [0,10001]),
            'Both setup and application IDs required')


def digest_text(s):
    return isinstance(s,str) and len(s)==64 and all(c in '0123456789abcdef' for c in s)


def runner(folder, lane, form=None):
    from observations import check_observations, compare_form, require_no_failure
    name=lane+'.json'
    if not (folder/name).exists() and not (folder/name).is_symlink():
        issues=compare_form(lane,form,None)
        if (folder/(lane+'.trace')).exists():
            issues.append('orphan_trace')
        return {'status':'REJECTED' if issues else 'NO_RECORD','qualified':False,'issues':issues}
    raw=local(folder,name).read_bytes()
    doc=readjson(raw)
    require_no_failure(doc)
    require(doc['schema'] in ('mwb-runner-evidence/1','mwb-runner-evidence/2') and doc['lane']==lane, 'Wrong lane or schema')
    require(all(text_ok(doc[k]) for k in ('job','runner','operator','reviewer','authorization_ref','utc')),
            'Missing job or reviewer context')
    require(datetime.fromisoformat(doc['utc']).utcoffset()==timedelta(0),
            'Expected an explicit UTC timestamp')
    require(doc['decision']=='PASS' and doc['exit_code']==0 and type(doc['exit_code']) is int,
            'Failure or incomplete decision')
    issues=compare_form(lane,form,doc)
    if issues:
        return dict(status='REJECTED',qualified=False,issues=issues,record_sha256=sha(raw))
    logs=evidence(folder,doc['log'])
    if lane=='CI':
        require(doc['python_sha256']==PYTHON, 'Interpreter drift')
        require(text_ok(doc['identity']) and doc['identity']==doc['regression_identity'],
                'Wrong regression identity')
        require(doc['family']=='AF_UNIX' and doc['type']=='SOCK_STREAM' and
                doc['operations']==OPS and doc['cleanup'] is True, 'Stream round trip missing')
        for a,b in [('sent','received'),('ack_sent','ack_received')]:
            require(doc[a]!=sha(b'') and digest_text(doc[a]) and doc[a]==doc[b], 'Payload or acknowledgement mismatch')
    else:
        require(lane=='OCI' and doc['image']==IMAGE and doc['argv']==COMMAND and
                text_ok(doc['engine']) and text_ok(doc['engine_version']), 'Image, engine or command drift')
        for kind in ('uid','gid'):
            identity_maps(doc[kind+'_map'])
            require(type(doc[kind]) is int and doc[kind]==10001, 'Wrong process identity')
        require(doc['ready'] is True and doc['shutdown'] is True and text_ok(doc['cgroup_path']),
                'Launch or shutdown evidence missing')
        for key in ['cpu_quota_us','cpu_period_us','memory_bytes']:
            requested=doc['requested'][key]
            observed=doc['effective'][key]
            require(type(requested) is int and type(observed) is int and requested>0 and
                    requested==observed, 'Resource limit mismatch '+key)
        require(doc['limits_observed'] is True,'Missing enforcement observations')
        evidence(folder,doc['enforcement_log'])
    scope = (check_observations(folder,doc) if doc['schema']=='mwb-runner-evidence/2'
             else 'DECLARATION_ONLY')
    return dict(status='REVIEW_REQUIRED',qualified=False,record_sha256=sha(raw),
                log_sha256=logs,scope=scope, enforcement_sha256=doc['enforcement_log']['sha256']
                if lane=='OCI' else None)


def source_set(folder,index,expected):
    """Reconcile an independently pinned index. No invented external handoff schema."""
    raw=index.read_bytes()
    require(sha(raw)==expected,'Index digest mismatch')
    d=readjson(raw)
    require(d['schema']=='mwb-source-index/1' and d['freeze']==FREEZE,'Wrong source target')
    require(all(text_ok(d[k]) for k in ('issuer','issued','signatory','controlling_ref')),
            'Missing issuer, ref or signatory')
    require(d['controlling_ref'].startswith(('refs/heads/','refs/tags/')), 'Full ref required')
    candidate=d['successor']
    require(isinstance(candidate,str) and candidate.startswith('ab477a7') and len(candidate)==40
            and all(v in '0123456789abcdef' for v in candidate), 'Unresolved successor')
    from intake import custody_record
    roles={'workshop','handoff','revision_manifest','signoff'}
    require(set(d['files'])==roles,'Missing or unexpected artifact')
    result={}
    for role in sorted(roles):
        row=d['files'][role]
        result[role]=custody_record(local(folder,row['path']),role,row['sha256'])
    require(len({r['sha256'] for r in result.values()})==4,'Repeated artifact requires review')
    return dict(HOLD,controlling_ref=d['controlling_ref'],successor=candidate,status='INDEX_MATCH_ONLY',index_sha256=expected,files=result,
                history_authenticated=False,signatory_authenticated=False,
                historical_discrepancy='UNVERIFIED')

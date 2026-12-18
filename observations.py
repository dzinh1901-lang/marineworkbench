"""Compare submitted runner declarations with structured observations, offline."""
from intake import local, readjson, require, sha
from review_records import OPS


def require_no_failure(item):
    """Reject contradictory outcomes even when the enclosing record says PASS."""
    require(isinstance(item, dict), 'Expected observation object')
    require(item.get('error') in (None, ''), 'Failure reported in evidence')
    for key in ('errno', 'exit_code'):
        if key in item:
            require(type(item[key]) is int and item[key] == 0, 'Invalid or failed '+key)
    require(item.get('decision', 'PASS') == 'PASS', 'Conflicting evidence decision')


def read_record(folder, item):
    raw = local(folder,item['path']).read_bytes()
    require(sha(raw)==item['sha256'], 'Observation bytes changed')
    return readjson(raw)


def check_observations(folder, doc):
    trace = read_record(folder,doc['log'])
    require_no_failure(trace)
    require(trace['schema']=='mwb-observations/1' and
            all(trace[k]==doc[k] for k in ('lane','runner','job','utc','authorization_ref')),
            'Observation belongs to another job')
    if doc['lane']=='CI':
        require(trace['identity']==doc['regression_identity'] and
                trace['python_sha256']==doc['python_sha256'], 'Process drift')
        events = trace['events']
        require([e['op'] for e in events]==OPS+['cleanup'], 'Incomplete operation trace')
        require(trace['family']=='AF_UNIX' and trace['type']=='SOCK_STREAM' and
                isinstance(trace['path'],str) and trace['path'].startswith('/') and
                trace['path'] not in ('/','') and trace['removed'] is True, 'Wrong endpoint')
        for event in events:
            require_no_failure(event)
            require('errno' in event, 'Stream outcome missing')
        for event,key in zip(events[4:8], ('sent','received','ack_sent','ack_received')):
            require(type(event['bytes']) is int and event['bytes']>0 and
                    event['sha256']==doc[key] and event['sha256']!=sha(b''), 'Invalid transfer')
        require(events[4]['bytes']==events[5]['bytes'] and events[6]['bytes']==events[7]['bytes'],
                'Truncated exchange')
    else:
        require(all(trace[k]==doc[k] for k in ('engine','engine_version','image','argv','cgroup_path')),
                'Container launch drift')
        require(trace['ready'] is True and type(trace['exit_code']) is int and
                trace['exit_code']==0, 'Incomplete launch')
        for key in ('uid','gid'):
            rows = [[int(n) for n in line.split()] for line in trace[key+'_map'].splitlines()]
            require(rows==doc[key+'_map'], 'Kernel mapping drift')
            for role, expected in [('setup',0),('app',10001)]:
                actual = trace[role][key]
                require(type(actual) is int and actual==expected, 'Process identity drift')
                mapped = next(host+actual-start for start,host,count in rows
                              if start<=actual<start+count)
                parent = trace[role]['parent_'+key]
                require(type(parent) is int and parent==mapped, 'Parent identity drift')
        limits = read_record(folder,doc['enforcement_log'])
        require_no_failure(limits)
        require(limits['schema']=='mwb-cgroup-v2/1' and
                all(limits[k]==doc[k] for k in ('job','runner','cgroup_path','utc')) and
                limits['container_id']==trace['container_id'] and
                isinstance(trace['container_id'],str) and trace['container_id'].strip(),
                'Unrelated cgroup observation')
        path = doc['cgroup_path']
        require(path.startswith('/') and all(n not in ('','.','..') for n in path[1:].split('/'))
                and limits['membership'].strip()=='0::'+path, 'Wrong cgroup membership')
        effective = doc['effective']
        require([int(x) for x in limits['cpu.max'].split()]==
                [effective['cpu_quota_us'],effective['cpu_period_us']] and
                int(limits['memory.max'].strip())==effective['memory_bytes'], 'Kernel limit drift')
        for counter in ('nr_throttled','memory_events_max'):
            before, after = limits['before'][counter], limits['after'][counter]
            require(type(before) is int and type(after) is int and 0<=before<after,
                    'No observed enforcement for '+counter)
    return 'OBSERVATIONS_CONSISTENT'


def compare_form(lane, form, doc):
    """Return only discrepancy labels. Never export entered field values."""
    if not form:
        return []
    fields = {0:'operator',1:'runner',7:'decision',8:'reviewer'}
    if lane=='CI':
        fields[4]='sent'
    else:
        fields[4]='cgroup_path'
    issues=[]
    for index,key in fields.items():
        value = next(v for k,v in form.items() if k.startswith(f'{lane}_{index}_'))
        if value and ((index==7 and value.upper()!='PASS') or
                      (doc and value!=doc[key])):
            issues.append(key)
    return issues

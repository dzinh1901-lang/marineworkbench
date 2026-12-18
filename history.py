"""Offline evidence from a complete Git bundle. No checkout, fetch or ref update."""
import csv
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
from intake import HOLD, require, sha, streamhash
from review_records import FREEZE


def audit(bundle, digest, ref, requests, request_digest):
    return compare(bundle, digest, ref, requests, request_digest, FREEZE)


def compare(bundle, digest, ref, requests, request_digest, checkpoint):
    raw = requests.read_bytes()
    require(sha(raw) == request_digest, 'Object request digest mismatch')
    rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter='\t'))
    require(re.fullmatch('[0-9a-f]{40}',checkpoint) and
            any(r['Commit']==checkpoint for r in rows), 'Checkpoint missing')
    require(ref.startswith(('refs/heads/','refs/tags/')), 'Full controlling ref required')
    require(bundle.is_file() and not bundle.is_symlink(), 'Expected regular bundle')
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp)/'incoming.bundle'
        with bundle.open('rb') as src, local.open('xb') as dst:
            while block := src.read(1048576):
                dst.write(block)
        with local.open('rb') as f:
            require(streamhash(f)==digest, 'Bundle digest mismatch')

        def git(*args):
            env = dict(PATH=os.environ['PATH'], HOME=tmp, GIT_CONFIG_NOSYSTEM='1',
                       GIT_NO_REPLACE_OBJECTS='1', GIT_ALLOW_PROTOCOL='', LC_ALL='C')
            result = subprocess.run(['git',*args],cwd=tmp,env=env,timeout=120,
                                    stdin=subprocess.DEVNULL,capture_output=True)
            require(result.returncode==0, 'Git verification failed at '+args[0])
            return result.stdout

        git('init','--bare','--template=','--object-format=sha1','.')
        git('check-ref-format',ref)
        git('bundle','verify',str(local))
        heads = git('bundle','unbundle',str(local)).splitlines()
        ids = [h.split()[0].decode() for h in heads if h.split()[1]==ref.encode()]
        require(len(ids)==1 and re.fullmatch('[0-9a-f]{40}',ids[0]), 'Missing or ambiguous ref')
        tip = git('rev-parse','--verify',ids[0]+'^{commit}').decode().strip()
        git('fsck','--strict','--full','--no-reflogs',tip)
        records = []
        checked = set()
        for row in rows:
            rev, name = row['Commit'], row['Path']
            require(re.fullmatch('[0-9a-f]{40}',rev), 'Expected full commit ID')
            if rev not in checked:
                require(git('cat-file','-t',rev)==b'commit\n','Expected commit')
                git('merge-base','--is-ancestor',rev,tip)
                checked.add(rev)
            if rev==checkpoint and name=='<complete commit, tree and reachable source objects>':
                continue
            require(name and not name.startswith('/') and ':' not in name and
                    all(p not in ('','.','..') for p in name.split('/')), 'Invalid requested path')
            actual = sha(git('cat-file','blob',rev+':'+name))
            def match(key):
                expected = row[key]
                require(not expected or re.fullmatch('[0-9a-f]{64}',expected),'Invalid file hash')
                return actual==expected if expected else None
            records.append(dict(commit=rev,path=name,sha256=actual,
                                held_match=match('Held file SHA256 when available'),
                                candidate_match=match('Candidate file SHA256')))
        return dict(HOLD,status='HISTORY_REVIEW_REQUIRED',history_authenticated=False,
                    bundle_sha256=digest,request_sha256=request_digest,controlling_ref=ref,
                    tip=tip,checkpoint=checkpoint,reachable=sorted(checked),files=records,
                    historical_discrepancy='UNVERIFIED')

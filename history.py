"""Offline evidence from a complete Git bundle. No checkout, fetch or ref update."""
from contextlib import contextmanager
import csv
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
from intake import HOLD, require, sha, streamhash
from review_records import FREEZE
from frozen import REQUEST, snapshot, compare_tree


def audit(bundle, digest, ref, requests, request_digest, archive=None):
    require(request_digest==REQUEST, 'Expected the complete frozen request')
    require(archive is not None, 'Missing source export')
    receipt, blobs = snapshot(archive)
    result = compare(bundle, digest, ref, requests, request_digest, FREEZE, blobs)
    result['snapshot'] = receipt
    return result


def compare(bundle, digest, ref, requests, request_digest, checkpoint, expected=None):
    raw = requests.read_bytes()
    require(sha(raw) == request_digest, 'Object request digest mismatch')
    rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter='\t'))
    require(re.fullmatch('[0-9a-f]{40}',checkpoint) and
            any(r['Commit']==checkpoint for r in rows), 'Checkpoint missing')
    with verified_bundle(bundle, digest, ref) as (git, tip):
        git('merge-base','--is-ancestor',checkpoint,tip)
        tree = None
        if expected is not None:
            tree = compare_tree(git('ls-tree','-r','-z','--full-tree',checkpoint),expected)
        records = []
        checked = set()
        for row in rows:
            rev, name = row['Commit'], row['Path']
            require(re.fullmatch('[0-9a-f]{40}',rev), 'Expected full commit ID')
            if rev not in checked:
                require(git('cat-file','-t',rev)==b'commit\n','Expected commit')
                git('merge-base','--is-ancestor',rev,checkpoint)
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
        mismatches = [i for i, record in enumerate(records,1) if record['held_match'] is False]
        inconsistent = bool(mismatches or (tree is not None and not tree['subset_match']))
        return dict(HOLD,status='REJECTED' if inconsistent else 'HISTORY_REVIEW_REQUIRED',
                    history_authenticated=False, export_comparison=tree, held_mismatch_rows=mismatches,
                    bundle_sha256=digest,request_sha256=request_digest,controlling_ref=ref,
                    tip=tip,checkpoint=checkpoint,reachable=sorted(checked),files=records,
                    historical_discrepancy='UNVERIFIED')



@contextmanager
def verified_bundle(bundle, digest, ref):
    """Read an independently pinned, self-contained bundle without a checkout."""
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
        yield git, tip

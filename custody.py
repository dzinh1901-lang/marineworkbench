"""Offline comparison only. No checkout, network, execution of supplied code or release decision."""
import argparse, hashlib, json, os, re, subprocess as sp, sys, tempfile, zipfile
from pathlib import Path
FREEZE='88fa82333897880e9805bf9f4f7783391ce4c38c'
EXPORT='e8dae784a9f3091645ed15448121585e5ab7177d942b9ae20ff124528d9b29e8'
HISTORY=['00130df419116e612f136c76ed4b99b197898850','042aec51dd1ff36903b5cec9a38cfb6ab00c8945','2ff5c4d3cd18ecdafa0db6b1e01da096ed18b9e5','addff24d51f6ac1fae95a7241d203a3c7133c518','be082174146cdda4e66dbe9921830ff43e847255']
def need(cond,msg):
 if not cond: raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def inventory(path):
 b=path.read_bytes();need(sha(b)==EXPORT,'Wrong frozen archive')
 import io
 with zipfile.ZipFile(io.BytesIO(b)) as z:
  m=json.loads(z.read('DELIVERY_MANIFEST.json'))
  need(m['revision']==FREEZE and m['source_only'] and not m['execution_authorized'] and not m['scientific_acceptance'],'Wrong scope')
  result={}
  for n,record in m['files'].items():
   if n.startswith('source/'):
    h=sha(z.read(n));need(h==record['sha256'],n);result[n[7:]]=h
  need(len(result)==4030,'Source count differs')
  return result
def inspect(bundle,digest,ref,freeze,history,expected):
 need(re.fullmatch(r'refs/(heads|tags)/[A-Za-z0-9_./-]+',ref),'Require full controlling branch or tag')
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp)
  env={'PATH':os.environ['PATH'],'HOME':tmp,'LC_ALL':'C','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull,'GIT_NO_REPLACE_OBJECTS':'1','GIT_ALLOW_PROTOCOL':''}
  def git(*args):
   p=sp.run(['git','--no-lazy-fetch',*args],cwd=root,env=env,capture_output=True,timeout=180)
   need(p.returncode==0,'Git '+args[0]+' refused input '+p.stderr.decode(errors='replace')[:500])
   return p.stdout
  git('init','--bare','--quiet','--template=')
  git('check-ref-format',ref)
  import shutil
  with bundle.open('rb') as src,(root/'input.bundle').open('wb') as dst:shutil.copyfileobj(src,dst)
  with (root/'input.bundle').open('rb') as f:need(hashlib.file_digest(f,'sha256').hexdigest()==digest,'Bundle digest mismatch')
  git('bundle','verify','input.bundle')
  heads=git('bundle','unbundle','input.bundle').decode().splitlines()
  refs=[l.split(' ',1)[0] for l in heads if l.endswith(' '+ref)]
  need(len(refs)==1 and refs[0]==freeze,'Ref must point directly to frozen commit. Escalate annotated tags for review.')
  for rev in [freeze]+history:
   need(git('cat-file','-t',rev).strip()==b'commit','Commit type')
   git('merge-base','--is-ancestor',rev,freeze)
  git('fsck','--full','--strict','--no-dangling',freeze)
  tree={}
  for r in git('ls-tree','-rz',freeze).split(b'\0'):
   if r:
    meta,name=r.split(b'\t',1);mode,kind,oid=meta.decode().split()
    tree[name.decode()]=(mode,oid)
  absent=sorted(expected.keys()-tree.keys());extra=sorted(tree.keys()-expected.keys());different=[]
  for name,h in expected.items():
   if name not in tree:continue
   mode,oid=tree[name]
   if mode not in ('100644','100755') or sha(git('cat-file','blob',oid))!=h:different.append(name)
  return dict(bundle_sha256=digest,ref=ref,revision=freeze,ancestors_checked=history,expected=len(expected),missing=absent,additional=extra,different_or_special=sorted(different),comparison='REVIEW_DIFFERENCES' if absent or extra or different else 'BYTE_MATCH_ONLY')
def main():
 a=argparse.ArgumentParser()
 a.add_argument('snapshot',type=Path);a.add_argument('bundle',type=Path);a.add_argument('sha256');a.add_argument('freeze_ref')
 x=a.parse_args()
 result={'admission':'HOLD','signatory_authenticated':False,'execution_authorized':False}
 try:result.update(inspect(x.bundle,x.sha256,x.freeze_ref,FREEZE,HISTORY,inventory(x.snapshot)))
 except Exception as e: result.update(comparison='INCOMPLETE',reason=str(e))
 print(json.dumps(result,indent=2))
 return 0 if result['comparison']=='BYTE_MATCH_ONLY' else 2
if __name__=='__main__':sys.exit(main())

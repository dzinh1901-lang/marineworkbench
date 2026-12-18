"""Check the source-only export without extracting, importing or executing it."""
import hashlib
import zipfile
from intake import HOLD, encoded, readjson, relative, require, sha, streamhash
from review_records import FREEZE

EXPORT = 'e8dae784a9f3091645ed15448121585e5ab7177d942b9ae20ff124528d9b29e8'
REQUEST = '0347ae1a8e0dbc3c62e128906482856bda5d2dc9ff15c0cf424943ddd1a4e64f'


def snapshot(path):
    require(path.is_file() and not path.is_symlink(), 'Expected frozen archive')
    with path.open('rb') as stream:
        require(streamhash(stream) == EXPORT, 'Frozen archive digest mismatch')
        with zipfile.ZipFile(stream) as z:
            manifest = z.read('DELIVERY_MANIFEST.json')
            doc = readjson(manifest)
            require(doc['revision'] == FREEZE and doc['source_only'] is True and
                    doc['execution_authorized'] is False and doc['scientific_acceptance'] is False,
                    'Declared revision or authority changed')
            files = doc['files']
            require(len(files) == 4035 and len(z.namelist()) == 4036 and
                    set(z.namelist()) == set(files) | {'DELIVERY_MANIFEST.json'}, 'Membership drift')
            blobs = {}
            excluded = 0
            for name, record in files.items():
                relative(name)
                raw = z.read(name)
                require(len(raw)==record['bytes'] and sha(raw)==record['sha256'], 'File drift')
                if name.startswith('source/.local/'):
                    excluded += 1
                elif name.startswith('source/'):
                    # Git SHA-1 object identity only. SHA-256 guards the source bytes.
                    header = f'blob {len(raw)}\0'.encode()
                    blobs[name[7:]] = hashlib.sha1(header+raw).hexdigest()
    require(len(blobs)==4012 and excluded==18, 'Unexpected export coverage')
    return dict(HOLD, status='SNAPSHOT_ONLY', revision=FREEZE, history_authenticated=False,
                zip_sha256=EXPORT, manifest_sha256=sha(manifest), verified=len(files),
                compared_paths=len(blobs), excluded_local_paths=excluded,
                blob_map_sha256=sha(encoded(blobs))), blobs


def compare_tree(listing, expected):
    found = {}
    for line in listing.split(b'\0'):
        if not line:
            continue
        meta, name = line.split(b'\t',1)
        mode, kind, oid = meta.split()
        key = name.decode('utf8','surrogateescape')
        require(key not in found, 'Duplicate tree entry')
        found[key] = oid.decode() if kind==b'blob' and mode in (b'100644',b'100755') else None
    missing = sorted(expected.keys()-found.keys())
    changed = sorted(k for k in expected.keys() & found.keys() if found[k]!=expected[k])
    return dict(missing=missing, changed=changed, matched=len(expected)-len(missing)-len(changed),
                additional_paths=len(found.keys()-expected.keys()), subset_match=not (missing or changed))

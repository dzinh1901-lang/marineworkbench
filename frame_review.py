"""Documentary identity only. No coordinate conversion or approval decisions."""
import hashlib
import json
from collections import defaultdict

SCALARS = ('frame_id', 'axes', 'origin_and_vertical_datum', 'units')
REFERENCES = ('geometry_evidence', 'signed_frame_evidence')
FIELDS = SCALARS + REFERENCES


def project(frame, verified, valid):
    """Project known fields, independent of other omissions or local file aliases."""
    identity = {}
    if not isinstance(frame, dict):
        return identity
    for key in SCALARS:
        if valid(frame.get(key)):
            identity[key] = frame[key]
    for key in REFERENCES:
        ref = frame.get(key)
        if not isinstance(ref, dict) or not valid(ref.get('file_id')):
            continue
        record = verified.get(ref['file_id'])
        if not record:
            continue
        identity[key + '.sha256'] = record['sha256']
        identity[key + '.revision'] = record['revision']
        if valid(ref.get('object_or_record')):
            identity[key + '.object_or_record'] = ref['object_or_record']
    return identity


def conflicts(projections):
    """No majority or first-row winner. Compare only known values of the same field."""
    groups = defaultdict(lambda: defaultdict(list))
    for case, projection in projections.items():
        for key, value in projection.items():
            groups[key][value].append(case)
    return [
        {'field': key, 'case_groups': sorted(sorted(cases) for cases in values.values())}
        for key, values in sorted(groups.items()) if len(values) > 1
    ]


def fingerprint(projection):
    """Retain the R02 digest for complete v1 frames with the six declared keys."""
    if any(key not in projection for key in SCALARS):
        return None
    canonical = {key: projection[key] for key in SCALARS}
    for key in REFERENCES:
        names = [key + '.' + part for part in ('sha256','revision','object_or_record')]
        if any(name not in projection for name in names):
            return None
        canonical[key] = [projection[name] for name in names]
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()

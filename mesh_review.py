"""Read-only incidence analysis of two pinned flag maps. No solver or mesh writes."""
from collections import Counter, defaultdict
import csv
import gzip
import io
import math
from intake import HOLD, require, sha

PINS = {'baseline':'3cfb2c4a1b8fee72e5ff626122b205861223ca7f8ec46df4906cad1bd7a5d65a',
        'guarded':'61cdf97311c366c219c643d15a165845342ea5afb0e8ce20ba94b91b7cfb548a'}
DET, SKEW, WEIGHT, RATIO, WARNING = ('cellDeterminant','skewFaces','lowWeightFaces',
                                    'faceVolumeRatio','nonOrthoFaces')


def incidence(rows):
    flags = defaultdict(set)
    face_cells = {}
    cell_ids = {}
    for row in rows:
        key = row['criterion']
        require(key in (DET,SKEW,WEIGHT,RATIO,WARNING),'Unknown criterion')
        index = int(row['foam_id_0'])
        require(index>=0 and index not in flags[key], 'Invalid or repeated entity')
        require(all(math.isfinite(float(row[k])) for k in ('value','x_m','y_m','z_m')),
                'Invalid metric or position')
        flags[key].add(index)
        owner = int(row['msh_element_1'])
        require(owner>0, 'Invalid owner')
        if key==DET:
            cell_ids[index]=owner
        else:
            other = row['neighbour_element_1']
            pair = (owner,int(other)) if other else (owner,)
            require(min(pair)>0 and len(set(pair))==len(pair) and
                    face_cells.setdefault(index,pair)==pair, 'Inconsistent incidence')
    det = set(cell_ids.values())
    require(len(det)==len(cell_ids),'Duplicate cell mapping')
    strict = flags[SKEW] | flags[WEIGHT] | flags[RATIO]
    by_cell = defaultdict(set)
    for key in (SKEW, WEIGHT, RATIO):
        for index in flags[key]:
            for cell in face_cells[index]:
                by_cell[cell].add(key)
    touched = set(by_cell)
    for cell in det:
        by_cell[cell].add(DET)
    groups = Counter(' + '.join(sorted(keys)) for keys in by_cell.values())
    return dict(counts={k:len(v) for k,v in flags.items()},strict_faces=len(strict),
                ratio_outside_weight=len(flags[RATIO]-flags[WEIGHT]),
                strict_faces_with_warning=len(strict & flags[WARNING]),
                warning_only_faces=len(flags[WARNING]-strict),face_incident_cells=len(touched),
                determinant_and_face=len(det & touched),determinant_only=len(det-touched),
                face_only=len(touched-det),unique_affected_cells=len(by_cell),
                signature_counts=dict(sorted(groups.items()))), flags, set(by_cell)


def compare_maps(baseline,guarded):
    reports, flags, touched = {}, {}, {}
    for name,path in [('baseline',baseline),('guarded',guarded)]:
        raw = path.read_bytes()
        require(sha(raw)==PINS[name], 'Unexpected flag map '+name)
        with gzip.open(io.BytesIO(raw),'rt',newline='') as f:
            reports[name],flags[name],touched[name]=incidence(csv.DictReader(f))
    deltas={}
    for key in (DET,SKEW,WEIGHT,RATIO,WARNING):
        a,b=flags['baseline'][key],flags['guarded'][key]
        deltas[key]=dict(removed=len(a-b),new=len(b-a),persistent=len(a&b))
    return dict(HOLD,status='HELD_ARCHIVED_MAPS',maps=PINS,reports=reports,deltas=deltas,
                added_incident_or_flagged=len(touched['guarded']-touched['baseline']),
                removed_incident_or_flagged=len(touched['baseline']-touched['guarded']),
                solver_started=False,admission=False)

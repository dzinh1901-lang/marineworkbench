"""Synthetic SI verification only. No vessel file, mesh or solver input."""
import csv
import io
import math
import zipfile
from fractions import Fraction as Q
from pathlib import Path
from intake import HOLD, encoded, require, sha

RHO = 1025
G = Q(980665, 100000)
DRAFTS = tuple(Q(i, 4) for i in range(1, 9))


def section(d):
    """Four-metre prismatic fixture. Width grows from 2 to 4 m over 2 m."""
    require(type(d) in (int, Q) and 0 < d <= 2, 'Draft outside synthetic domain')
    d = Q(d)
    y = 1 + d/2
    vertices = [(-1, Q(0)), (1, Q(0)), (y, d), (-y, d)]
    twice_area = moment_y = moment_z = 0
    wet = 0.0
    lift = 0
    for (a, b), (c, e) in zip(vertices, vertices[1:] + vertices[:1]):
        wedge = a*e - c*b
        twice_area += wedge
        moment_y += (a+c)*wedge
        moment_z += (b+e)*wedge
        if b == e == d:
            continue
        wet += 4 * math.hypot(c-a, e-b)
        # Inward vertical pressure component on each longitudinal strip.
        lift += 4 * RHO * G * (d-(b+e)/2) * (c-a)
    volume = 2*twice_area
    mass = volume*RHO
    cb = moment_z/(3*twice_area)
    waterplane = 4*(vertices[2][0]-vertices[3][0])
    wetted = wet + float(twice_area)
    require(twice_area > 0 and moment_y == 0, 'Section orientation or symmetry')
    require(volume == 8*d+2*d*d and cb == (d*d+d**3/3)/(2*d+d*d/2),
            'Integrated volume or centre mismatch')
    require(waterplane == 8+4*d and lift == mass*G, 'Area or force imbalance')
    require(math.isclose(wetted, 8+4*math.sqrt(5)*float(d)+float(4*d+d*d),
                         abs_tol=1e-8, rel_tol=1e-12), 'Wetted area mismatch')
    return dict(draft_m=d, volume=volume, cb_x=0, cb_y=0, cb_z=cb, plane_area=waterplane,
                wetted_area=wetted, supported_mass=mass, lift_N=lift, net_vertical_force=lift-mass*G)


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w-z*v, z*u-x*w, x*v-y*u


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def transfer(rotation, origin_mm, point_mm, force_N, couple_Nm):
    """Target coordinates of source origin, source point, force and free couple."""
    require(len(rotation) == 3 and all(len(v) == 3 and all(type(x) in (int, Q) for x in v)
            for v in (*rotation, origin_mm, point_mm, force_N, couple_Nm)), 'Exact 3-vectors required')
    a, b, c = rotation
    require(all(dot(v, v) == 1 for v in rotation) and cross(a, b) == tuple(c),
            'Expected right-handed orthonormal frame')
    def rotate(v):
        return tuple(dot(row, v) for row in rotation)
    arm = tuple(Q(x+y, 1000) for x, y in zip(origin_mm, rotate(point_mm)))
    force = rotate(force_N)
    return force, tuple(x+y for x, y in zip(rotate(couple_Nm), cross(arm, force)))


def reference():
    rows = [section(d) for d in DRAFTS]
    frame = dict(rotation=((0,-1,0),(1,0,0),(0,0,1)), origin_mm=(1000,0,-500),
                 point_mm=(2000,500,0), force_N=(30,40,-100), couple_Nm=(1,2,3))
    force, moment = transfer(**frame)
    # Target point (0.5, 2, -0.5) m. Arm moment (-185, 70, 95) N m.
    require(force == (-40,30,-100) and moment == (-187,71,98), 'Signed load mismatch')
    return dict(HOLD, schema='mwb-reference/1', status='SYNTHETIC_CHECKS_PASSED',
                physical_M130='HOLD', experimental='UNVALIDATED', design='INDETERMINATE',
                solver_qualification='NOT_ASSESSED', rows=rows, frame=frame,
                target_force_N=force, target_moment_Nm=moment, density_kg_m3=RHO, gravity_m_s2=G,
                source_sha256={name:sha(Path(__file__).with_name(name).read_bytes())
                               for name in ('engineering.py','workbench.py','intake.py')})


def page(report):
    body = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MarineWorkbench R04 | Reference checks</title>
<style>body{font:16px/1.55 system-ui;max-width:940px;margin:auto;padding:4%;color:#123548}
header{background:#103448;color:white;padding:1.3rem;border-left:7px solid #32b8ac}
h1,h2{line-height:1.15}section{overflow:auto}table{width:100%;border-collapse:collapse}
td,th{padding:.55em;text-align:right;border-bottom:1px solid #bdd2d9;font-variant-numeric:tabular-nums}
tr:nth-child(4){background:#d6f6ed}strong{color:#086c63}small{color:#afe8dc}</style>
<header><small>MARINEWORKBENCH &nbsp; / &nbsp; R04</small><h1>Synthetic reference checks</h1>
Eight draft checks passed. Physical execution and engineering release remain held.</header>
<h2>Displacement and vertical balance</h2>
<p>The 4 m prism widens from 2 m at the keel to 4 m at 2 m height. Each row uses
water density 1,025 kg/m³ and gravity 9.80665 m/s². The supported mass varies with
draft. The highlighted row is the 1 m comparison point.</p>
<section><table><thead><tr><th>Draft m</th><th>Volume m³</th><th>CB height m</th>
<th>Waterplane m²</th><th>Wetted m²</th><th>Mass kg</th><th>Net N</th></tr></thead><tbody>"""
    for row in report['rows']:
        body += '<tr>'+''.join(f'<td>{float(row[k]):.6f}'.rstrip('0').rstrip('.')+'</td>'
            for k in ('draft_m','volume','cb_z','plane_area','wetted_area','supported_mass','net_vertical_force'))+'</tr>'
    return (body+f"""</tbody></table></section>
<p>Polygon moments agree with the integrated width law. Bottom and side pressure balance
weight at each declared draft. This checks vertical balance only.</p>
<h2>Signed load at the target origin</h2>
<p>A 90° rotation about +Z and a translated origin give a lever arm of (0.5, 2, −0.5) m.
The moment includes the rotated free couple.</p>
<strong>Force {report['target_force_N']} N · Moment {tuple(map(int,report['target_moment_Nm']))} N·m</strong>
<p>These synthetic checks do not qualify a vessel, solver, experiment or design.
QA-104, G0, 29 pilot cases, VP1304 and physical M130 remain held.</p></html>""").encode()


def export_reference(output, prior=None):
    report = reference()
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(report['rows'][0]), lineterminator='\n')
    writer.writeheader()
    for row in report['rows']:
        writer.writerow({k:float(v) for k,v in row.items()})
    files = {'reference.json':encoded(report), 'drafts.csv':stream.getvalue().encode(),
             'Reference.html':page(report)}
    files['SHA256SUMS'] = ''.join(f'{sha(b)}  {k}\n' for k,b in files.items()).encode()
    data = io.BytesIO()
    with zipfile.ZipFile(data,'w') as z:
        for name, raw in files.items():
            z.writestr(zipfile.ZipInfo(name),raw)
    raw = data.getvalue()
    if prior is not None:
        require(prior.read_bytes() == raw, 'Reference replay drift')
    with output.open('xb') as f:
        f.write(raw)
    return dict(HOLD,status=report['status'],export_sha256=sha(raw),replay=prior is not None)

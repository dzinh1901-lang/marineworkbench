"""Cross-tabulate received evidence without certifying it or selecting a case."""
from collections import Counter
from html import escape
from intake import require


def summarize(cases):
    summary = []
    for case in cases:
        fields = case['fields']
        require(len(fields)==len({f['path'] for f in fields})==21,'Unexpected field coverage')
        by_owner = {}
        for tag in ('G','W','S','M','O'):
            subset = [f for f in fields if f['packet']==tag]
            states = Counter(f['alignment'] for f in subset)
            by_owner[tag] = dict(total=len(subset), missing=states['FORM_ONLY']+states['OPEN'],
                                 inventory_only=states['INVENTORY_ONLY'],form_only=states['FORM_ONLY'],
                                 both=states['BOTH_REQUIRE_REVIEW'])
        require([v['total'] for v in by_owner.values()]==[7,5,4,3,2] and
                sum(v['missing'] for v in by_owner.values())==case['missing'],'Routing drift')
        summary.append(dict(case=case['case'],owners=by_owner,missing=case['missing'],
                            both=sum(v['both'] for v in by_owner.values()),approved=False))
    return summary


def table(rows):
    if not rows:
        return '<p>Coverage unavailable because the inventory was rejected.</p>'
    header = ['Case','Naval','Weights','Structures','Machinery','Outfit','Total gaps','Both present']
    body = []
    for row in rows:
        cells = [row['case']]
        for tag in 'GWSMO':
            v = row['owners'][tag]
            cells.append(f"{v['missing']} / {v['total']}")
        cells.extend([row['missing'],row['both']])
        body.append('<tr>'+''.join('<td>'+escape(str(x))+'</td>' for x in cells)+'</tr>')
    return """<section id="coverage" style="min-width:0;max-width:100%;overflow:auto">
    <h2>Loading evidence by owner</h2><p>Missing inventory entries / required entries.
    Both present means a completed form and an inventory entry still need review.
    All four physical cases remain held.</p>
    <table style="border-spacing:12px 6px;text-align:left;white-space:nowrap"><thead><tr>""" + ''.join(
        '<th>'+x+'</th>' for x in header)+'</tr></thead><tbody>'+''.join(body)+'</tbody></table></section>'

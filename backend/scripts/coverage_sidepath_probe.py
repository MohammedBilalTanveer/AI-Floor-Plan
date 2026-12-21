"""The campaign's A1 south/west sample (width % 6 == 2, depth % 8 == 4) again with the side walkway on
(preferences.side_path_entrance, F-016). The campaign registry keeps the default (off).

    python scripts/coverage_sidepath_probe.py [CAMPAIGN_DIR]   # from backend/; writes evidence/side_path_probe.jsonl
"""
import copy, json, sys
from multiprocessing import Pool
sys.path.insert(0, '.')
OUT = sys.argv[1] if len(sys.argv) > 1 else '../docs/full-test-campaign-v2'

def one(c):
    from scripts.coverage_runner import run_case
    c = copy.deepcopy(c)
    c['input']['preferences']['side_path_entrance'] = True
    r = run_case(c, 300.0, False)
    res = r['result']
    anc = [a for a in r.get('anchors', []) if a.get('candidate_id') == res.get('selected_candidate')]
    vo = [v for v in r.get('vastu', []) if v.get('candidate_id') == res.get('selected_candidate')]
    return {'case_id': c['case_id'], 'status': res['status'], 'runtime_s': res.get('runtime_s'),
            'score': vo[0]['score'] if vo else None,
            'entrance': next(({'status': a['status'], 'zone': a['actual_zone'], 'feasible': a['feasible']} for a in anc if a['anchor'] == 'main_entrance'), None)}

if __name__ == '__main__':
    cases = [json.loads(l) for l in open(OUT + '/raw/test_cases.jsonl')]
    pick = [c for c in cases if c['tier'] == 'A1' and c['facing'] in ('south', 'west') and c['width'] % 6 == 2 and c['depth'] % 8 == 4]
    print(len(pick), flush=True)
    with Pool(4) as p, open(OUT + '/evidence/side_path_probe.jsonl', 'w') as f:
        for r in p.imap_unordered(one, pick):
            f.write(json.dumps(r) + '\n'); f.flush()

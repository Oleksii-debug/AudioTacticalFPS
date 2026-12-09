"""Recompute the preregistered calibration refinement; no model/holdout input."""
from hashlib import sha256
import json
from pathlib import Path

root = Path(__file__).resolve().parent
raw = (root / 'input-bigram-probe.json').read_bytes()
assert sha256(raw).hexdigest() == '43d1ff09979425a93111d777a075058d29eb15adb481f6f350d08e4c5db15885'
probe = json.loads(raw)
assert probe['fixture_sha256'] == '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
assert len(probe['rows']) == 24
rows = [{'positive': row['positive'], 'language': row['language'],
         'best': max((c['full_query_cosine'] for c in row['candidates'] if c['coverage'] >= .30), default=None)}
        for row in probe['rows']]
assert sum(row['positive'] for row in rows) == 12
assert {language: sum(row['positive'] for row in rows if row['language'] == language)
        for language in ('uk', 'en', 'sk')} == {'uk': 4, 'en': 4, 'sk': 4}
grid = []
for numerator in range(400, 451, 5):
    floor = numerator / 1000
    accepted = [row for row in rows if row['best'] is not None and row['best'] >= floor]
    positives = sum(row['positive'] for row in accepted)
    # Losing any of twelve positives exceeds the frozen .05 loss guard.
    # Their original ranks are unchanged for an admitted query, so precision
    # is tied across eligible profiles and cannot alter the chosen floor.
    grid.append({'query_floor': floor, 'positive_queries_kept': positives,
                 'negative_queries_with_results': sum(not row['positive'] for row in accepted),
                 'all_positives_kept': positives == 12})
selected = min((row for row in grid if row['all_positives_kept']),
               key=lambda row: (row['negative_queries_with_results'], row['query_floor']))
frozen = json.loads((root / 'calibration.json').read_bytes())
assert grid == frozen['grid'] and selected == frozen['selected']
print(json.dumps({'arithmetic': 'MATCH', 'selected': selected,
                  'new_qualification_cohort': 'NOT_READ_NOT_RUN', 'd12_b_acceptance': 'NOT_DECIDED'}))

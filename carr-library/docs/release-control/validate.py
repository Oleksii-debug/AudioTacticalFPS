#!/usr/bin/env python3
"""Read-only closure dashboard. Run from any path: python validate.py."""
import json,re
from pathlib import Path
from collections import Counter,defaultdict
root=Path(__file__).parent
manifest=json.loads((root/"GATES.json").read_text(encoding="utf-8"))
gates={g["id"]:g for g in manifest["gates"]}
assert len(gates)==54 and len(manifest["gates"])==54
assert set(gates)=={f"D{n:02d}-{c}" for n in range(1,19) for c in "ABC"}
states={}; errors=[]
for p in sorted((root/"state").glob("D*.json")):
    doc=json.loads(p.read_text(encoding="utf-8"))
    for s in doc["states"]:
        k=s["id"]
        if k not in gates or k in states or gates[k]["direction"]!=doc["direction"]: errors.append(f"{p.name}: invalid/duplicate {k}"); continue
        states[k]=s
        if s["status"] not in {"UNRECONCILED","OPEN","IN_PROGRESS","BLOCKED","DONE"}: errors.append(f"{k}: invalid status")
        if s["status"]=="DONE" and (not re.fullmatch(r"[a-f0-9]{40}",s.get("candidate_sha") or "") or not s.get("evidence_urls") or not s.get("verified_scope") or s.get("blocker")): errors.append(f"{k}: DONE without exact proof fields")
        if s["status"]=="BLOCKED" and (not s.get("blocker") or not s.get("next_action")): errors.append(f"{k}: BLOCKED without reason and next action")
if set(states)!=set(gates): errors.append("missing/extra CEU state")
if errors: raise SystemExit("\n".join(errors))
counts=Counter(s["status"] for s in states.values())
bydir=defaultdict(list); byplan=defaultdict(list)
for k,g in gates.items(): bydir[g["direction"]].append(states[k]["status"]); byplan[g["plan"]].append(states[k]["status"])
print(f"CEU DONE {counts['DONE']}/54; remaining {54-counts['DONE']}; state counts {dict(counts)}")
print(f"Directions with 3/3 recorded DONE: {sum(all(x=='DONE' for x in v) for v in bydir.values())}/18; plans with all gates recorded DONE: {sum(all(x=='DONE' for x in v) for v in byplan.values())}/8")
for k in sorted(byplan): print(f"Plan {k}: {byplan[k].count('DONE')}/{len(byplan[k])} CEU")
print("Counts are ledger entries, not independent evidence review or common-candidate attestation.")

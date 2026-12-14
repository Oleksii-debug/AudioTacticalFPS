#!/usr/bin/env python3
"""Read-only structural check and two separate progress counts; not evidence attestation."""
import json,re,sys
from pathlib import Path
from collections import Counter,defaultdict
def complete_plans(accepted, byplan, release):
    scopes=release.get("original_plan_requirements", {})
    return {p for p,ds in byplan.items() if ds<=accepted and
            (str(p) not in scopes or scopes[str(p)].get("status")=="DONE")}
def validate(root):
    root=Path(root)
    manifest=json.loads((root/"GATES.json").read_text(encoding="utf-8"))
    gates={g["id"]:g for g in manifest["gates"]}
    required={f"D{n:02d}-{c}" for n in range(1,19) for c in "ABC"}
    errors=[]
    if len(manifest["gates"])!=54 or set(gates)!=required: errors.append("invalid gate set")
    if set(g["plan"] for g in gates.values())!=set(range(1,9)): errors.append("invalid plans")
    sha_ok=lambda v: isinstance(v,str) and re.fullmatch(r"[a-f0-9]{40}",v) is not None
    links_ok=lambda v: isinstance(v,list) and bool(v) and all(isinstance(x,str) and x.startswith("https://") for x in v)
    scope_ok=lambda v: isinstance(v,str) and bool(v.strip())
    states={}
    for p in sorted((root/"state").glob("D*.json")):
        doc=json.loads(p.read_text(encoding="utf-8"))
        n=doc["direction"]
        if p.name!=f"D{n:02d}.json": errors.append(f"{p.name}: wrong direction")
        for s in doc["states"]:
            k=s["id"]
            if k not in gates or k in states or gates[k]["direction"]!=n: errors.append(f"{p.name}: invalid/duplicate {k}"); continue
            states[k]=s
            if s["status"] not in {"UNRECONCILED","OPEN","IN_PROGRESS","BLOCKED","DONE"}: errors.append(f"{k}: invalid status")
            if s["status"]=="DONE" and (not sha_ok(s.get("candidate_sha")) or not links_ok(s.get("evidence_urls")) or not scope_ok(s.get("verified_scope")) or s.get("blocker")): errors.append(f"{k}: DONE without exact proof fields")
            if s["status"]=="BLOCKED" and (not s.get("blocker") or not s.get("next_action")): errors.append(f"{k}: BLOCKED without reason and next action")
    if set(states)!=required: errors.append("missing/extra CEU state")
    if errors: raise ValueError("; ".join(errors))
    counts=Counter(s["status"] for s in states.values())
    bydir=defaultdict(list); byplan=defaultdict(set)
    for k,g in gates.items(): bydir[g["direction"]].append(states[k]["status"]); byplan[g["plan"]].add(g["direction"])
    recorded={n for n,ss in bydir.items() if all(x=="DONE" for x in ss)}
    release=json.loads((root/"RELEASE.json").read_text(encoding="utf-8"))
    candidate=release.get("candidate_sha")
    if candidate is not None and (not sha_ok(candidate) or not links_ok(release.get("candidate_evidence_urls"))): errors.append("invalid elected candidate proof")
    scopes=release.get("original_plan_requirements", {})
    if not isinstance(scopes,dict):
        errors.append("original plan requirements must be an object")
        scopes={}
    for plan,row in scopes.items():
        if plan not in {str(p) for p in byplan} or not isinstance(row,dict):
            errors.append(f"plan {plan}: invalid original requirement record"); continue
        if row.get("status") not in {"OPEN","IN_PROGRESS","BLOCKED","DONE"}:
            errors.append(f"plan {plan}: invalid original requirement status")
        if not links_ok(row.get("source_urls")):
            errors.append(f"plan {plan}: missing original requirement sources")
        remaining=row.get("remaining")
        if not isinstance(remaining,list) or any(not isinstance(item,str) or not item.strip() for item in remaining):
            errors.append(f"plan {plan}: invalid remaining original requirements")
        if row.get("status")=="DONE" and (remaining!=[] or not sha_ok(candidate)
                or row.get("candidate_sha")!=candidate or not links_ok(row.get("evidence_urls"))
                or not scope_ok(row.get("verified_scope"))):
            errors.append(f"plan {plan}: DONE lacks original-scope common-candidate proof")
    accepted=set()
    for row in release["accepted_directions"]:
        n=row.get("direction")
        if n in accepted or n not in recorded or not sha_ok(candidate) or row.get("candidate_sha")!=candidate or not links_ok(row.get("evidence_urls")) or not scope_ok(row.get("verified_scope")): errors.append(f"direction {n}: unsupported common-candidate acceptance")
        else: accepted.add(n)
    expected_routes={"script_to_restored_scene","document_to_restored_citation"}
    if set(release["routes"])!=expected_routes: errors.append("missing/extra integrated route")
    for name,row in release["routes"].items():
        if row.get("status") not in {"OPEN","IN_PROGRESS","BLOCKED","DONE"}: errors.append(f"{name}: invalid route status")
        if row.get("status")=="DONE" and (not sha_ok(candidate) or row.get("candidate_sha")!=candidate or not links_ok(row.get("evidence_urls"))): errors.append(f"{name}: unsupported route acceptance")
    if release.get("release_status") not in {"OPEN","IN_PROGRESS","BLOCKED","DONE"}: errors.append("invalid release status")
    if release.get("release_status")=="DONE" and (accepted!=set(range(1,19)) or any(x.get("status")!="DONE" for x in release["routes"].values()) or not links_ok(release.get("release_evidence_urls"))): errors.append("release DONE lacks common-candidate direction/route/artifact proof")
    if release.get("release_status")=="DONE" and any(row.get("status")!="DONE" for row in scopes.values() if isinstance(row,dict)):
        errors.append("release DONE has unfinished original plan requirements")
    if errors: raise ValueError("; ".join(errors))
    return counts,recorded,accepted,byplan,release,states,gates
def main():
    root=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent
    counts,recorded,accepted,byplan,release,states,gates=validate(root)
    print(f"Recorded CEU DONE {counts['DONE']}/54; remaining {54-counts['DONE']}; state counts {dict(counts)}")
    print(f"Directions with 3/3 recorded DONE: {len(recorded)}/18")
    print(f"Common candidate directions: {len(accepted)}/18; plans: {len(complete_plans(accepted,byplan,release))}/8; release: {release['release_status']}")
    for p,ds in sorted(byplan.items()):
        ids=[k for k,g in gates.items() if g["direction"] in ds]
        scope=release.get("original_plan_requirements",{}).get(str(p),{})
        suffix=f"; original requirements: {scope['status']}" if scope else ""
        print(f"Plan {p}: {sum(states[k]['status']=='DONE' for k in ids)}/{len(ids)} CEU; {len(ds&accepted)}/{len(ds)} compatible directions{suffix}")
    print("Structural validation only; primary evidence and compatibility require engineering review.")
if __name__=="__main__":
    try: main()
    except (ValueError,KeyError,TypeError,OSError) as exc: raise SystemExit(str(exc))

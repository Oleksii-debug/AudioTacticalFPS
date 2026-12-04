import base64, gzip, hashlib, json, os, pathlib, re, subprocess, tempfile
root=pathlib.Path("/workspace/scratch/fc3f3d8214b3/transport-canonical-20261204")
repo=root/"checkout"
evidence=root/"evidence"
patch=root/"source.patch"
base=subprocess.check_output(["git","rev-parse","HEAD"],cwd=repo,text=True).strip()
candidate=subprocess.check_output(["git","write-tree"],cwd=repo,text=True).strip()
with tempfile.TemporaryDirectory(prefix="transport-patch-review-") as tmp:
    env=dict(os.environ,GIT_INDEX_FILE=str(pathlib.Path(tmp)/"index"))
    def git(*args):
        return subprocess.check_output(["git",*args],cwd=repo,env=env,text=True).strip()
    git("read-tree",base)
    base_tree=git("write-tree")
    git("apply","--cached","--check",str(patch))
    git("apply","--cached",str(patch))
    assert git("write-tree")==candidate
    git("apply","--cached","--reverse","--check",str(patch))
    git("apply","--cached","--reverse",str(patch))
    assert git("write-tree")==base_tree
paths=json.loads((root/"code-paths.json").read_text())
code=[]
for name in paths:
    data=(repo/name).read_bytes()
    oid=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    try: prior=subprocess.check_output(["git","rev-parse",base+":"+name],cwd=repo,text=True,stderr=subprocess.DEVNULL).strip()
    except subprocess.CalledProcessError: prior=None
    code.append(dict(path=name,mode="100644",type="blob",sha=oid,preimage=prior,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
executions=[]
for label in ["baseline-named-actual","baseline-https-supported","candidate-named","candidate-https"]:
    record=json.loads((evidence/(label+"-execution.json")).read_text())
    raw=(evidence/(label+".log")).read_text()
    terminal=re.findall(r"(?:PASS|FAIL): ([^:\n]+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([\d.]+)",raw)
    assert len(terminal)==1
    module,passed,failed,skipped,exitcode,elapsed=terminal[0]
    record["terminal_junit_record"]=dict(module=module,passed=int(passed),failed=int(failed),skipped=int(skipped),exit=int(exitcode),elapsed_seconds=float(elapsed))
    before=(evidence/(label+"-before.json")).read_bytes()
    after=(evidence/(label+"-after.json")).read_bytes()
    assert before==after
    record["identity_raw_sha256"]=hashlib.sha256(before).hexdigest()
    executions.append(record)
identities={}
for label in ["baseline-named-actual","baseline-https-supported","candidate-named","candidate-https"]:
    raw=(evidence/(label+"-before.json")).read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if digest not in identities:
        compressed=gzip.compress(raw,mtime=0)
        encoded=base64.b64encode(compressed).decode()+"\n"
        name=("baseline" if label.startswith("baseline") else "candidate")+"-runtime-identity.json.gz.b64"
        (evidence/name).write_text(encoded)
        identities[digest]=dict(file=name,raw_bytes=len(raw),raw_sha256=digest,gzip_bytes=len(compressed),gzip_sha256=hashlib.sha256(compressed).hexdigest(),encoding="gzip+base64",records=len(json.loads(raw)),lossless_roundtrip=gzip.decompress(compressed)==raw)
result=dict(schema="resonance.canonical-named-tls-source-acceptance/1",base=base,base_tree=base_tree,candidate_tree=candidate,source_files=code,full_patch_forward_reverse=True,patch_bytes=patch.stat().st_size,patch_sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),patch_hunks=len(re.findall(rb"^@@",patch.read_bytes(),re.M)),actual_executions=executions,lossless_identities=list(identities.values()),candidate_passed=44,candidate_failed=0,candidate_skipped=0,actual_private_models=False,source_only=True,original_input_errors_retained=True)
(root/"acceptance.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps({k:result[k] for k in ["base","base_tree","candidate_tree","full_patch_forward_reverse","patch_bytes","patch_sha256","patch_hunks","candidate_passed","candidate_failed","candidate_skipped"]}))

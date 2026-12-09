"""Bounded reader of immutable first-output artifacts. No inference or product imports."""
from __future__ import annotations
import argparse,base64,datetime,hashlib,io,json,os,re,subprocess,sys,tempfile,urllib.error,urllib.parse,urllib.request,zipfile
from pathlib import Path,PurePosixPath
SOURCE="0aabd47d669eb08b510648dc3fe7056c9815f007"
RUN=48391975356
REPO="Oleksii-debug/AudioTacticalFPS"
PRODUCTION="84fd6e091da2b5a189ff5219cd1332d2cc9fb336"
CAMPAIGN="62209365d231edab036bd1d2c3e2df1e6ab74e4b3642481c6302788b7f65e7f6"
AUDITOR_SHA="b12e6a55eb344fddbf4771b816ad3b4cdfb961b43bb9b72418cedf534d6f9935"
MAX_ZIP=2*1024*1024
MAX_UNPACKED=32*1024*1024
MAX_LOG=4*1024*1024
OUTPUT_BYTES=0

class ReaderError(Exception):pass

def require(ok,message):
    if not ok:raise ReaderError(message)

def digest(data):return hashlib.sha256(data).hexdigest()

def decode(data):
    def pairs(items):
        result={}
        for k,v in items:
            require(k not in result,"Duplicate JSON member")
            result[k]=v
        return result
    return json.loads(data,object_pairs_hook=pairs,parse_constant=lambda v:(_ for _ in ()).throw(ValueError("Nonfinite JSON")))

def emit(kind,value):
    global OUTPUT_BYTES
    line="PLAN6_READER_"+kind+" "+json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    OUTPUT_BYTES+=len(line.encode("utf-8"))+1
    require(OUTPUT_BYTES<=MAX_LOG,"Reader log bound exceeded")
    print(line,flush=True)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def api_read(path,token,limit=131072,redirect=False):
    require(path.startswith("/repos/"+REPO+"/actions/"),"Unapproved API path")
    request=urllib.request.Request("https://api.github.com"+path,headers={
        "Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28","User-Agent":"plan6-original-artifact-reader"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request,timeout=60) as response:
            require(not redirect,"Expected original ZIP redirect")
            data=response.read(limit+1);require(len(data)<=limit,"API metadata bound")
            return data
    except urllib.error.HTTPError as exc:
        if redirect and exc.code in (301,302,303,307,308):
            location=exc.headers.get("Location");require(location,"Missing ZIP redirect")
            return location
        raise ReaderError("GitHub artifact API failed with HTTP "+str(exc.code)) from None
    except urllib.error.URLError:
        raise ReaderError("GitHub artifact API transport failed") from None

def anonymous_download(location,expected_size):
    for _ in range(4):
        parsed=urllib.parse.urlsplit(location)
        require(parsed.scheme=="https" and parsed.hostname and parsed.username is None and parsed.password is None and parsed.port in (None,443),"Invalid artifact HTTPS redirect")
        request=urllib.request.Request(location,headers={"User-Agent":"plan6-original-artifact-reader"})
        # A new unauthenticated request is created for every redirected host.
        try:
            with urllib.request.build_opener(NoRedirect).open(request,timeout=60) as response:
                data=response.read(expected_size+1)
            require(len(data)==expected_size,"Original ZIP size mismatch")
            return data
        except urllib.error.HTTPError as exc:
            if exc.code in (301,302,303,307,308):
                next_location=exc.headers.get("Location");require(next_location,"Missing anonymous redirect")
                location=urllib.parse.urljoin(location,next_location)
                continue
            raise ReaderError("Anonymous artifact download failed with HTTP "+str(exc.code)) from None
        except urllib.error.URLError:
            raise ReaderError("Anonymous artifact download transport failed") from None
    raise ReaderError("Too many anonymous artifact redirects")

def emit_file(cohort,name,data):
    emit("FILE",dict(cohort=cohort,path=name,bytes=len(data),sha256=digest(data),encoding="utf-8",content=data.decode("utf-8",errors="strict")))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--cohort",required=True)
    args=parser.parse_args()
    repo=Path(__file__).resolve().parents[2]
    product=repo/"carr-library"
    manifest=decode(args.manifest.read_bytes())
    require(manifest["schema"]=="plan6-first70-reader-manifest/1" and manifest["source_commit"]==SOURCE and manifest["run_id"]==RUN,"Reader manifest identity")
    item=next(x for x in manifest["artifacts"] if x["cohort"]==args.cohort)
    cohort=item["cohort"]
    require(re.fullmatch(r"regression-v[1-6]|untouched-v7|campaign|source|native",cohort) is not None,"Unexpected cohort")
    require(type(item["artifact_id"]) is int and 0<item["bytes"]<=MAX_ZIP and re.fullmatch("[0-9a-f]{64}",item["sha256"]) is not None,"Invalid artifact binding")
    expected_name=({"campaign":"res11-research-campaign-","source":"res11-research-source-","native":"res11-research-native-entrypoint-"}[cohort]+SOURCE if cohort in ("campaign","source","native") else "res11-research-cohort-"+SOURCE+"-"+cohort)
    require(item["name"]==expected_name,"Artifact name binding")
    actual_src=subprocess.check_output(["git","rev-parse","HEAD:carr-library/src"],cwd=repo,text=True).strip()
    require(actual_src==PRODUCTION,"Reader changed original production source tree")
    token=os.environ.pop("PLAN6_READER_TOKEN")
    meta=decode(api_read("/repos/"+REPO+"/actions/artifacts/"+str(item["artifact_id"]),token))
    require(meta["id"]==item["artifact_id"] and meta["name"]==expected_name and meta["size_in_bytes"]==item["bytes"] and meta["digest"]=="sha256:"+item["sha256"] and meta["expired"] is False,"Actions artifact identity changed")
    require(meta["workflow_run"]["id"]==RUN and meta["workflow_run"]["head_sha"]==SOURCE,"Wrong original run/source")
    location=api_read("/repos/"+REPO+"/actions/artifacts/"+str(item["artifact_id"])+"/zip",token,redirect=True)
    del token
    payload=anonymous_download(location,item["bytes"])
    del location
    require(digest(payload)==item["sha256"],"Original ZIP digest mismatch")
    target=Path(tempfile.mkdtemp(prefix="plan6-reader-"+cohort+"-",dir=os.environ.get("RUNNER_TEMP")))
    (target/"original.zip").write_bytes(payload)
    extracted=target/"original";extracted.mkdir()
    members=[]
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        infos=archive.infolist()
        require(len(infos)<=512 and len({x.filename for x in infos})==len(infos),"ZIP entry count or duplicate names")
        require(sum(x.file_size for x in infos)<=MAX_UNPACKED,"ZIP unpacked byte bound")
        for info in infos:
            name=PurePosixPath(info.filename)
            require(not name.is_absolute() and ".." not in name.parts and "\\" not in info.filename and not info.is_dir() and ((info.external_attr>>16)&0o170000)!=0o120000,"Unsafe ZIP member")
            require(info.file_size<=8*1024*1024,"ZIP member bound")
            data=archive.read(info) # ZipFile validates each original member CRC.
            path=extracted.joinpath(*name.parts);path.parent.mkdir(parents=True,exist_ok=True)
            with path.open("xb") as stream:stream.write(data)
            members.append(dict(path=info.filename,bytes=len(data),sha256=digest(data)))
    get=lambda name:decode((extracted/name).read_bytes())
    if cohort in ("source","native"):
        require((extracted/"source-commit.txt").read_text(encoding="utf-8").strip()==SOURCE,"Original source/native checkout identity")
        require((extracted/"product-tree.txt").read_text(encoding="utf-8").strip()=="c400021b7b8cb6ea6e1f967f40579aef417b445e","Original source/native product tree")
        if cohort=="source":
            require(digest((extracted/"campaign.json").read_bytes())==CAMPAIGN,"Original source campaign")
            require(get("source-before.json")==get("source-after.json"),"Original source maps differ")
            integrity=get("source-integrity.json")
            require(integrity["status"]=="PASS" and integrity["changed"]==integrity["errors"]==[] and integrity["files"]==1838 and integrity["source_commit"]==SOURCE,"Original source integrity")
        else:
            require(get("source-runtime.json")["application_installed"] is False,"Native original was not a source runtime")
            for language in ("en","uk"):
                native=get("native-"+language+".json")
                require(native["status"]=="PASS" and native["language"]==language and native["model_transport"]=="SYNTHETIC_NO_NETWORK" and native["actual_model"]=="NOT_RUN_BY_THIS_PROBE" and native["physical_keyboard"]==native["nvda"]=="NOT_RUN","Original native scope changed")
        emit("ARTIFACT",dict(cohort=cohort,artifact_id=item["artifact_id"],name=expected_name,bytes=len(payload),sha256=digest(payload),original_run_id=RUN,original_source=SOURCE,crc="PASS",members=members,reader_model_calls=0,product_imports=0,remote_mutations=0))
        encoded=base64.b64encode(payload).decode("ascii");parts=(len(encoded)+3999)//4000
        for index in range(parts):emit("ZIP",dict(cohort=cohort,part=index,parts=parts,data=encoded[index*4000:(index+1)*4000]))
        for member in sorted(members,key=lambda x:x["path"]):emit_file(cohort,member["path"],(extracted/member["path"]).read_bytes())
        emit("END",dict(cohort=cohort,status="ORIGINAL_ARTIFACT_READ_COMPLETE",original_product_status="NOT_AN_INFERENCE_ARTIFACT",emitted_bytes_before_end=OUTPUT_BYTES,model_calls=0,automatic_retry=False,scope="Original stored source/native receipts only. No test, native smoke, product or model is executed."))
        return
    if cohort=="campaign":
        result=get("result.json")
        require(result["source_commit"]==SOURCE and result["campaign_sha256"]==CAMPAIGN and result["policy_sha256"]=="e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc","Original aggregate identity")
        require(result["model_inference_by_aggregator"] is False and result["automatic_retry"] is False and result["first_failed_attempt_replaced"] is False,"Original aggregate inference/retry changed")
        emit("ARTIFACT",dict(cohort=cohort,artifact_id=item["artifact_id"],name=expected_name,bytes=len(payload),sha256=digest(payload),original_run_id=RUN,original_source=SOURCE,crc="PASS",members=members,reader_model_calls=0,product_imports=0,remote_mutations=0))
        encoded=base64.b64encode(payload).decode("ascii");parts=(len(encoded)+3999)//4000
        for index in range(parts):emit("ZIP",dict(cohort=cohort,part=index,parts=parts,data=encoded[index*4000:(index+1)*4000]))
        for member in sorted(members,key=lambda x:x["path"]):emit_file(cohort,member["path"],(extracted/member["path"]).read_bytes())
        emit("END",dict(cohort=cohort,status="ORIGINAL_ARTIFACT_READ_COMPLETE",original_product_status=result["status"],emitted_bytes_before_end=OUTPUT_BYTES,model_calls=0,automatic_retry=False,scope="Original aggregate bytes only; no semantic acceptance."))
        return
    campaign=get("campaign.json")
    require(digest((extracted/"campaign.json").read_bytes())==CAMPAIGN,"Original campaign digest")
    selected=next(x for x in campaign["cohorts"] if x["id"]==cohort)
    before=get("source-before.json");after=get("source-after.json");integrity=get("source-integrity.json")
    require(before==after and len(before)==integrity["files"]==1838,"Original source maps changed")
    require(integrity["status"]=="PASS" and integrity["changed"]==integrity["errors"]==[] and integrity["source_commit"]==SOURCE and integrity["campaign_sha256"]==CAMPAIGN,"Original source integrity failed")
    for name,expected in before.items():
        path=(product/name).resolve()
        require(path.is_relative_to(repo) and path.is_file() and not path.is_symlink(),"Original inventory path missing")
        require(digest(path.read_bytes())==expected,"Original inventory postimage differs: "+name)
    require(len([x for x in before if x.startswith("src/")])==579,"Incomplete production inventory")
    auditor=product/"docs/evidence/res11-local-research-answers-20261209/v7/reviewer-tools/audit_span3_research_cohort.py"
    require(digest(auditor.read_bytes())==AUDITOR_SHA,"Independent auditor changed")
    report=target/"independent-mechanical-review.json"
    command=[sys.executable,"-I","-B",str(auditor),"--cohort-directory",str(extracted/"actual"),
        "--cohort",cohort,"--role",selected["role"],"--source-commit",SOURCE,
        "--service",str(product/"src/carr_library/research/local_answers.py"),
        "--provider",str(product/"src/carr_library/providers.py"),
        "--qualifier",str(product/"scripts/qualify_local_research_answers.py"),
        "--fixture-sha256",selected["sha256"],"--output",str(report)]
    completed=subprocess.run(command,cwd=target,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
    require(len(completed.stdout)+len(completed.stderr)<=131072,"Mechanical auditor diagnostic bound")
    emit("ARTIFACT",dict(cohort=cohort,artifact_id=item["artifact_id"],name=expected_name,bytes=len(payload),sha256=digest(payload),original_run_id=RUN,original_source=SOURCE,crc="PASS",members=members,reader_model_calls=0,product_imports=0,remote_mutations=0))
    encoded=base64.b64encode(payload).decode("ascii");parts=(len(encoded)+3999)//4000
    for index in range(parts):emit("ZIP",dict(cohort=cohort,part=index,parts=parts,data=encoded[index*4000:(index+1)*4000]))
    emit("INVENTORY",dict(cohort=cohort,files=len(before),runtime_files=579,source_tree=PRODUCTION,original_before_after_equal=True,all_checkout_postimages_match=True,before_sha256=digest((extracted/"source-before.json").read_bytes()),after_sha256=digest((extracted/"source-after.json").read_bytes())))
    selected_paths=[
        "artifact-info.json","preflight.json","source-integrity.json","cohort-report.json",
        "server-parameters.txt","llama-version.txt","server-executable.sha256","model-before.sha256","model-after.txt",
        "network-namespace.txt","server-health.json","server.log","actual/frozen-corpus.json","actual/frozen-policy.json",
        "actual/source-setup-preflight.json","actual/result.json"]
    for index in range(1,11):
        selected_paths += [f"actual/case-{index:02}/"+name for name in (
            "source-metadata-binding.json","input.json","request.json","response.json","result.json","draft.json","draft.txt")]
    for name in selected_paths:
        path=extracted/name
        if path.is_file():emit_file(cohort,name,path.read_bytes())
        else:emit("ABSENT",dict(cohort=cohort,path=name))
    if report.is_file():emit_file(cohort,"independent-mechanical-review.json",report.read_bytes())
    emit("AUDITOR",dict(cohort=cohort,sha256=AUDITOR_SHA,exit_code=completed.returncode,stdout=completed.stdout.decode("utf-8",errors="strict"),stderr=completed.stderr.decode("utf-8",errors="strict"),model_calls=0,product_imports=0,scope="Mechanical provenance only; original product failures remain failures; semantic review is separate."))
    require(completed.returncode==0 and report.is_file(),"Independent reader audit failed")
    emit("END",dict(cohort=cohort,status="ORIGINAL_ARTIFACT_READ_COMPLETE",original_product_status=get("actual/result.json")["status"],emitted_bytes_before_end=OUTPUT_BYTES,model_calls=0,automatic_retry=False))

if __name__=="__main__":
    try:main()
    except Exception as exc:
        # Do not emit request headers, credentials, temporary download URLs or environment.
        print("PLAN6_READER_ERROR "+json.dumps(dict(type=type(exc).__name__,message=str(exc) if isinstance(exc,ReaderError) else "Reader stopped; external exception detail withheld"),ensure_ascii=False),flush=True)
        raise SystemExit(1)

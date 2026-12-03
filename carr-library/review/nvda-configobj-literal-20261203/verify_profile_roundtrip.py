from __future__ import annotations
import argparse,hashlib,importlib.util,json,sys,tempfile
from pathlib import Path

def read_module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--parser-root",type=Path,required=True)
    p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--candidate",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.parser_root.resolve()))
    from configobj import ConfigObj,__version__
    values=[
        "{0.0.0.00000000}.{12345678-1234-1234-1234-123456789abc}",
        "spaces remain exactly "," leading and trailing ",
        "\\\\Device\\path, #comment; semicolon","Український вихід 🎧",
    ]
    for head in ["x","'",'"',"'x",'"x']:
        for middle in ["x'y",'x"y',"x'y\"z"]:
            for tail in ["x","'",'"',"''",'""']:
                values.append(head+middle+tail)
    rejected=["literal %(missing)s endpoint","%(outputDevice)s",
              "unicode %(пристрій)s output","%()s","prefix %%((nested)s suffix"]
    values.extend(["ordinary % character","ordinary %% characters",
                   "$(name) remains literal","endpoint%20id %(incomplete) %(other)t",*rejected])
    values=list(dict.fromkeys(values))
    results={}
    with tempfile.TemporaryDirectory(prefix="nvda-configobj-real-") as temporary:
        profile=Path(temporary)/"nvda.ini"
        for kind,path,revision in [
            ("baseline",args.baseline,"32e5551744ecd0eca8d84d9fc8527b68acde0e0c"),
            ("candidate",args.candidate,"d457e3ca3ff97a05fccd8fe6f6ac153d8264488e"),
        ]:
            module=read_module(kind,path)
            rows=[]
            for value in values:
                try:
                    section=module.profile_audio_section(value)
                except AssertionError as exc:
                    rows.append(dict(endpoint_id=value,outcome="REJECTED_BEFORE_PROFILE",message=str(exc)))
                    continue
                profile.write_text(section,encoding="utf-8")
                try:
                    # Exact current ConfigManager._loadConfig constructor/options.
                    conf=ConfigObj(str(profile),indent_type="\t",encoding="UTF-8",file_error=True)
                    conf.newlines="\r\n"
                    actual=conf["audio"]["outputDevice"]
                    rows.append(dict(endpoint_id=value,outcome="ROUNDTRIP_EQUAL" if actual==value else "CHANGED",actual=actual))
                except Exception as exc:
                    rows.append(dict(endpoint_id=value,outcome="PARSER_ERROR",error=type(exc).__name__,message=str(exc)))
            results[kind]=dict(revision=revision,script_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),rows=rows)
    baseline=results["baseline"]["rows"]
    candidate=results["candidate"]["rows"]
    checks={
        "baseline_reproduces_exact_interpolation_failures":all(
            r["outcome"]==("PARSER_ERROR" if r["endpoint_id"] in rejected else "ROUNDTRIP_EQUAL") for r in baseline),
        "candidate_retains_every_representable_identifier":all(
            r["outcome"]==("REJECTED_BEFORE_PROFILE" if r["endpoint_id"] in rejected else "ROUNDTRIP_EQUAL") for r in candidate),
        "candidate_refusal_is_the_specific_interpolation_guard":all(
            r["message"]=="The literal endpoint contains a ConfigObj interpolation token."
            for r in candidate if r["outcome"]=="REJECTED_BEFORE_PROFILE"),
    }
    result=dict(status="PASS" if all(checks.values()) else "FAIL",scope="Actual exact pinned ConfigObj parser; native NVDA, Windows and capture NOT_RUN",
        configobj_revision="9c8a0a80c767bf8a3d6493ed01df6c351bddca42",configobj_version=__version__,
        configobj_module_sha256=hashlib.sha256((args.parser_root/"configobj/__init__.py").read_bytes()).hexdigest(),
        nvda_config_git_blob="c83a6eacca79658ed7da572f3b07ce09ee99200d",
        python=sys.version,cases_per_revision=len(values),checks=checks,results=results)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False,indent=2))
    return 0 if all(checks.values()) else 1
if __name__=="__main__":
    raise SystemExit(main())

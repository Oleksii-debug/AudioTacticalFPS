import hashlib,json,shutil,subprocess,sysconfig,time
from pathlib import Path
R=Path("/workspace/scratch/fc3f3d8214b3/final-product-reconciliation-20261204")
E=R/"final77-evidence";UV="/opt/codex/runtimes/codex-primary-runtime/dependencies/python/bin/uv"
source=Path("/workspace/scratch/fc3f3d8214b3/transport-canonical-20261204/venv/lib/python3.11/site-packages")
target=R/"final77-installed-venv/lib/python3.11/site-packages"
assert not list(source.glob("*.pth"))
excluded=[];copied=[]
for path in sorted(source.iterdir()):
 if path.name in {"carr_library","bootstrap","__pycache__"} or path.name.startswith("universal_research_library-"):
  excluded.append(path.name);continue
 dest=target/path.name
 assert not dest.exists(),str(dest)
 if path.is_dir():shutil.copytree(path,dest)
 else:shutil.copy2(path,dest)
 for inp in ([path] if path.is_file() else sorted(path.rglob("*"))):
  if inp.is_file():
   relative=inp.relative_to(source);out=target/relative
   b=inp.read_bytes();assert out.read_bytes()==b
   copied.append({"path":str(relative),"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest()})
assert "carr_library" in excluded and not (target/"carr_library").exists() and not (target/"bootstrap").exists()
rec={"method":"Fresh uv virtualenv; copy exact existing third-party tool dependencies after offline cache miss; application and bootstrap deliberately absent before installing final wheel.","source":str(source),"target":str(target),"excluded":excluded,"copied_files":copied,"copied_files_count":len(copied),"all_copied_bytes_exact":True,"source_environment_unmodified":True}
(E/"fresh-installed-dependency-copy.json").write_text(json.dumps(rec,indent=2)+"\n")
print(json.dumps({"copied_files":len(copied),"excluded":excluded}),flush=True)
def call(label,cmd,cwd=None):
 tick=time.monotonic()
 with (E/(label+".log")).open("wb") as f:p=subprocess.run(cmd,cwd=cwd,stdout=f,stderr=subprocess.STDOUT)
 b=(E/(label+".log")).read_bytes();r={"command":cmd,"cwd":str(cwd) if cwd else None,"exit_code":p.returncode,"elapsed_seconds":time.monotonic()-tick,"log_bytes":len(b),"log_sha256":hashlib.sha256(b).hexdigest()}
 (E/(label+"-execution.json")).write_text(json.dumps(r,indent=2)+"\n");print(json.dumps(r),flush=True)
 if p.returncode:raise SystemExit(p.returncode)
python=str(R/"final77-installed-venv/bin/python")
call("fresh-installed-dependency-identity",[UV,"pip","freeze","--python",python])
lines=(E/"fresh-installed-dependency-identity.log").read_text().splitlines()
expected=set((E/"fresh-installed-tool-requirements.txt").read_text().splitlines())
assert {x for x in lines if "==" in x}==expected
assert not any("universal-research-library" in x for x in lines)
call("wheel-build",[UV,"build","--offline","--wheel","--out-dir",str(R/"final77-dist")],R/"final-receiver/carr-library")
wheel=R/"final77-dist/universal_research_library-0.2.0.dev3-py3-none-any.whl";assert wheel.is_file()
call("wheel-install",[UV,"pip","install","--offline","--python",python,"--no-deps",str(wheel)])
call("fresh-installed-pip-check",[UV,"pip","check","--python",python])

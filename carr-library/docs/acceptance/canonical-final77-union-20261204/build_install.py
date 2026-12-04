import hashlib,json,subprocess,time
from pathlib import Path
R=Path("/workspace/scratch/fc3f3d8214b3/final-product-reconciliation-20261204")
E=R/"final77-evidence";UV="/opt/codex/runtimes/codex-primary-runtime/dependencies/python/bin/uv"
for suffix in [".log","-execution.json"]:
 old=E/("wheel-build"+suffix);new=E/("wheel-build-offline-cache-miss"+suffix)
 assert old.is_file() and not new.exists();old.rename(new)
constraints=E/"build-constraints.txt";constraints.write_text("setuptools==84.2.1\nwheel==0.48.0\n")
def call(label,cmd,cwd=None):
 tick=time.monotonic()
 with (E/(label+".log")).open("wb") as f:p=subprocess.run(cmd,cwd=cwd,stdout=f,stderr=subprocess.STDOUT)
 b=(E/(label+".log")).read_bytes();r={"command":cmd,"cwd":str(cwd) if cwd else None,"exit_code":p.returncode,"elapsed_seconds":time.monotonic()-tick,"log_bytes":len(b),"log_sha256":hashlib.sha256(b).hexdigest()}
 (E/(label+"-execution.json")).write_text(json.dumps(r,indent=2)+"\n");print(json.dumps(r),flush=True)
 if p.returncode:raise SystemExit(p.returncode)
python=str(R/"final77-installed-venv/bin/python")
call("wheel-build",[UV,"build","--python",python,"--no-python-downloads","--build-constraints",str(constraints),"--wheel","--out-dir",str(R/"final77-dist")],R/"final-receiver/carr-library")
wheel=R/"final77-dist/universal_research_library-0.2.0.dev3-py3-none-any.whl";assert wheel.is_file()
call("wheel-install",[UV,"pip","install","--offline","--python",python,"--no-deps",str(wheel)])
call("fresh-installed-pip-check",[UV,"pip","check","--python",python])

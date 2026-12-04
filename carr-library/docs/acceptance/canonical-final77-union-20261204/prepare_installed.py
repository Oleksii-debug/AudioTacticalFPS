import hashlib,json,os,subprocess,time
from pathlib import Path
R=Path("/workspace/scratch/fc3f3d8214b3/final-product-reconciliation-20261204")
E=R/"final77-evidence"; UV="/opt/codex/runtimes/codex-primary-runtime/dependencies/python/bin/uv"
source="/workspace/scratch/fc3f3d8214b3/transport-canonical-20261204/venv/bin/python"
target=R/"final77-installed-venv"
def call(label,cmd,cwd=None):
 tick=time.monotonic()
 with (E/(label+".log")).open("wb") as f:
  p=subprocess.run(cmd,cwd=cwd,stdout=f,stderr=subprocess.STDOUT)
 b=(E/(label+".log")).read_bytes()
 rec={"command":cmd,"cwd":str(cwd) if cwd else None,"exit_code":p.returncode,"elapsed_seconds":time.monotonic()-tick,"log_bytes":len(b),"log_sha256":hashlib.sha256(b).hexdigest()}
 (E/(label+"-execution.json")).write_text(json.dumps(rec,indent=2)+"\n")
 print(json.dumps(rec),flush=True)
 if p.returncode:raise SystemExit(p.returncode)
freeze=subprocess.run([UV,"pip","freeze","--python",source],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
(E/"source-tool-environment-freeze.txt").write_bytes(freeze.stdout)
(E/"source-tool-environment-freeze-stderr.txt").write_bytes(freeze.stderr)
packages=[line for line in freeze.stdout.decode().splitlines() if line and not line.lower().startswith("universal-research-library")]
assert len(packages)>50 and all("==" in line for line in packages)
requirements=E/"fresh-installed-tool-requirements.txt";requirements.write_text("\n".join(packages)+"\n")
assert not target.exists()
call("fresh-installed-venv",[UV,"venv","--offline","--python",source,str(target)])
call("fresh-installed-dependencies",[UV,"pip","install","--offline","--python",str(target/"bin/python"),"--no-deps","-r",str(requirements)])
call("wheel-build",[UV,"build","--offline","--wheel","--out-dir",str(R/"final77-dist")],R/"final-receiver/carr-library")
wheel=R/"final77-dist/universal_research_library-0.2.0.dev3-py3-none-any.whl"
assert wheel.is_file()
call("wheel-install",[UV,"pip","install","--offline","--python",str(target/"bin/python"),"--no-deps",str(wheel)])
call("fresh-installed-pip-check",[UV,"pip","check","--python",str(target/"bin/python")])

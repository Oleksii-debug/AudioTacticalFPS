import base64,csv,hashlib,importlib.util,io,json,subprocess,tomllib,zipfile
from pathlib import Path
R=Path("/workspace/scratch/fc3f3d8214b3/final-product-reconciliation-20261204")
E=R/"final-b6-evidence";repo=R/"final-b6-receiver";project=repo/"carr-library"
tree=subprocess.check_output(["git","write-tree"],cwd=repo,text=True).strip();assert tree=="d477eec0cdca271fdee9790b39f867d4c4f17882"
entries={}
for row in subprocess.check_output(["git","ls-files","-s","-z"],cwd=repo).split(b"\0"):
 if row:
  meta,name=row.split(b"\t",1);mode,sha,stage=meta.decode().split();assert stage=="0";entries[name.decode()]=(mode,"blob",sha)
spec=importlib.util.spec_from_file_location("_current_source_recipe",project/"packaging/source_wheel.py");module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
admitted,required=module._inventory(tomllib.loads((project/"pyproject.toml").read_text()),entries)
assert len(admitted)==552
python=[name for name in admitted if name.endswith(".py")];assert len(python)==480
wheel=R/"final-b6-dist/universal_research_library-0.2.0.dev3-py3-none-any.whl"
raw=wheel.read_bytes();rows=[];installed=R/"final-b6-installed-venv/lib/python3.11/site-packages"
with zipfile.ZipFile(wheel) as archive:
 names=archive.namelist();assert len(names)==len(set(names));assert archive.testzip() is None
 appnames={name for name in names if name.startswith(("carr_library/","bootstrap/")) and not name.endswith("/")}
 assert appnames==set(admitted)
 for dest,source in sorted(admitted.items()):
  b=(repo/source).read_bytes();oid=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
  assert oid==entries[source][2]
  assert archive.read(dest)==b and (installed/dest).read_bytes()==b
  rows.append({"path":dest,"source_path":source,"source_blob":oid,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest()})
 record=next(x for x in names if x.endswith(".dist-info/RECORD"));listed=list(csv.reader(io.StringIO(archive.read(record).decode())))
 assert {x[0] for x in listed}==set(names)
 for name,digest,size in listed:
  if name==record:assert not digest and not size;continue
  b=archive.read(name);assert int(size)==len(b)
  assert digest=="sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("=")
installed_python=sorted(str(x.relative_to(installed)) for package in ["carr_library","bootstrap"] for x in (installed/package).rglob("*.py"))
assert installed_python==sorted(python)
assert not (installed/"bootstrap/semantic_compat").exists()
identity=subprocess.check_output([str(R/"final-b6-installed-venv/bin/python"),"-I","-B","-c","import carr_library,bootstrap,json,sys;print(json.dumps(dict(executable=sys.executable,prefix=sys.prefix,application=carr_library.__file__,bootstrap=bootstrap.__file__,version=sys.version)))"],text=True)
proof={"source_base":"b6b1ecfc4654e1d9689a0ad16c58fb509aead7df","source_index_tree":tree,"wheel":wheel.name,"wheel_bytes":len(raw),"wheel_sha256":hashlib.sha256(raw).hexdigest(),"crc_all_members":True,"wheel_record_all_members_verified":True,"payload_source_and_installed_bytes_all_exact":True,"payload_files":len(admitted),"python_files":len(python),"application_python":sum(x.startswith("carr_library/") for x in python),"bootstrap_python":sum(x.startswith("bootstrap/") for x in python),"installed_identity":json.loads(identity),"files":rows}
(E/"wheel-identity.json").write_text(json.dumps(proof,indent=2)+"\n")
print(json.dumps({k:v for k,v in proof.items() if k!="files"},indent=2))

from pathlib import Path
import ast, hashlib, json, re, shutil, subprocess, sys, yaml
root=Path('/workspace/scratch/e28fef40c29c/owner-bootstrap-work')
head='89b4ab69fd6037d807906e29f10bd61341b8647b'
def git(*args): return subprocess.check_output(['git',*args],cwd=root).decode().strip()
assert git('rev-parse','HEAD')==head
assert not git('status','--porcelain')
selected=['packaging/setup_owner.py','packaging/build_owner_bootstrap.py','tests/packaging/test_owner_bootstrap.py','scripts/windows_owner_semantic_smoke.py']
files={}
for relative in selected:
    path=root/'carr-library'/relative
    raw=path.read_bytes()
    compile(raw,str(path),'exec')
    blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    assert blob==git('rev-parse',head+':carr-library/'+relative)
    files[relative]=dict(git_blob=blob,sha256=hashlib.sha256(raw).hexdigest())
tree=ast.parse((root/'carr-library/packaging/setup_owner.py').read_bytes())
wanted={'relation','register_voice','select_language','acquire_model','verify_model','integrity'}
embedded={}
for node in ast.walk(tree):
    if isinstance(node,ast.Assign):
        names=[target.id for target in node.targets if isinstance(target,ast.Name)]
        for name in names:
            if name in wanted:
                program=ast.literal_eval(node.value)
                assert isinstance(program,str) and name not in embedded
                compile(program,'setup_owner.py:'+name,'exec')
                embedded[name]=hashlib.sha256(program.encode()).hexdigest()
assert set(embedded)==wanted
workflow_path=root/'.github/workflows/res14-owner-bootstrap.yml'
workflow_raw=workflow_path.read_bytes()
workflow=yaml.safe_load(workflow_raw)
jobs=workflow['jobs']
source=jobs['source']
owner=next(job for job in jobs.values() if job.get('name')=='Actual owner CMD / separately qualified application')
source_gates=[step for step in source['steps'] if 'run' in step]
assert len(source_gates)==3
owner_names={step.get('name'):step for step in owner['steps']}
for step in source_gates:
    assert step['run']==owner_names[step['name']]['run'],step['name']
workflow_python=[]
for job_name,job in jobs.items():
    for step in job['steps']:
        run=step.get('run','')
        for index,(variable,program) in enumerate(re.findall(r"\$(\w+)\s*=\s*@'\n(.*?)\n'@",run,re.S)):
            name=job_name+':'+step.get('name','')+':'+variable+':'+str(index)
            compile(program,name,'exec')
            workflow_python.append(name)
assert len(workflow_python)==7,workflow_python
app='a78ce815b687c8fbf1bcdf6c3749dcfe26be78d7'
run='47038165796'
assert app in workflow['env']['APPLICATION_SHA']
assert run in workflow['env']['QUALIFICATION_RUN']
event=workflow.get('on',workflow.get(True))
inputs=event['workflow_dispatch']['inputs']
assert str(inputs['application_sha']['default'])==app
assert str(inputs['qualification_run']['default'])==run
assert owner['timeout-minutes']==165
admission=owner_names['Admit the exact successful application run before obtaining its artifact']
assert admission['timeout-minutes']==65
assert '[Diagnostics.Stopwatch]::StartNew()' in admission['run']
assert '3600 - $wait.Elapsed.TotalSeconds' in admission['run']
assert 'github.ref' in workflow['concurrency']['group']
cmd=(root/'carr-library/packaging/SetupResonance.cmd.in').read_bytes()
assert cmd.count(b'__RECIPE_SHA256__')==1
assert cmd.count(b'\r\n')==24 and cmd.replace(b'\r\n',b'').count(b'\n')==0
decoded=cmd.decode('utf-8')
assert max(map(len,decoded.splitlines()))<7000
expanded=cmd.replace(b'__RECIPE_SHA256__',b'a'*64)
assert max(map(len,expanded.splitlines()))<8191
assert max(len(line.encode('utf-16-le'))//2 for line in expanded.decode('utf-8').splitlines())<8191
subprocess.run(['git','-c','core.whitespace=cr-at-eol','diff','--check','a4f2ac9101480a661dd546fe18414b117c7e4499',head],cwd=root,check=True)
assert not git('status','--porcelain')
previous='a4f2ac9101480a661dd546fe18414b117c7e4499'
assert git('diff','--name-only',previous,head)=='.github/workflows/res14-owner-bootstrap.yml'
original=subprocess.check_output(['git','show',previous+':.github/workflows/res14-owner-bootstrap.yml'],cwd=root)
assert workflow_raw.count(app.encode())==2 and workflow_raw.count(run.encode())==2
reversed_pins=workflow_raw.replace(app.encode(),b'a3979875c662f7ce0392317e066ef2e064a2858f').replace(run.encode(),b'47021224876')
assert reversed_pins==original
assert b"$desktop = @'" not in workflow_raw
record=dict(status='PASS',source_suite_repeated=False,unchanged_source_suite_commit=previous,only_four_workflow_pin_lines_changed=True,qualification='Linux static source compilation and structured workflow checks',bootstrap_commit=head,tree=git('rev-parse','HEAD^{tree}'),python=sys.version,yaml=yaml.__version__,python_files=files,embedded_python=embedded,workflow_python=workflow_python,identical_source_gates=[step['name'] for step in source_gates],application_commit=app,qualification_run=run,cmd=dict(lines=24,source_max_characters=max(map(len,decoded.splitlines())),source_max_utf8_bytes=max(map(len,cmd.splitlines())),expanded_max_utf8_bytes=max(map(len,expanded.splitlines())),sha256=hashlib.sha256(cmd).hexdigest()),workflow_sha256=hashlib.sha256(workflow_raw).hexdigest(),powershell_path=shutil.which('pwsh'),native_powershell_parser='NOT_RUN',actual_windows_bootstrap='NOT_RUN')
output=Path('/workspace/scratch/e28fef40c29c/evidence/owner-bootstrap-89b4ab6-static/static-checks.json')
with output.open('x',encoding='utf-8',newline='\n') as stream: json.dump(record,stream,indent=2,ensure_ascii=False); stream.write('\n')
print(json.dumps(record,indent=2,ensure_ascii=False))


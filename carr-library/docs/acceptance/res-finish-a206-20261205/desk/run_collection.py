import json,os,subprocess,sys
from pathlib import Path
phase=sys.argv[1]
product=Path('/home/agent/resonance-a206621fda80/desk-id-fix/carr-library')
evidence=Path('/workspace/scratch/a206621fda80/desk-id-evidence')
output=evidence/phase
suite=product/'tests/reader/test_res02_desk_admission.py'
env=dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join((str(product/'src'),str(product))),PYTHONDONTWRITEBYTECODE='1',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',ORT_DISABLE_TELEMETRY='1')
for key in ('PYTEST_ADDOPTS','PYTEST_PLUGINS','PYTEST_CURRENT_TEST'):
    env.pop(key,None)
commands=[
    ('preflight',[sys.executable,'-B',str(product/'scripts/ci_audio_check.py'),'--collect-only','-qq','-p','no:cacheprovider','-o','addopts=','--',str(suite)]),
    ('nodeids',[sys.executable,'-B',str(evidence/'collect_ids.py'),str(output/'nodeids.json'),str(suite)]),
]
receipts=[]
for label,command in commands:
    with (output/(label+'.log')).open('wb') as log:
        result=subprocess.run(command,cwd=output,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=60)
    receipts.append(dict(kind=label,command=command,cwd=str(output),exit=result.returncode))
(output/'commands.json').write_text(json.dumps(receipts,indent=2)+'\n')
print(json.dumps(receipts,indent=2))
print((output/'audio-ci-results/audio-collection.json').read_text())
rows=json.loads((output/'nodeids.json').read_text())
print(json.dumps([r for r in rows if 'test_invalid_digest_is_not_transferred_to_python' in r['test_function']],indent=2))

"""Invoke the existing synthetic bundle test once, retaining both guide hashes before fixture cleanup."""
import hashlib, importlib.util, json, sys, traceback
from pathlib import Path
root=Path.cwd()
test='tests/packaging/test_windows_bundle.py'
spec=importlib.util.spec_from_file_location('documentation_receipt_case',root/test)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
method='test_complete_bundle_verifies_without_network'
case=module.WindowsBundleTests(method)
receipt={'source':'b30bccb01bda88e9bef2d918b3357ab521e01340','case':test+'::WindowsBundleTests::'+method,'qualifier':'Existing synthetic wheel fixture. Verify exact staged bytes and sealed SHA-256 for both guides before cleanup.','native_windows':False,'model_execution':False}
try:
 case.setUp()
 getattr(case,method)()
 manifest=json.loads((case.output/'bundle-manifest.json').read_bytes())
 guides={}
 for name in ['START_UK.txt','START_V3_UK.txt']:
  staged=(case.output/name).read_bytes()
  original=(root/'docs'/name).read_bytes()
  assert staged==original
  digest=hashlib.sha256(staged).hexdigest()
  assert manifest['files'][name]==digest
  guides[name]={'bytes':len(staged),'sha256':digest,'matches_source_bytes':True,'matches_sealed_manifest':True}
 receipt.update(status='PASS',guides=guides,existing_fixture_tamper_case='Existing unrelated SAPI4 guide modification rejected by install_windows.verify.')
except BaseException:
 receipt.update(status='FAIL',error=traceback.format_exc())
 raise
finally:
 case.doCleanups()
 out=root.parent/'bundle-check.json'
 out.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
 print(json.dumps(receipt,ensure_ascii=False))

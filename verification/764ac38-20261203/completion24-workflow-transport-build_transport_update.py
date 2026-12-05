from __future__ import annotations
import ast
import hashlib
import json
from pathlib import Path
import pprint
import shutil

BASE = Path('/tmp/resonance-shutdown-consumers-764ac38/staged')
ROOT = Path('/tmp/resonance-workflow-transport-764ac38')
OLD = ROOT / 'baseline'
NEW = ROOT / 'staged'
OLD.mkdir(exist_ok=True)
NEW.mkdir(exist_ok=True)
for path in BASE.iterdir():
    if path.is_file():
        for dest in (OLD / path.name, NEW / path.name):
            if dest.exists():
                raise RuntimeError('Preparation destination already exists: ' + str(dest))
            shutil.copyfile(path, dest)

def identity(raw):
    return {'blob': hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest(),
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

changes = {}
def replace(text, before, after, label, edits):
    if text.count(before) != 1 or after in text:
        raise RuntimeError('Nonunique transform: ' + label)
    edits.append({'label': label, 'before': before, 'after': after})
    return text.replace(before, after)

def save(name, text, edits):
    original = (OLD / name).read_text(encoding='utf-8')
    inverse = text
    for item in reversed(edits):
        if inverse.count(item['after']) != 1:
            raise RuntimeError('Nonunique inverse: ' + name + ':' + item['label'])
        inverse = inverse.replace(item['after'], item['before'])
    if inverse != original:
        raise RuntimeError('Whole source inverse differs: ' + name)
    raw = text.encode('utf-8')
    (NEW / name).write_bytes(raw)
    changes[name] = {'old': identity(original.encode('utf-8')), 'new': identity(raw),
                     'transforms': edits, 'whole_inverse_byte_exact': True}
    return identity(raw)

workflow_before = '''    require(workflow["type"] == "file" and workflow["path"] == WORKFLOW
            and workflow["sha"] == producer["workflow_blob"] and workflow["encoding"] == "base64",
            "The installed producer workflow is not in the admitted commit.")
'''
workflow_after = '''    require(type(workflow) is dict and set(workflow) ==
                {"content", "encoding", "sha", "display_url", "display_title"}
            and workflow["display_url"] == "https://github.com/" + REPOSITORY
                + "/blob/" + actual["qualifier"] + "/" + WORKFLOW
            and workflow["display_title"] == WORKFLOW.rsplit("/", 1)[-1]
            and workflow["sha"] == producer["workflow_blob"]
            and workflow["encoding"] == "base64" and type(workflow["content"]) is str,
            "The complete actual fetch_file response does not bind the immutable workflow.")
'''
metadata_name = 'execution_metadata_page1.py'
metadata = (OLD / metadata_name).read_text(encoding='utf-8')
edits = []
metadata = replace(metadata, workflow_before, workflow_after, 'actual structured workflow predicate', edits)
metadata_pin = save(metadata_name, metadata, edits)

name = 'recover_installed_owner_zip.py'
source = (OLD / name).read_text(encoding='utf-8')
edits = []
source = replace(source,
    'The original GitHub artifact and five unchanged MCP GitHub response bodies are\ninputs.',
    'The original GitHub artifact, four unchanged MCP fetch response texts and one\nlossless JSON serialization of the actual fetch_file structured result are inputs.',
    'truthful transport description', edits)
source = replace(source, 'resonance-madlad7-v2-direct-local-zip-inputs/1',
                 'resonance-madlad7-v2-direct-local-zip-inputs/2', 'input schema representation version', edits)
source = replace(source, 'resonance-madlad7-v2-direct-local-original-zip/1',
                 'resonance-madlad7-v2-direct-local-original-zip/2', 'result schema representation version', edits)
old_metadata = changes[metadata_name]['old']
for key in ('blob', 'bytes', 'sha256'):
    source = replace(source, str(old_metadata[key]), str(metadata_pin[key]), 'metadata derived ' + key, edits)
source = replace(source,
    '    """Derive reviewed REST paths and collection selection; keep original predicates."""',
    '    """Derive exact REST reads and authentic fetch_file workflow representation."""',
    'metadata derivation description', edits)
tree = ast.parse(source)
function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'rest_metadata_validator')
assignment = next(n for n in function.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == 'transforms' for t in n.targets))
lines = source.splitlines(keepends=True)
old_assignment = ''.join(lines[assignment.lineno - 1:assignment.end_lineno])
transforms = ast.literal_eval(assignment.value) + ((workflow_before, workflow_after),)
new_assignment = '    transforms = ' + pprint.pformat(transforms, width=110, sort_dicts=False).replace('\n', '\n    ') + '\n'
source = replace(source, old_assignment, new_assignment, 'six exact metadata transforms', edits)
source = replace(source, 'A metadata change escaped the five declared regions.',
                 'A metadata change escaped the six declared regions.', 'six inverse regions', edits)
manifest_before = '''        require(type(item) is dict and set(item) ==
                    {"path", "bytes", "sha256", "tool", "requested_url", "representation"}
                and item["path"] == "api/" + name + ".json"
                and item["tool"] == "mcp__codex_apps__github_fetch"
                and item["requested_url"] == helper.API + request_path
                and item["representation"] == "UNCHANGED_MCP_RESPONSE_TEXT",
                "An original API document has another request or representation.")
'''
manifest_after = '''        if name == "workflow":
            require(type(item) is dict and set(item) ==
                        {"path", "bytes", "sha256", "tool", "arguments", "representation"}
                    and item["path"] == "api/workflow.json"
                    and item["tool"] == "mcp__codex_apps__github_fetch_file"
                    and item["arguments"] == {"repository_full_name": helper.REPOSITORY,
                        "path": helper.WORKFLOW, "ref": actual["qualifier"], "encoding": "base64"}
                    and item["representation"] == "LOSSLESS_MCP_FETCH_FILE_STRUCTURED_CONTENT_JSON",
                    "The original workflow connector object has another request or representation.")
        else:
            require(type(item) is dict and set(item) ==
                        {"path", "bytes", "sha256", "tool", "requested_url", "representation"}
                    and item["path"] == "api/" + name + ".json"
                    and item["tool"] == "mcp__codex_apps__github_fetch"
                    and item["requested_url"] == helper.API + request_path
                    and item["representation"] == "UNCHANGED_MCP_RESPONSE_TEXT",
                    "An original API document has another request or representation.")
'''
source = replace(source, manifest_before, manifest_after, 'separate actual workflow tool arguments', edits)
source = replace(source,
    '            # Exact original MCP document source; no HTTP object or response is simulated.',
    '            # Four exact fetch texts and the unmodified fetch_file object; no REST envelope is simulated.',
    'truthful input object comment', edits)
source = replace(source,
    '''        # Original predicates remain exact; only the declared REST paths/tree view
        # and complete-list unique artifact selection are derived. Raw documents
        # remain whole and unchanged, including the full artifact collection.
''',
    '''        # Run/job/artifact/commit predicates remain exact apart from the declared
        # REST paths/tree view and complete-list selection. Workflow membership uses
        # the authentic fetch_file immutable URL, SHA and complete base64 source.
        # All four response texts and the full structured object are retained.
''', 'truthful workflow derivation scope', edits)
source = replace(source, '"api_document_source": "UNCHANGED_MCP_GITHUB_FETCH_RESPONSE_TEXT"',
                 '"api_document_source": "UNCHANGED_MCP_FETCH_TEXT_AND_LOSSLESS_FETCH_FILE_OBJECT"',
                 'mixed original provenance label', edits)
adapter_pin = save(name, source, edits)

name = 'restore_installed_originals.js'
source = (OLD / name).read_text(encoding='utf-8')
edits = []
for oldpin, newpin, label in ((changes['recover_installed_owner_zip.py']['old'], adapter_pin, 'adapter'),
                              (old_metadata, metadata_pin, 'metadata')):
    for key in ('blob', 'bytes', 'sha256'):
        source = replace(source, str(oldpin[key]), str(newpin[key]), label + ' ' + key, edits)
source = replace(source, 'resonance-madlad7-v2-direct-local-original-zip/1',
                 'resonance-madlad7-v2-direct-local-original-zip/2', 'result schema representation version', edits)
source = replace(source, 'resonance-madlad7-v2-direct-local-zip-inputs/1',
                 'resonance-madlad7-v2-direct-local-zip-inputs/2', 'input schema representation version', edits)
source = replace(source, '"UNCHANGED_MCP_GITHUB_FETCH_RESPONSE_TEXT"',
                 '"UNCHANGED_MCP_FETCH_TEXT_AND_LOSSLESS_FETCH_FILE_OBJECT"',
                 'mixed original provenance label', edits)
source = replace(source, ' const {check,eq}=U, {parseOriginalJSON,originalText}=originalUtils;',
                 ' const {check,eq}=U, {parseOriginalJSON,originalText,strictBase64}=originalUtils;',
                 'unchanged strict base64 utility access', edits)
bridge_before = '''  eq(input.tool,"mcp__codex_apps__github_fetch","real API tool origin");
  eq(input.representation,"UNCHANGED_MCP_RESPONSE_TEXT","no invented raw HTTP representation");
  const raw=readExact(target(input.path,root),wanted,MiB);
  helperViews[input.path]=parseOriginalJSON(originalText(raw,"utf-8")).value;
'''
bridge_after = '''  if(name==="workflow"){
   eq(Object.keys(input).sort(),["arguments","bytes","path","representation","sha256","tool"],"complete workflow provenance fields");
   eq(input.tool,"mcp__codex_apps__github_fetch_file","actual file connector origin");
   eq(input.arguments,{repository_full_name:"Oleksii-debug/AudioTacticalFPS",
     path:expectedAuthority.producer.workflow_path,ref:expectedAuthority.actual.qualifier,encoding:"base64"},
     "exact immutable workflow file request");
   eq(input.representation,"LOSSLESS_MCP_FETCH_FILE_STRUCTURED_CONTENT_JSON","truthful full connector object serialization");
  }else{
   eq(input.tool,"mcp__codex_apps__github_fetch","real API tool origin");
   eq(input.representation,"UNCHANGED_MCP_RESPONSE_TEXT","no invented raw HTTP representation");
  }
  const raw=readExact(target(input.path,root),wanted,MiB);
  const value=parseOriginalJSON(originalText(raw,"utf-8")).value;
  if(name==="workflow"){
   eq(Object.keys(value).sort(),["content","display_title","display_url","encoding","sha"],"whole actual file connector shape");
   eq(value.display_url,"https://github.com/Oleksii-debug/AudioTacticalFPS/blob/"+
      expectedAuthority.actual.qualifier+"/"+expectedAuthority.producer.workflow_path,"immutable returned workflow URL");
   eq(value.display_title,expectedAuthority.producer.workflow_path.split("/").at(-1),"returned workflow title");
   eq(value.encoding,"base64","actual returned workflow encoding");
   eq(value.sha,expectedAuthority.producer.workflow_blob,"returned workflow Git identity");
   check(typeof value.content==="string","complete actual workflow base64 text");
   const source=Buffer.from(strictBase64(value.content.replace(/[ \\t\\r\\n\\f\\v]/g,"")));
   check(source.length>0&&source.length<=256*1024,"complete bounded workflow bytes");
   eq(gid(source),expectedAuthority.producer.workflow_blob,"independent complete workflow Git hash");
   eq(report.api.workflow,{blob:gid(source),...identity(source)},"independent whole workflow bytes and SHA256");
  }
  helperViews[input.path]=value;
'''
source = replace(source, bridge_before, bridge_after, 'independent actual connector object and source verification', edits)
bridge_pin = save(name, source, edits)

name = 'invoke_installed_integrity.js'
source = (OLD / name).read_text(encoding='utf-8')
edits = []
for file, newpin in (('recover_installed_owner_zip.py', adapter_pin),
                     ('restore_installed_originals.js', bridge_pin),
                     (metadata_name, metadata_pin)):
    for key in ('blob', 'bytes', 'sha256'):
        source = replace(source, str(changes[file]['old'][key]), str(newpin[key]), file + ' ' + key, edits)
save(name, source, edits)

unchanged = {}
for path in OLD.iterdir():
    if path.name not in changes:
        raw = path.read_bytes()
        if raw != (NEW / path.name).read_bytes():
            raise RuntimeError('An unrelated source changed: ' + path.name)
        unchanged[path.name] = identity(raw)

proof = {'schema': 'resonance-installed-workflow-connector-representation-update/1',
         'status': 'SOURCE_PREPARATION_ONLY',
         'reason': 'github_fetch contents returns decoded file text; the purpose-built fetch_file returns the genuine complete base64 structured object with immutable URL and Git SHA.',
         'workflow_original_structured_object': identity((ROOT / 'originals/workflow-fetch-file-structured.json').read_bytes()),
         'whole_connector_return': identity((ROOT / 'originals/workflow-fetch-file-full-connector.json').read_bytes()),
         'changed_local_data_sources': changes, 'unchanged_sources': unchanged,
         'raw_rest_workflow_envelope_manufactured': False,
         'private_ci_helper_or_native_sources_changed': False,
         'native_model_source_tests_or_acceptance_executed': False,
         'future_actual_success_and_complete_reviews_required': True}
(ROOT / 'transport-transform-proof.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'changed': {n: v['new'] for n, v in changes.items()},
                  'unchanged': unchanged,
                  'proof': identity((ROOT / 'transport-transform-proof.json').read_bytes())}, indent=2))

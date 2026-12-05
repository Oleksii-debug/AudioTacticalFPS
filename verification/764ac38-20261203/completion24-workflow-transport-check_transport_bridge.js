"use strict";
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto"),assert=require("node:assert/strict");
const root="/tmp/resonance-workflow-transport-764ac38",staged=path.join(root,"staged");
const bridge=fs.readFileSync(path.join(staged,"restore_installed_originals.js"),"utf8");
const invoker=fs.readFileSync(path.join(staged,"invoke_installed_integrity.js"),"utf8");
new Function("require",bridge);new Function("require","__dirname","process",invoker);
const audit=JSON.parse(fs.readFileSync(path.join(staged,"installed_data_audit.json"),"utf8"));
const originalUtils=new Function(audit.programs.find(p=>p.name==="original_decoding_and_lexemes").source)();
const check=(value,label)=>assert.ok(value,label),eq=(actual,expected,label)=>assert.deepEqual(JSON.parse(JSON.stringify(actual)),JSON.parse(JSON.stringify(expected)),label);
const identity=raw=>({bytes:raw.length,sha256:crypto.createHash("sha256").update(raw).digest("hex")});
const gid=raw=>crypto.createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex");
const expectedAuthority={actual:{qualifier:"1219121569a63db6ded6cef8d45a8ae95dc2383a"},
 producer:{workflow_path:".github/workflows/resonance-madlad7-v2-installed-owner.yml",workflow_blob:"e976487536f4d4f47e0e1011c59279af3bdde95d"}};
const originalRaw=fs.readFileSync(path.join(root,"originals/workflow-fetch-file-structured.json"));
const original=originalUtils.parseOriginalJSON(originalUtils.originalText(originalRaw,"utf-8")).value;
const source=fs.readFileSync(path.join(staged,"owner-caller.yml"));
const report={api:{workflow:{blob:gid(source),...identity(source)}}};
const begin='  if(name==="workflow"){\n   eq(Object.keys(value).sort()',end='\n  helperViews[input.path]=value;';
assert.equal(bridge.split(begin).length,2);assert.equal(bridge.split(end).length,2);
const block=bridge.slice(bridge.indexOf(begin),bridge.indexOf(end));
const verify=new Function("name","value","expectedAuthority","report","check","eq","strictBase64","gid","identity",block);
function run(value){verify("workflow",value,expectedAuthority,report,check,eq,originalUtils.strictBase64,gid,identity);}
run(original);
const mutations=[];
for(const [label,field,value] of [
 ["wrong immutable ref","display_url",original.display_url.replace(expectedAuthority.actual.qualifier,"0".repeat(40))],
 ["wrong path","display_url",original.display_url+".changed"],
 ["wrong title","display_title","another.yml"],
 ["wrong declared Git","sha","0".repeat(40)],
 ["wrong encoding","encoding","utf-8"],
 ["complete valid base64 but wrong bytes","content","eA=="],
 ["invalid base64","content",original.content+"!"],
 ["non-string content","content",["not","original"]],
 ["invented REST field","type","file"]
]){const candidate=structuredClone(original);candidate[field]=value;assert.throws(()=>run(candidate));mutations.push({label,result:"REFUSED"});}
const result={schema:"resonance-workflow-connector-js-representation-controls/1",status:"PASS_LOCAL_DATA_REPRESENTATION_ONLY",
 scope:"Exact isolated new workflow bridge branch, actual immutable connector object and existing strict base64 utility; no complete recovery/native fixture.",
 actual_workflow_object_and_full_source_hash:"PASS",javascript_source_syntax:"PASS",mutation_controls:mutations,
 complete_recovery_native_model_tests_or_acceptance_executed:false};
fs.writeFileSync(path.join(root,"javascript-representation-controls.json"),JSON.stringify(result,null,2)+"\n",{flag:"wx"});
console.log(JSON.stringify(result,null,2));

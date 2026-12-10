async function q3CustodyIntakeOne(role,id,ctx){
const {tools,load,store}=ctx, repo="Oleksii-debug/AudioTacticalFPS",base="carr-library/docs/release-control/evidence/plan6-first-qwen3-resource-6306-20261209/";
const state=load("q3custody_intake_state");if(state.roles_completed.includes(role))throw Error("Already preserved "+role);
const j=JSON.parse(load("q3custody_jobs_latest_raw")).jobs.find(x=>x.id===id);
if(!j||j.status!=="completed"||j.conclusion!=="success"||j.run_id!==state.custody_run||j.run_attempt!==1||j.head_sha!==state.custody_source||j.name!=="Preserve original "+role)throw Error("Wrong completed custody job");
const api=new Function(load("q3custody_js_unsealed")+"\n"+load("q3custody_bundle_builder_unsealed")+"\n"+load("q3custody_preservation_builder")+";return {decodeQwen3ResourceCustodyLog,buildQwen3ResourceReviewBundle,qwen3_resourcePreservationDocuments,sha256String,utf8Bytes,strictJSON};")();
const response=await tools.mcp__codex_apps__github_fetch_workflow_job_logs({repo_full_name:repo,job_id:id});
const raw=response.structuredContent.content;
store("q3custody_active_raw_log",{role,id,raw});
const d=api.decodeQwen3ResourceCustodyLog(raw,load("q3custody_manifest_raw"),role,{custody_source:state.custody_source,custody_run:state.custody_run});
d.custody_job_id=id;
if(role==="regression-v2")store("q3custody_priority_v2_members",d.members.filter(m=>m.path.startsWith("actual/case-09/")||["actual/result.json","independent-mechanical.json"].includes(m.path)));
const docs=api.qwen3_resourcePreservationDocuments(d,raw,role,null);
const isCohort=role.startsWith("regression-"),bundle=isCohort?api.buildQwen3ResourceReviewBundle(d):null;
const lines=raw.split(/\r?\n/).map(s=>s.replace(/^\ufeff/,"").replace(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[.]\d+Z /,"")),controls=[];
function take(s){try{const x=api.strictJSON(s);if(x&&["res11-qwen3-resource-custody-self-tests/1","res11-qwen3-resource-cloud-custody-controls/1"].includes(x.schema))controls.push(x);}catch{}}
for(let i=0;i<lines.length;i++){if(lines[i].startsWith("{")&&lines[i]!=="{")take(lines[i]);if(lines[i]==="{"){for(let k=i+1;k<Math.min(lines.length,i+101);k++)if(lines[k]==="}"){take(lines.slice(i,k+1).join("\n"));break;}}}
if(controls.length!==2||controls.some(x=>x.status!=="PASS")||!controls.some(x=>x.passed===47)||!controls.some(x=>x.passed===43))throw Error("Native controls failed");
const controlDoc={path:base+"custody/native-controls/"+role+".json",content:JSON.stringify({schema:"res11-qwen3-resource-original-native-controls/1",custody_source:d.custody_source,custody_run:d.custody_run,custody_job_id:id,role,controls,status:"PASS",model_calls:0,evaluation_calls:0},null,2)+"\n"};
let bundlePin=null;
if(bundle){const br=JSON.stringify(bundle,null,2)+"\n";const r=await tools.mcp__codex_apps__github_create_blob({repository_full_name:repo,encoding:"utf-8",content:br});bundlePin={bytes:api.utf8Bytes(br).length,sha256:api.sha256String(br),blob:r.structuredContent.sha};store("q3custody_bundle_"+role,{raw:br,pin:bundlePin});}
const zr=await tools.mcp__codex_apps__github_create_blob({repository_full_name:repo,encoding:"base64",content:d.original_zip.base64});
const lr=await tools.mcp__codex_apps__github_create_blob({repository_full_name:repo,encoding:"utf-8",content:raw});
const textDocs=[...docs.slice(1),controlDoc];
const entries=[{path:base+"originals/"+role+".zip",mode:"100644",type:"blob",sha:zr.structuredContent.sha},{path:base+"custody/logs/"+role+".log",mode:"100644",type:"blob",sha:lr.structuredContent.sha},...textDocs.map(x=>({path:x.path,mode:"100644",type:"blob",content:x.content}))];
if(bundlePin)entries.push({path:base+"review-bundles/"+role+".json",mode:"100644",type:"blob",sha:bundlePin.blob});
const tr=await tools.mcp__codex_apps__github_create_tree({repository_full_name:repo,base_tree_sha:state.archive_tree,tree_elements:entries});
const cr=await tools.mcp__codex_apps__github_create_commit({repository_full_name:repo,parent_sha:state.archive_parent,tree_sha:tr.structuredContent.sha,message:"Preserve qwen3_resource first original "+role+" bytes and evidence"});
const pin={role,custody_job:id,status:d.status,original_artifact_id:d.intake.id,zip:{bytes:d.original_zip.bytes,sha256:d.original_zip.sha256,blob:zr.structuredContent.sha},log:{bytes:api.utf8Bytes(raw).length,sha256:d.raw_log_sha256,blob:lr.structuredContent.sha},original_members:d.intake.inspection.members,original_uncompressed_bytes:d.intake.inspection.uncompressed_bytes,selected_members:d.members.length,bundle:bundlePin,documents:textDocs.map(x=>({path:x.path,bytes:api.utf8Bytes(x.content).length,sha256:api.sha256String(x.content)})),semantic_review:"NOT_ASSESSED",checkpoint_commit:cr.structuredContent.sha,original_top_level_members:d.members.filter(x=>!x.path.includes("/")).map(x=>({path:x.path,bytes:x.bytes,sha256:x.sha256,crc32:x.crc32}))};
if(bundle){
 const original=bundle.original_cohort_result,me=bundle.original_mechanical_receipt_summary,count=kind=>d.members.filter(m=>new RegExp("^actual/case-\\d\\d/"+kind+"\\.json$").test(m.path)).length;
 pin.cohort={status:original.status,model_calls:original.model_calls,automatic_passes:original.automatic_passes,backup_restore:original.backup_restore,fixture_sha256:original.fixture_sha256,policy_sha256:original.policy_sha256,request_count:count("request"),response_count:count("response"),saved_draft_count:count("draft"),mechanical_counts:me.counts,mechanical_verdict:me.mechanical_verdict,case_statuses:bundle.cases.map(x=>({ordinal:x.ordinal,id:x.case_id,draft_status:x.original_draft_status,original_result_status:x.original_result?.status,model_calls:x.original_result?.model_calls,notebook_reopen:x.original_result?.notebook_reopen,original_bytes_unchanged:x.original_result?.original_bytes_unchanged}))};
}
if(role==="aggregate")store("q3custody_aggregate_original_members",d.members.map(x=>({path:x.path,text:x.text,bytes:x.bytes,sha256:x.sha256,crc32:x.crc32})));
state.archive_parent=cr.structuredContent.sha;state.archive_tree=tr.structuredContent.sha;state.roles_completed.push(role);state.role_pins.push(pin);store("q3custody_intake_state",state);store("q3custody_active_raw_log",null);
return {role,commit:cr.structuredContent.sha,tree:tr.structuredContent.sha,zip:pin.zip,log:pin.log,members:pin.original_members,uncompressed_bytes:pin.original_uncompressed_bytes,selected_members:pin.selected_members,bundle:pin.bundle,cohort:pin.cohort&&{status:pin.cohort.status,model_calls:pin.cohort.model_calls,automatic_passes:pin.cohort.automatic_passes,backup_restore:pin.cohort.backup_restore,counts:pin.cohort.mechanical_counts}};
}
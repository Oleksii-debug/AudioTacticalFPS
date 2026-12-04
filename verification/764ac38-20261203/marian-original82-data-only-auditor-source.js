/* Read-only independent original238de data audit. Arguments are the recovered public original report, UTF-8 SHA256/byte helpers, frozen32 cases, and explicit APP/qualifier/model identities. It retains original FAIL and requires absent later gates. It performs no network, file writes, process launch, model import or inference. */
function auditMarianObserved82(full,sha256,utf8,cases,expected){
 const need=(x,m)=>{if(!x)throw Error(m);};
 const canon=x=>x&&typeof x==="object"?Array.isArray(x)?x.map(canon):Object.fromEntries(Object.keys(x).sort().map(k=>[k,canon(x[k])])):x;
 const eq=(a,b)=>JSON.stringify(canon(a))===JSON.stringify(canon(b));
 const texts=full.retained_original_text,files=full.files,checks=[];
 for(const [path,text]of Object.entries(texts)){const row=files[path];need(row&&utf8(text).length===row.bytes&&sha256(text)===row.sha256,"Retained original hash: "+path);checks.push({path,...row});}
 const parse=path=>{need(typeof texts[path]==="string","Missing original: "+path);return JSON.parse(texts[path].replace(/^\uFEFF/,""));};
 const runtime=parse("native/run/matrix/runtime-evidence.json");
 const q=full.selected_original_child_fields?.["native/qualification.json"]?.original_fields??parse("native/qualification.json");
 need(q.status==="FAIL"&&q.application_commit===expected.app&&q.qualification_commit===expected.qualifier,"Native completion identity");
 need(eq(q.application_probe,runtime),"Full original runtime record differs from native report");
 need(eq(q.source_before,q.source_after)&&eq(q.installed_before,q.installed_after),"Source or installed closure");
 need(q.error==="AssertionError: The delivered Start CLI did not complete its actual owned lifetime."&&!("converted_inputs_after" in q),"Preserve late failure and absent final converted input check");
 need(q.installed_before.installed_python_files===475&&q.installed_before.wheel_archive_members===564&&q.installed_before.installed_wheel_members===563,"Installed counts");
 need(runtime.status==="APPLICATION_PATH_PASS"&&runtime.application_commit===expected.app&&runtime.endpoint==="http://127.0.0.1:18091"&&runtime.model_label===expected.revision&&runtime.protocol==="opus-marian-pair-ct2/1","Runtime endpoint/pair");
 need(runtime.model_identity==="NOT_ATTESTED"&&runtime.actual_model_inference==="NOT_INDEPENDENTLY_ATTESTED","Generic API evidence scope altered");
 const wire=runtime.raw_wire;need(Array.isArray(wire)&&wire.length===83,"Wire count");
 const requests=[],responses=[];
 for(let i=0;i<wire.length;i++){
  const row=wire[i],idx=i+1;need(row.index===idx,"Raw request order");
  const respPath="native/run/matrix/wire/response-"+idx+".json",raw=texts[respPath],response=parse(respPath);
  need(sha256(raw)===row.response_sha256,"Response hash");
  if(i===0){need(row.method==="GET"&&row.route==="/languages"&&eq(response,[{code:"en",name:"English",targets:["uk"]},{code:"uk",name:"Ukrainian",targets:["en"]}]),"Exact discovery catalog");continue;}
  const reqPath="native/run/matrix/wire/request-"+idx+".json",request=parse(reqPath);
  need(row.method==="POST"&&row.route==="/translate"&&eq(Object.keys(request).sort(),["format","q","source","target"])&&request.format==="text"&&typeof request.q==="string"&&request.q.trim().length>0&&Array.from(request.q).length<=4500,"Exact generic request shape");
  need(request.source===row.source&&request.target===row.target&&sha256(texts[reqPath])===row.request_sha256&&sha256(request.q)===row.source_sha256,"Request/source binding");
  need(eq(Object.keys(response),["translatedText"])&&typeof response.translatedText==="string"&&response.translatedText.trim().length>0,"Original successful response shape");
  requests.push({index:idx,...request,request_sha256:row.request_sha256,source_sha256:row.source_sha256});
  responses.push({index:idx,text:response.translatedText,sha256:row.response_sha256});
 }
 need(requests.length===82&&q.translation_posts===82&&q.quality_rows===64,"Full matrix totals");
 const actualRequests=Object.keys(files).filter(x=>/^native\/run\/matrix\/wire\/request-\d+\.json$/.test(x));
 const actualResponses=Object.keys(files).filter(x=>/^native\/run\/matrix\/wire\/response-\d+\.json$/.test(x));
 need(actualRequests.length===82&&actualResponses.length===83,"Complete raw file set");
 const split=value=>{
  const chars=Array.from(value),parts=[];let start=0;
  if(!value.trim()){for(let i=0;i<chars.length;i+=4500)parts.push(chars.slice(i,i+4500).join(""));return parts;}
  while(start<chars.length){let end=Math.min(start+4500,chars.length);if(end<chars.length){let b=-1;for(let i=start+2250;i<end;i++)if(chars[i]==="\n"||chars[i]===" ")b=i;if(b>=0)end=b+1;}parts.push(chars.slice(start,end).join(""));start=end;}
  return parts;
 };
 const all64=parse("native/run/all64-review.json");need(all64.linguistic_quality==="NOT_REVIEWED"&&all64.rows.length===64,"Raw64 review scope");
 const payloads=["original.txt","translated.txt","bilingual.txt","translation.narration.json","structured-bilingual.html","structured-translation.json"].sort();
 const directionReports=[],allRows=[];
 let cursor=0,translatableParts=0,literalSections=0;
 for(const [di,direction]of ["en-uk","uk-en"].entries()){
  const [source,target]=direction.split("-"),ev=runtime.directions[di];need(ev.direction===direction&&ev.accepted_before_resume===1,"Direction order/reopen");
  need(eq(ev.negative_controls,["absent_direction","changed_profile_label","synthetic_changed_cached_inventory"]),"Original negative controls");
  const prefix="native/run/matrix/"+direction+"/",original=texts[prefix+"original.txt"],translated=texts[prefix+"translated.txt"],structure=parse(prefix+"structured-translation.json"),provenance=parse(prefix+"translation-provenance.json"),review=parse("native/run/matrix/quality-review-"+direction+".json");
  need(structure.schema==="carr-structured-translation-export/1"&&structure.source_is_immutable===true&&structure.quotation_authority===false&&structure.documents.length===2,"Structured original/derivative");
  need(provenance.schema==="carr-translation-export/4"&&provenance.source_is_immutable===true&&provenance.quotation_authority===false&&provenance.local_runtime_identity==="not attested by the local API"&&provenance.source_language===source&&provenance.target_language===target&&provenance.documents===2,"Provenance semantics");
  need(eq(Object.keys(provenance.files).sort(),payloads)&&eq(provenance.files,ev.files),"Complete export inventory");
  for(const name of payloads)need(sha256(texts[prefix+name])===provenance.files[name],"Export digest: "+direction+"/"+name);
  need(sha256(original)===ev.source_sha256&&provenance.source_sha256===ev.source_sha256&&Array.from(original).length===ev.source_characters,"Complete source digest");
  let joinedOriginal="",joinedTranslation="",observed=[],remoteCount=0;
  for(const [docIndex,doc]of structure.documents.entries()){
   if(docIndex){joinedOriginal+="\n\n";joinedTranslation+="\n\n";}
   for(const section of doc.sections){
    need(typeof section.text==="string"&&typeof section.translated==="string","Structured text types");
    const parts=split(section.text);let output="";
    for(const part of parts){
     const remote=section.kind!=="literal"&&part.trim().length>0;
     if(remote){
      const req=requests[cursor],res=responses[cursor];
      need(req&&req.q===part&&req.source===source&&req.target===target,"Original exact ordered source part");
      output+=res.text;observed.push(res.sha256);cursor++;remoteCount++;translatableParts++;
     }else output+=part;
    }
    need(output===section.translated,"Raw response to exported section equality");
    if(section.kind==="literal"){literalSections++;need(section.translated===section.text,"Protected literal changed");}
    joinedOriginal+=section.text;joinedTranslation+=section.translated;
   }
  }
  need(joinedOriginal===original&&joinedTranslation===translated,"Whole source/translation concatenation");
  need(remoteCount===ev.posts&&eq(observed,ev.observed_response_sha256),"Per-direction raw response inventory");
  need(sha256(texts["native/run/matrix/quality-review-"+direction+".json"])===ev.quality_review.sha256&&review.cases.length===32&&ev.quality_review.cases===32,"Quality original byte bindings");
  for(let i=0;i<32;i++){const row=review.cases[i],frozen=cases[i];need(row.id===frozen.id&&row.source===frozen[source]&&row.reference===frozen[target]&&typeof row.derivative==="string"&&sha256(row.source)===row.source_sha256&&sha256(row.derivative)===row.derivative_sha256&&row.checklist===frozen.checklist,"Frozen corpus source/reference/derivative");allRows.push({direction,...row});}
  directionReports.push({direction,posts:remoteCount,original_characters:ev.source_characters,original_sha256:ev.source_sha256,source_sections:structure.documents.reduce((n,x)=>n+x.sections.length,0),full_export_payloads:6,provenance_manifests:1,all_response_sections_exact:true,frozen_cases:32});
 }
 need(cursor===82&&translatableParts===82&&eq(allRows,all64.rows),"Complete82/64 ordered binding");
 const sourceReports={};for(const [path,count]of [["source/source-contracts.json",109],["source/publisher-wait-contracts.json",30],["source/worker-startup-contracts.json",45],["source/direct-interpreter-contracts.json",17]]){const r=parse(path);need(r.status==="PASS"&&r.tests===count&&eq(r.source_before,r.source_after)&&r.modules.every(m=>m.status==="PASS"&&m.skipped===0),"Source gate "+path);sourceReports[path]={tests:count,modules:r.modules,source_entries:Object.keys(r.source_before).length};}
 const session=q.session_observations;need(session.length===1&&session[0].stock_owner_returned===false&&session[0].error==="AssertionError: The unchanged full generic matrix call inventory differs.","One settled stock owner");
 need(session[0].command[0]===q.installed_before.base_executable&&eq(session[0].command.slice(1,4),["-I","-S","-B"]),"Actual direct admitted command");
 need(q.start_cli_observation.restoration==="PASS"&&q.start_cli_observation.stock_health_observations.length===1,"Health/restoration");
 const log=texts["native/run/owned-server.log"],readyRows=log.split(/\r?\n/).filter(x=>x.startsWith("{")).map(JSON.parse);
 need(readyRows.length===1,"One readiness original");
 const ready=readyRows[0],health=q.start_cli_observation.stock_health_observations[0],owned=q.owned_server;
 need(eq(ready,health)&&ready.pid===owned.pid&&ready.manifest_sha256===owned.manifest_sha256&&eq(ready.model_pair,expected.pair)&&ready.revision===expected.revision&&ready.protocol==="opus-marian-pair-ct2/1"&&ready.port===18091,"Actual exact readiness/health/model/PID");
 need(q.start_cli_exit===1&&["occupied_endpoint","same_owned_health_after_second_start","endpoint_released","owned_family_stopped","raw_requests","converted_inputs_after"].every(k=>!(k in q)),"Original later gates must remain absent, not inferred");
 need(Array.isArray(q.exports)&&q.exports.length===14&&q.export_payloads===12&&q.provenance_manifests===2,"Export complete inventory");
 for(const row of q.exports){const path="native/run/matrix/"+row.path;need(files[path]&&files[path].bytes===row.bytes&&files[path].sha256===row.sha256,"Native retained export binding");}
 need(actualRequests.length===82,"Every original raw request exists despite absent later native summary");
 need(eq(session[0].boundary_calls.map(r=>r.action),["Apply","Check","Cleanup"])&&session[0].boundary_calls.every(r=>r.receipt.status==="PASS")&&session[0].firewall_cleanup.errors.length===0,"Boundary lifecycle");
 const pidLog=texts["source/test_marian_direct_interpreter.stdout.log"],pidRows=pidLog.split(/\r?\n/).filter(x=>x.startsWith("MARIAN_PID_CONTROL ")).map(x=>JSON.parse(x.slice("MARIAN_PID_CONTROL ".length)));
 need(pidRows.length===1&&pidRows[0].scope==="SOURCE_GATE_HOST_ONLY_NOT_INSTALLED_CORE"&&pidRows[0].model_execution===false,"Source-host real PID control");
 const pid=pidRows[0].observations;need(pid.length===2&&pid[0].mode==="venv_redirector"&&pid[0].owned_pid!==pid[0].worker_pid&&pid[1].mode==="direct_base"&&pid[1].owned_pid===pid[1].worker_pid,"Real source-host PID observations");
 return {original_retained_texts:checks.length,original_retained_bytes:checks.reduce((n,x)=>n+x.bytes,0),source_reports:sourceReports,all_request_response_bindings:82,discovery:1,directions:directionReports,frozen_cases:64,export_payloads:12,provenance_manifests:2,literal_sections_unchanged:literalSections,source_host_pid_control:pidRows[0],actual_installed_worker_pid:ready.pid,exact_owned_readiness_health_match:true,original_native_status:"FAIL",later_qualification_gates:"NOT_EXECUTED",recipe_attestation_scope:"Pinned worker/core and admitted pair bytes plus original owner health; generic API keeps its NOT_ATTESTED scope.",linguistic_quality:"SEPARATE_HUMAN_REVIEW_REQUIRED"};
}

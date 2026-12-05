// Direct-local original-ZIP recovery bridge only.
// Supplied programs/U remain immutable. No HTTP, model, native or application call.
const fs = require("node:fs"), path = require("node:path"), crypto = require("node:crypto");
const MiB=1024**2, KIT="delivered-kit/Resonance-MADLAD7-V2-Owner-Kit.zip";
const HELPER={"blob":"b19dde8b4611126449350df3c661abc5a5f941cd","bytes":78137,"sha256":"46cd32dc18c790231461327c7c10f2a46a5f5eead0b5a0974b4729a100480b06"};
const ADAPTER={"blob":"ae7b9e93ef12b0312f4f21ab0d201a60aecd1917","bytes":25029,"sha256":"b31605eedb90d891b1aba37fe2c6e495f14ca4f169775f76ec74b157012a8ae3"};
const METADATA_VALIDATOR={
 baseline:{blob:"246c4d1e4c137d03d727f71650c78af8fdb175b3",bytes:3796,
  sha256:"526ce4a061354c6378e153d483cdb9d06a56ccac3242f0d0a30de7be2cc2e89e"},
 derived:{blob:"da3b287ad71076d2995024509ca4b3e101b62462",bytes:5375,
  sha256:"ed40ace22d0ec476b6b05280fb616a75b0c9def6880d8d7c4e8ea67ea7fccc79"}
};

function restoreLocalInstalledOriginals(work,receiptIdentity,expectedAuthority,U,originalUtils){
 const {check,eq}=U, {parseOriginalJSON,originalText,strictBase64}=originalUtils;
 const started=Date.now(), deadline=started+600000;
 const root=path.resolve(work), evidence=path.join(root,"evidence");
 function remaining(){check(Date.now()<deadline,"fixed local recovery-input read deadline");}
 const sha=b=>crypto.createHash("sha256").update(b).digest("hex");
 const gid=b=>crypto.createHash("sha1").update(Buffer.from("blob "+b.length+"\0","ascii")).update(b).digest("hex");
 const identity=b=>({bytes:b.length,sha256:sha(b)});
 const stamp=s=>[s.dev,s.ino,s.size,s.mtimeMs,s.ctimeMs];
 function ordinary(name,directory=false){
  const absolute=path.resolve(name);let current=absolute;
  while(true){const info=fs.lstatSync(current);check(!info.isSymbolicLink(),"local path is not linked");const parent=path.dirname(current);if(parent===current)break;current=parent;}
  const info=fs.lstatSync(absolute);
  check(directory?info.isDirectory():info.isFile()&&info.nlink===1,"ordinary local entry");
  return info;
 }
 function target(name,base=evidence){
  check(typeof name==="string"&&name.length>0&&name.length<=512
    &&!name.includes("\\")&&!name.includes("\0")&&!name.startsWith("/")
    &&name.split("/").every(x=>x&&x!=="."&&x!=="..")
    &&path.posix.normalize(name)===name,"exact relative retained path");
  const result=path.resolve(base,...name.split("/"));
  check(result.startsWith(path.resolve(base)+path.sep),"local retained path containment");
  return result;
 }
 function row(value,maximum){
  check(value&&Number.isSafeInteger(value.bytes)&&value.bytes>=0&&value.bytes<=maximum
    &&typeof value.sha256==="string"&&/^[0-9a-f]{64}$/.test(value.sha256),"bounded complete file identity");
  return {bytes:value.bytes,sha256:value.sha256};
 }
 function readExact(name,wanted,maximum=64*MiB){
  remaining();const expected=row(wanted,maximum),before=ordinary(name);
  eq(before.size,expected.bytes,"exact original file size");
  const fd=fs.openSync(name,"r");let raw;
  try{
   eq(stamp(fs.fstatSync(fd)),stamp(before),"original open identity");
   const buffer=Buffer.alloc(expected.bytes+1);let count=0;
   while(count<buffer.length){const n=fs.readSync(fd,buffer,count,buffer.length-count,null);if(!n)break;count+=n;remaining();}
   raw=buffer.subarray(0,count);
   eq(stamp(fs.fstatSync(fd)),stamp(before),"original read identity");
  }
  finally{fs.closeSync(fd);}
  eq(stamp(ordinary(name)),stamp(before),"original path after identity");
  eq(identity(raw),expected,"complete original file hash");remaining();return raw;
 }
 function fileIdentity(name,maximum){
  remaining();const before=ordinary(name);check(before.size>=0&&before.size<=maximum,"bounded original file");
  const fd=fs.openSync(name,"r"),digest=crypto.createHash("sha256"),buffer=Buffer.alloc(MiB);let count=0;
  try{
   eq(stamp(fs.fstatSync(fd)),stamp(before),"whole file open identity");
   for(;;){const n=fs.readSync(fd,buffer,0,buffer.length,null);if(!n)break;
    count+=n;check(count<=maximum,"whole file growth bound");digest.update(buffer.subarray(0,n));remaining();}
   eq(stamp(fs.fstatSync(fd)),stamp(before),"whole file handle after identity");
  }finally{fs.closeSync(fd);}
  eq(count,before.size,"whole file byte count");eq(stamp(ordinary(name)),stamp(before),"whole file path after identity");
  return {bytes:count,sha256:digest.digest("hex")};
 }
 ordinary(root,true);ordinary(evidence,true);
 const receiptPath=path.join(root,"direct-local-materialization.json");
 const receiptRaw=readExact(receiptPath,receiptIdentity,16*MiB);
 const report=parseOriginalJSON(originalText(receiptRaw,"utf-8")).value;
 eq(report.schema,"resonance-madlad7-v2-direct-local-original-zip/2","separate local recovery schema");
 eq(report.status,"DATA_ONLY_VERIFIED","local complete data admission");
 eq(report.transport,"DIRECT_LOCAL_ORIGINAL_ZIP","truthful direct transport");
 eq(report.authority,expectedAuthority,"exact actual CI authority");
 eq(report.validator_source,HELPER,"immutable pure archive/receipt validator");
 eq(report.adapter_source,ADAPTER,"reviewed separate local adapter");
 eq(report.metadata_validator_source,METADATA_VALIDATOR,"exact REST and artifact-collection metadata source");
 eq(report.local_host.version_info.slice(0,2),[3,12],"truthful local Python3.12 host");
 eq(report.local_host.scope,"LOCAL_DATA_RECOVERY_ONLY_NOT_INSTALLED_RUNTIME","local host scope");
 eq(report.api_document_source,"UNCHANGED_MCP_FETCH_TEXT_AND_LOSSLESS_FETCH_FILE_OBJECT","original metadata source");
 for(const field of ["complete_local_after_identity","whole_original_archive_preserved",
   "all_original_members_and_crc_verified","all_original_text_bytes_preserved"])eq(report[field],true,field);
 for(const field of ["producer_windows_paths_resolved","archive_recompressed","binary_payload_emitted_as_text",
   "materialize_entrypoint_called","network_or_token_entrypoint_called","reader_workflow_executed_by_adapter",
   "reader_transport_tests_executed","reader_chunk_or_job_metadata_manufactured",
   "application_model_native_or_source_tests_executed","model_payload_acquired_or_copied","publication_performed"])
   eq(report[field],false,field);
 eq(report.linguistic_acceptance,"SEPARATE_AUTHORITY_REQUIRED","no linguistic acceptance inference");
 for(const [name,pin] of [["installed_owner_artifact.py",HELPER],["recover_installed_owner_zip.py",ADAPTER],
   ["execution_metadata_rest.py",METADATA_VALIDATOR.derived]]){
  const raw=readExact(path.join(root,"recovery-source",name),pin,128*1024);eq(gid(raw),pin.blob,"retained validator Git identity");
 }
 for(const [name,item] of Object.entries(report.local_inputs)){
  const expectedPath=name==="authority"?"authority.json":name==="manifest"?"input-provenance.json":null;
  check(expectedPath!==null,"only exact local input originals");eq(item.path,expectedPath,"local input path");
  const raw=readExact(target(item.path,root),item,256*1024),value=parseOriginalJSON(originalText(raw,"utf-8")).value;
  eq(value,name==="authority"?expectedAuthority:report.input_provenance,"complete original local input value");
 }
 eq(Object.keys(report.local_inputs).sort(),["authority","manifest"],"both original local input documents");
 eq(report.input_provenance.schema,"resonance-madlad7-v2-direct-local-zip-inputs/2","exact local input schema");
 eq(report.input_provenance.download.artifact_id,expectedAuthority.artifact.id,"original download artifact binding");
 eq(report.input_provenance.download.tool,"mcp__codex_apps__github_download_workflow_artifact","real artifact tool origin");
 const helperViews={}, apiNames=["run","jobs","artifact","commit","workflow"];
 eq(Object.keys(report.api.metadata_originals).sort(),apiNames.slice().sort(),"all five actual API originals");
 for(const name of apiNames){
  const wanted=report.api.metadata_originals[name],input=report.input_provenance.api[name];
  eq(row(wanted,MiB),row(input,MiB),"MCP input versus retained API byte identity");
  eq(input.path,"api/"+name+".json","fixed original API local path");
  if(name==="workflow"){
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
   const source=Buffer.from(strictBase64(value.content.replace(/[ \t\r\n\f\v]/g,"")));
   check(source.length>0&&source.length<=256*1024,"complete bounded workflow bytes");
   eq(gid(source),expectedAuthority.producer.workflow_blob,"independent complete workflow Git hash");
   eq(report.api.workflow,{blob:gid(source),...identity(source)},"independent whole workflow bytes and SHA256");
  }
  helperViews[input.path]=value;
 }
 // This is the complete returned commit-identity page, not all changed-file patches.
 const commitPath="/commits/"+expectedAuthority.actual.qualifier+"?per_page=1";
 eq(report.input_provenance.api.commit.requested_url,
   "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS"+commitPath,
   "actual complete commit identity response page request");
 const collection=helperViews["api/artifact.json"];
 check(collection&&typeof collection==="object"&&!Array.isArray(collection)
   &&Number.isSafeInteger(collection.total_count)&&collection.total_count>=1&&collection.total_count<=100
   &&Array.isArray(collection.artifacts)&&collection.artifacts.length===collection.total_count
   &&collection.artifacts.every(item=>item&&typeof item==="object"&&!Array.isArray(item)
     &&Number.isSafeInteger(item.id)&&item.id>0)
   &&new Set(collection.artifacts.map(item=>item.id)).size===collection.total_count,
   "complete unmodified run-artifacts collection");
 const matching=collection.artifacts.filter(item=>item.id===expectedAuthority.artifact.id);
 eq(matching.length,1,"unique admitted artifact in original collection");
 const collectionPath="/actions/runs/"+expectedAuthority.actual.run_id+"/artifacts?per_page=100";
 eq(report.input_provenance.api.artifact.requested_url,
   "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS"+collectionPath,"actual collection request");
 eq(report.api.artifact_metadata_selection,{
   representation:"UNCHANGED_FULL_RUN_ARTIFACTS_COLLECTION",path:collectionPath,
   total_count:collection.total_count,selected_artifact_id:matching[0].id,matching_count:1
 },"separate artifact selection without replacing the original collection");
 const archivePath=path.join(root,"Resonance-MADLAD7-V2-Qualification.zip");
 eq(path.resolve(report.original_archive.path),archivePath,"local original archive path");
 eq(fileIdentity(archivePath,320*MiB),row(expectedAuthority.artifact,320*MiB),"whole unchanged actual original ZIP");
 eq(row(report.original_archive,320*MiB),row(expectedAuthority.artifact,320*MiB),"original ZIP receipt identity");
 const files=report.files,names=Object.keys(files);check(names.length>0&&names.length<=2001,"complete file-count bound");
 eq(names.length,report.file_count,"actual full member count");check(Object.hasOwn(files,KIT),"sole original kit present");
 eq(names.filter(n=>n.endsWith(".zip")),[KIT],"sole binary original");
 let allBytes=0,textBytes=0,textFiles=0;
 function original(name){
  check(Object.hasOwn(files,name)&&name!==KIT,"requested exact original text exists");
  const raw=readExact(target(name),files[name]);const encoding=files[name].encoding;
  return {bytes:raw.length,sha256:files[name].sha256,raw,text:originalText(raw,encoding),encoding};
 }
 for(const name of names){
  const expected=row(files[name],64*MiB);allBytes+=expected.bytes;
  if(name===KIT){
   eq(files[name].encoding,"binary-kit-zip-not-in-text-transport","binary original scope");
   eq(fileIdentity(target(name),64*MiB),expected,"whole unchanged nested kit bytes");
  }else{const value=original(name);textFiles++;textBytes+=value.bytes;}
 }
 eq(allBytes,report.original_bytes,"complete original byte sum");check(allBytes<=272*MiB,"original expanded envelope");
 const inventory=parseOriginalJSON(original("evidence-inventory.json").text).value;
 const authored=Object.fromEntries(names.filter(n=>n!=="evidence-inventory.json").map(n=>[n,row(files[n],64*MiB)]));
 eq(inventory.schema,"resonance-madlad7-v2-installed-owner-evidence-inventory/1","original producer inventory schema");
 eq(inventory.files,authored,"all original authored file bytes");
 eq(inventory.count,Object.keys(authored).length,"all authored members");
 eq(inventory.bytes,Object.values(authored).reduce((n,x)=>n+x.bytes,0),"all authored bytes");
 check(inventory.bytes<=256*MiB&&inventory.count<=2000,"unchanged authored bounds");
 eq([inventory.maximum_files,inventory.maximum_member_bytes,inventory.maximum_total_bytes,
   inventory.controller_native_aggregate_bound,inventory.worker_sink_bound,inventory.runtime_context_member_bound],
   [2000,64*MiB,256*MiB,160*MiB,36*MiB,16*MiB],"unchanged original producer envelopes");
 eq([inventory.complete_original_bytes,inventory.model_payload_included],[true,false],"complete original scope");
 const kitBuild=parseOriginalJSON(original("kit-build.json").text).value,kit=report.kit;
 eq(path.resolve(kit.path),target(KIT),"local kit path");eq(row(kit,64*MiB),row(files[KIT],64*MiB),"whole nested kit identity");
 eq(kit.member_count,45,"all45 original delivered kit members");
 eq(kit.members,kitBuild.archive.members,"all45 original kit-build identities");
 eq(kit.members,kitBuild.extracted.files,"all45 original extracted identities");
 eq(Object.keys(kit.members).length,45,"exact delivered kit inventory");
 eq(kit.all_member_bytes_and_crc_verified,true,"actual pinned local validator whole nested CRC/hash proof");
 eq(kit.binary_in_text_transport,false,"no binary-as-text claim");
 const guidePath=path.join(root,"MADLAD7_V2_OWNER_SETUP.txt");
 eq(path.resolve(report.guide.path),guidePath,"original guide local path");
 eq(fileIdentity(guidePath,16*MiB),row(report.guide,16*MiB),"whole unchanged original guide");
 eq(row(report.guide,16*MiB),kit.members["MADLAD7_V2_OWNER_SETUP.txt"],"guide is the exact nested original");
 eq(fileIdentity(archivePath,320*MiB),row(expectedAuthority.artifact,320*MiB),"original ZIP after identity");
 eq(readExact(receiptPath,receiptIdentity,16*MiB).equals(receiptRaw),true,"original local receipt after identity");
 return {
  root:null,index:null,report,original,helperViews,
  provenance:{
   transport:"DIRECT_LOCAL_ORIGINAL_ZIP",authority:expectedAuthority,
   original_archive:{bytes:expectedAuthority.artifact.bytes,sha256:expectedAuthority.artifact.sha256},
   local_recovery_receipt:{path:"direct-local-materialization.json",...identity(receiptRaw),git_identity:gid(receiptRaw)},
   local_recovery_host:report.local_host,validator_source:HELPER,adapter_source:ADAPTER,
   original_api_documents:report.api.metadata_originals,
   mcp_input_provenance:report.input_provenance,
   all_original_text_files:textFiles,all_original_text_bytes:textBytes,
   complete_text_originals_independently_rehashed:true,
   all_original_files:Object.fromEntries(names.map(n=>[n,row(files[n],64*MiB)])),
   delivered_binary_kit:{...kit,review_scope:"Complete binary ZIP and all45 CRC/hash checks were executed by the separate local adapter through immutable current-source helper validators. Node independently rehashed the whole nested binary and every original text; the ZIP remains unchanged."},
   reader_job_or_chunk_execution_claim:false,git_chunk_transport_used:false,
   producer_windows_paths_resolved:false,semantic_or_publication_acceptance:false
  }
 };
}
return {restoreLocalInstalledOriginals};

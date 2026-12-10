// Separate forensic intake for two known incomplete custody job logs.
// The original strict reader remains rejected and unchanged. No missing bytes
// are filled and no complete-transfer PASS is returned by this function.
function readWire6KnownPartialLog(rawLog, manifestRaw, role, expected) {
  const known = {
    "regression-v6": {log_sha256:"fe5667cc0223a2c45209bd88ae497d1035218b70187497502e7c875a7c4f45a5",missing:[2]},
    "regression-v7": {log_sha256:"2da9bb456ca4a6c8178f43c123a328f77d9f139255a5313a73b90c794af3565d",missing:[14]}
  };
  need(known[role] && sha256String(rawLog) === known[role].log_sha256, "Known first incomplete log only");
  const manifest = validateWire6Manifest(strictJSON(manifestRaw)), manifestSha = sha256String(manifestRaw);
  const pin = manifest.artifacts.find(a=>a.role===role), streams=new Map();
  let active=null,intake=null,result=null,processReceipt=null;
  for (const rawLine of rawLog.replace(/^\ufeff/,"").split(/\r?\n/)) {
    const line=rawLine.replace(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[.]\d+Z /,"");
    if(!line.startsWith("WIRE6_CUSTODY_V1_"))continue;
    const at=line.indexOf(" "),kind=line.slice(0,at),o=strictJSON(line.slice(at+1));
    if(kind==="WIRE6_CUSTODY_V1_ERROR")throw Error("Original worker error");
    if(kind==="WIRE6_CUSTODY_V1_INTAKE"){need(!intake&&!active&&streams.size===0,"Intake order");intake=o;continue;}
    if(kind==="WIRE6_CUSTODY_V1_START"){
      need(intake&&!active&&!result&&!processReceipt,"Stream order");
      exactKeys(o,["schema","stream_id","kind","artifact_id","role","path","bytes","sha256","chunks","encoding","manifest_sha256","original_run","original_attempt","original_source"],"Start keys");
      need(o.schema==="res11-original-custody-payload/1"&&o.artifact_id===pin.id&&o.role===role
        &&o.manifest_sha256===manifestSha&&o.original_run===WIRE6.run&&o.original_attempt===1&&o.original_source===WIRE6.source
        &&o.encoding==="base64"&&["manifest","metadata","zip","member"].includes(o.kind)
        &&typeof o.path==="string"&&o.path.length>0&&o.path.length<=512&&o.stream_id===o.kind+":"+o.path&&!streams.has(o.stream_id)
        &&Number.isSafeInteger(o.bytes)&&o.bytes>=0&&o.bytes<=WIRE6.maxMember&&/^[0-9a-f]{64}$/.test(o.sha256)
        &&o.chunks===Math.ceil(4*Math.ceil(o.bytes/3)/WIRE6.chunk),"Start binding");
      active={summary:o,chunks:new Map(),last:-1};continue;
    }
    if(kind==="WIRE6_CUSTODY_V1_CHUNK"){
      need(active&&!result&&!processReceipt,"Chunk order");
      exactKeys(o,["stream_id","artifact_id","index","base64"],"Chunk keys");
      need(o.stream_id===active.summary.stream_id&&o.artifact_id===pin.id&&Number.isInteger(o.index)
        &&o.index>active.last&&o.index<active.summary.chunks&&!active.chunks.has(o.index)
        &&typeof o.base64==="string"&&o.base64.length>0&&o.base64.length<=WIRE6.chunk
        &&(o.index===active.summary.chunks-1||o.base64.length===WIRE6.chunk),"Chunk identity or bounds");
      active.chunks.set(o.index,o.base64);active.last=o.index;continue;
    }
    if(kind==="WIRE6_CUSTODY_V1_END"){
      need(active&&same(o,active.summary),"End identity");
      const missing=Array.from({length:o.chunks},(_,i)=>i).filter(i=>!active.chunks.has(i));
      if(missing.length){
        need(o.stream_id==="member:source-before.json"&&same(missing,known[role].missing),"Unexpected missing original stream");
        streams.set(o.stream_id,{...o,transfer_status:"INCOMPLETE",missing_chunks:missing,received_chunks:active.chunks.size});
      } else {
        const base64=Array.from({length:o.chunks},(_,i)=>active.chunks.get(i)).join(""),b=decode64(base64);
        need(b.length===o.bytes&&sha256Bytes(b)===o.sha256,"Complete payload digest");
        let text=null;try{text=decodeUtf8(b);}catch{}
        streams.set(o.stream_id,{...o,transfer_status:"COMPLETE_AUTHENTICATED",base64,text,crc32:crc32(b)});
      }
      active=null;continue;
    }
    if(kind==="WIRE6_CUSTODY_V1_RESULT"){need(intake&&!active&&!result&&!processReceipt,"Result order");result=o;continue;}
    if(kind==="WIRE6_CUSTODY_V1_PROCESS"){need(result&&!active&&!processReceipt,"Process order");processReceipt=o;continue;}
    throw Error("Unknown marker");
  }
  need(intake&&result&&processReceipt&&!active,"Incomplete framing");
  need(intake.schema==="res11-wire6-original-zip-intake/1"&&intake.status==="VERIFIED"
    &&["id","role","name","bytes","sha256","job_id"].every(k=>intake[k]===pin[k])
    &&intake.original_run===WIRE6.run&&intake.original_attempt===1&&intake.original_source===WIRE6.source
    &&intake.manifest_sha256===manifestSha&&intake.original_bytes_repacked===false&&intake.members_extracted===false,"Original worker intake binding");
  need(result.schema==="res11-wire6-original-custody/1"&&result.status==="PASS"
    &&result.source_commit===expected.custody_source&&String(result.custody_run_id)===String(expected.custody_run)&&result.custody_run_attempt===1
    &&result.original_source===WIRE6.source&&result.original_run===WIRE6.run&&result.original_attempt===1
    &&result.manifest_sha256===manifestSha&&same(result.verified_artifact,pin)
    &&result.model_calls===0&&result.evaluation_calls===0&&result.automatic_retry===false
    &&result.original_outputs_replaced===false&&result.artifact_download_attempts===1&&result.metadata_requests===3
    &&result.independent_quality==="NOT_ASSESSED_BY_CUSTODY_READER"&&result.plan6_acceptance==="NOT_DECIDED","Original worker result binding");
  need(processReceipt.schema==="res11-wire6-custody-process/1"&&processReceipt.source_commit===expected.custody_source
    &&processReceipt.role===role&&String(processReceipt.custody_run_id)===String(expected.custody_run)
    &&processReceipt.custody_run_attempt===1&&processReceipt.manifest_sha256===manifestSha
    &&processReceipt.hard_seconds===250&&processReceipt.kill_grace_seconds===10
    &&processReceipt.attempts===1&&processReceipt.automatic_retry===false&&processReceipt.timed_out===false
    &&processReceipt.termination_confirmed===true&&processReceipt.returncode===0
    &&processReceipt.model_calls===0&&processReceipt.evaluation_calls===0,"Original worker process binding");
  const zip=streams.get("zip:"+role+".zip");
  need(zip?.transfer_status==="COMPLETE_AUTHENTICATED"&&zip.bytes===pin.bytes&&zip.sha256===pin.sha256,"Complete original ZIP required");
  need(streams.get("manifest:fixed-manifest.json")?.text===manifestRaw,"Exact manifest required");
  const metadata={};
  for(const name of ["run.json","jobs.json","artifacts.json"]){
    const s=streams.get("metadata:"+name);need(s?.transfer_status==="COMPLETE_AUTHENTICATED"&&s.text!==null,"Complete API metadata required");
    metadata[name]=strictJSON(s.text.replace(/^\ufeff/,""));
  }
  validateWire6Metadata(manifest,metadata["run.json"],metadata["jobs.json"],metadata["artifacts.json"]);
  const inventory=intake.inspection;
  need(inventory&&Array.isArray(inventory.files)&&inventory.files.length===inventory.members&&inventory.members<=4096,"Original ZIP inventory");
  const byName=new Map(),members=[],missing=[];
  let total=0;
  for(const f of inventory.files){
    need(typeof f.name==="string"&&!byName.has(f.name)&&Number.isSafeInteger(f.bytes)&&f.bytes>=0&&f.bytes<=WIRE6.maxMember
      &&/^[0-9a-f]{64}$/.test(f.sha256)&&/^[0-9a-f]{8}$/.test(f.crc32)&&typeof f.directory==="boolean","Original member inventory");
    byName.set(f.name,f);total+=f.bytes;
  }
  need(total===inventory.uncompressed_bytes&&total<=32*1024*1024,"Original inventory total");
  const selected=inventory.files.filter(f=>!f.directory&&wire6SelectedMember(role,f.name))
    .map(f=>({name:f.name,bytes:f.bytes,sha256:f.sha256})).sort((a,b)=>a.name<b.name?-1:a.name>b.name?1:0);
  need(same(selected,intake.selected_text_members)&&result.members_verified===inventory.members
    &&result.selected_members_transferred===selected.length&&streams.size===5+selected.length,"Original selected inventory");
  for(const f of selected){
    const s=streams.get("member:"+f.name),original=byName.get(f.name);
    need(s&&s.bytes===f.bytes&&s.sha256===f.sha256,"Selected member identity");
    if(s.transfer_status==="INCOMPLETE"){need(f.name==="source-before.json","No missing case stream allowed");missing.push(s);}
    else{need(s.crc32===original.crc32,"Complete selected member CRC");members.push(s);}
  }
  need(missing.length===1&&members.filter(m=>m.path.startsWith("actual/case-")).length===70,"All seventy case files required for semantic reading");
  const source=members.find(m=>m.path==="source-commit.txt");
  need(source?.text?.replace(/^\ufeff/,"").trim()===WIRE6.source,"Original source commit member");
  return {schema:"res11-wire6-partial-log-transfer-intake/1",status:"PARTIAL_LOG_TRANSFER",
    role,original_run:WIRE6.run,original_source:WIRE6.source,original_attempt:1,
    manifest_sha256:manifestSha,custody_source:expected.custody_source,custody_run:String(expected.custody_run),
    raw_log_sha256:sha256String(rawLog),raw_log_bytes:utf8Bytes(rawLog).length,
    strict_receiver_status:"REJECTED",strict_receiver_error:"Error: chunk order or size",
    original_zip:zip,members,missing_streams:missing,metadata,intake,result,process:processReceipt,
    authenticated_complete_case_files:70,missing_case_files:0,original_outputs_replaced:false,
    model_calls:0,evaluation_calls:0,quality:"NOT_ASSESSED_BY_PARTIAL_TRANSPORT_READER",
    plan6_acceptance:"NOT_DECIDED"};
}

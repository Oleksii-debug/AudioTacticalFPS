// Synthetic transport controls only: no original artifact download or model call.
"use strict";
function runReasonedResearchReceiverControls(api) {
  const {decodeReasonedResearchCustodyLog,validateReasonedResearchManifest,sha256Bytes,sha256String,encode64,decode64,decodeUtf8,crc32,strictJSON,reasoned_researchSelectedMember,reasoned_researchArtifactName,REASONED_RESEARCH,REASONED_RESEARCH_ROLES}=api;
  const need=(ok,code)=>{if(!ok)throw Error(code);};
  const bytes=s=>{const b=[];for(const c of s){const n=c.codePointAt(0);if(n<128)b.push(n);else if(n<2048)b.push(192|(n>>6),128|(n&63));else if(n<65536)b.push(224|(n>>12),128|((n>>6)&63),128|(n&63));else b.push(240|(n>>18),128|((n>>12)&63),128|((n>>6)&63),128|(n&63));}return b;};
  const checks=[];
  const pass=(name,fn)=>{fn();checks.push(name);};
  const reject=fn=>{let failed=false;try{fn();}catch{failed=true;}need(failed,"mutation accepted");};
  pass("SHA-256 empty and ASCII reference vectors",()=>{
    need(sha256Bytes([])==="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","empty SHA");
    need(sha256String("abc")==="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad","ASCII SHA");
  });
  pass("SHA-256 all 256 binary octets",()=>need(sha256Bytes(Array.from({length:256},(_,i)=>i))==="40aff2e9d2d8922e47afd4648e6967497158785fbd1da870e7110266bf944880","binary SHA"));
  pass("CRC32 reference vector",()=>need(crc32(bytes("123456789"))==="cbf43926","CRC32"));
  pass("Base64 all binary octets round trip",()=>{const b=Array.from({length:256},(_,i)=>i);need(JSON.stringify(decode64(encode64(b)))===JSON.stringify(b),"base64");});
  pass("Reject noncanonical base64 padding bits",()=>reject(()=>decode64("Zh==")));
  pass("Reject invalid base64 alphabet",()=>reject(()=>decode64("AA?=")));
  pass("UTF-8 Ukrainian and supplementary characters",()=>need(decodeUtf8(bytes("тест 🚀"))==="тест 🚀","UTF-8"));
  pass("Reject invalid UTF-8 overlong scalar",()=>reject(()=>decodeUtf8([0xc0,0x80])));
  pass("Reject duplicate JSON key",()=>reject(()=>strictJSON('{"a":1,"a":2}')));
  pass("Reject nonfinite JSON scalar",()=>reject(()=>strictJSON('{"a":1e999}')));
  pass("Preserve prototype-like JSON key as ordinary data",()=>need(Object.getPrototypeOf(strictJSON('{"__proto__":{"x":1}}'))===null,"JSON prototype"));

  const role="source",source="a".repeat(40),custodyRun="40000000001";
  const entries=[
    ["request.json",bytes(JSON.stringify({prompt:"тест ".repeat(9000),model:"synthetic-control"}))],
    ["response.json",bytes("malformed original JSON — exact bytes retained")],
    ["draft.json",bytes(JSON.stringify({findings:[{text:"Synthetic only"}]}))],
    ["frozen-corpus.json",bytes(JSON.stringify({documents:[{text:"Synthetic evidence only"}]}))],
    ["source-commit.txt",bytes(REASONED_RESEARCH.source+"\n")],
    ["actual/research-backup/originals/a.txt",bytes("Preserved in original archive only")]
  ];
  function storedZip(items){
    const chunks=[],central=[];let offset=0;
    const le=(n,k)=>Array.from({length:k},(_,i)=>(n>>>(8*i))&255);
    const h=(...parts)=>parts.flat();
    for(const [name,content] of items){
      const n=bytes(name),crc=parseInt(crc32(content),16),size=content.length;
      const local=h(le(0x04034b50,4),le(20,2),le(0x800,2),le(0,2),le(0,2),le(0,2),le(crc,4),le(size,4),le(size,4),le(n.length,2),le(0,2),n,content);
      const cd=h(le(0x02014b50,4),le(20,2),le(20,2),le(0x800,2),le(0,2),le(0,2),le(0,2),le(crc,4),le(size,4),le(size,4),le(n.length,2),le(0,2),le(0,2),le(0,2),le(0,2),le(0,4),le(offset,4),n);
      chunks.push(local);central.push(cd);offset+=local.length;
    }
    const c=central.flat(),e=h(le(0x06054b50,4),le(0,2),le(0,2),le(items.length,2),le(items.length,2),le(c.length,4),le(offset,4),le(0,2));
    return chunks.flat().concat(c,e);
  }
  const zip=storedZip(entries);
  const manifest={schema:"res11-fixed-campaign-artifact-custody/1",repository:REASONED_RESEARCH.repository,
    run:{id:REASONED_RESEARCH.run,attempt:1,source:REASONED_RESEARCH.source,branch:REASONED_RESEARCH.branch,event:"push",conclusion:"failure",workflow_path:REASONED_RESEARCH.workflow},
    jobs:REASONED_RESEARCH_ROLES.map((r,i)=>({id:i+1,name:({source:"source-contracts",native:"native-entrypoint",aggregate:"aggregate-first-outputs"})[r],conclusion:"success"}))
      .concat({id:4,name:"actual-qwen",conclusion:"skipped"}),
    artifacts:REASONED_RESEARCH_ROLES.map((r,i)=>({role:r,id:i+100,name:reasoned_researchArtifactName(r),bytes:r===role?zip.length:1,sha256:r===role?sha256Bytes(zip):"0".repeat(64),job_id:i+1}))};
  const manifestRaw=JSON.stringify(manifest)+"\n",manifestSha=sha256String(manifestRaw),pin=manifest.artifacts.find(a=>a.role===role);
  const run={id:REASONED_RESEARCH.run,run_attempt:1,head_sha:REASONED_RESEARCH.source,head_branch:manifest.run.branch,path:manifest.run.workflow_path,event:"push",status:"completed",conclusion:"failure",repository:{full_name:REASONED_RESEARCH.repository}};
  const jobs={total_count:4,jobs:manifest.jobs.map(j=>({...j,run_id:REASONED_RESEARCH.run,run_attempt:1,head_sha:REASONED_RESEARCH.source,head_branch:manifest.run.branch,status:"completed"}))};
  const artifacts={total_count:3,artifacts:manifest.artifacts.map(a=>({id:a.id,name:a.name,size_in_bytes:a.bytes,digest:"sha256:"+a.sha256,expired:false,workflow_run:{id:REASONED_RESEARCH.run,head_sha:REASONED_RESEARCH.source}}))};
  const selected=entries.filter(([n])=>reasoned_researchSelectedMember(role,n)).sort(([a],[b])=>a<b?-1:a>b?1:0);
  const files=entries.map(([name,b])=>({name,bytes:b.length,sha256:sha256Bytes(b),crc32:crc32(b),directory:false}));
  const intake={schema:"res11-reasoned-original-zip-intake/1",status:"VERIFIED",...pin,original_run:REASONED_RESEARCH.run,original_attempt:1,original_source:REASONED_RESEARCH.source,manifest_sha256:manifestSha,
    inspection:{members:files.length,uncompressed_bytes:files.reduce((n,x)=>n+x.bytes,0),files},
    selected_text_members:selected.map(([name,b])=>({name,bytes:b.length,sha256:sha256Bytes(b)})),
    source_commit_members_verified:["source-commit.txt"],original_bytes_repacked:false,members_extracted:false};
  const result={schema:"res11-reasoned-original-custody/1",status:"PASS",source_commit:source,custody_run_id:custodyRun,custody_run_attempt:1,original_source:REASONED_RESEARCH.source,original_run:REASONED_RESEARCH.run,original_attempt:1,manifest_sha256:manifestSha,verified_artifact:pin,members_verified:files.length,selected_members_transferred:selected.length,model_calls:0,evaluation_calls:0,automatic_retry:false,original_outputs_replaced:false,artifact_download_attempts:1,metadata_requests:3,stdout_maximum_bytes:6*1024*1024,independent_quality:"NOT_ASSESSED_BY_CUSTODY_READER",plan6_acceptance:"NOT_DECIDED"};
  const processReceipt={schema:"res11-reasoned-custody-process/1",source_commit:source,role,hard_seconds:250,kill_grace_seconds:10,custody_run_id:custodyRun,custody_run_attempt:1,manifest_sha256:manifestSha,attempts:1,automatic_retry:false,timed_out:false,termination_confirmed:true,returncode:0,model_calls:0,evaluation_calls:0};
  const records=[];
  const emit=(kind,o)=>records.push({kind:"REASONED_RESEARCH_CUSTODY_V1_"+kind,o});
  function payload(kind,path,b){
    const base64=encode64(b),count=Math.ceil(base64.length/REASONED_RESEARCH.chunk);
    const start={schema:"res11-original-custody-payload/1",stream_id:kind+":"+path,kind,artifact_id:pin.id,role,path,bytes:b.length,sha256:sha256Bytes(b),chunks:count,encoding:"base64",manifest_sha256:manifestSha,original_run:REASONED_RESEARCH.run,original_attempt:1,original_source:REASONED_RESEARCH.source};
    emit("START",start);
    for(let index=0;index<count;index++)emit("CHUNK",{stream_id:start.stream_id,artifact_id:pin.id,index,base64:base64.slice(index*REASONED_RESEARCH.chunk,(index+1)*REASONED_RESEARCH.chunk)});
    emit("END",start);
  }
  emit("INTAKE",intake);
  payload("manifest","fixed-manifest.json",bytes(manifestRaw));
  for(const [name,o] of Object.entries({"run.json":run,"jobs.json":jobs,"artifacts.json":artifacts}))payload("metadata",name,bytes(JSON.stringify(o)));
  payload("zip",role+".zip",zip);
  for(const [name,b] of selected)payload("member",name,b);
  emit("RESULT",result);emit("PROCESS",processReceipt);
  const log=rs=>"\ufeff"+rs.map((r,i)=>"2026-12-10T01:02:03.1234567Z "+r.kind+" "+JSON.stringify(r.o)).join("\r\n")+"\r\n";
  const expected={custody_source:source,custody_run:custodyRun};
  const decode=(rs=records,m=manifestRaw,r=role,e=expected)=>decodeReasonedResearchCustodyLog(log(rs),m,r,e);
  let baseline;
  pass("Complete timestamped multi-chunk ZIP and selected member transfer",()=>{baseline=decode();need(baseline.original_zip.base64===encode64(zip)&&baseline.members.length===5&&baseline.status==="VERIFIED","baseline");});
  pass("Malformed original response remains original text",()=>need(baseline.members.find(x=>x.path.endsWith("response.json")).text==="malformed original JSON — exact bytes retained","malformed response"));
  pass("No original backup text duplicated in selected streams",()=>need(!baseline.members.some(x=>x.path.includes("/originals/"))&&baseline.intake.inspection.members===6,"selection"));
  const changed=fn=>{const rs=JSON.parse(JSON.stringify(records));fn(rs);return rs;};
  const find=(rs,suffix)=>rs.find(r=>r.kind.endsWith("_"+suffix));
  pass("Reject first missing chunk",()=>reject(()=>decode(changed(rs=>rs.splice(rs.findIndex(r=>r.kind.endsWith("_CHUNK")),1)))));
  pass("Reject duplicate chunk index",()=>reject(()=>decode(changed(rs=>{const i=rs.findIndex(r=>r.kind.endsWith("_CHUNK"));rs.splice(i,0,rs[i]);}))));
  pass("Reject reordered multi-chunk payload",()=>reject(()=>decode(changed(rs=>{const i=rs.findIndex(r=>r.kind.endsWith("_CHUNK")&&r.o.stream_id.startsWith("zip:"));[rs[i],rs[i+1]]=[rs[i+1],rs[i]];}))));
  pass("Reject payload byte mutation",()=>reject(()=>decode(changed(rs=>{const r=find(rs,"CHUNK");r.o.base64=(r.o.base64[0]==="A"?"B":"A")+r.o.base64.slice(1);}))));
  pass("Reject mismatched END stream identity",()=>reject(()=>decode(changed(rs=>find(rs,"END").o.bytes++))));
  pass("Reject wrong manifest bytes",()=>reject(()=>decode(records,manifestRaw+" ")));
  pass("Reject substituted original manifest source",()=>reject(()=>{const m=JSON.parse(manifestRaw);m.run.source="0".repeat(40);decode(records,JSON.stringify(m));}));
  pass("Reject substituted role",()=>reject(()=>decode(records,manifestRaw,"native")));
  pass("Reject substituted custody source",()=>reject(()=>decode(records,manifestRaw,role,{...expected,custody_source:"b".repeat(40)})));
  pass("Reject substituted custody run",()=>reject(()=>decode(records,manifestRaw,role,{...expected,custody_run:"40000000002"})));
  pass("Reject missing process receipt",()=>reject(()=>decode(records.slice(0,-1))));
  pass("Reject timed out collector",()=>reject(()=>decode(changed(rs=>find(rs,"PROCESS").o.timed_out=true))));
  pass("Reject nonzero collector exit",()=>reject(()=>decode(changed(rs=>find(rs,"PROCESS").o.returncode=1))));
  pass("Reject restarted collector attempt",()=>reject(()=>decode(changed(rs=>find(rs,"PROCESS").o.attempts=2))));
  pass("Reject selected member CRC substitution",()=>reject(()=>decode(changed(rs=>find(rs,"INTAKE").o.inspection.files[0].crc32="00000000"))));
  pass("Reject omitted selected member inventory",()=>reject(()=>decode(changed(rs=>find(rs,"INTAKE").o.selected_text_members.pop()))));
  pass("Reject injected extra selected original",()=>reject(()=>decode(changed(rs=>find(rs,"INTAKE").o.selected_text_members.push({name:"x.txt",bytes:0,sha256:"0".repeat(64)})))));
  pass("Reject custody PASS used to claim product acceptance",()=>reject(()=>decode(changed(rs=>find(rs,"RESULT").o.plan6_acceptance="PASS"))));
  pass("Reject collector-reported model call",()=>reject(()=>decode(changed(rs=>find(rs,"RESULT").o.model_calls=1))));
  pass("Reject collector error marker",()=>reject(()=>decode(changed(rs=>rs.push({kind:"REASONED_RESEARCH_CUSTODY_V1_ERROR",o:{status:"FAIL"}})))));
  pass("Reject duplicate manifest artifact-to-job mapping",()=>reject(()=>{const m=JSON.parse(manifestRaw);m.artifacts[1].job_id=m.artifacts[0].job_id;validateReasonedResearchManifest(m);}));
  const rejectManifest=change=>reject(()=>{const m=JSON.parse(manifestRaw);change(m);validateReasonedResearchManifest(m);});
  pass("Reject missing skipped model job",()=>rejectManifest(m=>m.jobs.pop()));
  pass("Reject renamed skipped model job",()=>rejectManifest(m=>m.jobs[3].name="different-model-job"));
  pass("Reject unskipped model job",()=>rejectManifest(m=>m.jobs[3].conclusion="success"));
  pass("Reject artifact attributed to skipped model job",()=>rejectManifest(m=>m.artifacts[0].job_id=4));
  pass("Reject swapped source and native artifact ownership",()=>rejectManifest(m=>{m.artifacts[0].job_id=2;m.artifacts[1].job_id=1;}));
  pass("Reject failed first run relabelled successful",()=>rejectManifest(m=>m.run.conclusion="success"));
  // The wire6 first logs retained an interior line BOM before a chunk timestamp.
  // These controls exercise framing only and retain strict byte/ordering checks.
  const memberChunkIndex=rs=>rs.findIndex(r=>r.kind.endsWith("_CHUNK")&&r.o.stream_id==="member:request.json"&&r.o.index===2);
  const framedLog=(rs,decorate)=>rs.map((r,i)=>decorate("2026-12-10T01:02:03.1234567Z "+r.kind+" "+JSON.stringify(r.o),r,i)).join("\r\n")+"\r\n";
  const decodeFramed=(rs,decorate)=>decodeReasonedResearchCustodyLog(framedLog(rs,decorate),manifestRaw,role,expected);
  const lineBOM=line=>"\ufeff"+line;
  const sameOriginals=got=>{
    need(got.original_zip.base64===baseline.original_zip.base64,"BOM changed original ZIP");
    need(JSON.stringify(got.members)===JSON.stringify(baseline.members),"BOM changed original members");
    need(got.status==="VERIFIED","BOM framing incomplete");
  };
  pass("Leading BOM before one interior member chunk timestamp preserves exact originals",()=>{
    const index=memberChunkIndex(records);need(index>0,"interior member chunk");
    sameOriginals(decodeFramed(records,(line,r,i)=>i===index?lineBOM(line):line));
  });
  pass("Leading BOM before every timestamp preserves exact originals",()=>sameOriginals(decodeFramed(records,lineBOM)));
  pass("Missing chunk remains rejected when every line has a leading BOM",()=>{
    const rs=changed(rs=>rs.splice(memberChunkIndex(rs),1));
    reject(()=>decodeFramed(rs,lineBOM));
  });
  pass("Duplicate chunk remains rejected when every line has a leading BOM",()=>{
    const rs=changed(rs=>{const i=memberChunkIndex(rs);rs.splice(i,0,rs[i]);});
    reject(()=>decodeFramed(rs,lineBOM));
  });
  pass("Reordered chunks remain rejected when every line has a leading BOM",()=>{
    const rs=changed(rs=>{const i=memberChunkIndex(rs);[rs[i],rs[i+1]]=[rs[i+1],rs[i]];});
    reject(()=>decodeFramed(rs,lineBOM));
  });
  pass("BOM inside base64 payload remains rejected",()=>{
    const rs=changed(rs=>{const r=rs[memberChunkIndex(rs)];r.o.base64=r.o.base64.slice(0,8)+"\ufeff"+r.o.base64.slice(8);});
    reject(()=>decodeFramed(rs,lineBOM));
  });
  pass("BOM after timestamp is not stripped as leading line framing",()=>{
    const index=memberChunkIndex(records);
    reject(()=>decodeFramed(records,(line,r,i)=>i===index?line.replace("Z ","Z \ufeff"):line));
  });
  pass("Two leading BOMs do not broaden the one-BOM framing correction",()=>{
    const index=memberChunkIndex(records);
    reject(()=>decodeFramed(records,(line,r,i)=>i===index?"\ufeff\ufeff"+line:line));
  });
  return {schema:"res11-reasoned-cloud-custody-controls/1",status:"PASS",passed:checks.length,checks,
    execution:"Pure JavaScript synthetic receiver controls; no model or original artifact reads",
    synthetic_fixture_only:true,original_artifacts_read:0,network_calls:0,model_calls:0,
    baseline_log_bytes:bytes(log(records)).length,baseline_zip_bytes:zip.length,
    baseline_selected_members:baseline.members.length};
}
if(typeof module!=="undefined")module.exports={runReasonedResearchReceiverControls};
if(typeof require!=="undefined"&&typeof module!=="undefined"&&require.main===module){
  process.stdout.write(JSON.stringify(runReasonedResearchReceiverControls(require("./read_reasoned_research_custody_log.cjs")),null,2)+"\n");
}

// Decode immutable reasoned_research custody logs only; no network, models, evaluator or original changes.
// CRC/decompression of all ZIP members is performed by the frozen stdlib CI collector.
// This separate receiver verifies log stream completeness, exact archive SHA-256/size,
// metadata bindings and original selected-member bytes against the collector inventory.
"use strict";
function utf8Bytes(s){const out=[];for(const c of s){const n=c.codePointAt(0);if(n<128)out.push(n);else if(n<2048)out.push(192|(n>>>6),128|(n&63));else if(n>=0xd800&&n<=0xdfff)throw Error("surrogate");else if(n<65536)out.push(224|(n>>>12),128|((n>>>6)&63),128|(n&63));else out.push(240|(n>>>18),128|((n>>>12)&63),128|((n>>>6)&63),128|(n&63));}return out;}
function sha256Bytes(bytes){const b=Array.from(bytes),n=b.length*8;b.push(128);while(b.length%64!==56)b.push(0);for(const v of [Math.floor(n/4294967296),n>>>0])for(let i=3;i>=0;i--)b.push((v>>>(8*i))&255);const K=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];const H=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19],R=(x,n)=>(x>>>n)|(x<<(32-n));for(let o=0;o<b.length;o+=64){const W=Array(64);for(let i=0;i<16;i++)W[i]=((b[o+i*4]<<24)|(b[o+i*4+1]<<16)|(b[o+i*4+2]<<8)|b[o+i*4+3])>>>0;for(let i=16;i<64;i++){const x=W[i-15],y=W[i-2];W[i]=(W[i-16]+(R(x,7)^R(x,18)^(x>>>3))+W[i-7]+(R(y,17)^R(y,19)^(y>>>10)))>>>0;}let[a,c,d,e,f,g,h,j]=H;for(let i=0;i<64;i++){const t=(j+(R(f,6)^R(f,11)^R(f,25))+((f&g)^(~f&h))+K[i]+W[i])>>>0;const u=((R(a,2)^R(a,13)^R(a,22))+((a&c)^(a&d)^(c&d)))>>>0;j=h;h=g;g=f;f=(e+t)>>>0;e=d;d=c;c=a;a=(t+u)>>>0;}const a2=[a,c,d,e,f,g,h,j];for(let i=0;i<8;i++)H[i]=(H[i]+a2[i])>>>0;}return H.map(x=>x.toString(16).padStart(8,"0")).join("");}
function sha256String(s){return sha256Bytes(utf8Bytes(s));}
function strictJSON(raw) {
  if (typeof raw !== 'string' || utf8Bytes(raw).length > 8*1024*1024) throw Error('JSON byte bound');
  let i=0;
  const ws=()=>{while(i<raw.length && /[ \n\r\t]/.test(raw[i]))i++;};
  function string() {const start=i++;while(i<raw.length){if(raw[i]==='\\'){i+=2;continue;}if(raw[i++]==='"')return JSON.parse(raw.slice(start,i));}throw Error('Unterminated JSON string');}
  function value(depth=0) {
    if(depth>96)throw Error('JSON nesting bound');ws();const c=raw[i];
    if(c==='"')return string();
    if(c==='{'){i++;const out=Object.create(null),keys=new Set();ws();if(raw[i]==='}'){i++;return out;}while(true){ws();if(raw[i]!=='"')throw Error('Object key');const k=string();if(keys.has(k))throw Error('Duplicate JSON key: '+k);keys.add(k);ws();if(raw[i++]!==':')throw Error('Object colon');out[k]=value(depth+1);ws();const d=raw[i++];if(d==='}')return out;if(d!==',')throw Error('Object separator');}}
    if(c==='['){i++;const out=[];ws();if(raw[i]===']'){i++;return out;}while(true){if(out.length>100000)throw Error('Array bound');out.push(value(depth+1));ws();const d=raw[i++];if(d===']')return out;if(d!==',')throw Error('Array separator');}}
    for(const [s,v]of[['true',true],['false',false],['null',null]])if(raw.startsWith(s,i)){i+=s.length;return v;}
    const m=raw.slice(i).match(/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/);if(!m)throw Error('JSON scalar');i+=m[0].length;const n=Number(m[0]);if(!Number.isFinite(n))throw Error('Nonfinite JSON');return n;
  }
  const result=value();ws();if(i!==raw.length)throw Error('Trailing JSON');return result;
}
function canonical(value) {
  if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
  if(value && typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
  return JSON.stringify(value);
}
function same(a,b) {return canonical(a)===canonical(b);}

const REASONED_RESEARCH = Object.freeze({
  repository:"Oleksii-debug/AudioTacticalFPS",
  source:"e13e9b702340281b54f8bf64430ed64a982e8ba9",
  run:48467709260, attempt:1, branch:"res11/plan6-reasoned-research-regression-20261209",
  workflow:".github/workflows/res11-reasoned-research-regression.yml", chunk:16384, maxZip:4*1024*1024,
  maxMember:8*1024*1024, maxLog:8*1024*1024
});
const REASONED_RESEARCH_ROLES=Object.freeze(["source","native","aggregate"]);
const REASONED_RESEARCH_JOB_NAMES=Object.freeze({source:"source-contracts",native:"native-entrypoint",aggregate:"aggregate-first-outputs"});
const REASONED_RESEARCH_SKIPPED_JOB="actual-qwen";
function need(test,code){if(!test)throw Error(code);}
function exactKeys(o,keys,code){need(o&&typeof o==="object"&&!Array.isArray(o)&&same(Object.keys(o).sort(),keys.slice().sort()),code);}
function safeInteger(n,max=Number.MAX_SAFE_INTEGER){return Number.isSafeInteger(n)&&n>0&&n<=max;}
function decode64(s){
  need(typeof s==="string"&&s.length%4===0&&/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(s),"base64 syntax");
  const alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  const out=[];
  for(let i=0;i<s.length;i+=4){
    const a=alphabet.indexOf(s[i]),b=alphabet.indexOf(s[i+1]),c=alphabet.indexOf(s[i+2]),d=alphabet.indexOf(s[i+3]);
    out.push((a<<2)|(b>>4));
    if(s[i+2]!=="=")out.push(((b&15)<<4)|(c>>2));
    else need((b&15)===0,"base64 pad bits");
    if(s[i+3]!=="=")out.push(((c&3)<<6)|d);
    else if(s[i+2]!=="=")need((c&3)===0,"base64 pad bits");
  }
  return out;
}
function encode64(bytes){
  const a="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/",out=[];
  for(let i=0;i<bytes.length;i+=3){
    const x=bytes[i],y=bytes[i+1],z=bytes[i+2];
    out.push(a[x>>2],a[((x&3)<<4)|((y||0)>>4)],
             i+1<bytes.length?a[((y&15)<<2)|((z||0)>>6)]:"=",
             i+2<bytes.length?a[z&63]:"=");
  }
  return out.join("");
}
function decodeUtf8(b){
  const out=[];
  for(let i=0;i<b.length;){
    const a=b[i++];let n,c,min;
    if(a<128){out.push(String.fromCharCode(a));continue;}
    if(a>=0xc2&&a<=0xdf){n=1;c=a&31;min=0x80;}
    else if(a>=0xe0&&a<=0xef){n=2;c=a&15;min=0x800;}
    else if(a>=0xf0&&a<=0xf4){n=3;c=a&7;min=0x10000;}
    else throw Error("UTF-8 leading byte");
    need(i+n<=b.length,"UTF-8 truncated");
    for(let k=0;k<n;k++){const d=b[i++];need((d&0xc0)===0x80,"UTF-8 continuation");c=(c<<6)|(d&63);}
    need(c>=min&&c<=0x10ffff&&!(c>=0xd800&&c<=0xdfff),"UTF-8 scalar");
    out.push(String.fromCodePoint(c));
  }
  return out.join("");
}
function crc32(bytes){
  let crc=0xffffffff;
  for(const b of bytes){crc^=b;for(let j=0;j<8;j++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);}
  return ((crc^0xffffffff)>>>0).toString(16).padStart(8,"0");
}
function reasoned_researchArtifactName(role){
  const prefixes={source:"res11-reasoned-source-",native:"res11-reasoned-native-entrypoint-",aggregate:"res11-reasoned-campaign-"};
  return Object.hasOwn(prefixes,role)?prefixes[role]+REASONED_RESEARCH.source:"res11-reasoned-cohort-"+REASONED_RESEARCH.source+"-"+role;
}
function validateReasonedResearchManifest(m){
  exactKeys(m,["schema","repository","run","jobs","artifacts"],"manifest keys");
  need(m.schema==="res11-fixed-campaign-artifact-custody/1"&&m.repository===REASONED_RESEARCH.repository,"manifest schema");
  exactKeys(m.run,["id","attempt","source","branch","event","conclusion","workflow_path"],"manifest run keys");
  need(m.run.id===REASONED_RESEARCH.run&&m.run.attempt===1&&m.run.source===REASONED_RESEARCH.source
    &&m.run.event==="push"&&m.run.conclusion==="failure"
    &&m.run.branch===REASONED_RESEARCH.branch&&m.run.workflow_path===REASONED_RESEARCH.workflow,"manifest run binding");
  need(Array.isArray(m.jobs)&&m.jobs.length===4&&Array.isArray(m.artifacts)&&m.artifacts.length===3,"manifest coverage");
  const jobs=new Set(),jobNames=new Set(),ids=new Set(),names=new Set(),roles=new Set(),artifactJobs=new Set();
  for(const j of m.jobs){
    exactKeys(j,["id","name","conclusion"],"manifest job keys");
    need(safeInteger(j.id)&&!jobs.has(j.id)&&typeof j.name==="string"&&j.name.length>0&&j.name.length<=240&&!jobNames.has(j.name)
      &&["success","failure","cancelled","skipped","timed_out","action_required","neutral","stale"].includes(j.conclusion),"manifest job");
    jobs.add(j.id);jobNames.add(j.name);
  }
  const byId=new Map(m.jobs.map(j=>[j.id,j]));
  const skipped=m.jobs.filter(j=>j.name===REASONED_RESEARCH_SKIPPED_JOB);
  need(same(Array.from(jobNames).sort(),Object.values(REASONED_RESEARCH_JOB_NAMES).concat(REASONED_RESEARCH_SKIPPED_JOB).sort())
    &&skipped.length===1&&skipped[0].conclusion==="skipped","manifest skipped model job");
  const skippedId=skipped[0].id;
  for(const a of m.artifacts){
    exactKeys(a,["role","id","name","bytes","sha256","job_id"],"manifest artifact keys");
    need(REASONED_RESEARCH_ROLES.includes(a.role)&&!roles.has(a.role)&&safeInteger(a.id)&&!ids.has(a.id)
      &&safeInteger(a.bytes,REASONED_RESEARCH.maxZip)&&a.name===reasoned_researchArtifactName(a.role)&&!names.has(a.name)
      &&/^[0-9a-f]{64}$/.test(a.sha256)&&jobs.has(a.job_id)
      &&byId.get(a.job_id).name===REASONED_RESEARCH_JOB_NAMES[a.role]&&!artifactJobs.has(a.job_id),"manifest artifact");
    roles.add(a.role);ids.add(a.id);names.add(a.name);artifactJobs.add(a.job_id);
  }
  need(roles.size===REASONED_RESEARCH_ROLES.length&&artifactJobs.size===jobs.size-1&&!artifactJobs.has(skippedId),"manifest artifact ownership coverage");
  return m;
}
function reasoned_researchSelectedMember(role,name){
  if(!REASONED_RESEARCH_ROLES.includes(role))return false;
  if(!name.includes("/"))return /\.(json|txt)$/.test(name);
  if(!role.startsWith("regression-v"))return false;
  return /^actual\/case-[0-9]{2}\/(input|request|response|draft|result|source-metadata-binding)\.(json|txt)$/.test(name)
    ||["actual/frozen-corpus.json","actual/frozen-policy.json","actual/result.json","actual/source-setup-preflight.json","actual/research-backup/manifest.json"].includes(name);
}
function validateReasonedResearchMetadata(m,run,jobs,artifacts){
  need(run.id===m.run.id&&run.run_attempt===1&&run.head_sha===m.run.source
    &&run.head_branch===m.run.branch&&run.path===m.run.workflow_path&&run.event===m.run.event
    &&run.status==="completed"&&run.conclusion===m.run.conclusion&&run.repository?.full_name===m.repository,"original API run");
  need(jobs.total_count===4&&Array.isArray(jobs.jobs)&&jobs.jobs.length===4,"original API jobs count");
  const jb=new Map(jobs.jobs.map(j=>[j.id,j]));need(jb.size===4,"original API duplicate job");
  for(const p of m.jobs){
    const j=jb.get(p.id);
    need(j&&j.run_id===REASONED_RESEARCH.run&&j.run_attempt===1&&j.head_sha===REASONED_RESEARCH.source
      &&j.head_branch===m.run.branch&&j.name===p.name&&j.status==="completed"&&j.conclusion===p.conclusion,"original API job");
  }
  need(artifacts.total_count===3&&Array.isArray(artifacts.artifacts)&&artifacts.artifacts.length===3,"original API artifacts count");
  const ab=new Map(artifacts.artifacts.map(a=>[a.id,a]));need(ab.size===3,"original API duplicate artifact");
  for(const p of m.artifacts){
    const a=ab.get(p.id);
    need(a&&a.name===p.name&&a.size_in_bytes===p.bytes&&a.digest==="sha256:"+p.sha256
      &&a.expired===false&&a.workflow_run?.id===REASONED_RESEARCH.run&&a.workflow_run?.head_sha===REASONED_RESEARCH.source,"original API artifact");
  }
}
function decodeReasonedResearchCustodyLog(rawLog,manifestRaw,role,expected){
  need(typeof rawLog==="string"&&utf8Bytes(rawLog).length<=REASONED_RESEARCH.maxLog,"log byte bound");
  need(typeof manifestRaw==="string"&&utf8Bytes(manifestRaw).length<=128*1024,"manifest byte bound");
  const manifest=validateReasonedResearchManifest(strictJSON(manifestRaw)),manifestSha=sha256String(manifestRaw);
  const pin=manifest.artifacts.find(a=>a.role===role);need(pin,"unknown role");
  need(expected&&/^[0-9a-f]{40}$/.test(expected.custody_source)&&safeInteger(Number(expected.custody_run)),"expected custody identity");
  const streams=new Map();let active=null,intake=null,result=null,processReceipt=null;
  // GitHub can begin an interior log segment with one BOM before its timestamp.
  // Strip only that leading line framing character; original payload bytes stay exact.
  for(const rawLine of rawLog.split(/\r?\n/)){
    const line=rawLine.replace(/^\ufeff/,"").replace(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[.]\d+Z /,"");
    if(!line.startsWith("REASONED_RESEARCH_CUSTODY_V1_"))continue;
    const pos=line.indexOf(" ");need(pos>0,"marker syntax");
    const kind=line.slice(0,pos),o=strictJSON(line.slice(pos+1));
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_ERROR")throw Error("collector error");
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_INTAKE"){
      need(!intake&&!active&&streams.size===0&&!result&&!processReceipt,"intake order");
      intake=o;continue;
    }
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_START"){
      need(intake&&!active&&!result&&!processReceipt,"start order");
      exactKeys(o,["schema","stream_id","kind","artifact_id","role","path","bytes","sha256","chunks","encoding","manifest_sha256","original_run","original_attempt","original_source"],"start keys");
      need(o.schema==="res11-original-custody-payload/1"&&o.artifact_id===pin.id&&o.role===role
        &&o.manifest_sha256===manifestSha&&o.original_run===REASONED_RESEARCH.run&&o.original_attempt===1&&o.original_source===REASONED_RESEARCH.source
        &&o.encoding==="base64"&&["manifest","metadata","zip","member"].includes(o.kind)
        &&typeof o.path==="string"&&o.path.length>0&&o.path.length<=512
        &&o.stream_id===o.kind+":"+o.path&&!streams.has(o.stream_id)
        &&Number.isSafeInteger(o.bytes)&&o.bytes>=0&&o.bytes<=REASONED_RESEARCH.maxMember
        &&/^[0-9a-f]{64}$/.test(o.sha256)
        &&o.chunks===Math.ceil((4*Math.ceil(o.bytes/3))/REASONED_RESEARCH.chunk),"start binding");
      active={summary:o,chunks:[]};continue;
    }
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_CHUNK"){
      need(active&&!result&&!processReceipt,"chunk without active stream");
      exactKeys(o,["stream_id","artifact_id","index","base64"],"chunk keys");
      need(o.stream_id===active.summary.stream_id&&o.artifact_id===pin.id
        &&o.index===active.chunks.length&&o.index<active.summary.chunks
        &&typeof o.base64==="string"&&o.base64.length>0&&o.base64.length<=REASONED_RESEARCH.chunk
        &&(o.index===active.summary.chunks-1||o.base64.length===REASONED_RESEARCH.chunk),"chunk order or size");
      active.chunks.push(o.base64);continue;
    }
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_END"){
      need(active&&same(o,active.summary)&&active.chunks.length===o.chunks,"end binding");
      const base64=active.chunks.join(""),bytes=decode64(base64);
      need(bytes.length===o.bytes&&sha256Bytes(bytes)===o.sha256,"payload digest or size");
      let text=null;try{text=decodeUtf8(bytes);}catch{}
      streams.set(o.stream_id,{...o,base64,text,crc32:crc32(bytes)});active=null;continue;
    }
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_RESULT"){
      need(intake&&!active&&!result&&!processReceipt,"result order");result=o;continue;
    }
    if(kind==="REASONED_RESEARCH_CUSTODY_V1_PROCESS"){
      need(result&&!active&&!processReceipt,"process order");processReceipt=o;continue;
    }
    throw Error("unknown custody marker");
  }
  need(intake&&result&&processReceipt&&!active,"incomplete custody log");
  need(intake.schema==="res11-reasoned-original-zip-intake/1"&&intake.status==="VERIFIED"
    &&["id","role","name","bytes","sha256","job_id"].every(k=>intake[k]===pin[k])
    &&intake.original_run===REASONED_RESEARCH.run&&intake.original_attempt===1&&intake.original_source===REASONED_RESEARCH.source
    &&intake.manifest_sha256===manifestSha&&intake.original_bytes_repacked===false&&intake.members_extracted===false,"intake binding");
  need(result.schema==="res11-reasoned-original-custody/1"&&result.status==="PASS"
    &&result.source_commit===expected.custody_source&&String(result.custody_run_id)===String(expected.custody_run)&&result.custody_run_attempt===1
    &&result.original_source===REASONED_RESEARCH.source&&result.original_run===REASONED_RESEARCH.run&&result.original_attempt===1
    &&result.manifest_sha256===manifestSha&&same(result.verified_artifact,pin)
    &&result.model_calls===0&&result.evaluation_calls===0&&result.automatic_retry===false
    &&result.original_outputs_replaced===false&&result.artifact_download_attempts===1&&result.metadata_requests===3
    &&result.independent_quality==="NOT_ASSESSED_BY_CUSTODY_READER"&&result.plan6_acceptance==="NOT_DECIDED","result binding");
  need(processReceipt.schema==="res11-reasoned-custody-process/1"&&processReceipt.source_commit===expected.custody_source
    &&processReceipt.role===role&&String(processReceipt.custody_run_id)===String(expected.custody_run)
    &&processReceipt.custody_run_attempt===1&&processReceipt.manifest_sha256===manifestSha
    &&processReceipt.hard_seconds===250&&processReceipt.kill_grace_seconds===10
    &&processReceipt.attempts===1&&processReceipt.automatic_retry===false
    &&processReceipt.timed_out===false&&processReceipt.termination_confirmed===true
    &&processReceipt.returncode===0&&processReceipt.model_calls===0&&processReceipt.evaluation_calls===0,"process binding");
  const zip=streams.get("zip:"+role+".zip");
  need(zip&&zip.bytes===pin.bytes&&zip.sha256===pin.sha256,"original archive stream binding");
  need(streams.get("manifest:fixed-manifest.json")?.text===manifestRaw,"exact manifest stream");
  const metadata={};
  for(const name of ["run.json","jobs.json","artifacts.json"]){
    const stream=streams.get("metadata:"+name);need(stream&&stream.text!==null,"API metadata stream");
    metadata[name]=strictJSON(stream.text.replace(/^\ufeff/,""));
  }
  validateReasonedResearchMetadata(manifest,metadata["run.json"],metadata["jobs.json"],metadata["artifacts.json"]);
  const inventory=intake.inspection;
  need(inventory&&Array.isArray(inventory.files)&&inventory.files.length===inventory.members
    &&inventory.members>0&&inventory.members<=4096,"ZIP inventory count");
  const byName=new Map();let total=0;
  for(const f of inventory.files){
    need(typeof f.name==="string"&&!byName.has(f.name)&&Number.isSafeInteger(f.bytes)&&f.bytes>=0&&f.bytes<=REASONED_RESEARCH.maxMember
      &&/^[0-9a-f]{64}$/.test(f.sha256)&&/^[0-9a-f]{8}$/.test(f.crc32)&&typeof f.directory==="boolean","ZIP inventory member");
    byName.set(f.name,f);total+=f.bytes;
  }
  need(total===inventory.uncompressed_bytes&&total<=32*1024*1024,"ZIP inventory total");
  const selected=inventory.files.filter(f=>!f.directory&&reasoned_researchSelectedMember(role,f.name)).map(f=>({name:f.name,bytes:f.bytes,sha256:f.sha256})).sort((a,b)=>a.name<b.name?-1:a.name>b.name?1:0);
  need(same(selected,intake.selected_text_members)&&result.members_verified===inventory.members
    &&result.selected_members_transferred===selected.length,"selected original inventory");
  const members=[];
  for(const f of selected){
    const stream=streams.get("member:"+f.name),all=byName.get(f.name);
    need(stream&&stream.bytes===f.bytes&&stream.sha256===f.sha256&&stream.crc32===all.crc32,"selected member binding");
    members.push(stream);
  }
  need(streams.size===5+selected.length,"unexpected or missing stream");
  const source=members.find(x=>x.path==="source-commit.txt");
  if(source)need(source.text!==null&&source.text.replace(/^\ufeff/,"").trim()===REASONED_RESEARCH.source,"source commit member");
  return {schema:"res11-reasoned-cloud-custody-intake/1",status:"VERIFIED",role,
    original_run:REASONED_RESEARCH.run,original_source:REASONED_RESEARCH.source,original_attempt:1,manifest_sha256:manifestSha,
    custody_source:expected.custody_source,custody_run:String(expected.custody_run),
    raw_log_sha256:sha256String(rawLog),original_zip:zip,members,metadata,intake,result,process:processReceipt,
    integrity_method:"Independent SHA-256, byte count, chunk completeness and selected-member CRC; complete ZIP CRC/decompression by frozen stdlib CI collector",
    model_calls:0,evaluation_calls:0,quality:"NOT_ASSESSED_BY_CUSTODY_RECEIVER",plan6_acceptance:"NOT_DECIDED"};
}
if(typeof module!=="undefined")module.exports={decodeReasonedResearchCustodyLog,validateReasonedResearchManifest,validateReasonedResearchMetadata,sha256Bytes,sha256String,encode64,decode64,decodeUtf8,crc32,strictJSON,reasoned_researchSelectedMember,reasoned_researchArtifactName,REASONED_RESEARCH,REASONED_RESEARCH_ROLES};
if(typeof require!=="undefined"&&typeof module!=="undefined"&&require.main===module){
  const fs=require("node:fs"),args=process.argv.slice(2),options={};
  for(let i=0;i<args.length;i+=2){need(args[i]?.startsWith("--")&&typeof args[i+1]==="string","CLI arguments");need(!Object.hasOwn(options,args[i]),"duplicate CLI argument");options[args[i]]=args[i+1];}
  exactKeys(options,["--log","--manifest","--role","--custody-source","--custody-run","--output"],"CLI required arguments");
  const result=decodeReasonedResearchCustodyLog(fs.readFileSync(options["--log"],"utf8"),fs.readFileSync(options["--manifest"],"utf8"),options["--role"],{custody_source:options["--custody-source"],custody_run:options["--custody-run"]});
  fs.writeFileSync(options["--output"],JSON.stringify(result,null,2)+"\n",{flag:"wx"});
  process.stdout.write(JSON.stringify({status:result.status,role:result.role,zip_bytes:result.original_zip.bytes,members:result.members.length,quality:result.quality})+"\n");
}

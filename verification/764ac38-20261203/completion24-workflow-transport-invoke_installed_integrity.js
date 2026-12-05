"use strict";
// Invocation scaffolding only. The pinned decoder and three analytical programs
// execute unchanged only when genuine admitted installed originals are supplied.
// No network, application/model import, source contracts or native inference.
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const PINS={
  "helper": {
    "file": "installed_owner_artifact.py",
    "blob": "b19dde8b4611126449350df3c661abc5a5f941cd",
    "bytes": 78137,
    "sha256": "46cd32dc18c790231461327c7c10f2a46a5f5eead0b5a0974b4729a100480b06"
  },
  "adapter": {
    "file": "recover_installed_owner_zip.py",
    "blob": "ae7b9e93ef12b0312f4f21ab0d201a60aecd1917",
    "bytes": 25029,
    "sha256": "b31605eedb90d891b1aba37fe2c6e495f14ca4f169775f76ec74b157012a8ae3"
  },
  "bridge": {
    "file": "restore_installed_originals.js",
    "blob": "f899936457e15723ffb18796bc2f30b929c8240f",
    "bytes": 16942,
    "sha256": "b510b05a26327075e9b44dc431ae1637885262afac8ff42a67b2cb63133b9f4d"
  },
  "metadata": {
    "file": "execution_metadata_page1.py",
    "blob": "da3b287ad71076d2995024509ca4b3e101b62462",
    "bytes": 5375,
    "sha256": "ed40ace22d0ec476b6b05280fb616a75b0c9def6880d8d7c4e8ea67ea7fccc79"
  },
  "audit": {
    "file": "installed_data_audit.json",
    "blob": "f2a0d0c60b376a0845aad9dc3ecf1aeaaa82eae4",
    "bytes": 81825,
    "sha256": "a0821e99c185e88f6ed31a904888458e5671e357d05a2fee7539c9858cb45684"
  },
  "geometry": {
    "file": "frozen-request-geometry.json",
    "blob": "87c51b0af5e7844f04bd6a0d5db1714125b2b763",
    "bytes": 226434,
    "sha256": "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"
  },
  "corpus": {
    "file": "res09_quality_cases.py",
    "blob": "38e65befbed5872258cb8a0da12fa882f98d9a25",
    "bytes": 13346,
    "sha256": "701c2ff0d0eb6376acd4a3d79c873d80df9befe9bde024bce8ca977d93a858fd"
  },
  "hash": {
    "file": "sha256_source.js",
    "blob": "a46ce1eb621bf9b576ccf80b27737636bbe4a4b4",
    "bytes": 2165,
    "sha256": "062f98c937f6c663d1e8a9f4292be7f1bade9b3c920b2c8534bbc6cdbf084ba9"
  }
};
const MiB=1024**2;
function check(value,label){if(!value)throw new Error(label);}
function identity(raw){return {bytes:raw.length,sha256:crypto.createHash("sha256").update(raw).digest("hex")};}
function git(raw){return crypto.createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex");}
function ordinary(file,directory=false){
 const name=path.resolve(file);let current=name;
 for(;;){const s=fs.lstatSync(current);check(!s.isSymbolicLink(),"Linked local input refused");const parent=path.dirname(current);if(parent===current)break;current=parent;}
 const s=fs.lstatSync(name);
 check(directory?s.isDirectory():s.isFile()&&s.nlink===1,"Ordinary local input required");return s;
}
const stamp=s=>[s.dev,s.ino,s.size,s.mtimeMs,s.ctimeMs];
function read(file,expected,maximum){
 check(Number.isSafeInteger(expected.bytes)&&expected.bytes>=0&&expected.bytes<=maximum
   &&typeof expected.sha256==="string"&&/^[0-9a-f]{64}$/.test(expected.sha256),"Exact bounded input identity required");
 const before=ordinary(file);check(before.size===expected.bytes,"Exact input size required");
 const raw=fs.readFileSync(file);
 check(JSON.stringify(stamp(before))===JSON.stringify(stamp(ordinary(file))),"Input changed during read");
 const actual=identity(raw);check(actual.bytes===expected.bytes&&actual.sha256===expected.sha256,"Complete input hash differs");
 if(expected.blob)check(git(raw)===expected.blob,"Complete source Git identity differs");
 return raw;
}
function utf8(raw){const text=raw.toString("utf8");check(Buffer.from(text,"utf8").equals(raw),"Strict UTF8 source required");return text;}
function argBytes(value){check(/^(0|[1-9][0-9]*)$/.test(value),"Canonical byte argument required");const n=Number(value);check(Number.isSafeInteger(n),"Safe byte argument required");return n;}
function jsonBytes(value){return Buffer.from(JSON.stringify(value,null,2)+"\n","utf8");}
const argv=process.argv.slice(2);
check(argv.length===7,"Usage: node invoke_installed_integrity.js WORK RECEIPT_BYTES RECEIPT_SHA256 AUTHORITY_FILE AUTHORITY_BYTES AUTHORITY_SHA256 NEW_OUTPUT");
const work=path.resolve(argv[0]),receiptIdentity={bytes:argBytes(argv[1]),sha256:argv[2]};
const authorityPath=path.resolve(argv[3]),authorityIdentity={bytes:argBytes(argv[4]),sha256:argv[5]},output=path.resolve(argv[6]);
ordinary(work,true);ordinary(path.dirname(output),true);
check(!fs.existsSync(output),"The audit output directory must be new");
check(output!==work&&!output.startsWith(work+path.sep)&&!work.startsWith(output+path.sep),"Audit outputs must be separate from admitted originals");
check(output!==__dirname&&!__dirname.startsWith(output+path.sep),"Audit output must not contain its source directory");
const sourceBefore={},sourceText={};
for(const [name,pin]of Object.entries(PINS)){const raw=read(path.join(__dirname,pin.file),pin,MiB);sourceBefore[name]=identity(raw);sourceText[name]=utf8(raw);}
const audit=JSON.parse(sourceText.audit);
const required=["original_decoding_and_lexemes","two_level_original_reassembly","complete_installed_native_replay","complete_installed_export_reconstruction","installed_runtime_and_ownership"];
check(JSON.stringify(audit.programs.map(p=>p.name))===JSON.stringify(required),"Exact five prepared source programs required");
for(const p of audit.programs){const raw=Buffer.from(p.source,"utf8"),actual=identity(raw);check(actual.bytes===p.bytes&&actual.sha256===p.sha256,"Prepared program source hash differs");}
const utility=audit.closed_standalone_tools.utilities,utilityRaw=Buffer.from(utility.source,"utf8");
check(git(utilityRaw)===utility.git_blob&&identity(utilityRaw).bytes===utility.bytes&&identity(utilityRaw).sha256===utility.sha256,"Exact original arithmetic utility required");
const programs=Object.fromEntries(audit.programs.map(p=>[p.name,p]));
const originalUtils=new Function(programs.original_decoding_and_lexemes.source)();
const parseOriginalJSON=originalUtils.parseOriginalJSON;
const authorityRaw=read(authorityPath,authorityIdentity,256*1024);
const authority=parseOriginalJSON(utf8(authorityRaw)).value;
const receiptRaw=read(path.join(work,"direct-local-materialization.json"),receiptIdentity,16*MiB);
const U=new Function("load",utility.source)(key=>{check(key==="hash","Only pinned original hash source may load");return sourceText.hash;});
const geometry=parseOriginalJSON(sourceText.geometry).value,corpusSource=sourceText.corpus;
const started=Date.now(),outputs={};let phase="input-retention";
fs.mkdirSync(output,{recursive:false});
function retain(name,raw){const file=path.join(output,name);fs.writeFileSync(file,raw,{flag:"wx"});const result={path:name,...identity(raw),git_identity:git(raw)};check(fs.readFileSync(file).equals(raw),"Complete audit output write differs");return result;}
function save(name,value){const row=retain(name,jsonBytes(value));outputs[name]=row;return row;}
try{
 retain("authority-original.json",authorityRaw);
 retain("local-recovery-receipt-original.json",receiptRaw);
 phase="direct-original-recovery";
 const recovered=new Function("require",sourceText.bridge)(require).restoreLocalInstalledOriginals(
   work,receiptIdentity,authority,U,originalUtils);
 save("recovery-provenance.json",recovered.provenance);
 const original=recovered.original;
 const qualificationJSON=parseOriginalJSON(original("native/qualification.json").text);
 const qualification=qualificationJSON.value;
 const liveJSON=parseOriginalJSON(original("native/run/native-live-after.json").text);
 phase="complete-native-replay";
 const native=new Function("U","input",programs.complete_installed_native_replay.source)(
   U,{geometry,qualification,original,liveJSON});
 check(native.status==="PASS"&&native.requests===93&&native.generic_wire_records===94
   &&native.generations===328&&native.candidates===1312&&native.scoring_calls===2624,
   "Complete unchanged installed native review result required");
 save("native-replay.json",native);
 phase="complete-export-reconstruction";
 const documents=new Function("U","input",programs.complete_installed_export_reconstruction.source)(
   U,{geometry,qualification,original,parseOriginalJSON,outputs:native.reconstructed_outputs,corpusSource});
 check(documents.status==="PASS"&&documents.all_parts===464&&documents.formal_rows===64
   &&documents.full_notes===2&&documents.full_longs===2&&documents.exports.length===14,
   "Complete unchanged installed export reconstruction result required");
 save("export-reconstruction.json",documents);
 phase="runtime-and-ownership";
 const runtime=new Function("U","input",programs.installed_runtime_and_ownership.source)(
   U,{qualification,live:liveJSON.value,original,parseOriginalJSON,authority,fixed:audit.fixed_runtime});
 check(runtime.status==="PASS"&&runtime.held_payload_files===1150&&runtime.site_files===1140,
   "Complete unchanged installed runtime and ownership result required");
 save("runtime-ownership.json",runtime);
 phase="complete-after-identity";
 const sourceAfter={};
 for(const [name,pin]of Object.entries(PINS))sourceAfter[name]=identity(read(path.join(__dirname,pin.file),pin,MiB));
 check(read(authorityPath,authorityIdentity,256*1024).equals(authorityRaw),"Original authority changed");
 check(read(path.join(work,"direct-local-materialization.json"),receiptIdentity,16*MiB).equals(receiptRaw),"Original recovery receipt changed");
 for(const row of Object.values(outputs))read(path.join(output,row.path),row,512*MiB);
 const report={
  schema:"resonance-madlad7-v2-local-installed-integrity-invocation/1",status:"PASS",
  scope:"Complete technical installed-original data analysis. Linguistic acceptance and private publication remain separate.",
  actual_authority:authority,transport:"DIRECT_LOCAL_ORIGINAL_ZIP",
  original_recovery_receipt:receiptIdentity,original_authority:authorityIdentity,
  source_pins:PINS,source_before:sourceBefore,source_after:sourceAfter,
  unchanged_programs:audit.programs.map(p=>({name:p.name,bytes:p.bytes,sha256:p.sha256,
    executed:p.name!=="two_level_original_reassembly"})),
  complete_outputs:outputs,elapsed_seconds:(Date.now()-started)/1000,
  local_analysis_host:{node:process.version,platform:process.platform,scope:"DATA_ONLY_NOT_INSTALLED_RUNTIME"},
  numerical_reconstruction_runtime_status:"PASS",
  all_originals_preserved:true,raw_originals_rewritten:false,
  source_contracts_or_model_or_native_invoked:false,
  whole_original_journal_is_not_this_review:true,linguistic_acceptance:"SEPARATE_REVIEW_REQUIRED"
 };
 const result=retain("integrity-invocation.json",jsonBytes(report));
 console.log(JSON.stringify({status:"PASS",report:result,complete_outputs:outputs}));
}catch(primary){
 try{save("integrity-failure.json",{
  schema:"resonance-madlad7-v2-local-installed-integrity-invocation/1",status:"FAIL",phase,
  actual_authority:authority,original_recovery_receipt:receiptIdentity,original_authority:authorityIdentity,
  source_pins:PINS,completed_outputs:outputs,error_type:primary?.name||"Error",
  error_message:String(primary?.message||primary),source_contracts_or_model_or_native_invoked:false,
  linguistic_acceptance:"NOT_CLAIMED"
 });}catch(secondary){process.stderr.write("Failure evidence write error: "+String(secondary?.name||"Error")+"\n");}
 throw primary;
}

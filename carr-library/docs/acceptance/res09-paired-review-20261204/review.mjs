// Offline, review-only diagnostic; no production dependency or network use.
import {readFileSync} from "node:fs";
import {resolve} from "node:path";
import {createHash} from "node:crypto";
function assert(ok,msg){if(!ok)throw new Error(msg)}

function inventory(rows){
  assert(Array.isArray(rows)&&rows.length===64,"Expected 64 rows");
  const by=new Map();
  for(const r of rows){
    assert(["en-uk","uk-en"].includes(r.direction)&&/^Q(00[1-9]|0[12][0-9]|03[0-2])$/.test(r.id),"Invalid direction or id");
    const k=r.direction+"/"+r.id;
    assert(!by.has(k),"Duplicate "+k);
    assert(/^[a-f0-9]{64}$/.test(r.source_sha256)&&/^[a-f0-9]{64}$/.test(r.derivative_sha256),"Bad digest "+k);
    by.set(k,r);
  }
  return by;
}

function tokens(s){return s.match(/[\p{L}\p{M}]+/gu)||[]}

function newTokens(source,output,predicate){
  const count=new Map();for(const t of tokens(source))if(predicate(t))count.set(t,(count.get(t)||0)+1);
  const added=[];for(const t of tokens(output))if(predicate(t)){if(count.get(t)>0)count.set(t,count.get(t)-1);else added.push(t);}
  return added;
}

function flags(source,output,direction){
  const digits=s=>(s.match(/[0-9]+/g)||[]).sort();
  const mixed=t=>/\p{Script=Latin}/u.test(t)&&/\p{Script=Cyrillic}/u.test(t);
  const result={digit_run_difference:JSON.stringify(digits(source))!==JSON.stringify(digits(output)),new_mixed_script_tokens:newTokens(source,output,mixed),unchanged:source===output};
  if(direction==="en-uk")result.new_tokens_with_russian_specific_letters=newTokens(source,output,t=>/[ёъыэ]/iu.test(t));
  else result.new_cyrillic_tokens=newTokens(source,output,t=>/\p{Script=Cyrillic}/u.test(t));
  return result;
}

function hasFlags(f){return Object.values(f).some(v=>Array.isArray(v)?v.length>0:v===true)}

function audit(mad,qw,rev,hash){
  const a=inventory(mad),b=inventory(qw),c=inventory(rev),rows=[];
  for(const key of [...a.keys()].sort()){
    const m=a.get(key),q=b.get(key),r=c.get(key);
    assert(q&&r,"Missing matched row "+key);
    for(const x of [m,q]){
      assert(typeof x.source==="string"&&x.source.trim()&&typeof x.derivative==="string"&&x.derivative.trim(),"Missing text "+key);
      if(hash)assert(hash(x.source)===x.source_sha256&&hash(x.derivative)===x.derivative_sha256,"Text digest mismatch "+key);
    }
    assert(m.source===q.source&&m.source_sha256===q.source_sha256,"Source mismatch "+key);
    assert(q.source_sha256===r.source_sha256&&q.derivative_sha256===r.derivative_sha256,"Review mismatch "+key);
    assert(["MATERIAL","EDIT_OR_REVIEW","NO_OBVIOUS_MATERIAL_DEFECT"].includes(m.triage),"Unknown MADLAD review "+key);
    assert(["MATERIAL_ERROR","REVIEW_REQUIRED","PRESERVED"].includes(r.meaning),"Unknown Qwen review "+key);
    assert(["ACCEPTABLE","NEEDS_EDIT"].includes(r.language),"Unknown Qwen language review "+key);
    const mf=flags(m.source,m.derivative,m.direction),qf=flags(q.source,q.derivative,q.direction);
    rows.push({key,source_sha256:m.source_sha256,madlad_sha256:m.derivative_sha256,qwen_sha256:q.derivative_sha256,
      madlad_review:m.triage,qwen_meaning:r.meaning,qwen_language:r.language,
      same_output:m.derivative===q.derivative,madlad_flags:mf,qwen_flags:qf});
  }
  const counts={};
  for(const d of ["en-uk","uk-en"]){
    const rr=rows.filter(x=>x.key.startsWith(d+"/"));
    const mm=x=>x.madlad_review==="MATERIAL",qm=x=>x.qwen_meaning==="MATERIAL_ERROR";
    const count=f=>rr.filter(f).length;
    counts[d]={rows:rr.length,both_material:count(x=>mm(x)&&qm(x)),madlad_only_material:count(x=>mm(x)&&!qm(x)),qwen_only_material:count(x=>!mm(x)&&qm(x)),neither_marked_material:count(x=>!mm(x)&&!qm(x)),same_output:count(x=>x.same_output),madlad_flagged:count(x=>hasFlags(x.madlad_flags)),qwen_flagged:count(x=>hasFlags(x.qwen_flags)),madlad_material_not_flagged:count(x=>mm(x)&&!hasFlags(x.madlad_flags)),qwen_material_not_flagged:count(x=>qm(x)&&!hasFlags(x.qwen_flags))};
  }
  return {schema:"res09-paired-review-diagnostic/1",row_digest_recomputed:Boolean(hash),quality_gate:"NOT_PASS",human_review:"NOT_RUN",automatic_selection:false,counts,rows};
}

function selfTest(){
  let passed=0;
  function t(v,n){assert(v,n);passed++}
  function rejects(fn,n){let failed=false;try{fn()}catch{failed=true}t(failed,n)}
  t(flags("Pay 42.","Сплатіть 42.","en-uk").digit_run_difference===false,"unchanged digits");
  t(flags("Pay 42.","Сплатіть 24.","en-uk").digit_run_difference,"changed digits");
  t(flags("1 2","2 1","en-uk").digit_run_difference===false,"order not inferred");
  t(flags("42","сорок два","en-uk").digit_run_difference,"word form review");
  t(flags("Then","Potім","en-uk").new_mixed_script_tokens[0]==="Potім","mixed script");
  t(flags("Potім","Potім","en-uk").new_mixed_script_tokens.length===0,"retained mixed token");
  t(flags("Potім","Potім Potім","en-uk").new_mixed_script_tokens.length===1,"new repetition");
  t(flags("Lock","дверь","en-uk").new_tokens_with_russian_specific_letters.length===0,"soft sign not Russian-specific");
  t(flags("Open","открыть","en-uk").new_tokens_with_russian_specific_letters[0]==="открыть","Russian-specific letter");
  t(flags("Потім","Then Потім","uk-en").new_cyrillic_tokens.length===0,"retained Cyrillic");
  t(flags("Потім","Then інше","uk-en").new_cyrillic_tokens[0]==="інше","new Cyrillic");
  t(flags("A","A","en-uk").unchanged,"unchanged source");
  t(!hasFlags(flags("Test","Тест","en-uk")),"no flag is not quality pass");
  const a=[],b=[],c=[],h="0".repeat(64),j="1".repeat(64);
  for(const direction of ["en-uk","uk-en"])for(let i=1;i<=32;i++){
    const x={direction,id:"Q"+String(i).padStart(3,"0"),source:"Test",derivative:"Тест",source_sha256:h,derivative_sha256:j};
    a.push({...x,triage:"NO_OBVIOUS_MATERIAL_DEFECT"});b.push({...x});c.push({...x,meaning:"PRESERVED",language:"ACCEPTABLE"});
  }
  t(audit(a,b,c).rows.length===64,"complete inventory");
  t(audit(a,b,c).quality_gate==="NOT_PASS","never certify");
  t(audit(a,b,c,s=>s==="Test"?h:j).row_digest_recomputed,"digest contract");
  rejects(()=>audit(a.slice(1),b,c),"missing");
  rejects(()=>audit([...a.slice(1),a[1]],b,c),"duplicate");
  rejects(()=>audit(a,[{...b[0],source:"Other"},...b.slice(1)],c),"source mismatch");
  rejects(()=>audit(a,b,[{...c[0],derivative_sha256:h},...c.slice(1)]),"review mismatch");
  rejects(()=>audit(a,b,c,()=>h),"digest mismatch");
  rejects(()=>audit([{...a[0],triage:"PASS"},...a.slice(1)],b,c),"unsupported review");
  rejects(()=>audit(a,[{...b[0],id:"Q033"},...b.slice(1)],c),"bad id");
  return passed;
}
const tests=selfTest();
if(process.argv[2]==="--self-test"){console.log(JSON.stringify({self_test_pass:tests}));}else{
const root=resolve(process.argv[2]||".");
const paths=["carr-library/docs/acceptance/res09-madlad-runtime-20261203/quality-triage.json","carr-library/docs/acceptance/qwen-ef1539-actual64-20261203/public-pairs.jsonl","carr-library/docs/acceptance/qwen-ef1539-actual64-20261203/ai-row-review.json"];
const raw=paths.map(p=>readFileSync(resolve(root,p),"utf8"));
const hash=s=>createHash("sha256").update(s,"utf8").digest("hex");
const result=audit(JSON.parse(raw[0]).cases,raw[1].trim().split("\n").map(JSON.parse),JSON.parse(raw[2]).rows,hash);
result.self_test_pass=tests;result.input_sha256=Object.fromEntries(paths.map((p,i)=>[p,hash(raw[i])]));
console.log(JSON.stringify(result,null,2));
}

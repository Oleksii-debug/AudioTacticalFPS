
function verifyP8FirstDevelopment(f, s, p7f, p7s, fixture, h) {
  const failures=[]; let checks=0;
  function req(value,label){checks++;if(!value)failures.push(label);}
  const canon=x=>x===null||typeof x!=="object"?JSON.stringify(x):Array.isArray(x)?"["+x.map(canon).join(",")+"]":"{"+Object.keys(x).sort().map(k=>JSON.stringify(k)+":"+canon(x[k])).join(",")+"}";
  const eq=(a,b)=>canon(a)===canon(b);
  function floatHex(x) {const a=new ArrayBuffer(8),v=new DataView(a);v.setFloat64(0,x,false);const hi=v.getUint32(0),lo=v.getUint32(4),sign=hi>>>31?"-":"";const exp=(hi>>>20)&2047;const frac=(hi&0xfffff).toString(16).padStart(5,"0")+lo.toString(16).padStart(8,"0");return x===0?sign+"0x0.0p+0":sign+"0x"+(exp?1:0)+"."+frac+"p"+((exp?exp-1023:-1022)>=0?"+":"")+(exp?exp-1023:-1022);}
  const unhex=x=>new Uint8Array(x.match(/../g).map(v=>parseInt(v,16)));
  req(f.scopes.length===384&&s.predictions.length===384,"complete384");
  req(f.source_commit===s.source_commit&&f.source_commit==="f4e0052574ac093ae83183fc533265a815c8dcd2","actual source");
  req(f.status==="COMPLETE"&&s.status==="CANDIDATE_REQUIRES_ACTUAL_REPLAY","statuses");
  req(f.scorer_calls_started===384&&f.complete_prevalidated_pairs===384&&f.model_instances===1&&f.model_initializations_attempted===1,"one first native call each");
  req(f.automatic_retry===false&&f.production_activation===false&&f.quality_acceptance==="NOT_ASSESSED","feature nonqualification flags");
  req(f.source_unchanged===true&&f.model_after_verified===true&&f.runtime_released===true&&eq(f.source_sha256,f.source_after_sha256),"source/resource/cleanup");
  const rows=[], scores=[]; let duration=0,pairMin=Infinity,pairMax=-Infinity;
  for(let i=0;i<384;i++){
    const r=f.scopes[i],old=p7f.scopes[i],a=r.anchors[0],oa=old.anchors[0],qi=Math.floor(i/16),di=i%16,q=fixture.queries[qi],d=fixture.documents[di];
    const base=Object.fromEntries(Object.entries(old).filter(([k])=>!["anchors","eligible_max_score","status"].includes(k)));
    base.p7_admitted=p7s.predictions[i];
    req(eq(Object.keys(r).sort(),Object.keys({...base,status:"COMPLETE",anchors:[],eligible_max_score:0}).sort()),"scope fields "+(i+1));
    for(const [k,v]of Object.entries(base))req(eq(r[k],v),"history "+(i+1)+"/"+k);
    const positive=q.relevant.includes(d.id), subgroup=positive?"positive":q.relevant.length?"wrong-edition":"original-negative";
    for(const [k,v]of Object.entries({ordinal:i+1,query_ordinal:qi+1,document_ordinal:di+1,document_id:d.id,language:q.language,positive,subgroup,query_sha256:h.sha256String(q.text),source_sha256:h.sha256String(d.text)}))req(eq(r[k],v),"fixture "+(i+1)+"/"+k);
    req(r.status==="COMPLETE"&&r.anchors.length===1,"complete exact one anchor "+(i+1));
    const anchor={window_ordinal:1,start:0,end:Array.from(d.text).length,window_sha256:r.source_sha256,query_sha256:r.query_sha256,whole_cosine:r.whole_cosine,selected_eligible:r.whole_cosine>=.25};
    for(const [k,v]of Object.entries(anchor)){req(eq(a[k],v),"P8 anchor "+(i+1)+"/"+k);req(eq(oa[k],v),"P7 anchor "+(i+1)+"/"+k);}
    req(base.p7_admitted===Boolean(r.lexical||(r.whole_cosine>=.25&&oa.score>=p7s.cutoff)),"P7 score bit "+(i+1));
    for(const n of ["query_tokens","source_tokens","prefix_tokens","body_tokens","suffix_tokens","pair_tokens"])req(Number.isInteger(a[n])&&a[n]>0&&a[n]<=512,"token count "+(i+1)+"/"+n);
    req(a.pair_tokens===a.prefix_tokens+a.body_tokens+a.suffix_tokens,"whole template equation "+(i+1));
    req(/^[0-9a-f]{64}$/.test(a.input_ids_sha256),"native input hash "+(i+1));
    for(const n of ["no_logit","yes_logit"]){const raw=a[n+"_f32_hex"];req(typeof raw==="string"&&/^[0-9a-f]{8}$/.test(raw),"f32 hex syntax "+(i+1)+n);const bytes=unhex(raw),dv=new DataView(bytes.buffer);req(Number.isFinite(a[n])&&Object.is(dv.getFloat32(0,true),a[n]),"f32 value "+(i+1)+n);const back=new ArrayBuffer(4),v=new DataView(back);v.setFloat32(0,a[n],true);req(Array.from(new Uint8Array(back)).map(z=>z.toString(16).padStart(2,"0")).join("")===raw,"f32 reverse "+(i+1)+n);}
    req(Object.is(a.score,a.yes_logit-a.no_logit)&&Number.isFinite(a.score),"binary64 difference "+(i+1));
    req(r.eligible_max_score===(a.selected_eligible?a.score:null),"eligible maximum "+(i+1));
    req(Number.isFinite(a.elapsed_milliseconds)&&a.elapsed_milliseconds>=0,"pair elapsed "+(i+1));
    duration+=a.elapsed_milliseconds;pairMin=Math.min(pairMin,a.pair_tokens);pairMax=Math.max(pairMax,a.pair_tokens);scores.push(a.score);rows.push(base);
  }
  req(h.sha256String(canon(rows))===f.projection_sha256,"whole original projection hash");
  req(duration<=f.elapsed_seconds*1000+.001&&f.elapsed_seconds<1200,"elapsed bound");
  const high=Math.min(...scores.filter((_,i)=>rows[i].positive));
  const low=Math.max(...scores.filter(x=>x<high));const cutoff=low/2+high/2;
  req(Number.isFinite(cutoff)&&low<cutoff&&cutoff<high,"strict midpoint");
  const raw=scores.map(x=>x>=high),mr=scores.map(x=>x>=cutoff);
  const pred=raw.map((x,i)=>Boolean(rows[i].lexical||(rows[i].whole_cosine>=.25&&x)));
  const mp=mr.map((x,i)=>Boolean(rows[i].lexical||(rows[i].whole_cosine>=.25&&x)));
  for(const [k,v]of Object.entries({reference_raw_predictions:raw,midpoint_raw_predictions:mr,predictions:pred,midpoint_predictions:mp}))req(eq(s[k],v),"all384 "+k);
  req(eq(raw,mr)&&eq(pred,mp)&&s.exact_mask_equality===true,"exact masks");
  req(s.cutoff===cutoff&&s.cutoff_hex===floatHex(cutoff),"cutoff binary64");
  req(eq(s.interval,{low,low_hex:floatHex(low),high,high_hex:floatHex(high),midpoint:cutoff,midpoint_hex:floatHex(cutoff),strict_interior:true}),"exact interval");
  req(eq(s.cutoff_witness_ordinals,rows.filter((r,i)=>r.positive&&scores[i]===high).map(r=>r.ordinal)),"positive witnesses");
  req(eq(s.lower_witness_ordinals,rows.filter((r,i)=>scores[i]===low).map(r=>r.ordinal)),"lower witnesses");
  const counts={};
  for(const lang of ["overall","uk","en","sk"]){const ids=rows.map((r,i)=>[r,i]).filter(([r])=>lang==="overall"||r.language===lang);counts[lang]={positive:ids.filter(([r])=>r.positive).length,retained_positive:ids.filter(([r,i])=>r.positive&&pred[i]).length,negative:ids.filter(([r])=>!r.positive).length,admitted_negative:ids.filter(([r,i])=>!r.positive&&pred[i]).length};}
  req(eq(s.counts,counts),"language/all denominators");
  const negatives=Object.fromEntries(["original-negative","wrong-edition"].map(g=>[g,rows.filter((r,i)=>r.subgroup===g&&pred[i]).length]));
  req(eq(s.negative_by_subgroup,negatives),"negative subgroups");
  for(const [key,g]of [["original_negative_queries","original-negative"],["wrong_edition_queries","wrong-edition"]])req(s[key]===new Set(rows.filter((r,i)=>r.subgroup===g&&pred[i]).map(r=>r.query_ordinal)).size,key);
  req(s.admitted===pred.filter(Boolean).length&&s.rejected===384-s.admitted,"admitted/rejected");
  const history={p3:53,p4:52,p5:29,p6:39,p7:52},deltas={};
  for(const [k,n]of Object.entries(history)){const bits=rows.map(r=>r[k+"_admitted"]);req(bits.filter(Boolean).length===n+36,k+" prior count");req(rows.filter((r,i)=>r.positive&&bits[i]).length===36,k+" prior positives");const dif=rows.filter((r,i)=>bits[i]!==pred[i]).map(r=>r.ordinal);req(eq(s[k+"_difference_ordinals"],dif),k+" differences");deltas[k]=counts.overall.admitted_negative-n;req(s["negative_delta_vs_"+k]===deltas[k],k+" delta");}
  for(const [k,v]of Object.entries({negative_labels_choose_numeric_midpoint:true,exposed_scores_used:false,epsilon:null,selection_failure:null,production_activation:false,quality_acceptance:"NOT_ASSESSED",production_readiness:"NOT_READY_FOR_PRODUCTION",model_inference_performed_by_selector:false,automatic_retry:false}))req(s[k]===v,"selection flag "+k);
  req(counts.overall.retained_positive===36&&counts.overall.admitted_negative<=53,"prospective feasibility");
  req(f.graph_contract.inputs.length===59&&f.graph_contract.outputs.length===1&&eq(f.graph_contract.providers,["CPUExecutionProvider"]),"native graph shape");
  req(eq(f.graph_contract.inputs.slice(0,3).map(x=>[x.name,x.type]),[["input_ids","tensor(int64)"],["attention_mask","tensor(int64)"],["position_ids","tensor(int64)"]]),"integer input names/types");
  for(let i=0;i<28;i++)for(const [j,kind]of ["key","value"].entries())req(eq(f.graph_contract.inputs[3+i*2+j],{name:"past_key_values."+i+"."+kind,shape:["batch_size",8,"past_sequence_length",128],type:"tensor(float)"}),"empty-cache ABI "+i+"/"+kind);
  req(eq(f.graph_contract.outputs,[{name:"__res11_p8_no_yes__logits",shape:[1,2],type:"tensor(float)"}]),"two-logit ABI");
  return {status:failures.length?"FAIL":"PASS",checks,failures,rows:384,positives:counts.overall.positive,retained_positive:counts.overall.retained_positive,admitted:s.admitted,rejected:s.rejected,admitted_negative:counts.overall.admitted_negative,counts,negative_by_subgroup:negatives,prior_negative_deltas:deltas,cutoff,cutoff_hex:floatHex(cutoff),interval:s.interval,positive_witnesses:s.cutoff_witness_ordinals,lower_witnesses:s.lower_witness_ordinals,minimum_pair_tokens:pairMin,maximum_pair_tokens:pairMax,sum_pair_milliseconds:duration,collection_seconds:f.elapsed_seconds,load_seconds:f.load_seconds,ordinary_replay:"NOT_RUN",fresh_quality:"NOT_ASSESSED",default_activation:false};
}

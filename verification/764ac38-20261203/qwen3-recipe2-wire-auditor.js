function utf8Bytes(s) {
 const out=[];
 for(let i=0;i<s.length;i++){let c=s.charCodeAt(i); if(c>=0xd800&&c<=0xdbff){if(i+1>=s.length)throw Error("unpaired UTF16");const lo=s.charCodeAt(++i);if(lo<0xdc00||lo>0xdfff)throw Error("unpaired UTF16");c=0x10000+((c-0xd800)<<10)+(lo-0xdc00);}else if(c>=0xdc00&&c<=0xdfff)throw Error("unpaired UTF16");
 if(c<0x80)out.push(c);else if(c<0x800)out.push(0xc0|(c>>6),0x80|(c&63));else if(c<0x10000)out.push(0xe0|(c>>12),0x80|((c>>6)&63),0x80|(c&63));else out.push(0xf0|(c>>18),0x80|((c>>12)&63),0x80|((c>>6)&63),0x80|(c&63));}
 return out;
}
function sha256Text(s){
 const a=utf8Bytes(s), n=a.length, bitlo=(n*8)>>>0, bithi=Math.floor(n/0x20000000);
 a.push(128);while(a.length%64!==56)a.push(0);for(let i=3;i>=0;i--)a.push((bithi>>>(i*8))&255);for(let i=3;i>=0;i--)a.push((bitlo>>>(i*8))&255);
 const K=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
 const h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19], rr=(x,n)=>(x>>>n)|(x<<(32-n));
 for(let o=0;o<a.length;o+=64){const w=new Array(64);for(let i=0;i<16;i++)w[i]=((a[o+i*4]<<24)|(a[o+i*4+1]<<16)|(a[o+i*4+2]<<8)|a[o+i*4+3])>>>0;
 for(let i=16;i<64;i++){const s0=rr(w[i-15],7)^rr(w[i-15],18)^(w[i-15]>>>3),s1=rr(w[i-2],17)^rr(w[i-2],19)^(w[i-2]>>>10);w[i]=(w[i-16]+s0+w[i-7]+s1)>>>0;}
 let [a0,b,c,d,e,f,g,hh]=h;
 for(let i=0;i<64;i++){const S1=rr(e,6)^rr(e,11)^rr(e,25),ch=(e&f)^(~e&g),t1=(hh+S1+ch+K[i]+w[i])>>>0,S0=rr(a0,2)^rr(a0,13)^rr(a0,22),maj=(a0&b)^(a0&c)^(b&c),t2=(S0+maj)>>>0;hh=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b;b=a0;a0=(t1+t2)>>>0;}
 const v=[a0,b,c,d,e,f,g,hh];for(let i=0;i<8;i++)h[i]=(h[i]+v[i])>>>0;
 }return h.map(x=>x.toString(16).padStart(8,"0")).join("");
}
function auditQwenEvidence(o, expectedProtocol, expectedRecipe) {
 const hash={sha256Text,utf8Bytes}; function require(c,m){if(!c)throw Error(m);}
 const texts=o.retained_original_text, ev=JSON.parse(texts["native/run/matrix/runtime-evidence.json"]), rows=[];
 require(ev.status==="APPLICATION_PATH_PASS"&&ev.protocol===expectedProtocol,"runtime protocol/status");
 require(ev.directions.length===2,"directions");
 for(const d of ev.directions){require(["en-uk","uk-en"].includes(d.direction)&&d.status==="APPLICATION_PATH_PASS"&&d.calls.length===37&&d.translation_posts===36&&d.cases===32,"direction boundary");require(d.calls[0].method==="GET"&&d.calls[0].route==="/v1/models","only discovery");
 for(let i=1;i<d.calls.length;i++){const c=d.calls[i],p="native/run/matrix/"+d.direction+"/",qraw=texts[p+"request-"+(i+1)+".json"],rraw=texts[p+"response-"+(i+1)+".json"],q=JSON.parse(qraw),r=JSON.parse(rraw);
 require(c.method==="POST"&&c.route==="/completion","POST route");require(c.request_sha256===hash.sha256Text(qraw)&&c.response_sha256===hash.sha256Text(rraw),"call hash");
 require(o.files[p+"request-"+(i+1)+".json"].sha256===c.request_sha256&&o.files[p+"response-"+(i+1)+".json"].sha256===c.response_sha256,"inventory call crossbind");
 const markers=q.prompt.match(/<\|im_start\|>/g)||[];require(markers.length===3&&q.prompt.endsWith("<|im_start|>assistant\n"),"single native frame");
 const marker="<|im_start|>user\n",end="<|im_end|>\n<|im_start|>assistant\n",sourceRaw=q.prompt.slice(q.prompt.indexOf(marker)+marker.length,-end.length),sourceObj=JSON.parse(sourceRaw);
 require(Object.keys(sourceObj).length===1&&typeof sourceObj.source_text==="string"&&hash.sha256Text(sourceObj.source_text)===c.source_sha256,"source receipt");
 const fixed={cache_prompt:false,ignore_eos:false,min_p:0,model:"qwen3-4b-instruct-2507-q8_0",n_predict:1536,repeat_penalty:1,seed:42,stream:false,...expectedRecipe.wire};
 for(const [k,v] of Object.entries(fixed))require(q[k]===v,"recipe "+k);
 require(q.stop.length===0&&r.model===q.model&&r.prompt===q.prompt&&r.stop===true&&r.stop_type==="eos"&&r.truncated===false,"native receipt");
 for(const k of ["seed","min_p","repeat_penalty","n_predict","ignore_eos","stream"])require(r.generation_settings[k]===q[k],"native fixed "+k);
 for(const [k,v] of Object.entries(expectedRecipe.native))require(r.generation_settings[k]===v,"native sampler "+k);
 const output=JSON.parse(r.content);require(Object.keys(output).length===1&&typeof output.translation==="string"&&output.translation.length>0,"output envelope");
 rows.push({direction:d.direction,post:i,source_sha256:c.source_sha256,request_sha256:c.request_sha256,response_sha256:c.response_sha256,request_path:p+"request-"+(i+1)+".json",response_path:p+"response-"+(i+1)+".json",prompt_sha256:hash.sha256Text(q.prompt),grammar_sha256:hash.sha256Text(r.generation_settings.grammar),request_keys:Object.keys(q),tokens_evaluated:r.tokens_evaluated,tokens_predicted:r.tokens_predicted});
 }}
 require(rows.length===72&&new Set(rows.map(r=>r.direction)).size===2,"all72");require(new Set(rows.map(x=>x.grammar_sha256)).size===1,"onegrammar");
 return {schema:"resonance-qwen3-wire-independent-audit/1",status:"ALL72_VERIFIED",protocol:expectedProtocol,rows,one_grammar:rows[0].grammar_sha256,all_requests_source_and_response_sha_recomputed:true,all_native_echoes_exact:true,all_post_eos:true,quality:"NOT_REASSESSED"};
}
function canonical(value) {
 if(value===null||typeof value!=="object")return JSON.stringify(value);
 if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
 return "{"+Object.keys(value).sort().map(k=>JSON.stringify(k)+":"+canonical(value[k])).join(",")+"}";
}
function compareQwenRecipeEvidence(original, changed) {
 function require(c,m){if(!c)throw Error(m);}
 const base=auditQwenEvidence(original,"qwen3-2507-translation-native-chatml/1",
   {wire:{temperature:0,top_p:1,top_k:1},native:{temperature:0,top_p:1,top_k:1}});
 const next=auditQwenEvidence(changed,"qwen3-2507-translation-native-chatml/2",
   {wire:{temperature:0.7,top_p:0.8,top_k:20},
    native:{temperature:0.699999988079071,top_p:0.800000011920929,top_k:20}});
 const ot=original.retained_original_text,nt=changed.retained_original_text,rows=[];
 const oldPaths=Object.keys(ot),newPaths=Object.keys(nt);
 const onlyOld=oldPaths.filter(p=>!newPaths.includes(p)),onlyNew=newPaths.filter(p=>!oldPaths.includes(p));
 require(onlyOld.length===3&&onlyNew.length===3,"unexpected evidence path difference");
 for(const action of ["apply","check","cleanup"]){
  const re=new RegExp("^native/run/firewall-"+action+"-[0-9a-f]{32}\\.json$");
  require(onlyOld.filter(p=>re.test(p)).length===1&&onlyNew.filter(p=>re.test(p)).length===1,
   "only separately named firewall receipts may differ");
 }

 let bytes=0;for(const[p,raw]of Object.entries(nt)){require(typeof raw==="string","retained native text");const inv=changed.files[p];
  require(inv&&utf8Bytes(raw).length===inv.bytes&&sha256Text(raw)===inv.sha256,"new inventory hash "+p);bytes+=inv.bytes;}
 require(Object.keys(nt).length===209,"full209");
 for(let i=0;i<72;i++){
  const a=base.rows[i],b=next.rows[i],prefix=a.direction+"/"+a.post;
  require(a.direction===b.direction&&a.post===b.post&&a.source_sha256===b.source_sha256&&a.prompt_sha256===b.prompt_sha256,"source order or prompt "+prefix);
  const oldRaw=ot[a.request_path],newRaw=nt[b.request_path];let transformed=oldRaw;
  const transforms=[['"temperature":0,','"temperature":0.7,'],['"top_k":1,','"top_k":20,'],['"top_p":1}','"top_p":0.8}']];
  for(const[from,to]of transforms){require(transformed.split(from).length===2,"unique raw sampler field "+prefix);transformed=transformed.split(from).join(to);}
  require(transformed===newRaw,"unexpected raw request change "+prefix);
  let inverse=newRaw;for(const[from,to]of transforms.slice().reverse()){require(inverse.split(to).length===2,"unique inverse sampler field "+prefix);inverse=inverse.split(to).join(from);}
  require(inverse===oldRaw,"raw inverse "+prefix);
  const oldR=JSON.parse(ot[a.response_path]),newR=JSON.parse(nt[b.response_path]);
  const oldSettings={...oldR.generation_settings},newSettings={...newR.generation_settings};
  for(const key of ["temperature","top_p","top_k"]){delete oldSettings[key];delete newSettings[key];}
  require(canonical(oldSettings)===canonical(newSettings),"unexpected native generation setting "+prefix);
  require(a.grammar_sha256===b.grammar_sha256,"native grammar "+prefix);
  for(const key of ["index","model","prompt","stop","stop_type","stopping_word","truncated","tokens_evaluated"])
   require(canonical(oldR[key])===canonical(newR[key]),"unexpected fixed native echo "+key+" "+prefix);
  rows.push({direction:a.direction,post:a.post,source_sha256:a.source_sha256,
   prompt_sha256:a.prompt_sha256,original_request_sha256:a.request_sha256,new_request_sha256:b.request_sha256,
   original_response_sha256:a.response_sha256,new_response_sha256:b.response_sha256,
   raw_exact_three_replacements_and_inverse:true,native_exact_three_recipe_changes:true,
   original_tokens_predicted:a.tokens_predicted,new_tokens_predicted:b.tokens_predicted,
   tokens_evaluated:a.tokens_evaluated,output_content_unchanged:oldR.content===newR.content});
 }
 const oldQ=JSON.parse(ot["native/qualification.json"]),newQ=JSON.parse(nt["native/qualification.json"]);
 for(const q of [oldQ,newQ]){
  require(q.status==="PASS"&&q.translation_posts===72&&q.quality_rows===64,"native full matrix status/count");
  require(canonical(q.converted_inputs_before)===canonical(q.converted_inputs_after),"model before/after changed");
  require(q.owned_family_stopped===true&&q.endpoint_released===true,"native ownership unsettled");
 }
 require(canonical(oldQ.converted_inputs_before)===canonical(newQ.converted_inputs_before),"model/provenance changed between runs");
 require(oldQ.model_revision===newQ.model_revision&&oldQ.runtime_release===newQ.runtime_release,"model/runtime release changed");
 require(oldQ.session_observations.length===1&&newQ.session_observations.length===1,"native session count");
 const os=oldQ.session_observations[0],ns=newQ.session_observations[0];
 require(canonical(os.native_executable_sha256)===canonical(ns.native_executable_sha256),"native executable inventory changed");
 function normalizeCommand(argv){require(argv.length===30&&argv[1]==="--model","stock command shape");
  require(/llama-server\.exe$/i.test(argv[0])&&/qwen3-4b-instruct-2507-q8_0-00001-of-00003\.gguf$/.test(argv[2]),"owned binary/model entry");
  return argv.map((value,index)=>index===0?"<same-hashed-native-executable>":index===2?"<same-hashed-model-entry>":value);
 }
 require(canonical(normalizeCommand(os.command))===canonical(normalizeCommand(ns.command)),"native fixed command changed");
 const oldInventory={...oldQ.unchanged_asset_inventory},newInventory={...newQ.unchanged_asset_inventory};
 const sourceLocks={original:oldInventory["source-lock.json"],new:newInventory["source-lock.json"]};
 delete oldInventory["source-lock.json"];delete newInventory["source-lock.json"];
 require(canonical(oldInventory)===canonical(newInventory),"model/runtime/notices changed");
 return {
  status:"ALL72_ONLY_DECLARED_RECIPE_CHANGES",full_inventory:{original_members:209,new_members:209,new_bytes:bytes,new_sha256_recomputed:true,same_member_names_except_three_owned_firewall_nonces:true},
  changes:{wire:{temperature:[0,0.7],top_p:[1,0.8],top_k:[1,20]},
   native:{temperature:[0,0.699999988079071],top_p:[1,0.800000011920929],top_k:[1,20]}},
  requests:72,posts_per_direction:36,rows,grammar_sha256:base.one_grammar,
  native_executables:Object.keys(os.native_executable_sha256).length,
  native_command_unchanged_except_owned_paths:true,all398_tensor_metadata_and_three_shards_identical:true,
  model_revision:newQ.model_revision,runtime_release:newQ.runtime_release,
  source_locks:sourceLocks,stock_assets_without_recipe_source_lock_unchanged:true,
  source_lock_protocol_update_expected:true,
  linguistic_quality:"NOT_ASSESSED_BY_THIS_WIRE_AUDIT"
 };
}

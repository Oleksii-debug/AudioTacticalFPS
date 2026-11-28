// Review-only fixed pre-voice-host transformation. Actual observed JSONL is mandatory.
// The receipt prose distinguishes additive execution identities from an unchanged resource module.
function refreshObservedCensus(input, sha256, canonical) {
 const cp=v=>JSON.parse(JSON.stringify(v)), same=(a,b)=>JSON.stringify(canonical(a))===JSON.stringify(canonical(b));
 const sum=f=>Object.values(f).reduce((s,n)=>s+n,0), total=m=>Object.values(m).reduce((s,f)=>s+sum(f),0);
 const assert=(v,m)=>{if(!v)throw Error(m)};
 const {oldFunctions,oldQualified,oldSelected,oldReconciliation,oldOracle,collection,plan,tree,source,run,job,attempt,rawLog,jobConclusion,artifacts}=input;
 assert(collection.summary.source_commit===source&&collection.summary.run_id===run&&collection.summary.run_attempt===attempt,"Actual collection identity");
 assert(collection.summary.plan_sha256===sha256(input.planText),"Plan byte binding");
 assert(same(collection.rows.map(r=>r.selector),plan.selectors.map(r=>r.selector)),"Ordered observed selectors");
 assert(collection.rows.length===input.expectedFocused.modules&&collection.cases===input.expectedFocused.cases&&collection.function_keys===input.expectedFocused.function_keys&&collection.qualified_owners===input.expectedFocused.qualified_owners,"Exact observed focused population");
 assert(collection.summary.test_files===662,"Observed tracked inventory");
 const files=Object.fromEntries(tree.tree.filter(e=>e.type==="blob").map(e=>[e.path,e.sha]));
 assert(tree.truncated===false,"Whole exact source tree");
 for(const [p,b] of Object.entries(plan.test_blobs))assert(files["carr-library/"+p]===b,"Current plan/test blob "+p);
 assert(Object.keys(plan.test_blobs).length===662,"Complete plan");
 const changed=Object.keys(plan.test_blobs).filter(p=>oldReconciliation.current_test_blobs[p]!==plan.test_blobs[p]).sort();
 assert(same(Object.keys(plan.test_blobs).sort(),Object.keys(oldReconciliation.current_test_blobs).sort()),"Retained tracked inventory");
 const observedPaths=collection.rows.map(r=>r.selector).sort(); const extraObserved=observedPaths.filter(p=>!changed.includes(p)); assert(changed.every(p=>observedPaths.includes(p))&&same(extraObserved,(input.unchangedDependentSelectors||[]).slice().sort()),"Every changed test file and only explicit unchanged dependents actually collected");
 const functions=cp(oldFunctions),qualified=cp(oldQualified),selected=cp(oldSelected),reconciliation=cp(oldReconciliation),oracle=cp(oldOracle);
 const oldFs=oldFunctions.functions, oldQs=oldQualified.qualified_functions;
 const additions={};
 for(const row of collection.rows){
  const module=row.selector.slice(0,-3).replaceAll("/",".");
  assert(Object.keys(row.functions).length===1&&module in row.functions&&module in oldFs,"Single retained module "+module);
  const nf=row.functions[module], of=oldFs[module];
  for(const [name,count]of Object.entries(of))assert(nf[name]===count,"Retained old function multiplicity "+module+"."+name);
  const added=Object.fromEntries(Object.entries(nf).filter(([name])=>!(name in of)));
  if(Object.keys(added).length)additions[module]=added;
  functions.functions[module]=cp(nf);
  const oldOwners=Object.keys(oldQs).filter(k=>k===module||k.startsWith(module+"."));
  assert(same(oldOwners.sort(),Object.keys(row.qualified_functions).sort()),"Retained class owners "+module);
  for(const [owner,nq]of Object.entries(row.qualified_functions)){
   for(const [name,count]of Object.entries(oldQs[owner]))assert(nq[name]===count,"Retained class-qualified multiplicity "+owner+"."+name);
   qualified.qualified_functions[owner]=cp(nq);
  }
  for(const phase of ["source","installed"]){
   if(module in oracle[phase]){
    assert(same(oldOracle[phase][module],oldFs[module]),"Changed module was selected in full: "+phase+" "+module);
    oracle[phase][module]=cp(nf);
   }
   for(const owner of oldOwners)if(owner in selected.qualified_functions[phase])selected.qualified_functions[phase][owner]=cp(row.qualified_functions[owner]);
  }
  reconciliation.module_origins[module]={cases:row.case_count,git_blob:plan.test_blobs[row.selector],job_id:job,path:"carr-library/"+row.selector,run_id:run,source};
 }
 assert(same(additions,input.expectedAdditions),"Only exact newly observed Windows cases");
 assert(total(functions.functions)===total(oldFs)+total(input.expectedAdditions)&&total(qualified.qualified_functions)===total(oldQs)+total(input.expectedAdditions),"Complete map growth");
 assert(Object.keys(functions.functions).length===662&&Object.keys(qualified.qualified_functions).length===681,"Retained collected population");
 const selectedOutsideTracked=Object.keys(selected.test_blobs).filter(path=>!(path in plan.test_blobs)).sort();
 const expectedOutsideTracked=["tests/ui/probe_advanced_query_builder.py","tests/ui/probe_catalog_insights_actions.py","tests/ui/probe_workspace_shell.py"];
 assert(same(selectedOutsideTracked,expectedOutsideTracked),"Retained three selected UI probes outside tracked collection plan");
 for(const [path,previousBlob]of Object.entries(selected.test_blobs)){
  const currentBlob=files["carr-library/"+path];
  assert(typeof currentBlob==="string","Selected test binding exists in actual source tree");
  if(path in plan.test_blobs)assert(currentBlob===plan.test_blobs[path],"Selected current plan/tree test binding");
  else assert(currentBlob===previousBlob,"Uncollected selected UI probe must remain byte-exact");
  selected.test_blobs[path]=currentBlob;
 }
 assert(Object.keys(selected.test_blobs).length===553,"Selected source bindings");
 reconciliation.current_test_blobs=cp(plan.test_blobs);
 const countSelector=(selector,map)=>{
  const parts=selector.split("::"),path=parts[0],mod=path.endsWith(".py")?path.slice(0,-3).replaceAll("/","."):null;
  if(mod){assert(mod in map,"Selected module absent "+selector);if(parts.length===1)return sum(map[mod]);assert(parts.length===2&&parts[1]in map[mod],"Unsupported or absent node "+selector);return map[mod][parts[1]];}
  assert(parts.length===1,"Directory node");
  const prefix=path.replaceAll("/",".")+".";
  const found=Object.entries(map).filter(([m])=>m.startsWith(prefix));
  assert(found.length>0,"Directory population");return found.reduce((s,[m,f])=>s+sum(f),0);
 };
 const weightedSource=selected.source_selectors.reduce((s,p)=>s+countSelector(p,functions.functions),0);
 const weightedInstalled=selected.installed_selectors.reduce((s,p)=>s+countSelector(p,functions.functions),0);
 selected.counts={source_modules:Object.keys(oracle.source).length,source_cases:total(oracle.source),source_selectors:selected.source_selectors.length,installed_modules:Object.keys(oracle.installed).length,installed_cases:total(oracle.installed),installed_selectors:selected.installed_selectors.length};
 assert(same(selected.counts,input.expectedSelected.counts),"Exact observed selected totals");
 assert(weightedSource===input.expectedSelected.source_executed_cases&&weightedInstalled===input.expectedSelected.counts.installed_cases,"Retained selector multiplicities");
 assert(total(selected.qualified_functions.source)===selected.counts.source_cases&&total(selected.qualified_functions.installed)===selected.counts.installed_cases,"Qualified and leaf totals");
 const newReceipt={source_commit:source,run_id:run,job_id:job,run_attempt:attempt,conclusion:jobConclusion,payload:cp(collection.descriptor),selected_policy:"Every changed test module and each explicitly selected unchanged dependent module is refreshed only from its successful exact actual collection row; every old function multiplicity and all untouched observed module origins remain retained. " + (total(additions) ? "The additive cases are observed in this receipt, not inferred from source declarations. " : "This receipt introduces no additional function identities. ") + "Test-body execution is a separate runtime result.",log:{bytes:unescape(encodeURIComponent(rawLog)).length,sha256:sha256(rawLog)},artifact:artifacts.length===1?cp(artifacts[0]):null,...(artifacts.length===1?{}:{artifacts:cp(artifacts)})};
 assert(!oldSelected.collection_receipts.some(r=>r.run_id===run),"Duplicate receipt");
 assert(same(oldSelected.collection_receipts,oldReconciliation.collection_receipts),"Prior receipts agree");
 selected.collection_receipts.push(cp(newReceipt));reconciliation.collection_receipts.push(cp(newReceipt));
 for(const d of[functions,qualified,selected]){d.subject_source=source;d.runtime_acceptance="NOT_RUN";assert(d.status==="COLLECTED_NOT_EXECUTED","Collection-only status");} reconciliation.subject_source=source;reconciliation.runtime_acceptance="NOT_RUN";assert(reconciliation.status==="ALL_SELECTED_REQUIRED_IDENTITIES_OBSERVED_NO_TEST_BODIES_EXECUTED","Retained reconciliation status");
 selected.source_executed_cases=weightedSource;
 selected.census_sha256=sha256(JSON.stringify(canonical({qualified_functions:selected.qualified_functions,test_blobs:selected.test_blobs})));
 reconciliation.application_and_test_source=source;reconciliation.counts=cp(selected.counts);reconciliation.source_executed_cases=weightedSource;
 reconciliation.all_collected_modules=Object.keys(functions.functions).length;reconciliation.all_collected_cases=total(functions.functions);reconciliation.all_collected_qualified_owners=Object.keys(qualified.qualified_functions).length;
 for(const key of Object.keys(oldOracle).filter(k=>!["source","installed"].includes(k)))assert(same(oracle[key],oldOracle[key]),"Native/nonpopulation oracle preserved "+key);
 assert(same(reconciliation.corrected_identity_rows,oldReconciliation.corrected_identity_rows)&&same(reconciliation.advisory_uncollected_selectors,oldReconciliation.advisory_uncollected_selectors),"Historical corrections and advisories preserved");
 return {functions,qualified,selected,reconciliation,oracle,receipt:newReceipt,changedTests:changed,additions,weightedSource,weightedInstalled};
}

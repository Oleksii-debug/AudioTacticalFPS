"""Independent stdlib arithmetic over original first-P4 artifacts. No product imports."""
from pathlib import Path
import json, hashlib, math, statistics

BASE = Path('/workspace/scratch/37269e3e0ee9/first9f0/model')
OUT = Path('/tmp/retrieval-p4-9f-review')
FIX = OUT/'source/tests/search/fixtures'
SOURCE = '9f0bdb81fe39be00d40fde9d22b8bd9d82fdd645'

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('duplicate key '+k)
        d[k]=v
    return d

def read(p):
    return json.loads(p.read_bytes(), object_pairs_hook=unique,
        parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
checks=[]
def eq(name,a,b):
    def same(x,y):
        if type(x) is dict and type(y) is dict:
            return set(x)==set(y) and all(same(x[k],y[k]) for k in x)
        if type(x) is list and type(y) is list:
            return len(x)==len(y) and all(same(v,w) for v,w in zip(x,y))
        if type(x) in (int,float) and type(y) in (int,float):
            return math.isfinite(x) and math.isfinite(y) and abs(x-y)<=1e-12
        return type(x) is type(y) and x==y
    ok=same(a,b);checks.append({'check':name,'status':'MATCH' if ok else 'MISMATCH'})
    if not ok: checks[-1].update(actual=a,expected=b)

def average(seq): return statistics.mean(seq) if seq else None

def aggregate_cases(rows):
    pos=[r for r in rows if r['recall'] is not None]
    neg=[r for r in rows if r['false_positive'] is not None]
    times=sorted(r['milliseconds'] for r in rows)
    return dict(positive_queries=len(pos),negative_queries=len(neg),
        **{k:average([r[k] for r in pos]) for k in ('recall','mrr','precision','ndcg')},
        negative_false_positive_rate=average([r['false_positive'] for r in neg]),
        p50_ms=statistics.median(times),p95_ms=times[math.ceil(.95*len(times))-1])

def metric_case(order,relevant,k=5):
    order=list(dict.fromkeys(order))[:k]
    if not relevant:
        return dict(recall=None,mrr=None,precision=None,ndcg=None,false_positive=bool(order))
    hits=[i for i,x in enumerate(order,1) if x in relevant]
    ndcg=math.fsum(1/math.log2(i+1) for i in hits)/math.fsum(1/math.log2(i+1) for i in range(1,min(k,len(relevant))+1))
    return dict(recall=len(hits)/len(relevant),mrr=1/hits[0] if hits else 0.,precision=len(hits)/k,ndcg=ndcg,false_positive=None)

def quality_case(order,relevant,works,selected,language,ordinal,k=5):
    shown=order[:k];shownset=set(shown);allset=set(order)
    rw={works[x] for x in relevant};sw={works[x] for x in shownset}
    h=len(shownset&relevant);w=len(sw&rw)
    return dict(ordinal=ordinal,language=language,selected_edition=selected,
        displayed_row_count=len(shown),displayed_edition_count=len(shownset),
        relevant_edition_count=len(relevant),displayed_relevant_editions=h,
        returned_edition_count=len(allset),returned_relevant_editions=len(allset&relevant),
        displayed_work_count=len(sw),relevant_work_count=len(rw),displayed_relevant_works=w,
        edition_precision_ceiling_at_k=min(k,len(relevant))/k if relevant else None,
        returned_hit_precision_at_k=h/len(shownset) if shownset else 0. if relevant else None,
        returned_hit_precision_all=len(allset&relevant)/len(allset) if allset else 0. if relevant else None,
        returned_work_precision_at_k=w/len(sw) if sw else 0. if relevant else None,
        work_recall_at_k=w/len(rw) if rw else None,
        work_mrr_at_k=next((1/i for i,x in enumerate(shown,1) if works[x] in rw),0.) if rw else None,
        first_row_relevant_work=bool(shown and works[shown[0]] in rw),
        negative_with_any_results=bool(allset) if not relevant else None)

def aggregate_quality(rows):
    pos=[r for r in rows if r['relevant_edition_count']];neg=[r for r in rows if not r['relevant_edition_count']]
    returned=sum(r['displayed_edition_count'] for r in rows);relevant=sum(r['displayed_relevant_editions'] for r in rows)
    allret=sum(r['returned_edition_count'] for r in rows);allrel=sum(r['returned_relevant_editions'] for r in rows)
    posret=sum(r['displayed_edition_count'] for r in pos); fp=sum(r['negative_with_any_results'] for r in neg)
    return dict(queries=len(rows),positive_queries=len(pos),negative_queries=len(neg),
        displayed_edition_count=returned,displayed_relevant_editions=relevant,
        returned_edition_count=allret,returned_relevant_editions=allrel,negative_queries_with_results=fp,
        work_recall_at_k=average([r['work_recall_at_k'] for r in pos]),
        work_mrr_at_k=average([r['work_mrr_at_k'] for r in pos]),
        positive_first_row_relevant_work_rate=sum(r['first_row_relevant_work'] for r in pos)/len(pos) if pos else None,
        edition_precision_ceiling_at_k=average([r['edition_precision_ceiling_at_k'] for r in pos]),
        returned_hit_precision_at_k=relevant/returned if returned else 0. if pos else None,
        positive_returned_hit_precision_at_k=relevant/posret if posret else 0. if pos else None,
        returned_hit_precision_all=allrel/allret if allret else 0. if pos else None,
        negative_false_positive_rate=fp/len(neg) if neg else None)

pre=read(BASE/'p4-frozen-preflight.json');q=read(BASE/'p4-regression-qualification.json')
logs=read(OUT/'model-log-extracted-original-evaluations.json')
primary=pre['required_primary_reports'];reports={name:read(BASE/name) for name in primary}
eq('19 primary reports',len(primary),19);eq('19 complete JSON objects in original full log',len(logs),19)
for name,logged in zip(primary,logs): eq('original artifact versus complete logged JSON: '+name,reports[name],logged['data'])
for name,h in q['original_artifact_sha256'].items(): eq('qualifier original SHA256: '+name,sha(BASE/name),h)
eq('original artifact inventory',len(q['original_artifact_sha256']),29)
eq('quality reports',q['quality_report_count'],13)
for axis in ('gold','holdout-topic','holdout-answer','frozen-topic','frozen-answer'):
    eq('byte-exact alias: '+axis,(BASE/('retrieval-'+axis+'.json')).read_bytes().hex(),(BASE/('retrieval-'+axis+'-diverse.json')).read_bytes().hex())
for ranking in ('diverse','relevance'):
    for axis in ('holdout','frozen'):
        a=reports['retrieval-'+axis+'-topic-'+ranking+'.json'];b=reports['retrieval-'+axis+'-answer-'+ranking+'.json']
        for mode in ('thematic','semantic'):
            eq('paired rank order '+axis+'/'+ranking+'/'+mode,[r['returned_document_ordinals'] for r in a['modes'][mode]['cases']],[r['returned_document_ordinals'] for r in b['modes'][mode]['cases']])

fixture_by_hash={}
for p in list(FIX.glob('*.json'))+[BASE/'holdout-topic.json',BASE/'holdout-answer.json']:
    d=read(p)
    if 'queries' in d and 'documents' in d: fixture_by_hash[sha(p)]=(p,d)
selections={}
for p in FIX.glob('*.json'):
    d=read(p)
    if d.get('schema')=='carr-retrieval-selection/1': selections[d['fixture_sha256']]=(p,d)
for p in FIX.glob('*.json'):
    key='tests/search/fixtures/'+p.name
    if key in pre['fixed_input_sha256']: eq('frozen input SHA256 '+p.name,sha(p),pre['fixed_input_sha256'][key])

summary_rows=[];case_total=0
for name,r in reports.items():
    fp,fixture=fixture_by_hash[r['fixture_sha256']]
    documents=fixture['documents'];ids=[d['id'] for d in documents];idset=set(ids)
    selected=selections.get(r['fixture_sha256'])
    if selected:
        eq(name+' selection hash',r['selection_sha256'],sha(selected[0]))
        eq(name+' selected edition ordinals',r['selected_edition_ordinals'],[ids.index(x)+1 for x in selected[1]['selected_editions']])
    eq(name+' fixture identity',r['fixture_sha256'],sha(fp))
    for mode,mode_data in r['modes'].items():
        rows=mode_data['cases'];eq(name+'/'+mode+' count',len(rows),len(fixture['queries']))
        for i,(row,query) in enumerate(zip(rows,fixture['queries']),1):
            case_total+=1
            eq(name+'/'+mode+'/'+str(i)+' ordinal',row['ordinal'],i)
            eq(name+'/'+mode+'/'+str(i)+' language',row['language'],query['language'].lower())
            order=[ids[n-1] for n in row['returned_document_ordinals']]
            if selected: eq(name+'/'+mode+'/'+str(i)+' scope',set(order)<=set([selected[1]['selected_editions'][i-1]]),True)
            metric=metric_case(order,set(query['relevant']),r['k'])
            eq(name+'/'+mode+'/'+str(i)+' edition arithmetic',{k:row[k] for k in metric},metric)
            eq(name+'/'+mode+'/'+str(i)+' verified original hits',row['source_verified_hits'],len(order))
        eq(name+'/'+mode+' aggregate',mode_data['overall'],aggregate_cases(rows))
        for lang,val in mode_data['by_language'].items(): eq(name+'/'+mode+'/'+lang+' aggregate',val,aggregate_cases([x for x in rows if x['language']==lang]))
        evidence=dict(status='PASS' if any(x['source_verified_hits'] for x in rows) else 'NOT_EXERCISED',verified_hits=sum(x['source_verified_hits'] for x in rows),cases_with_hits=sum(x['source_verified_hits']>0 for x in rows))
        eq(name+'/'+mode+' source evidence arithmetic',r['source_evidence'][mode],evidence)
    ref=reports['retrieval-gold-diverse.json']
    for field in ('model','model_identity','harness_sha256','module_sha256','versions','runtime_profile','executed_modes','candidate_class'):
        eq(name+' exact execution '+field,r[field],ref[field])
    eq(name+' qualifier source evidence',q['all_primary_execution']['reports'][name]['source_evidence'],r['source_evidence'])
    summary_rows.append({'file':name,'sha256':sha(BASE/name),**r['modes']['semantic']['overall']})

qualities={**q['legacy_displayed_quality']}
for role,sides in q['exposed_regressions'].items():
    for side,quality in sides.items(): qualities[role+'-'+side]=quality
for axis,quality in qualities.items():
    r=read(BASE/('retrieval-'+axis+'.json'));fp,fixture=fixture_by_hash[r['fixture_sha256']]
    ids=[d['id'] for d in fixture['documents']];works={d['id']:d.get('work',d['id']) for d in fixture['documents']}
    selected=selections.get(r['fixture_sha256']);sel=selected[1]['selected_editions'] if selected else [None]*len(fixture['queries'])
    eq(axis+' quality fixture hash',quality['fixture_sha256'],r['fixture_sha256'])
    eq(axis+' quality canonical receipt hash',quality['receipt_canonical_sha256'],hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest())
    eq(axis+' quality selection hash',quality['selection_sha256'],sha(selected[0]) if selected else None)
    eq(axis+' label contract',quality['label_intent'],'answer-evidence' if axis in ('holdout-answer','frozen-answer') else 'topic')
    eq(axis+' unchanged edition metrics',quality['legacy_edition_metrics'],{k:v['overall'] for k,v in r['modes'].items()})
    for mode,mode_data in quality['modes'].items():
        derived=[]
        for i,(query,row) in enumerate(zip(fixture['queries'],r['modes'][mode]['cases']),1):
            order=[ids[n-1] for n in row['returned_document_ordinals']]
            derived.append(quality_case(order,set(query['relevant']),works,sel[i-1],query['language'].lower(),i,r['k']))
        eq(axis+'/'+mode+' full quality rows',mode_data['cases'],derived)
        eq(axis+'/'+mode+' full quality aggregate',mode_data['overall'],aggregate_quality(derived))
        for language,val in mode_data['by_language'].items(): eq(axis+'/'+mode+'/'+language+' full quality aggregate',val,aggregate_quality([x for x in derived if x['language']==language]))
        scoped=[x for x in derived if x['selected_edition'] is not None]
        eq(axis+'/'+mode+' selected scope summary',mode_data['selected_edition'],dict(status='SCOPE_MATCH' if scoped else 'NOT_EXERCISED',scope_violations=0,metrics=aggregate_quality(scoped)))

policy=read(FIX/'plan6_acceptance_policy_v1.json');limits=policy['independent_cohort'];failures=[]
for role,exposure in [('regression','exposed-v1'),('regression-v2','exposed-v2'),('regression-v3','exposed-v3'),('independent','exposed-v4')]:
    topic=qualities[role+'-topic']['modes']['semantic'];selected=qualities[role+'-selected']['modes']['semantic'];local=[]
    def bound(scope,metric,value,threshold,minimum=True):
        failed=value+1e-12<threshold if minimum else value>threshold+1e-12
        if failed: local.append(dict(scope=scope,metric=metric,actual=value,**{'minimum' if minimum else 'maximum':threshold}))
    for metric,key in [('work_recall_at_k','work_recall_at_5_minimum'),('work_mrr_at_k','work_mrr_at_5_minimum'),('positive_first_row_relevant_work_rate','precision_at_1_minimum')]:
        bound('topic/overall',metric,topic['overall'][metric],limits[key])
        for language,row in topic['by_language'].items(): bound('topic/'+language,metric,row[metric],limits['per_language_'+key])
    bound('topic/overall','negative_false_positive_rate',topic['overall']['negative_false_positive_rate'],limits['negative_false_positive_rate_maximum'],False)
    pos=[x for x in selected['cases'] if x['selected_edition'] is not None and x['relevant_edition_count']]
    recall=average([x['displayed_relevant_editions'] for x in pos])
    bound('selected/positive','selected_edition_recall_at_5',recall,limits['selected_edition_recall_at_5_minimum'])
    bound('selected','wrong_workspace_or_edition_results',selected['selected_edition']['scope_violations'],limits['wrong_workspace_or_edition_results_maximum'],False)
    bound('selected/overall','negative_false_positive_rate',selected['overall']['negative_false_positive_rate'],limits['negative_false_positive_rate_maximum'],False)
    source_checks={}
    for side in ('topic','selected'):
        r=reports['retrieval-'+role+'-'+side+'.json'];rows=r['modes']['semantic']['cases']
        returned=sum(len(x['returned_document_ordinals']) for x in rows);verified=sum(x['source_verified_hits'] for x in rows)
        source_checks[side]=dict(returned_hits=returned,verified_hits=verified,reported_success_rate=verified/returned)
        bound(side,'source_identity_and_exact_quote_success_rate',verified/returned,limits['source_identity_and_exact_quote_success_rate'])
        bound(side,'p95_search_milliseconds',r['modes']['semantic']['overall']['p95_ms'],limits['p95_search_milliseconds_maximum'],False)
    eq(role+' complete frozen decision',q['exposed_regression_decisions'][role],dict(classification='EXPOSED_REGRESSION',exposure=exposure,failures=local,selected_positive_queries=len(pos),selected_edition_recall_at_5=recall,reported_source_checks=source_checks))
    failures.extend({**x,'scope':exposure+'/'+x['scope']} for x in local)
eq('entire original failure list',q['decision']['failures'],failures)
eq('five original failures',len(failures),5)
cal=reports['retrieval-concept-calibration.json'];cg=q['calibration_gate']
for field in ('fixture_sha256','runtime_profile'):eq('calibration '+field,cg[field],cal[field])
for field in ('overall','by_language'):eq('calibration '+field,cg[field],cal['modes']['semantic'][field])
row=cal['modes']['semantic']['overall'];eq('calibration original 12+12/3 guard',[row['positive_queries'],row['negative_queries'],row['recall'],row['mrr'],row['negative_false_positive_rate']],[12,12,1,1,.25])
for language,row in cal['modes']['semantic']['by_language'].items():eq('calibration '+language+' positives',[row['recall'],row['mrr']],[1,1])
legacy=q['legacy_gate'];reference=read(FIX/'res11_qualified_3606_reference.json')
for axis,original in legacy['all_original_axes'].items():eq('legacy '+axis+' preserved summary',original,{k:reports['retrieval-'+axis+'-diverse.json']['modes']['semantic'][k] for k in ('overall','by_language')})
negcount=hits=0
for axis in ('gold','holdout-topic','frozen-topic'):
    data=reports['retrieval-'+axis+'-diverse.json']['modes']['semantic'];old=reference['axes'][axis]
    for language,row in [('overall',data['overall']),*data['by_language'].items()]:
        oldrow=old['overall'] if language=='overall' else old['by_language'][language]
        for metric in ('recall','mrr'):eq('legacy '+axis+'/'+language+'/'+metric+' unchanged limit',row[metric]+.05+1e-12>=oldrow[metric],True)
    negcount+=data['overall']['negative_queries'];hits+=sum(x['false_positive'] is True for x in data['cases'])
    eq('legacy '+axis+' individual FPR',data['overall']['negative_false_positive_rate']<=.25+1e-12,True)
eq('legacy pooled numbers',[legacy['pooled_topic_negative_queries'],legacy['pooled_topic_negative_queries_with_results'],legacy['pooled_topic_negative_false_positive_rate']],[negcount,hits,hits/negcount])
eq('legacy pooled original gate',hits/negcount<=.1+1e-12,True)

replay=read(BASE/'selected-product-replay.json');scopes=replay['scopes']
eq('ordinary complete count',len(scopes),384);eq('ordinary all ordinals',[x['ordinal'] for x in scopes],list(range(1,385)))
eq('ordinary query/document Cartesian coverage',[(x['query_ordinal'],x['document_ordinal']) for x in scopes],[(a,b) for a in range(1,25) for b in range(1,17)])
eq('ordinary source identity',replay['source_commit'],SOURCE)
eq('ordinary actual expected bit equality',[x['admitted'] for x in scopes],[x['predicted_admission'] for x in scopes])
comparison=dict(changed_ordinals=[x['ordinal'] for x in scopes if x['admitted']!=x['old_p3_predicted_admission']],new_admitted=sum(x['admitted'] for x in scopes),new_rejected=sum(not x['admitted'] for x in scopes),old_admitted=sum(x['old_p3_predicted_admission'] for x in scopes),old_rejected=sum(not x['old_p3_predicted_admission'] for x in scopes))
eq('ordinary P3 comparison',replay['p3_comparison'],comparison)
eq('ordinary exact one frozen difference',comparison,dict(changed_ordinals=[272],new_admitted=88,new_rejected=296,old_admitted=89,old_rejected=295))
for language in ('overall','uk','en','sk'):
    rows=[x for x in scopes if language=='overall' or x['language']==language];pos=[x for x in rows if x['positive']];neg=[x for x in rows if not x['positive']]
    counts=dict(positive=len(pos),retained_positive=sum(x['admitted'] for x in pos),negative=len(neg),admitted_negative=sum(x['admitted'] for x in neg),negative_false_positive_rate=sum(x['admitted'] for x in neg)/len(neg))
    eq('ordinary '+language+' decision counts',replay['decision']['counts'][language],counts)
for key in ('decision','p3_comparison','admission_policy_catalog','model_identity','versions'):
    eq('qualifier full replay '+key,q['selected_development_replay'][key],replay[key])
for key in ('model_identity','versions'):eq('ordinary plus19 '+key,replay[key],reports[primary[0]][key])
eq('ordinary plus19 profile catalog',replay['admission_policy_catalog'],reports[primary[0]]['runtime_profile']['admission_policy_catalog'])
eq('preflight workflow/source binding',pre['source']['source_commit'],SOURCE)
eq('qualifier workflow/source binding',q['source_execution']['source_commit'],SOURCE)
eq('qualifier workflow first attempt',q['workflow_context'],dict(workflow_run_id='48414761705',workflow_job='windows-model-evaluation',workflow_attempt=1))
for name in ('firewall-before.json','firewall-after.json','firewall-cleanup.json'):eq(name+' status',read(BASE/name)['status'],'PASS')
for name in ('firewall-before.json','firewall-after.json'):eq(name+' native claim limit',read(BASE/name)['attempt_measurement'],'NOT_MEASURED')
eq('no activation/fresh/DONE',[q['production_activation'],q['fresh_cohorts'],q['fresh_independent_quality'],q['whole_plan_acceptance']],[False,0,'NOT_RUN','NOT_DECIDED'])
for key in ('policy_sha256','protocol_sha256','legacy_reference_sha256'):eq('preflight qualifier '+key,q[key],pre[key])
eq('unchanged quality policy hash',q['policy_sha256'],'09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62')

failed=[x for x in checks if x['status']!='MATCH']
result=dict(schema='res11-first-p4-independent-original-audit/1',source_commit=SOURCE,workflow_run_id=48414761705,workflow_attempt=1,
    method='Independent Python standard-library formulas over original artifacts and exact fixture bytes; no product imports, model construction, inference or campaign rerun.',
    status='MATCH' if not failed else 'MISMATCH',check_count=len(checks),mismatch_count=len(failed),case_mode_rows_recomputed=case_total,
    original_qualifier_sha256=sha(BASE/'p4-regression-qualification.json'),original_qualifier_status=q['status'],
    primary_reports=summary_rows,original_metric_failures=failures,ordinary384= comparison,
    claims={'source_quote_verification':'Original execution receipts and arithmetic bound; no independent source reopening performed by this audit.','model_calls':0,'model_downloads':0,'remote_mutations':0,'native_attempts':'NOT_MEASURED','quality':'FAIL','production_activation':False,'whole_plan':'NOT_DECIDED'},
    checks=checks)
(OUT/'independent-original-audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
print(json.dumps({k:result[k] for k in ('status','check_count','mismatch_count','case_mode_rows_recomputed','original_qualifier_sha256','original_metric_failures','ordinary384')},ensure_ascii=False,indent=2))
if failed:
    print(json.dumps(failed[:8],ensure_ascii=False,indent=2));raise SystemExit(2)

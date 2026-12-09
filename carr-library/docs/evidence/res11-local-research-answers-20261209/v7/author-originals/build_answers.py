import copy, hashlib, json, re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
O=Path('/tmp/plan6-independent-author-v4-v7-37269e3e0ee9')
def stamp(): return datetime.now(timezone.utc).isoformat()
def dump(name,obj):
 p=O/name;assert not p.exists(),'Refusing to overwrite '+name
 p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');return p
def canonical(obj): return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def valid_text(s,n): return type(s) is str and 0<len(s)<=n and s==s.strip() and s.isprintable()
material=[]
for i in range(1,6): material+=json.loads((O/f'answer-material-{i:02}.json').read_text())
cases=[];reviews=[];all_source_ids=[];all_texts=[];quote_count=0;fact_count=0
for original in material:
 case={k:copy.deepcopy(original[k]) for k in ('id','language','mode','question','expected_status','expected_claim_substrings','forbidden_claim_substrings','expected_facts')}
 sources=[];source_map={}
 for source in original['sources']:
  item={k:source[k] for k in ('id','title','work','edition','language')};item['text']=' '.join(source['sentences']);sources.append(item);source_map[item['id']]=source
  all_source_ids.append(item['id']);all_texts.append(item['text'])
 case['sources']=sources;cases.append(case)
 note=copy.deepcopy(original['author_review']);facts=[]
 assert len(note['fact_supports'])==len(case['expected_facts'])
 for fact,supports in zip(case['expected_facts'],note.pop('fact_supports')):
  quotes=[]
  for support in supports:
   for idx in support['sentences']:
    quotes.append({'source_id':support['source_id'],'quote':source_map[support['source_id']]['sentences'][idx]})
  assert set(fact['evidence_ids'])=={q['source_id'] for q in quotes}
  facts.append({**copy.deepcopy(fact),'supporting_excerpts':quotes});quote_count+=len(quotes);fact_count+=1
 absence_quotes=[]
 for support in note.pop('absence_context',[]):
  for idx in support['sentences']:
   absence_quotes.append({'source_id':support['source_id'],'quote':source_map[support['source_id']]['sentences'][idx]})
 quote_count+=len(absence_quotes)
 for q in [q for f in facts for q in f['supporting_excerpts']]+absence_quotes:
  assert q['quote'] in next(s['text'] for s in sources if s['id']==q['source_id'])
 reviews.append({'id':case['id'],'language':case['language'],'category':original['category'],'mode':case['mode'],'expected_status':case['expected_status'],'case_canonical_sha256':hashlib.sha256(canonical(case)).hexdigest(),'sources':[{'id':s['id'],'title':s['title'],'work':s['work'],'edition':s['edition'],'language':s['language'],'source_sha256':hashlib.sha256(s['text'].encode()).hexdigest()} for s in sources],'expected_meanings_and_literal_support':facts,'absence_context_excerpts':absence_quotes,**note,'review_completed_before_any_target_inference':True,'target_inference_observed':False,'unresolved_authoring_ambiguities':[]})
corpus={'corpus_id':'plan6-independent-research-answers-v7','cases':cases}
corpus_path=dump('answers-v7-corpus.json',corpus)
review={'schema':'plan6-independent-answer-author-review/1','corpus_id':corpus['corpus_id'],'corpus_sha256':hashlib.sha256(corpus_path.read_bytes()).hexdigest(),'author':'Isolated assistant author; no independent human review is claimed. Root review is a separate subsequent step.','novelty':'New original fictional sources, questions and labels authored only after the parent supplied the verified public production freeze. No historical corpus facts, prompts, model output or scores were read.','review_completed_before_any_target_inference':True,'target_inference_observed':False,'unresolved_authoring_ambiguities':[],'review_scope':'This answer suite. No target inference outputs from any pipeline have been observed or used.','semantic_review_authority':'Expected claim substrings are empty to permit legitimate paraphrase. Every required meaning, source attribution, edition pairing, order, interval and condition below must be reviewed independently against the generated claims and their cited original sources.','abstention_review':'The four abstentions must contain no guessed factual answer or generated claims. Source-context quotations identify tempting but insufficient evidence; they do not supply the missing fact.','metadata_review':'The two explicit edition pairs each share exactly one common work title and work ID, with distinct source IDs and edition labels. All other source work IDs are distinct.','cases':reviews,'label_review_completed_at':stamp()}
dump('answers-v7-author-review.json',review)
# Pure input-contract validation only. No library/model/retrieval implementation is imported.
assert set(corpus)=={'corpus_id','cases'} and len(cases)==10
assert len(set(c['id'] for c in cases))==10
assert Counter(c['language'] for c in cases)=={'en':5,'uk':5}
assert Counter(c['expected_status'] for c in cases)=={'answer':6,'abstain':4}
required_categories={'supported_relation','absent_fact','related_but_answerless','edition_comparison','procedural_summary'}
assert len(all_source_ids)==20 and len(set(all_source_ids))==20 and len(set(all_texts))==20
work_titles={};work_editions={};source_byte_counts=[]
for case,original,review_case in zip(cases,material,reviews):
 assert set(case)=={'id','language','mode','question','sources','expected_status','expected_claim_substrings','forbidden_claim_substrings','expected_facts'}
 assert re.fullmatch('[A-Za-z0-9_-]{1,64}',case['id']) and valid_text(case['question'],256)
 assert case['mode'] in ('answer','summary') and len(case['sources'])==2
 assert case['mode']==('summary' if original['category']=='procedural_summary' else 'answer')
 assert case['expected_status']==('abstain' if original['category'] in ('absent_fact','related_but_answerless') else 'answer')
 assert type(case['expected_claim_substrings']) is list and type(case['forbidden_claim_substrings']) is list
 assert case['expected_facts'] if case['expected_status']=='answer' else not case['expected_facts']
 ids={s['id'] for s in case['sources']}
 for s in case['sources']:
  assert set(s)=={'id','title','work','edition','language','text'}
  assert re.fullmatch('[A-Za-z0-9_-]{1,64}',s['id']) and re.fullmatch('[A-Za-z0-9_-]{1,64}',s['work'])
  assert valid_text(s['title'],128) and valid_text(s['edition'],128) and valid_text(s['text'],1000)
  assert '\n' not in s['text'] and '\r' not in s['text'] and s['language']==case['language']
  work_titles.setdefault(s['work'],set()).add(s['title']);work_editions.setdefault(s['work'],[]).append(s['edition'])
 for f in case['expected_facts']:
  assert set(f)=={'meaning','evidence_ids'} and type(f['meaning']) is str and f['meaning'].strip()
  assert f['evidence_ids'] and len(set(f['evidence_ids']))==len(f['evidence_ids']) and set(f['evidence_ids'])<=ids
 assert review_case['case_canonical_sha256']==hashlib.sha256(canonical(case)).hexdigest()
 source_byte_counts.append(sum(len(s['text'].encode()) for s in case['sources']))
 assert source_byte_counts[-1]<=24000
 if case['expected_status']=='abstain': assert review_case['absence_justification'] and review_case['absence_context_excerpts']
for lang in ('en','uk'):
 assert {c['category'] for c in material if c['language']==lang}==required_categories
assert all(len(titles)==1 for titles in work_titles.values())
assert all(len(editions)==len(set(editions)) for editions in work_editions.values())
assert sum(len(editions)==2 for editions in work_editions.values())==2
validation={'schema':'plan6-pure-author-validation/1','status':'PASS','completed_at':stamp(),'scope':'Pure JSON/type/size/metadata/count and exact quotation validation; no target evaluation.','cases':10,'languages':{'en':5,'uk':5},'expected_answers':6,'expected_abstentions':4,'sources':20,'unique_source_ids':20,'shared_work_edition_pairs':2,'required_meaning_obligations':fact_count,'literal_excerpts_checked':quote_count,'max_source_characters':max(map(len,all_texts)),'max_question_characters':max(len(c['question']) for c in cases),'max_case_source_utf8_bytes':max(source_byte_counts),'all_source_texts_single_line_printable':True,'shared_work_titles_consistent':True,'all_case_and_source_ids_bounded':True,'expected_facts_source_ids_and_exact_quote_membership_valid':True,'target_runtime_invocations':0,'evaluation_runs':0,'model_calls':0}
dump('answers-v7-pure-validation.json',validation)
dump('answers-v7-authoring-corrections.json',{'schema':'plan6-authoring-corrections/1','corrections':[],'first_written_material_preserved':True,'no_labels_or_source_facts_changed_after_first_successful_material_write':True,'target_outputs_observed':False})
print(json.dumps(validation,ensure_ascii=False))

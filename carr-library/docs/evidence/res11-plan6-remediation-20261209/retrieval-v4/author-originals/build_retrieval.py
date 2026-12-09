import ast, copy, hashlib, json, re, unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
O=Path('/tmp/plan6-independent-author-v4-v7-37269e3e0ee9')
R=Path('/workspace/scratch/37269e3e0ee9/resonance-plan6-compose/carr-library')
def stamp(): return datetime.now(timezone.utc).isoformat()
def dump(name, obj):
 p=O/name
 assert not p.exists(), 'Refusing to overwrite '+name
 p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
 return p
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
works=[]
for i in range(1,5): works+=json.loads((O/f'retrieval-material-{i:02}.json').read_text())
negatives=json.loads((O/'retrieval-negative-material.json').read_text())
corrections=[]
for work,language,index,old,new,why in [
 ('rw4_umerin_starwheel','uk',2,'крізьох три','крізь три','Correct an accidental Ukrainian typo.'),
 ('rw4_ivarrel_path','en',3,'upstream pole','uphill pole','Use the intended slope direction consistently with the Ukrainian edition; no watercourse is asserted.')]:
 row=next(w for w in works if w['work']==work)
 before=row[language][index]
 assert old in before
 row[language][index]=before.replace(old,new)
 corrections.append({'corrected_at':stamp(),'work':work,'language':language,'sentence_index':index,'before':before,'after':row[language][index],'reason':why,'labels_changed':False,'target_outputs_observed':False,'first_written_material_preserved':True})
dump('retrieval-v4-authoring-corrections.json',{'schema':'plan6-authoring-corrections/1','corrections':corrections})
meanings=[
 'Clean the outer face before lifting the screen; divert the first 3 minutes to the rinse jug; a persistently dark dust strip disconnects the screen all morning.',
 'A mosaic join requires both border and outline continuity. Check the underside mark before rotating a tracing and recording its neighbor; drawer labels are not floor positions.',
 'A white flag reserves freight priority. Departure waits 4 minutes after release with an inland marker, resets after a seaward turn, and is not authorized by the red attendant bell.',
 'The intended experimental difference is 11 days in a cool sleeve versus direct sowing. Water and count time are equal, and a root beyond the ring, not a split coat, defines sprouting.',
 'Curtain surface orientation changes while utterance and positions stay fixed. Opening the door before the echo fades invalidates the trial.',
 'Insert the reed support before paste. Rest the booklet open for 17 minutes and closed for 26; sideways pulling requires hinge realignment.',
 'Matched traces at both entrances establish a crossing; one entrance print establishes only a visit. Photograph before sweeping and alternate the entrance screen while keeping geometry and sand depth fixed.',
 'Hold the bird still as the river panel moves left. Brighten only after the chalk stop; two soft taps mean stalled and one long tap confirms the stop.',
 'Use the cord between permanent sockets as reference. Sketch a displaced pole before moving it, and restore the uphill pole first at a bend.',
 'Returning both saw and brass counter closes a loan. A bent tooth suspends the queue until an inspection card is signed; the sharpening-stone counter grants no saw priority.',
 'Compare covered and exposed halves of the same cloth every 9 days under one lamp. Move a swatch only after two successive differing comparisons.',
 'Keep the horizon mask fixed while rotating the disk. Changing observer latitude reverses the printed viewpoint but does not change the rotation interval.'
]
docs=[]; doc_notes=[]; topic=[]; selected=[]; choices=[]; topic_notes=[]; selected_notes=[]
for work,meaning in zip(works,meanings):
 for language in ('en','uk'):
  identity=work['work']+'_'+language
  text=' '.join(work[language])
  edition='English edition, 2051' if language=='en' else 'Українське видання, 2052'
  docs.append({'id':identity,'text':text,'work':work['work'],'edition':edition})
  doc_notes.append({'id':identity,'work':work['work'],'language':language,'edition':edition,'shared_title_note':work['title_note'],'source_sha256':hashlib.sha256(text.encode()).hexdigest(),'paired_edition_meaning_reviewed':True})
 for language in ('en','uk'):
  source_lang='uk' if language=='en' else 'en'
  relevant=[work['work']+'_en',work['work']+'_uk']
  selected_id=work['work']+'_'+source_lang
  tquery=work['topic_'+language]; squery=work['selected_'+language]
  topic.append({'language':language,'text':tquery,'relevant':relevant})
  selected.append({'language':language,'text':squery,'relevant':[selected_id]})
  choices.append(selected_id)
  tquotes=[{'source_id':work['work']+'_'+lang,'source_language':lang,'quote':work[lang][k]} for lang in ('en','uk') for k in work['topic_support']]
  squotes=[{'source_id':selected_id,'source_language':source_lang,'quote':work[source_lang][k]} for k in work['selected_support']]
  topic_notes.append({'query_index':len(topic)-1,'language':language,'query':tquery,'expected_relevant':relevant,'meaning_obligation':meaning,'supporting_excerpts':tquotes,'absence_justification':None})
  selected_notes.append({'query_index':len(selected)-1,'language':language,'query':squery,'selected_edition':selected_id,'selected_source_language':source_lang,'cross_language':True,'expected_relevant':[selected_id],'meaning_obligation':meaning,'supporting_excerpts':squotes,'absence_justification':None})
for n in negatives:
 language=n['language']; source_lang='uk' if language=='en' else 'en'; selected_id=works[n['work_index']]['work']+'_'+source_lang
 topic.append({'language':language,'text':n['topic'],'relevant':[]})
 selected.append({'language':language,'text':n['selected'],'relevant':[]});choices.append(selected_id)
 topic_notes.append({'query_index':len(topic)-1,'language':language,'query':n['topic'],'expected_relevant':[],'meaning_obligation':'Requested topic is absent throughout the complete frozen corpus.','supporting_excerpts':[],'absence_justification':n['absence']})
 selected_notes.append({'query_index':len(selected)-1,'language':language,'query':n['selected'],'selected_edition':selected_id,'selected_source_language':source_lang,'cross_language':True,'expected_relevant':[],'meaning_obligation':'Requested topic is absent throughout the complete frozen corpus and therefore from the explicit selected edition.','supporting_excerpts':[],'absence_justification':n['absence']})
topic_path=dump('retrieval-v4-topic.json',{'schema':'carr-retrieval-gold/2','documents':docs,'queries':topic})
selected_path=dump('retrieval-v4-selected.json',{'schema':'carr-retrieval-gold/2','documents':copy.deepcopy(docs),'queries':selected})
dump('retrieval-v4-selection.json',{'schema':'carr-retrieval-selection/1','fixture_sha256':digest(selected_path),'selected_editions':choices})
review={'schema':'plan6-independent-retrieval-author-review/1','cohort':'retrieval-v4','author':'Isolated assistant author; no human adjudication claimed.','review_completed_before_any_target_inference':True,'target_inference_observed':False,'unresolved_authoring_ambiguities':[],'indices':'query_index is zero-based and follows the exact serialized query order.','novelty':'Original fictional material authored after public production freeze; no historical fixture facts or output scores were viewed.','labels':'Topic positives are exactly the paired editions of one work; selected positives are exactly the explicit selected opposite-language edition. Negative topics are absent globally, not missing details about a present topic.','documents':doc_notes,'topic_queries':topic_notes,'selected_queries':selected_notes,'label_review_completed_at':stamp(),'target_evaluation_runs':0}
dump('retrieval-v4-author-review.json',review)
# Only previously authorized pure AST definitions are compiled; no product module is imported.
ns={'json':json,'re':re,'sha256':hashlib.sha256,'normalize':unicodedata.normalize,'category':unicodedata.category}
asts=[]
for path,names in [(R/'scripts/evaluate_retrieval.py',{'unique_object','valid_text','load_gold','load_selections'}),(R/'src/carr_library/search/thematic.py',{'_groups','extract_query_terms'})]:
 tree=ast.parse(path.read_text());chosen=[]
 for node in tree.body:
  if isinstance(node,ast.FunctionDef) and node.name in names:
   chosen.append(node);asts.append({'path':str(path),'name':node.name,'ast_sha256':hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()})
  elif path.name=='thematic.py' and isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ALIASES' for t in node.targets):
   ns['ALIASES']=ast.literal_eval(node.value)
 assert len([n for n in chosen if isinstance(n,ast.FunctionDef)])==len(names)
 exec(compile(ast.Module(body=chosen,type_ignores=[]),str(path),'exec'),ns)
contract=json.loads(Path('/tmp/plan6-independent-author-contract-37269e3e0ee9/read_provenance.json').read_text())
previous={(row['path'],d['name']):d['ast_sha256'] for row in contract['content_reads'] for d in row.get('definitions',[])}
assert all(row['ast_sha256']==previous[(row['path'],row['name'])] for row in asts)
raw_topic=topic_path.read_bytes();raw_selected=selected_path.read_bytes()
td,tq,tw=ns['load_gold'](raw_topic,with_works=True);sd,sq,sw=ns['load_gold'](raw_selected,with_works=True)
assert list(td.items())==list(sd.items()) and tw==sw
sc=ns['load_selections']((O/'retrieval-v4-selection.json').read_bytes(),raw_selected,sd,sq)
assert len(td)==24 and len({w[0] for w in tw.values()})==12
assert set(Counter(w[0] for w in tw.values()).values())=={2}
lang_by_id={d['id']:d['language'] for d in doc_notes}
concept_counts=[]
for queries in (tq,sq):
 assert len(queries)==36
 for lang in ('en','uk'):
  subset=[q for q in queries if q[0]==lang]
  assert len(subset)==18 and sum(bool(q[2]) for q in subset)==12
 for lang,text,relevant in queries:
  groups=ns['_groups'](text);assert groups and len(groups)<=24
  concept_counts.append(len(groups))
assert all(c is not None for c in sc)
for (lang,text,relevant),choice in zip(sq,sc):
 assert lang_by_id[choice]!=lang
 assert relevant==({choice} if relevant else set())
quote_count=0
for notes in (topic_notes,selected_notes):
 for n in notes:
  assert all(q['quote'] in td[q['source_id']] for q in n['supporting_excerpts'])
  if n['expected_relevant']:
   assert set(n['expected_relevant'])=={q['source_id'] for q in n['supporting_excerpts']}
  else: assert n['absence_justification']
  quote_count+=len(n['supporting_excerpts'])
assert len({q['text'] for q in topic+selected})==72
assert all(text.isprintable() and '\n' not in text and '\r' not in text for text in td.values())
validation={'schema':'plan6-pure-author-validation/1','status':'PASS','completed_at':stamp(),'scope':'Pure JSON schema, exact unchanged AST parser admission, hashes, counts, metadata and literal quotation membership; no target evaluation.','works':12,'documents':24,'topic_queries':36,'selected_queries':36,'selected_positive_cross_language':24,'max_document_characters':max(map(len,td.values())),'max_query_characters':max(len(q[1]) for q in tq+sq),'max_query_concept_groups':max(concept_counts),'literal_supporting_excerpts_checked':quote_count,'queries_admitted':72,'selected_sidecar_hash_valid':True,'parser_ast_unchanged_from_contract':True,'pure_definitions':asts,'alias_constant':'Used without displaying or reviewing its contents.','target_runtime_invocations':0,'evaluation_runs':0,'model_calls':0}
dump('retrieval-v4-pure-validation.json',validation)
print(json.dumps({k:v for k,v in validation.items() if k not in ('pure_definitions','alias_constant','scope')},ensure_ascii=False))

import sys, pathlib, hashlib, json, sqlite3, tempfile
from unittest.mock import patch
from carr_library.citations.anchors import Identity, Locator, Metadata, digest, make_anchor
from carr_library.citations.historical import historical_loader
from carr_library.research import outline_export as outline
from carr_library.research.saved_evidence import SavedEvidenceStore
from carr_library.research.topic_tree import TopicTree
from carr_library.storage.revisions import Page, Storage
root=pathlib.Path('/tmp/res11-4307-wheel')
def blob(p):
 b=p.read_bytes();return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
results={}
with tempfile.TemporaryDirectory() as td:
 storage=Storage(pathlib.Path(td)/'outline.sqlite',schema_version=3)
 db=storage.db;db.execute('BEGIN IMMEDIATE')
 for w in ('A','B'):db.execute('INSERT INTO workspace VALUES(?)',(w,))
 db.execute('INSERT INTO catalog_asset VALUES(?,?,?)',('a'*64,'application/pdf',20))
 for w in ('A','B'):
  db.execute('INSERT INTO catalog_work VALUES(?,?,?)',(w,'pdf','Catalog title'))
  db.execute('INSERT INTO catalog_edition VALUES(?,?,?,?,?,?,?)',(w,'pdf','pdf','a'*64,'uk','Current',None))
 identity=Identity('A','pdf','a'*64,'old');loc=Locator('physical_page',7,'iv',True);raw='Першоджерело Ž — exact historical quote.';meta=Metadata('Original Author','Original title','II','First')
 storage.stage_revision('A','pdf','old','a'*64,'synthetic',[Page(raw,7,'iv',True)])
 db.execute('INSERT INTO source_metadata VALUES(?,?,?,?,?,?,?)',('A','pdf','old',meta.author,meta.title,meta.volume,meta.edition))
 load=historical_loader(db,'A',lambda i,l,c:(i,l,c)==(identity,loc,digest(raw)))
 def attest_metadata(i,m):
  row=db.execute('SELECT author,title,volume,edition_label FROM source_metadata WHERE workspace=? AND edition=? AND revision=?',(i.workspace,i.edition_id,i.revision)).fetchone()
  return i==identity and row is not None and Metadata(*row)==m
 tree=TopicTree(db,'A');tree.create('root','Дослідження');TopicTree(db,'B').create('root','PRIVATE OTHER WORKSPACE')
 anchor=make_anchor(identity,loc,raw,0,len(raw),meta,text_verified=True)
 store=SavedEvidenceStore(db,'A',load,attest_metadata)
 for e in ('e1','e2'):store.save('root',e,anchor,'Research note '+e)
 for t,n in [('t1','Україна'),('t2','Železnica')]:
  db.execute('INSERT INTO research_tag VALUES(?,?,?)',('A',t,n));db.execute('INSERT INTO research_evidence_tag VALUES(?,?,?,?)',('A','root','e1',t))
 def export(connection=db):return outline.export_outline(connection,'A','root',load_page=load,attest_metadata=attest_metadata)
 expected_document=export();assert 'Original title' in expected_document and 'printed page iv' in expected_document and 'PRIVATE OTHER WORKSPACE' not in expected_document
 before=list(db.iterdump());changes=db.total_changes
 for phase in ('sizes','tags','rows'):
  for mode in ('primary_interrupt','primary_ordinary','close_interrupt','normal'):
   primary=sqlite3.OperationalError('primary read failure');interrupt=KeyboardInterrupt('cleanup interrupt');ordinary=OSError('ordinary cleanup error');faults=[]
   class Fault:
    def __init__(self,resource):self.resource=resource;self.reads=0;self.closes=0
    def __iter__(self):return self
    def __next__(self):
     if self.reads==1 and mode.startswith('primary_'):raise primary
     row=next(self.resource);self.reads+=1;return row
    def close(self):
     self.closes+=1;self.resource.close()
     if mode in ('primary_interrupt','close_interrupt'):raise interrupt
     if mode=='primary_ordinary':raise ordinary
   def wrap(resource):
    if faults:return resource
    f=Fault(resource);faults.append(f);return f
   class Proxy:
    def __getattr__(self,name):return getattr(db,name)
    def execute(self,query,*args):
     cursor=db.execute(query,*args)
     if ((phase=='sizes' and query.startswith('SELECT length(CAST(payload AS BLOB))')) or (phase=='tags' and 'FROM research_evidence_tag e LEFT JOIN research_tag t' in query)):return wrap(cursor)
     return cursor
   orig=outline.SavedEvidenceStore.iter_saved
   def iter_saved(s,*args,**kwargs):return wrap(orig(s,*args,**kwargs))
   err=None;doc=None
   try:
    if phase=='rows':
     with patch.object(outline.SavedEvidenceStore,'iter_saved',iter_saved):doc=export()
    else:doc=export(Proxy())
   except BaseException as e:err=e
   expected={'primary_interrupt':interrupt,'primary_ordinary':primary,'close_interrupt':interrupt,'normal':None}[mode]
   checks={'exact_exception':err is expected,'document':doc==expected_document if expected is None else doc is None,'one_close':len(faults)==1 and faults[0].closes==1,'read_only':db.in_transaction and db.total_changes==changes and list(db.iterdump())==before,'retry_exact':export()==expected_document,'integrity':tuple(db.execute('PRAGMA integrity_check').fetchone())==('ok',) and not db.execute('PRAGMA foreign_key_check').fetchall(),'note':mode!='primary_ordinary' or any('Additional research outline cleanup failure: OSError' in n for n in getattr(err,'__notes__',[]))}
   results[phase+'_'+mode]={'pass':all(checks.values()),'checks':checks,'exception':type(err).__name__ if err else None,'notes':getattr(err,'__notes__',[])}
 db.rollback();storage.close()
mods={}
for mod in list(sys.modules.values()):
 f=getattr(mod,'__file__',None)
 if not f:continue
 p=pathlib.Path(f)
 if p.is_file() and p.is_relative_to(root) and p.suffix=='.py':mods['carr-library/src/'+p.relative_to(root).as_posix()]=blob(p)
print(json.dumps({'module':blob(pathlib.Path(outline.__file__)),'document_sha256':hashlib.sha256(expected_document.encode()).hexdigest(),'pass':sum(r['pass'] for r in results.values()),'fail':sum(not r['pass'] for r in results.values()),'results':results,'loaded':mods},ensure_ascii=False,indent=2))

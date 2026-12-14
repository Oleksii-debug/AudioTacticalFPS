import sys, tempfile, hashlib, json
from pathlib import Path
from types import SimpleNamespace as N, ModuleType
from concurrent.futures import Future
from unittest.mock import Mock
from docx import Document
wheel=Path('/tmp/res-ap15/wheel');sys.path.insert(0,str(wheel))
from carr_library.application import LibraryApp
from carr_library.ui.academic_library_dialog import AcademicController,open_academic_library
from carr_library.ui.studio_dialog_language import dialog_translator
from carr_library.ui.citation_labels import UK
from carr_library.citations.bibliography_workbench import BibliographyWorkbench
from carr_library.citations.regeneration import regenerate_citation_docx

class Control:
    def __init__(self,*args,**kw):
        self.parent=args[0] if args else None;self.value=kw.get('value','');self.label=kw.get('label','');self.title=kw.get('title','')
        self.choices=list(kw.get('choices',()));self.selection=-1;self.enabled=True;self.focused=False;self.destroyed=False;self.hidden=False;self.bindings={};self.name=''
    def Bind(self,e,cb):self.bindings[e]=cb
    def SetName(self,x):self.name=x
    def SetValue(self,x):self.value=x
    def GetValue(self):return self.value
    def SetSelection(self,x):self.selection=x
    def GetSelection(self):return self.selection
    def GetParent(self):return self.parent
    def Append(self,x):self.choices.append(x)
    def SetString(self,i,x):self.choices[i]=x
    def Set(self,x):self.choices=list(x);self.selection=-1
    def Clear(self):self.value='';self.choices=[];self.selection=-1
    def SetLabel(self,x):self.label=x
    def Enable(self,x=True):self.enabled=x
    def Disable(self):self.enabled=False
    def SetFocus(self):self.focused=True
    def IsModal(self):return True
    def IsShown(self):return not self.hidden
    def EndModal(self,x):self.result=x
    def Hide(self):self.hidden=True
    def SetReturnCode(self,x):self.result=x
    def Destroy(self):
        assert not self.destroyed;self.destroyed=True
        if wx.EVT_WINDOW_DESTROY in self.bindings:self.bindings[wx.EVT_WINDOW_DESTROY](N(GetEventObject=lambda:self,Skip=lambda:None))
    def Add(self,*a,**kw):pass
    def AddGrowableCol(self,*a):pass
    def Wrap(self,*a):pass
    def SetMinSize(self,*a):pass
    def SetSizer(self,*a):pass
    def SetEscapeId(self,*a):pass
    def SetInsertionPoint(self,*a):pass
    def ShowModal(self):return current['show'](self)

class Executor:
    def __init__(self):self.calls=[];self.failures=[];self.shutdown=Mock()
    def submit(self,fn,*a,**kw):
        f=Future();self.calls.append((fn,a,kw))
        try:f.set_result(fn(*a,**kw))
        except Exception as e:self.failures.append(e);f.set_exception(e)
        return f

wx=ModuleType('wx')
for n in ('Dialog','BoxSizer','FlexGridSizer','GridSizer','StaticText','Choice','Button','TextCtrl','CheckBox','ListBox'):setattr(wx,n,Control)
for i,n in enumerate('DEFAULT_DIALOG_STYLE RESIZE_BORDER VERTICAL HORIZONTAL EXPAND ALL ALIGN_CENTER_VERTICAL TE_MULTILINE TE_READONLY TE_PROCESS_ENTER LEFT RIGHT BOTTOM TOP ALIGN_RIGHT ID_CANCEL ID_OK EVT_BUTTON EVT_CHOICE EVT_CLOSE EVT_WINDOW_DESTROY EVT_TEXT_ENTER EVT_LISTBOX EVT_LISTBOX_DCLICK FD_SAVE FD_OVERWRITE_PROMPT FD_OPEN FD_FILE_MUST_EXIST YES_NO NO_DEFAULT ICON_QUESTION ID_YES ID_NO'.split()):setattr(wx,n,1<<i)
wx.CallAfter=lambda fn,*a,**kw:fn(*a,**kw)
sys.modules['wx']=wx
current={}

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
results=[]
for lang in ('en','uk'):
 for selected in (True,False):
  for mode in ('decline','cancel-source','invalid-docx'):
   with tempfile.TemporaryDirectory() as t:
    root=Path(t);private=root/'private'; app=LibraryApp(private);workspace=app.create_workspace('Retained library');c=AcademicController(app,workspace);row=c.create({'title':'Стара бібліографія','authors':('Test Author',)})
    # Reopen the actual stored library from the same directory.
    app=LibraryApp(private);c=AcademicController(app,workspace);assert c.get(row.id)==row
    before=c.export(format='csl-json');src=root/'джерело.docx';dst=root/'новий.docx';doc=Document();doc.add_paragraph('Existing ordinary Word document; no citation snapshot.');doc.save(src);before_src=sha(src)
    executor=Executor();prev=Control();wx.Window=N(FindFocus=lambda:prev);reports=[];dialogs=[];pickers=[];consents=[]
    frame=N(library=app,working=False,busy=False,_closing=False,_workspace=lambda:workspace,executor=executor,active=(workspace,),ui_language=lang,choice=Control(),report=reports.append)
    def consent(*a,**kw):
        x=Mock();x.ShowModal.return_value=wx.ID_NO if mode=='decline' else wx.ID_YES;consents.append(x);return x
    def picker(*a,**kw):
        x=Mock();is_source=bool(kw['style']&wx.FD_OPEN);x.ShowModal.return_value=wx.ID_CANCEL if is_source and mode=='cancel-source' else wx.ID_OK;x.GetPath.return_value=str(src if is_source else dst);pickers.append(x);return x
    wx.MessageDialog=consent;wx.FileDialog=picker
    def show(self):
        dialogs.append(self)
        if type(self).__name__=='AcademicDialog':
            assert self.controller.library is app and self.controller.workspace==workspace and self.executor is executor
            assert [r.id for r in self.rows]==[row.id],(self.rows,self.status.value)
            if not selected:self.references.SetSelection(-1)
            self.actions['styles'].bindings[wx.EVT_BUTTON](None)
            assert self.references.focused
            return wx.ID_CANCEL
        assert type(self).__name__=='CitationStylesDialog'
        assert self.selected_identity==(row.id if selected else None)
        assert self.scope_choice.GetSelection()==int(selected)
        assert self.workbench.controller.library is app and self.workbench.controller.workspace==workspace
        assert self.executor is executor and not self.owns_executor
        assert self.regenerate_button.name==dialog_translator(frame,UK)('Regenerate saved citation document...')
        self.regenerate_button.bindings[wx.EVT_BUTTON](None)
        assert self.pending is None and self.regenerate_button.enabled
        if mode=='invalid-docx':
            assert len(executor.calls)==1
            fn,args,kwargs=executor.calls[0];assert fn.__self__ is self.workbench and fn.__func__ is BibliographyWorkbench.regenerate_document
            assert args==(str(src),str(dst)) and kwargs['approval'].require_absent
            assert self.status.value and self.status.focused
            assert len(executor.failures)==1 and isinstance(executor.failures[0],ValueError),executor.failures
            assert "snapshot" in str(executor.failures[0]).lower(),str(executor.failures[0])
            print("backend rejection:",str(executor.failures[0]))
        else:assert not executor.calls
        self.on_close()
        return wx.ID_CANCEL
    current['show']=show
    open_academic_library(frame)
    assert not reports,reports
    assert len(dialogs)==2 and all(d.destroyed for d in dialogs) and prev.focused
    assert not executor.shutdown.called
    assert len(consents)==1 and len(pickers)=={'decline':0,'cancel-source':1,'invalid-docx':2}[mode]
    for x in consents+pickers:x.Destroy.assert_called_once_with()
    assert sha(src)==before_src and not dst.exists() and not list(root.glob('.research-export-*'))
    reopened=AcademicController(LibraryApp(private),workspace);assert reopened.get(row.id)==row and reopened.export(format='csl-json')==before
    name=f'{lang}-{selected}-{mode}';results.append(name);print('PASS',name, 'actual backend calls',len(executor.calls))
print('PASS',len(results),'ordinary route cases')
loaded={}
for name,mod in list(sys.modules.items()):
 if not name.startswith('carr_library'):continue
 f=getattr(mod,'__file__',None)
 if f and Path(f).is_file() and Path(f).is_relative_to(wheel):
  p=Path(f);b=p.read_bytes();loaded[str(p.relative_to(wheel))]=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
Path('/tmp/res-ap15/loaded.json').write_text(json.dumps(loaded,sort_keys=True,indent=2));print('loaded exact bytes',len(loaded))

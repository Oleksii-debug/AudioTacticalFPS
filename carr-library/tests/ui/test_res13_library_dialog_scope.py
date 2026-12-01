"""Component tests for localized library dialogs and identity-bound modal consent."""
import ast
from collections import Counter
import unicodedata
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from carr_library.ui.studio_dialog_language import dialog_translator


ROOT = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'


def selected(path, class_name, names, extras, env, base=None):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = [n for n in tree.body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id in extras for t in n.targets)]
    nodes += [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in extras]
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    wrapper = ast.ClassDef(name=class_name, bases=[] if base is None else [ast.Name(id=base, ctx=ast.Load())],
                           keywords=[], body=methods, decorator_list=[])
    nodes.append(wrapper)
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), 'exec'), env)
    return env[class_name]


def path(env, name):
    return Path(os.environ.get(env, ROOT / name))


class Modal:
    def __init__(self, answer, index, callback):
        self.answer, self.index, self.callback = answer, index, callback
        self.destroyed = 0
        self.gets = 0
        self.labels = None
        self.buttons = {10: NS(SetLabel=Mock(), SetName=Mock()),
                        11: NS(SetLabel=Mock(), SetName=Mock())}

    def ShowModal(self):
        self.callback()
        return self.answer

    def GetSelection(self):
        self.gets += 1
        return self.index

    def Destroy(self): self.destroyed += 1
    def SetYesNoLabels(self, yes, no): self.labels = (yes,no)
    def FindWindow(self, identity): return self.buttons.get(identity)


@pytest.fixture
def make(monkeypatch):
    desktop = path('RES13_LIBRARY_DESKTOP_SOURCE', 'desktop_app.py')
    shell = path('RES13_LIBRARY_SHELL_SOURCE', 'workspace_shell.py')
    research = path('RES13_LIBRARY_RESEARCH_SOURCE', 'research_actions.py')
    wx = ModuleType('wx')
    wx.ID_OK, wx.ID_CANCEL, wx.ID_YES, wx.YES = 10,11,12,12
    wx.YES_NO, wx.NO_DEFAULT, wx.ICON_QUESTION = 1,2,4
    wx.MessageBox, wx.MessageDialog, wx.SingleChoiceDialog = Mock(),Mock(),Mock()
    monkeypatch.setitem(sys.modules,'wx',wx)
    research_mod = ModuleType('carr_library.ui.research_actions')
    research_mod.__package__ = 'carr_library.ui'
    selected(research,'NativeDialogs',{'choose'},{'_DIALOG_UK','localize_dialog_buttons'},research_mod.__dict__)
    monkeypatch.setitem(sys.modules,research_mod.__name__,research_mod)
    env = dict(wx=wx,dialog_translator=dialog_translator,__package__='carr_library.ui',text_dialog=Mock(),
               Counter=Counter,unicodedata=unicodedata)
    scope_source = path('RES13_LIBRARY_SCOPE_SOURCE', 'scope_bindings.py')
    scope_fn = next(n for n in ast.parse(scope_source.read_text(encoding='utf-8')).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'scope_labels')
    exec(compile(ast.Module(body=[scope_fn], type_ignores=[]), str(scope_source), 'exec'), env)
    selected(shell,'WorkspaceFrame',{'_shell_text','_dirty','_confirm','open_selected'},{'_SHELL_UK'},env)
    frame_type = selected(desktop,'DesktopFrame',{'_require_library_dialog_scope','new_library','rename_library','archive_library','unarchive_library'},set(),env,base='WorkspaceFrame')

    def build(language='en', active=('one','topic'), archived=True):
        frame=frame_type()
        frame.ui_language=language;frame.active=active
        frame.working=frame.busy=frame._closing=False
        frame.evidence=None
        rows=(NS(id='one',name='Книжки Ω "{1}"',description='Опис {2}',archived=False),
              NS(id='old1',name='Архів А',description='',archived=True),
              NS(id='old2',name='Архів Б',description='',archived=True))
        def lib():
            return NS(workspaces=Mock(side_effect=lambda include_archived=False:
                        rows if archived and include_archived else rows[:1]),create_workspace=Mock(return_value='created'),
                        rename_workspace=Mock(),archive_workspace=Mock(),restore_workspace=Mock())
        frame.library=lib();other=lib()
        frame._workspace=lambda: frame.active[0]
        frame._open_workspace=Mock();frame.refresh_scopes=Mock();frame.report=Mock();frame._restore_note_focus=Mock()
        text=env['text_dialog'];text.reset_mock(side_effect=True,return_value=True)
        wx.MessageBox.reset_mock(side_effect=True,return_value=True)
        wx.MessageDialog.reset_mock(side_effect=True,return_value=True)
        wx.SingleChoiceDialog.reset_mock(side_effect=True,return_value=True)
        return frame,frame.library,other,text,wx,rows
    return build


def change(frame, other, fault):
    if fault=='folder': frame.library=other
    elif fault=='scope': frame.active=('other',None)
    elif fault=='busy': frame.busy=True
    elif fault=='working': frame.working=True
    elif fault=='closing': frame._closing=True


def no_mutation(*libs):
    for lib in libs:
        for name in ('create_workspace','rename_workspace','archive_workspace','restore_workspace'):
            getattr(lib,name).assert_not_called()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('action',['new_library','rename_library'])
@pytest.mark.parametrize('cancel_at',[None,0,1])
def test_text_dialogs_use_language_and_keep_exact_user_text(make,language,action,cancel_at):
    f,lib,other,text,wx,rows=make(language)
    name='Нове Ω {ім’я}';description='Дані\n"опис" {0}'
    replies=[name,description]
    if cancel_at is not None: replies[cancel_at]=None
    text.side_effect=replies
    getattr(f,action)(None)
    uk=language=='uk'
    titles=('New library','New library') if action=='new_library' else ('Rename library','Describe library')
    translations={'New library':'Нова бібліотека','Rename library':'Перейменувати бібліотеку','Describe library':'Описати бібліотеку'}
    calls=text.call_args_list
    assert len(calls)==(1 if cancel_at==0 else 2)
    for i,call in enumerate(calls):
        assert call.args[1]==(translations[titles[i]] if uk else titles[i])
        assert call.args[2]==(('Назва бібліотеки','Опис бібліотеки (необов’язково)') if uk else ('Library name','Library description (optional)'))[i]
    if action=='rename_library':
        assert calls[0].args[3]==rows[0].name
        if len(calls)==2: assert calls[1].args[3]==rows[0].description
    if cancel_at is not None: no_mutation(lib,other)
    elif action=='new_library':
        lib.create_workspace.assert_called_once_with(name,description)
        f._open_workspace.assert_called_once_with('created')
    else:
        lib.rename_workspace.assert_called_once_with('one',name,description)
        f.refresh_scopes.assert_called_once_with()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('action',['new_library','rename_library'])
@pytest.mark.parametrize('stage',[0,1])
@pytest.mark.parametrize('fault',['folder','scope','busy','working','closing'])
def test_text_dialog_scope_change_never_targets_new_view(make,language,action,stage,fault):
    f,lib,other,text,wx,rows=make(language)
    calls=[]
    def answer(*a,**k):
        calls.append(a)
        if len(calls)-1==stage: change(f,other,fault)
        return 'name' if len(calls)==1 else 'description'
    text.side_effect=answer
    getattr(f,action)(None)
    no_mutation(lib,other)
    assert len(calls)==stage+1
    f.report.assert_called_once()
    expected=('Операція вже виконується.' if fault in ('busy','working') else 'Подання бібліотеки змінилося.') if language=='uk' else ('An operation is already running.' if fault in ('busy','working') else 'The library view changed.')
    assert f.report.call_args.args[0].startswith(expected)


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('action',['new_library','rename_library','archive_library','unarchive_library'])
@pytest.mark.parametrize('fault',['busy','working','closing'])
def test_programmatic_entry_rejected_before_opening_modal(make,language,action,fault):
    f,lib,other,text,wx,rows=make(language)
    change(f,other,fault)
    # Baseline routes still open a modal: give them a harmless decline.
    text.return_value=None;wx.MessageBox.return_value=0
    wx.SingleChoiceDialog.return_value=Modal(wx.ID_CANCEL,0,lambda:None)
    getattr(f,action)(None)
    no_mutation(lib,other)
    text.assert_not_called();wx.MessageBox.assert_not_called();wx.MessageDialog.assert_not_called();wx.SingleChoiceDialog.assert_not_called()
    f.report.assert_called_once()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('accepted',[False,True])
@pytest.mark.parametrize('note_confirmed',[False,True])
def test_archive_confirmation_preserves_identity_and_uses_safe_default(make,language,accepted,note_confirmed):
    f,lib,other,text,wx,rows=make(language)
    modal=Modal(wx.ID_YES if accepted else wx.ID_CANCEL,0,lambda:None)
    wx.MessageDialog.return_value=modal;wx.MessageBox.return_value=wx.YES if accepted else 0
    f._confirm=Mock(return_value=note_confirmed)
    f.archive_library(None)
    assert modal.destroyed==1 and wx.MessageDialog.call_count==1
    args,kw=wx.MessageDialog.call_args
    assert args[1]==(f'Архівувати бібліотеку «{rows[0].name}»? Її джерела й нотатки буде збережено.' if language=='uk' else f'Archive library "{rows[0].name}"? Its sources and notes will be preserved.')
    assert args[2]==('Архівувати бібліотеку' if language=='uk' else 'Archive library')
    assert kw['style']&wx.NO_DEFAULT
    assert modal.labels==(('Архівувати','Залишити бібліотеку') if language=='uk' else ('Archive','Keep library'))
    if accepted and note_confirmed:
        lib.archive_workspace.assert_called_once_with('one');f.refresh_scopes.assert_called_once_with()
    else:
        no_mutation(lib,other)
        if accepted: f._restore_note_focus.assert_called_once_with()
    assert f._confirm.call_count==int(accepted)


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('stage',['archive','note'])
@pytest.mark.parametrize('fault',['folder','scope','busy','working','closing'])
def test_archive_cannot_cross_confirmation_context(make,language,stage,fault):
    f,lib,other,text,wx,rows=make(language)
    def at_archive():
        if stage=='archive':change(f,other,fault)
    def at_note():
        if stage=='note':change(f,other,fault)
        return True
    wx.MessageDialog.return_value=Modal(wx.ID_YES,0,at_archive)
    wx.MessageBox.side_effect=lambda *a:(at_archive() or wx.YES)
    f._confirm=Mock(side_effect=at_note)
    f.archive_library(None)
    no_mutation(lib,other)
    assert f._confirm.call_count==int(stage=='note')
    f.report.assert_called_once();f._restore_note_focus.assert_not_called()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('index',[0,1,-1,2,True,False,1.0,'1',None])
def test_archived_choice_validates_exact_index_and_localizes_native_buttons(make,language,index):
    f,lib,other,text,wx,rows=make(language)
    modal=Modal(wx.ID_OK,index,lambda:None);wx.SingleChoiceDialog.return_value=modal
    f.unarchive_library(None)
    assert modal.destroyed==1 and modal.gets==1
    args=wx.SingleChoiceDialog.call_args.args
    assert args[1:3]==(('Виберіть бібліотеку для відновлення.','Архівовані бібліотеки') if language=='uk' else ('Choose a library to restore.','Archived libraries'))
    assert args[3]==[rows[1].name,rows[2].name]
    for identity,label,name in ((wx.ID_OK,'Гаразд (&O)' if language=='uk' else '&OK','Гаразд' if language=='uk' else 'OK'),(wx.ID_CANCEL,'Скасувати (&C)' if language=='uk' else '&Cancel','Скасувати' if language=='uk' else 'Cancel')):
        modal.buttons[identity].SetLabel.assert_called_once_with(label)
        modal.buttons[identity].SetName.assert_called_once_with(name)
    if type(index) is int and 0<=index<2:
        lib.restore_workspace.assert_called_once_with(rows[index+1].id)
        f._open_workspace.assert_called_once_with(rows[index+1].id)
    else:
        no_mutation(lib,other)
        f.report.assert_called_once_with('Виберіть один елемент зі списку.' if language=='uk' else 'Choose one item from the list.')


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('fault',['folder','scope','busy','working','closing'])
def test_archive_restore_never_uses_changed_view(make,language,fault):
    f,lib,other,text,wx,rows=make(language)
    modal=Modal(wx.ID_OK,1,lambda:change(f,other,fault));wx.SingleChoiceDialog.return_value=modal
    f.unarchive_library(None)
    no_mutation(lib,other)
    assert modal.destroyed==1
    f.report.assert_called_once()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('case',['empty','cancel'])
def test_empty_or_cancelled_restore(make,language,case):
    f,lib,other,text,wx,rows=make(language,archived=case!='empty')
    modal=Modal(wx.ID_CANCEL,1,lambda:None);wx.SingleChoiceDialog.return_value=modal
    f.unarchive_library(None)
    no_mutation(lib,other)
    if case=='empty':
        wx.SingleChoiceDialog.assert_not_called()
        f.report.assert_called_once_with('Немає архівованих бібліотек.' if language=='uk' else 'There are no archived libraries.')
    else: assert modal.destroyed==1 and modal.gets==0


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('fault',['unchanged','editor-replaced','row-replaced','draft-edited','scope-changed','folder-changed','destroyed','declined'])
def test_unsaved_note_consent_is_bound_to_exact_draft(make,language,fault):
    f,lib,other,text,wx,rows=make(language)
    def editor(): return NS(displayed=NS(note='saved'),note=NS(GetValue=Mock(return_value='draft Ω')),discard_recovery=Mock(return_value=True))
    old,new=editor(),editor();f.evidence=old
    def confirm(*args):
        if fault=='editor-replaced': f.evidence=new
        elif fault=='row-replaced': old.displayed=NS(note='saved')
        elif fault=='draft-edited': old.note.GetValue.return_value='new draft'
        elif fault=='scope-changed': f.active=('another','topic')
        elif fault=='folder-changed': f.library=other
        elif fault=='destroyed': old.note.GetValue.side_effect=RuntimeError('destroyed')
        return 0 if fault=='declined' else wx.YES
    wx.MessageBox.side_effect=confirm
    assert f._confirm() is (fault=='unchanged')
    args=wx.MessageBox.call_args.args
    assert args[:2]==(('Відкинути незбережену дослідницьку нотатку?','Незбережена нотатка') if language=='uk' else ('Discard the unsaved research note?','Unsaved note'))
    assert args[2]&wx.NO_DEFAULT
    assert old.discard_recovery.call_count==int(fault=='unchanged')
    new.discard_recovery.assert_not_called()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('case',['clean','no-editor','no-row','dead-editor'])
def test_confirm_checks_current_editor_once_before_modal(make,language,case):
    f,lib,other,text,wx,rows=make(language)
    editor=NS(displayed=NS(note='saved'),note=NS(GetValue=Mock(return_value='saved')),discard_recovery=Mock(return_value=True))
    f.evidence=editor
    if case=='no-editor':f.evidence=None
    elif case=='no-row':editor.displayed=None
    elif case=='dead-editor':editor.note.GetValue.side_effect=RuntimeError('destroyed')
    assert f._confirm() is (case!='dead-editor')
    wx.MessageBox.assert_not_called();editor.discard_recovery.assert_not_called()
    assert editor.note.GetValue.call_count==int(case in ('clean','dead-editor'))


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('fault',['unchanged','scope-replaced','no-active','native-selection-error'])
def test_cancelled_scope_open_does_not_destroy_live_view(make,language,fault):
    f,lib,other,text,wx,rows=make(language)
    initial=f.active;target=('target',None)
    f.scopes=[initial,target]
    f.choice=NS(GetSelection=Mock(return_value=1),SetSelection=Mock(),SetFocus=Mock())
    f._load_scopes=lambda: ((),(initial,target))
    f._drop=Mock();f._set_shell_status=Mock();f.bind_scope=Mock()
    def declined():
        if fault=='scope-replaced': f.active=('new','topic')
        elif fault=='no-active': f.active=None
        elif fault=='native-selection-error': f.choice.SetSelection.side_effect=RuntimeError('native widget unavailable')
        return False
    f._confirm=declined
    f.open_selected()
    f._drop.assert_not_called();f.bind_scope.assert_not_called();f._set_shell_status.assert_not_called()
    f._restore_note_focus.assert_called_once_with()
    f.choice.SetSelection.assert_called_once_with(-1 if fault in ('scope-replaced','no-active') else 0)
    assert not f.busy


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('index',[0,1])
@pytest.mark.parametrize('names',[('Same','Same'),('КНИГИ','книги'),('Café','Cafe\u0301'),('A  B','A B')])
def test_archived_duplicate_names_have_distinct_spoken_identity(make,language,index,names):
    f,lib,other,text,wx,rows=make(language)
    rows[1].name,rows[2].name=names
    modal=Modal(wx.ID_OK,index,lambda:None);wx.SingleChoiceDialog.return_value=modal
    f.unarchive_library(None)
    choices=wx.SingleChoiceDialog.call_args.args[3]
    assert len(choices)==2 and choices[0]!=choices[1]
    for name,row,label in zip(names,rows[1:],choices):
        assert label.startswith(name) and row.id in label
        assert ('лише бібліотека' if language=='uk' else 'library only') in label
    lib.restore_workspace.assert_called_once_with(rows[index+1].id)
    f._open_workspace.assert_called_once_with(rows[index+1].id)

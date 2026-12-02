"""Synthetic dialog projection and command tests; no engine or real recording."""
import re
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from carr_library.ui import voice_profiles as ui


class Control:
    def __init__(self, *args, **kw):
        self.options = kw
        self.value = kw.get('value', False if 'label' in kw else '')
        self.selection, self.name, self.items, self.enabled = -1, '', [], True
        self.hooks = {}
    def SetName(self, value): self.name = value
    def SetValue(self, value): self.ChangeValue(value)
    def ChangeValue(self, value):
        self.value = value
        if 'change' in self.hooks: self.hooks['change']()
    def GetValue(self): return self.value
    def GetSelection(self): return self.selection
    def SetSelection(self, value): self.selection = value
    def SetItems(self, value): self.items = list(value)
    def Enable(self, value): self.enabled = value
    def SetMaxLength(self, value): self.maximum = value
    def SetEscapeId(self, value): self.escape = value
    def GetId(self): return 123
    def SetSizer(self, value): pass
    def SetScrollRate(self, *args): pass
    def SetInsertionPoint(self, value): pass
    def FitInside(self): pass
    def Wrap(self, value): pass
    def Bind(self, *args): pass
    def Destroy(self): pass


def make_view(monkeypatch, language='uk'):
    created = {}
    def factory(kind):
        def make(*args, **kw):
            c = Control(*args, **kw)
            created.setdefault(kind, []).append(c)
            return c
        return make
    wx = NS(**{k: factory(k) for k in ('Dialog', 'ScrolledWindow', 'StaticText', 'ListBox', 'TextCtrl', 'Choice', 'CheckBox', 'Button')},
            **{k: 1 for k in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VSCROLL', 'TAB_TRAVERSAL', 'VERTICAL', 'HORIZONTAL', 'TOP', 'LEFT', 'EXPAND', 'ALL', 'LB_SINGLE', 'TE_MULTILINE', 'TE_READONLY', 'TE_PASSWORD', 'YES_NO', 'NO_DEFAULT', 'ICON_WARNING', 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'FD_SAVE')},
            ID_CLOSE=42, ID_ANY=-1, ID_OK=1, ID_YES=2, EVT_BUTTON=1, EVT_LISTBOX=2, EVT_CHOICE=3, EVT_TEXT=4, EVT_CLOSE=5, EVT_WINDOW_DESTROY=6,
            BoxSizer=lambda *a: NS(Add=Mock()), WrapSizer=lambda *a: NS(Add=Mock()), CallAfter=Mock())
    monkeypatch.setitem(sys.modules, 'wx', wx)
    session = NS(busy=False, closed=False, close_requested=False, current=Mock(return_value=True), submit=Mock(), stopped=Mock(), stop=Mock())
    monkeypatch.setattr(ui, 'TranscriptionSession', lambda *a, **k: session)
    monkeypatch.setattr(ui, 'WavePlayer', lambda: Mock())
    monkeypatch.setattr(ui, 'operation_progress_for', lambda f: None)
    frame = NS(ui_language=language, library=NS(root='/synthetic'))
    store = Mock(library_root='/synthetic')
    v = ui.VoiceProfilesDialog(frame, store=store)
    session.submit.reset_mock()
    v.stop_preview = Mock()
    return v, created


def receipt(warnings=()):
    return NS(sha256='a'*64, size_bytes=12345, source={'name':'Ref {opaque} & voice'}, warnings=warnings,
              audio={'duration_seconds':1.234, 'sample_rate':24000, 'channels':2, 'peak':0.125})


def profile(review, state='prepared', name='ref {one}'):
    return {'id':'b'*32, 'state':state, 'last_version':3, 'pending_delete':['a'],
            'versions':[] if state=='deleted' else [{'name':name, 'speaker':'Speaker & name', 'languages':['uk','en-US'],
              'consent':{'authority':'authorized','statement':'Rights {exact}', 'protected_export':True},
              'reference':{'sha256':review.sha256,'size_bytes':review.size_bytes},'audio':review.audio.copy()}]}


def setup_review(v):
    r=receipt()
    v.rows=(profile(r),)
    v.revision=7
    v.list.SetSelection(0)
    v.review=r
    v.registry=object()
    v.voices=(NS(id='voice/en-US'),)
    v.voice_choice.SetSelection(0)
    for key in ('local','listened','warnings','languages_listened','export_permission'):
        v.fields[key].SetValue(True)
    return r


@pytest.mark.parametrize('lang', ['en','uk','invalid'])
def test_form_names_mnemonics_and_consent(monkeypatch, lang):
    v, created=make_view(monkeypatch,lang)
    uk=lang=='uk'
    assert v.dialog.name == ('Керовані голосові референси' if uk else 'Managed voice references')
    assert len(v.fields)==16 and len(v.buttons)==16
    assert v.dialog.escape==42 and v.fields['password'].options['style']==v.wx.TE_PASSWORD
    for k in ('local','export_permission','listened','warnings','languages_listened'):
        c=v.fields[k]
        assert c.name==c.options['label'] and c.GetValue() is False
    assert v.fields['languages'].GetValue()=='uk' and v.fields['authority'].selection==0
    captions=[c.options['label'] for c in created['StaticText']+created['Button']]
    keys=[m.group(1).lower() for c in captions if (m:=re.search(r'&([A-Za-z])',c))]
    assert len(keys)==len(set(keys))==18 and set(keys)==set('fkgatvpnwrlysobeic')
    if uk:
        assert v.fields['authority'].options['choices']==['Я є мовцем','Я маю явний дозвіл мовця']
        assert all(re.search('[А-Яа-яІіЇїЄє]',c.name) for c in v.fields.values())
        assert all(re.search('[А-Яа-яІіЇїЄє]',c.name) for c in v.buttons.values())


@pytest.mark.parametrize('lang',['en','uk'])
@pytest.mark.parametrize('state',['prepared','revoked','deleted'])
def test_refresh_retains_machine_rows(monkeypatch,lang,state):
    v,_=make_view(monkeypatch,lang)
    row=profile(receipt(),state)
    snapshot=NS(revision=9,profiles=(row,))
    v.refresh(); v.session.submit.call_args.args[2](snapshot)
    state_text={'prepared':'підготовлено','revoked':'дозвіл відкликано','deleted':'видалено'}[state] if lang=='uk' else state
    name=('Видалений профіль ' if lang=='uk' else 'Deleted profile ')+'b'*8 if state=='deleted' else 'ref {one}'
    assert v.list.items==[name+' — v3 — '+state_text]
    assert v.rows is snapshot.profiles and v.revision==9 and row['state']==state
    assert ('Кількість профілів: 1' if lang=='uk' else '1 profiles.') in v.status.value


@pytest.mark.parametrize('lang',['en','uk'])
@pytest.mark.parametrize('warnings',[(),('short_reference',),('quiet_reference','clipped_reference','stereo_reference'),('external {code}',)])
def test_review_preserves_values_and_clears_consent(monkeypatch,lang,warnings):
    v,_=make_view(monkeypatch,lang); setup_review(v)
    r=receipt(warnings); v._reviewed(r)
    assert v.review is r and v.buttons['save'].enabled
    for k in ('local','listened','warnings','languages_listened'): assert v.fields[k].value is False
    text=v.details.value
    assert r.source['name'] in text and r.sha256 in text and '1.23' in text and '24000' in text and '0.12500' in text
    assert all(w in text for w in warnings)
    assert ('не оцінюють' if lang=='uk' else 'do not assess') in text
    assert ('Попередження:' if lang=='uk' else 'Warnings:') in text
    assert ('не виявлено за вимірюваннями' if lang=='uk' else 'none measured') in text if not warnings else True


@pytest.mark.parametrize('fault',['details','consent','rows','selection','revision','close','busy','stale'])
def test_partial_review_never_grants_new_save(monkeypatch,fault):
    v,_=make_view(monkeypatch); setup_review(v)
    def hook():
        v.save_new()
        if fault in ('details','consent'): raise RuntimeError('synthetic projection fault')
        if fault=='rows': v.rows=()
        if fault=='selection': v.list.selection=-1
        if fault=='revision': v.revision+=1
        if fault=='close': v.session.close_requested=True
        if fault=='busy': v.session.busy=True
        if fault=='stale': v.session.current.return_value=False
    target=v.fields['local'] if fault=='consent' else v.details
    target.hooks['change']=hook
    if fault in ('details','consent'):
        with pytest.raises(RuntimeError): v._reviewed(receipt())
    else: v._reviewed(receipt())
    assert v.review is None and not v.buttons['save'].enabled
    v.session.submit.assert_not_called()


@pytest.mark.parametrize('lang',['en','uk'])
@pytest.mark.parametrize('authority',[0,1])
def test_save_keeps_rights_language_and_machine_values(monkeypatch,lang,authority):
    v,_=make_view(monkeypatch,lang); r=setup_review(v)
    v.fields['authority'].selection=authority
    for key,value in {'name':'Name {x}', 'speaker':'Speaker & Co', 'languages':'uk, en-US', 'statement':'Rights {exact}'}.items(): v.fields[key].value=value
    v.save_new(); title,work,done=v.session.submit.call_args.args; work()
    args,kw=v.store.prepare.call_args
    assert args==(r,) and kw['name']=='Name {x}' and kw['languages']==['uk','en-US']
    assert kw['consent']=={'authority':('self','authorized')[authority],'statement':'Rights {exact}','local_synthesis':True,'protected_export':True}
    assert title==('Збереження незмінної версії голосового референсу' if lang=='uk' else 'Saving immutable voice reference version')


@pytest.mark.parametrize('lang',['en','uk'])
@pytest.mark.parametrize('mismatch',['none','sha','size','audio'])
def test_binding_preserves_exact_review_guard(monkeypatch,lang,mismatch):
    v,_=make_view(monkeypatch,lang); r=setup_review(v)
    if mismatch=='sha': r.sha256='c'*64
    if mismatch=='size': r.size_bytes+=1
    if mismatch=='audio': r.audio['channels']=1
    v.fields['output_languages'].value='en-US, uk'
    v.bind_voice()
    if mismatch!='none':
        v.session.submit.assert_not_called()
        assert ('саме збережений' if lang=='uk' else 'exact saved') in v.status.value
    else:
        v.session.submit.call_args.args[1]()
        args,kw=v.store.bind.call_args
        assert args==('b'*32,v.registry,'voice/en-US') and kw['output_languages']==['en-US','uk'] and kw['listened_languages']==['en-US','uk']


@pytest.mark.parametrize('state',['closing','projecting','busy','stale'])
@pytest.mark.parametrize('action',['refresh','new_reference','choose','record','selected','save_new','save_version','refresh_voices','bind_voice','revoke','delete','export','import_protected','preview'])
def test_no_command_while_invalid(monkeypatch,state,action):
    v,_=make_view(monkeypatch); setup_review(v)
    v.wx.FileDialog=Mock(); v.wx.MessageDialog=Mock()
    if state=='closing': v.session.close_requested=True
    if state=='projecting': v._projecting=True
    if state=='busy': v.session.busy=True
    if state=='stale': v.session.current.return_value=False
    getattr(v,action)()
    v.session.submit.assert_not_called(); v.wx.FileDialog.assert_not_called(); v.wx.MessageDialog.assert_not_called(); v.stop_preview.assert_not_called()


@pytest.mark.parametrize('lang',['en','uk'])
@pytest.mark.parametrize('action',['revoke','delete','export'])
def test_confirmation_decline(monkeypatch,lang,action):
    v,_=make_view(monkeypatch,lang); setup_review(v)
    dialog=Mock(); dialog.ShowModal.return_value=0; v.wx.MessageDialog=Mock(return_value=dialog)
    getattr(v,action)()
    v.session.submit.assert_not_called(); dialog.Destroy.assert_called_once()
    args=v.wx.MessageDialog.call_args.args
    assert args[3] & v.wx.NO_DEFAULT
    assert bool(re.search('[А-Яа-яІіЇїЄє]',args[1]))==(lang=='uk')

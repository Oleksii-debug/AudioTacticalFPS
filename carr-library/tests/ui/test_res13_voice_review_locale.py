"""Exercise the voice-review presentation against synthetic native controls."""
import ast
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest


NAMES = {
    'en': ['Candidate number, session and review state', 'Reviewed speaker label',
           'Transcript language code, for example uk or en', 'Verbatim words',
           'Voice corpus review status'],
    'uk': ['Номер кандидата, сеанс і стан перевірки', 'Позначення перевіреного мовця',
           'Код мови транскрипту, наприклад uk або en', 'Дослівний текст',
           'Стан перевірки голосового корпусу'],
}
FLAGS = {
    'en': ['Speaker and permission to use this recording confirmed', 'Transcript is verbatim',
           'Clean single-speaker recording', 'Exclude this candidate from training'],
    'uk': ['Особу мовця й дозвіл на використання запису підтверджено', 'Транскрипт дослівний',
           'Чистий запис одного мовця', 'Виключити цього кандидата з навчання'],
}
BUTTONS = {
    'en': ['Previous candidate', 'Next candidate', 'Find next pending', 'Listen to candidate',
           'Stop playback', 'Save reviewed copy (Ctrl+S)', 'Close'],
    'uk': ['Попередній кандидат', 'Наступний кандидат', 'Знайти наступного неперевіреного',
           'Прослухати запис кандидата', 'Зупинити відтворення',
           'Зберегти перевірену копію (Ctrl+S)', 'Закрити'],
}


@pytest.fixture
def exercise(monkeypatch, tmp_path):
    root = Path(__file__).resolve().parents[2]
    path = Path(os.environ.get('RES13_REVIEW_SOURCE', str(root / 'src/carr_library/ui/voice_corpus_dialog.py')))
    translator_path = Path(os.environ.get('RES13_TRANSLATOR_SOURCE', str(root / 'src/carr_library/ui/studio_dialog_language.py')))
    translator = ModuleType('carr_library.ui.studio_dialog_language')
    exec(compile(translator_path.read_text(encoding='utf-8'), str(translator_path), 'exec'), translator.__dict__)
    monkeypatch.setitem(sys.modules, translator.__name__, translator)
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = [node for node in tree.body if (isinstance(node, ast.FunctionDef) and node.name == 'show_voice_corpus_review')
             or (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '_REVIEW_UK' for t in node.targets))]
    env = {'__package__': 'carr_library.ui'}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), env)

    def run(language, action, *, row=None, dirty=False, modal_result=None, chooser_result=None, output=False):
        data = dict(session='Session {A} / α', speaker='Мовець {B}', language_id='uk',
                    text='Текст {C} / 漢字', review_status='pending', speaker_verified=True,
                    text_verified=False, clean_verified=True)
        data.update(row or {})
        state = NS(fields=[], checks=[], buttons=[], labels=[], focus=None, played=[], destroyed=[],
                   updates=[], saved=[], modals=[], bindings=[], accelerator=None, ended=None,
                   stops=0, player_closed=0)
        wx = ModuleType('wx')
        for name in ('DEFAULT_DIALOG_STYLE','RESIZE_BORDER','VERTICAL','HORIZONTAL','LEFT','TOP',
                     'EXPAND','ALL','TE_READONLY','TE_MULTILINE','FD_SAVE','YES_NO','CANCEL',
                     'ICON_QUESTION','ACCEL_CTRL','WXK_ESCAPE','ID_OK','ID_CLOSE','ID_NO','ID_YES',
                     'ID_CANCEL','EVT_BUTTON','EVT_MENU','EVT_CLOSE'):
            setattr(wx, name, len(wx.__dict__))
        monkeypatch.setitem(sys.modules, 'wx', wx)

        class Control:
            def __init__(self, parent=None, label=None, **kw):
                self.label, self.name, self.value, self.bound = label, None, '', None
            def SetName(self, value): self.name = value
            def SetMaxLength(self, value): pass
            def ChangeValue(self, value): self.value = value
            def SetValue(self, value): self.value = value
            def GetValue(self): return self.value
            def SetFocus(self): state.focus = self
            def Bind(self, event, handler, **kw): self.bound = handler
        class Sizer:
            def __init__(self, *args): pass
            def Add(self, *args): pass
        class Dialog(Control):
            def __init__(self, parent, title, **kw): super().__init__(parent); state.title = title
            def SetSizer(self, layout): pass
            def SetAcceleratorTable(self, table): state.accelerator = table
            def Bind(self, event, handler, **kw): state.bindings.append((event, handler, kw))
            def EndModal(self, value): state.ended = value
            def ShowModal(self): action(state, review, wx); return state.ended
            def Destroy(self): state.destroyed.append('dialog')
        class FileDialog:
            def __init__(self, parent, message, **kw): state.modals.append(('file', message, kw))
            def ShowModal(self): return wx.ID_OK if chooser_result is None else getattr(wx, chooser_result)
            def GetPath(self): return str(tmp_path / 'синтетична {копія}.json')
            def Destroy(self): state.destroyed.append('file')
        class MessageDialog:
            def __init__(self, parent, message, title, style): state.modals.append(('message', message, title))
            def SetYesNoCancelLabels(self, *values): state.confirm_labels = values
            def ShowModal(self): return wx.ID_CANCEL if modal_result is None else getattr(wx, modal_result)
            def Destroy(self): state.destroyed.append('message')
        def control_factory(collection):
            def create(*a, **kw):
                control = Control(*a, **kw); collection.append(control); return control
            return create
        wx.BoxSizer, wx.Dialog, wx.FileDialog, wx.MessageDialog = Sizer, Dialog, FileDialog, MessageDialog
        wx.StaticText, wx.TextCtrl = control_factory(state.labels), control_factory(state.fields)
        wx.CheckBox, wx.Button = control_factory(state.checks), control_factory(state.buttons)
        wx.NewIdRef = lambda: len(state.bindings) + 100
        wx.AcceleratorTable = lambda bindings: bindings
        player = ModuleType('carr_library.audio.player')
        class WavePlayer:
            def play(self, source): state.played.append(source)
            def stop(self): state.stops += 1
            def close(self): state.player_closed += 1
        player.WavePlayer = WavePlayer
        monkeypatch.setitem(sys.modules, player.__name__, player)
        class Review:
            def __init__(self):
                self.output = tmp_path / 'existing.json' if output else None
                self.source = tmp_path / 'source.json'
                self.dirty = dirty
            def __len__(self): return 1
            def row(self, index): assert index == 0; return dict(data)
            def next_pending(self, index=None): return 0 if index is None else None
            def update(self, index, **values): state.updates.append((index, values)); self.dirty = True
            def audio_path(self, index): assert index == 0; return tmp_path / 'fixture.wav'
            def save(self, path=None):
                state.saved.append(path)
                if path is not None: self.output = Path(path)
                self.dirty = False
        review = Review()
        parent = NS(GetParent=lambda: NS(ui_language=language))
        env['show_voice_corpus_review'](NS(dialog=parent, operation_progress=None), review)
        return state, review, wx, data
    return run


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('status', ['pending', 'approved', 'excluded', 'future-{id}'])
@pytest.mark.parametrize('source_language', ['uk', 'en', 'ja'])
def test_names_values_and_state_remain_separate(exercise, language, status, source_language):
    def action(s, review, wx):
        assert [x.name for x in s.fields] == NAMES[language]
        assert [x.label for x in s.labels] == NAMES[language]
        assert [x.name for x in s.checks] == FLAGS[language]
        assert [x.label for x in s.checks] == FLAGS[language]
        assert [x.name for x in s.buttons] == BUTTONS[language]
        assert [x.label for x in s.buttons] == BUTTONS[language]
        translated = {'pending':'очікує перевірки','approved':'схвалено','excluded':'виключено'}.get(status,status)
        expected = f'1 з 1; сеанс Session {{A}} / α; {translated}' if language == 'uk' else f'1 of 1; session Session {{A}} / α; {status}'
        assert s.fields[0].value == expected
        assert [x.value for x in s.fields[1:4]] == ['Мовець {B}', source_language, 'Текст {C} / 漢字']
        assert [x.value for x in s.checks] == [True, False, True, status == 'excluded']
        assert s.focus is s.fields[0]
        assert [(a,b) for a,b,_ in s.accelerator] == [(wx.ACCEL_CTRL, ord('S')), (0,wx.WXK_ESCAPE)]
    s, _, _, _ = exercise(language, action, row={'review_status':status,'language_id':source_language})
    assert s.title == ('Перевірка голосового корпусу' if language == 'uk' else 'Voice corpus review')
    assert s.destroyed == ['dialog'] and not s.updates


@pytest.mark.parametrize('language', ['uk','en'])
@pytest.mark.parametrize('index,en,uk', [
    (0,'This is the first candidate.','Це перший кандидат.'),
    (1,'This is the last candidate.','Це останній кандидат.'),
    (2,'There are no more pending candidates after this one.','Після цього кандидата більше немає неперевірених.'),
    (3,'Playback requested for candidate 1.','Запитано відтворення запису кандидата 1.'),
])
def test_navigation_and_playback_messages(exercise, language, index, en, uk):
    def action(s, review, wx):
        s.buttons[index].bound(None)
        assert s.fields[-1].value == (uk if language == 'uk' else en)
        assert s.focus is (s.fields[0] if index == 3 else s.fields[-1])
    s, _, _, _ = exercise(language, action)
    assert len(s.played) == (1 if index == 3 else 0)
    assert s.player_closed == (1 if index == 3 else 0)


@pytest.mark.parametrize('language', ['uk','en'])
@pytest.mark.parametrize('existing', [False,True])
@pytest.mark.parametrize('cancel', [False,True])
def test_save_keeps_exact_values_and_path(exercise, language, existing, cancel):
    def action(s, review, wx):
        s.fields[3].ChangeValue('Нова {репліка} / α')
        s.buttons[5].bound(None)
        if not existing:
            _, title, options = s.modals[0]
            assert title == ('Зберегти нову перевірену копію VoiceWorkshop' if language == 'uk' else 'Save a new reviewed VoiceWorkshop copy')
            assert options['wildcard'] == ('Файли JSON (*.json)|*.json' if language == 'uk' else 'JSON files (*.json)|*.json')
        if existing or not cancel:
            assert s.fields[-1].value == (('Перевірену копію збережено. ' if language == 'uk' else 'Reviewed copy saved. ') + str(review.output))
    s, _, _, _ = exercise(language, action, output=existing, chooser_result='ID_CANCEL' if cancel else 'ID_OK')
    assert s.updates[0][1]['transcript'] == 'Нова {репліка} / α'
    assert s.updates[0][1]['language_id'] == 'uk'
    assert len(s.saved) == int(existing or not cancel)


@pytest.mark.parametrize('language', ['uk','en'])
@pytest.mark.parametrize('choice', ['ID_CANCEL','ID_NO','ID_YES'])
@pytest.mark.parametrize('save_cancel', [False,True])
def test_dirty_close_preserves_original_modal_contract(exercise, language, choice, save_cancel):
    def action(s, review, wx):
        s.buttons[6].bound(None)
        assert s.modals[0] == ('message', 'Зберегти перевірену копію перед закриттям?' if language == 'uk' else 'Save the reviewed copy before closing?', 'Незбережена перевірка корпусу' if language == 'uk' else 'Unsaved corpus review')
        if language == 'uk':
            assert s.confirm_labels == ('Зберегти','Не зберігати','Скасувати')
        assert s.ended == (wx.ID_CLOSE if choice == 'ID_NO' or (choice == 'ID_YES' and not save_cancel) else None)
    s, _, _, _ = exercise(language, action, dirty=True, modal_result=choice, chooser_result='ID_CANCEL' if save_cancel else 'ID_OK')
    assert len(s.saved) == int(choice == 'ID_YES' and not save_cancel)

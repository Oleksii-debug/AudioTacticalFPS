"""Manual studio generation uses UI language without translating engine identities."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest
from carr_library.operations import ResourceLimits
from carr_library.ui import audio_generation as generation


class Dialogs:
    def __init__(self, choices, fields):
        self.choices, self.fields_values = iter(choices), iter(fields)
        self.seen_choices, self.seen_fields = [], []

    def choose(self, parent, title, label, choices):
        self.seen_choices.append((title, label, tuple(choices)))
        return next(self.choices)

    def fields(self, parent, title, fields):
        fields = tuple(fields)
        self.seen_fields.append((title, fields))
        values = next(self.fields_values)
        return None if values is None else {**{key: default for key, _, default, _ in fields}, **values}


def route(monkeypatch, tmp_path, language, *, choices=(), fields=(), files=(), ffmpeg='local-ffmpeg',
          busy=False, closed=False):
    dialogs = Dialogs(choices, fields)
    files = iter(files)
    file_calls, messages, errors, jobs, renders, manifests, requests = ([] for _ in range(7))

    class Picker:
        def __init__(self, parent, title, **kwargs):
            self.path = next(files)
            self.record = [title, kwargs, False]
            file_calls.append(self.record)

        def ShowModal(self):
            return 1 if self.path is not None else 0

        def GetPath(self):
            return str(self.path)

        def Destroy(self):
            self.record[2] = True

    @contextmanager
    def reserve(request, **kwargs):
        yield SimpleNamespace(cancelled=lambda: False)

    broker = SimpleNamespace(limits=ResourceLimits(), reserve=reserve)
    manifest = SimpleNamespace(settings={'device': 'cpu'})
    def load(path, *, engine, expected_sha256=None):
        if expected_sha256 is not None:
            assert expected_sha256 == 'a' * 64
        manifests.append((path, engine))
        return manifest

    def request(duration, parent, limits, **kwargs):
        requests.append((duration, parent, limits, kwargs))
        return 'request'

    def render(kind, target, **kwargs):
        renders.append((kind, target, {k: v for k, v in kwargs.items() if k not in ('cancelled', 'on_status')}))
        return {'path': target, 'manifest': target.with_suffix('.json')}

    def run(label, action, finished):
        jobs.append(label)
        finished(action())

    monkeypatch.setattr(generation, 'NativeDialogs', lambda: dialogs)
    monkeypatch.setattr(generation, 'digest_file', lambda *args, **kwargs: 'a' * 64, raising=False)
    monkeypatch.setattr(generation, 'LocalModelManifest', SimpleNamespace(load=load))
    monkeypatch.setattr(generation, 'resolve_ffmpeg', lambda path: ffmpeg)
    monkeypatch.setattr(generation, 'generation_request', request)
    monkeypatch.setattr(generation, 'render_music', lambda target, **kw: render('music', target, **kw))
    monkeypatch.setattr(generation, 'render_sound_cue', lambda target, **kw: render('cue', target, **kw))
    frame = SimpleNamespace() if language is None else SimpleNamespace(ui_language=language)
    studio = SimpleNamespace(parent=frame, dialog=object(), busy=busy, closed=closed,
        wx=SimpleNamespace(FileDialog=Picker, ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8),
        cancelled=threading.Event(), controller=SimpleNamespace(ffmpeg=None, _resource_broker=lambda **kw: broker),
        _message=lambda text, **kw: messages.append((text, kw)), _error=errors.append, _run=run)
    generation.show_generation(studio)
    return SimpleNamespace(dialogs=dialogs, files=file_calls, messages=messages, errors=errors,
                           jobs=jobs, renders=renders, manifests=manifests, requests=requests)


@pytest.mark.parametrize('engine', range(4))
@pytest.mark.parametrize('language', ['uk', 'en', None, 'future'])
def test_music_route_preserves_engine_and_data(monkeypatch, tmp_path, engine, language):
    path, manifest = tmp_path / 'Сцена {music}.wav', tmp_path / 'Модель {id}.json'
    data = {'duration': '2.5', 'seed': '7', 'tempo': '90', 'gain': '0.2', 'description': '  Музика {текст}  '}
    r = route(monkeypatch, tmp_path, language, choices=[0, engine, 1], fields=[data],
              files=[manifest, path] if engine else [path])
    assert not r.errors and len(r.renders) == 1
    kind, actual_path, settings = r.renders[0]
    assert (kind, actual_path, settings['engine'], settings['mood']) == ('music', path, generation.ENGINES[engine], 'suspense')
    assert settings['description'] == 'Музика {текст}' and settings['seed'] == 7 and settings['duration'] == 2.5
    assert r.manifests == ([(manifest, generation.ENGINES[engine])] if engine else [])
    assert r.files[-1][1] == {'wildcard': 'PCM WAV (*.wav)|*.wav', 'style': 8, 'defaultFile': 'music.wav'}
    assert all(f[2] for f in r.files)
    assert str(path) in r.messages[0][0] and str(path.with_suffix('.json')) in r.messages[0][0]
    assert r.messages[0][1] == {'focus': True}
    labels = r.dialogs.seen_choices
    if language == 'uk':
        assert labels[0][0] == 'Згенерувати локальне аудіо'
        assert labels[1][2][0] == 'Процедурна партитура й MIDI'
        assert labels[2][2][1] == 'Напружений'
        assert r.dialogs.seen_fields[0][0] == 'Налаштування локальної музики'
        assert r.dialogs.seen_fields[0][1][0] == ('duration', 'Тривалість у секундах', '15', False)
        assert r.files[-1][0] == 'Зберегти згенероване аудіо в новий WAV'
        assert r.jobs == ['Генерація локальної музики']
        assert r.messages[0][0].startswith('Згенеровано локально.\n')
    else:
        assert labels[0][0] == 'Generate local audio'
        assert labels[2][2][1] == 'suspense'
        assert r.jobs == ['Generating local music']
        assert r.messages[0][0].startswith('Generated locally.\n')


@pytest.mark.parametrize('cue', range(4))
def test_ukrainian_sound_cue_preserves_id(monkeypatch, tmp_path, cue):
    r = route(monkeypatch, tmp_path, 'uk', choices=[1, cue], fields=[{}], files=[tmp_path/'cue.wav'])
    assert not r.errors and r.renders[0][2]['cue'] == generation.SOUND_CUES[cue]
    assert r.dialogs.seen_choices[1][2] == ('Двері', 'Клацання', 'Передзвін', 'Шум')
    assert r.files[0][1]['defaultFile'] == generation.SOUND_CUES[cue] + '.wav'
    assert r.jobs == ['Генерація локального звукового ефекту']


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_direction_options_keep_engine_tokens(monkeypatch, tmp_path, language):
    r = route(monkeypatch, tmp_path, language, choices=[2, 0, 0], fields=[{}, {'genre':'ambient','instrumentation':'strings',
        'key':'Eb','mode':'minor','meter':'3/4','intensity':'0.4','fade_in':'0.2','fade_out':'0.3'}],
        files=[tmp_path/'music.wav'])
    assert not r.errors
    direction = r.renders[0][2]['direction']
    assert (direction.genre, direction.instrumentation, direction.key, direction.mode, direction.meter) == ('ambient','strings','Eb','minor','3/4')
    labels = {key: label for key, label, _, _ in r.dialogs.seen_fields[1][1]}
    assert all(token in labels['genre'] for token in generation.MUSIC_GENRES)
    assert all(token in labels['instrumentation'] for token in generation.MUSIC_INSTRUMENTS)
    assert all(token in labels['key'] for token in generation.MUSIC_KEYS)
    assert 'major' in labels['mode'] and 'minor' in labels['mode']
    assert labels['genre'].startswith('Жанр' if language == 'uk' else 'Genre')


@pytest.mark.parametrize('field,value,expected', [('duration','1,5','Тривалість'),('seed','1.5','Початкове число'),
    ('tempo','a','Темп'),('gain','x','Рівень джерела')])
def test_invalid_ukrainian_number_does_not_dispatch(monkeypatch, tmp_path, field, value, expected):
    r = route(monkeypatch, tmp_path, 'uk', choices=[0, 0, 0], fields=[{field:value}])
    assert len(r.errors) == 1 and isinstance(r.errors[0], ValueError)
    assert expected in str(r.errors[0]) and 'Введіть' in str(r.errors[0])
    assert not r.jobs and not r.renders and not r.files


@pytest.mark.parametrize('field,expected', [('intensity','Інтенсивність'),('fade_in','Плавний початок'),('fade_out','Плавне завершення')])
def test_invalid_direction_number_does_not_dispatch(monkeypatch, tmp_path, field, expected):
    r = route(monkeypatch, tmp_path, 'uk', choices=[2,0,0], fields=[{}, {field:'x'}])
    assert len(r.errors) == 1 and expected in str(r.errors[0]) and not r.jobs and not r.renders


@pytest.mark.parametrize('choices,fields,files', [([None],[],[]),([0,None],[],[]),([0,0,None],[],[]),
    ([0,1,0],[],[None]),([0,0,0],[None],[]),([2,0,0],[{},None],[]),([0,0,0],[{}],[None]),
    ([1,None],[],[]),([1,0],[None],[]),([1,0],[{}],[None])])
def test_cancelled_dialogs_never_dispatch(monkeypatch, tmp_path, choices, fields, files):
    r = route(monkeypatch, tmp_path, 'uk', choices=choices, fields=fields, files=files)
    assert not r.errors and not r.jobs and not r.renders and not r.manifests and not r.requests
    assert all(f[2] for f in r.files)


@pytest.mark.parametrize('busy,closed', [(True,False),(False,True)])
def test_busy_or_closed_studio_does_not_open_dialogs(monkeypatch,tmp_path,busy,closed):
    r=route(monkeypatch,tmp_path,'uk',busy=busy,closed=closed)
    assert not r.dialogs.seen_choices and not r.jobs and not r.errors


def test_missing_ffmpeg_is_localized_and_no_dispatch(monkeypatch,tmp_path):
    r=route(monkeypatch,tmp_path,'uk',choices=[0,0,0],fields=[{}],files=[tmp_path/'music.wav'],ffmpeg=None)
    assert len(r.errors)==1 and 'Виберіть установлений виконуваний файл FFmpeg' in str(r.errors[0])
    assert not r.jobs and not r.renders

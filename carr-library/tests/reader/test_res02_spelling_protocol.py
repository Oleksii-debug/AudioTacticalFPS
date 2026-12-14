"""Synthetic spelling wire contract; no installed dictionary/backend required."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.reader import spellcheck as sc, spell_worker as worker


def reply(text, *, checked=1, total=1, issues=None, complete=True):
    return dict(schema=1, text_sha256=sha256(text.encode()).hexdigest(),
                aff_sha256='a'*64, dic_sha256='d'*64, worker_sha256='f'*64,
                backend_version=sc.BACKEND_VERSION, backend_wheel_sha256='b'*64,
                issues=[] if issues is None else issues, checked_tokens=checked,
                total_tokens=total, complete=complete)


def decode(text, payload):
    identity = sc.DictionaryIdentity(Path('synthetic.aff'), Path('synthetic.dic'),
                                     'a'*64, 'd'*64, (), ())
    return sc._decode(payload, text, identity, sc.SpellBudget(max_issues=2),
                      {'wheel_sha256': 'b'*64}, 'f'*64)


@pytest.mark.parametrize('raw', [b'{"schema":2,"schema":1}', b'{"x":{"a":1,"a":2}}',
                                 b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}',
                                 b' '*(sc.MAX_REPLY)+b'{}', b'\xff', b''],
                         ids=['duplicate','nested-duplicate','nan','infinity','negative-infinity',
                              'oversized','invalid-utf8','empty'])
def test_invalid_reply_json(raw):
    with pytest.raises(ValueError):
        sc._reply_json(raw)


def test_valid_reply_json():
    assert sc._reply_json('{"word":"за́мок"}'.encode()) == {'word': 'за́мок'}


@pytest.mark.parametrize('text,checked,total,issues,complete', [
    ('слово', 0, 0, [[0, 5, 'слово', []]], True),
    ('а б', 1, 2, [[0, 1, 'а', []], [2, 3, 'б', []]], False),
    ('а б в', 1, 3, [], False),
    ('а б в', 1, 3, [[0, 1, 'а', []]], False),
    ('а', 2, 2, [], True),
    ('а'*97, 1, 1, [[0, 97, 'а'*97, []]], True),
    ('123', 1, 1, [[0, 3, '123', []]], True),
])
def test_impossible_review_rejected(text, checked, total, issues, complete):
    with pytest.raises(ValueError):
        decode(text, reply(text, checked=checked, total=total, issues=issues, complete=complete))


@pytest.mark.parametrize('text,checked,total,issues,complete', [
    ('...', 0, 0, [], True),
    ('за́мок', 1, 1, [[0, 6, 'за́мок', ['замо́к']]], True),
    ('а б в', 2, 3, [[0, 1, 'а', []], [2, 3, 'б', []]], False),
    ('а б', 2, 2, [[0, 1, 'а', []], [2, 3, 'б', []]], True),
    ('English', 1, 1, [], True),
])
def test_possible_review_preserved(text, checked, total, issues, complete):
    result = decode(text, reply(text, checked=checked, total=total, issues=issues, complete=complete))
    assert (result.checked_tokens, result.total_tokens, result.complete) == (checked, total, complete)
    assert [issue.word for issue in result.issues] == [row[2] for row in issues]


class GrowingFile:
    def __init__(self, content, claimed_size):
        self.content, self.claimed_size, self.read_sizes = content, claimed_size, []

    def stat(self):
        return SimpleNamespace(st_size=self.claimed_size)

    def read_bytes(self):
        self.read_sizes.append(-1)
        return self.content

    def open(self, mode):
        assert mode == 'rb'
        owner = self
        class Reader(BytesIO):
            def read(self, size=-1):
                owner.read_sizes.append(size)
                return super().read(size)
        return Reader(self.content)


class Stage:
    def __init__(self, aff, dic):
        self.files = {'dictionary.aff': aff, 'dictionary.dic': dic}

    def __truediv__(self, name):
        return self.files[name]


@pytest.mark.parametrize('claimed_size', [1, 15])
def test_changed_dictionary_rejected(claimed_size):
    aff = GrowingFile(b'SET UTF-8\n', claimed_size)
    dic = GrowingFile(b'1\nword\n', 7)
    stage = Stage(aff, dic)
    request = {'aff_sha256': sha256(aff.content).hexdigest(),
               'dic_sha256': sha256(dic.content).hexdigest()}
    with pytest.raises(ValueError):
        worker._pair(stage, request)
    assert aff.read_sizes == [2*1024**2+1]


def test_dictionary_reads_are_bounded():
    aff = GrowingFile(b'SET UTF-8\n', 10)
    dic = GrowingFile(b'1\nword\n', 7)
    request = {'aff_sha256': sha256(aff.content).hexdigest(),
               'dic_sha256': sha256(dic.content).hexdigest()}
    worker._pair(Stage(aff, dic), request)
    assert aff.read_sizes == [2*1024**2+1]
    assert dic.read_sizes == [16*1024**2+1]


def test_actual_synthetic_dictionary_pair(tmp_path):
    aff, dic = b'SET UTF-8\n', '1\nслово\n'.encode()
    (tmp_path/'dictionary.aff').write_bytes(aff)
    (tmp_path/'dictionary.dic').write_bytes(dic)
    worker._pair(tmp_path, {'aff_sha256': sha256(aff).hexdigest(),
                            'dic_sha256': sha256(dic).hexdigest()})


@pytest.mark.parametrize('marks', ['\u0301', '\u0308\u0306', '\ufe0f', '\u20dd', '\u0301' * 97])
@pytest.mark.parametrize('extras', ['', '0123456789'])
def test_orphan_marks_do_not_consume_spelling_budget(marks, extras):
    assert worker._tokens(marks, extras, 1) == []
    text = marks + ' 42 ' + 'за́мок'
    start = text.index('за')
    assert worker._tokens(text, extras, 1) == [(start, len(text), 'за́мок')]


@pytest.mark.parametrize('word', ['за́мок', 'замо́к', 'і\u0308жак', 'и\u0306од',
                                  'e\u0301', 'п’ять', 'New-York', 'word'])
def test_marked_word_preserves_original_offsets(word):
    text = '😀\r\n' + word + ' !'
    assert worker._tokens(text, '', 1) == [(3, 3 + len(word), word)]


@pytest.mark.parametrize('text', ['a' * 97, 'one two'])
def test_actual_spelling_words_still_obey_limits(text):
    with pytest.raises(ValueError):
        worker._tokens(text, '', 1)


@pytest.mark.parametrize('word', ['\u0301', '\u0308\u0306', '\ufe0f', '\u20dd', '42\u0301'])
def test_parent_rejects_issue_without_real_letter(word):
    with pytest.raises(ValueError, match='invalid reading positions'):
        decode(word, reply(word, issues=[[0, len(word), word, []]]))


@pytest.mark.parametrize('word', ['за́мок', 'і\u0308жак', 'e\u0301', 'п’ять', 'New-York'])
def test_parent_preserves_real_marked_issue(word):
    result = decode(word, reply(word, issues=[[0, len(word), word, []]]))
    assert result.issues[0].word == word
    assert (result.issues[0].start, result.issues[0].end) == (0, len(word))


@pytest.mark.parametrize('suffix', ['.aff', '.dic'])
@pytest.mark.parametrize('stage', ['eof', 'close', 'short-stop'])
def test_saved_dictionary_verification_settles_original_read_budget(tmp_path, monkeypatch, suffix, stage):
    from contextlib import contextmanager

    aff = tmp_path / 'chosen.aff'
    dic = aff.with_suffix('.dic')
    aff.write_bytes(b'SET UTF-8\n')
    dic.write_bytes('1\n\u0441\u043b\u043e\u0432\u043e\n'.encode())
    original = {p: p.read_bytes() for p in (aff, dic)}
    saved, _, _ = sc._capture_pair(aff, lambda: False)
    clock, stopped, observations = [0.0], [False], []
    actual = sc.verified_reader

    @contextmanager
    def delayed(path, **kwargs):
        with actual(path, **kwargs) as stream:
            if Path(path).suffix != suffix:
                yield stream
                return

            class Reader:
                def read(self, size):
                    block = stream.read(size)
                    if stage == 'short-stop' and block:
                        observations.append(stage)
                        stopped[0] = True
                        return b''
                    if stage == 'eof' and not block:
                        observations.append(stage)
                        clock[0] = 5.0
                    return block

            yield Reader()
        if stage == 'close':
            observations.append(stage)
            clock[0] = 5.0

    monkeypatch.setattr(sc, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(sc, 'verified_reader', delayed)
    error = InterruptedError if stage == 'short-stop' else TimeoutError
    with pytest.raises(error):
        sc.verify_dictionary(saved, cancelled=lambda: stopped[0])
    assert observations == [stage]
    assert {p: p.read_bytes() for p in (aff, dic)} == original
    # The previously captured identity remains valid after explicit retry.
    monkeypatch.setattr(sc, 'verified_reader', actual)
    clock[0], stopped[0] = 0.0, False
    sc.verify_dictionary(saved, cancelled=lambda: stopped[0])
    assert sc._capture_pair(aff, lambda: False)[0] == saved
    assert {p: p.read_bytes() for p in (aff, dic)} == original

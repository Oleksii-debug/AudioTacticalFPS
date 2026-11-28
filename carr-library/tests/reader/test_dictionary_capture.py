"""Actual file capture and review authority for the current narrator."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from carr_library.reader import pronunciation_formats as formats
from carr_library.reader.narration import (
    NarrationStore, PronunciationRule, new_project, encode_pronunciation_dictionary,
    MAX_DICTIONARY_BYTES,
)
from carr_library.ui.narration_editor import NarrationController


def dictionary(path, count=1):
    rules = tuple(PronunciationRule('word' + str(i), 'reading ' + 'x' * 200)
                  for i in range(count))
    raw = encode_pronunciation_dictionary(rules)
    path.write_bytes(raw)
    return raw


@pytest.fixture
def controller(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    result = NarrationController(NarrationStore(root), new_project('word0 original'))
    result.save()
    return result


def test_capture_keeps_current_wire_and_exact_digest(tmp_path):
    selected = tmp_path / 'rules.json'
    raw = dictionary(selected, 2)
    captured = formats.read_dictionary(selected)
    assert len(captured.dictionary.rules) == 2
    assert captured.dictionary.rules[1].written == 'word1'
    assert captured.sha256 == sha256(raw).hexdigest()
    assert captured.size == len(raw) and selected.read_bytes() == raw
    assert formats.verify_dictionary(captured) == captured.dictionary.rules


def test_current_legacy_json_mapping_is_retained_without_foreign_guessing(tmp_path):
    path = tmp_path / 'legacy.rules'
    path.write_text(json.dumps(dict(schema='carr.pronunciations.v1', rules=[
        dict(pattern='word', replacement='spoken', language='uk', regex=False,
             ignore_case=True, voice_id=''),
    ])), encoding='utf-8')
    captured = formats.read_dictionary(path)
    assert captured.dictionary.rules == (
        PronunciationRule('word', 'spoken', language='uk', ignore_case=True, language_scope=True),)
    with pytest.raises(ValueError, match='UTF-8'):
        formats.read_dictionary(path, encoding='cp1251')


def test_regular_replacement_before_open_is_refused(tmp_path, monkeypatch):
    selected = tmp_path / 'rules.json'
    original = dictionary(selected)
    replacement = tmp_path / 'replacement.json'
    changed = original.replace(b'word0', b'other')
    replacement.write_bytes(changed)
    real_open = formats._open_json_file
    def changed_open(path):
        os.replace(replacement, selected)
        return real_open(path)
    monkeypatch.setattr(formats, '_open_json_file', changed_open)
    with pytest.raises(ValueError, match='changed'):
        formats.read_dictionary(selected)
    assert selected.read_bytes() == changed and not replacement.exists()


def test_growing_file_reads_at_most_captured_size_plus_one(tmp_path, monkeypatch):
    selected = tmp_path / 'rules.json'
    original = dictionary(selected)
    real_open = formats._open_json_file
    reads, streams = [], []
    class Growing:
        def __init__(self, path):
            self.stream = real_open(path)
            streams.append(self.stream)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            if not reads:
                with selected.open('ab') as writer:
                    writer.write(b' ' * 100000)
                    writer.flush()
                    os.fsync(writer.fileno())
            value = self.stream.read(size)
            reads.append((size, len(value)))
            return value
    monkeypatch.setattr(formats, '_open_json_file', Growing)
    with pytest.raises(ValueError, match='grew|changed'):
        formats.read_dictionary(selected)
    assert sum(count for _, count in reads) <= len(original) + 1
    assert all(0 < size <= min(65536, len(original) + 1) for size, _ in reads)
    assert streams[0].closed and selected.read_bytes() == original + b' ' * 100000


def test_cancel_between_chunks_never_publishes_partial_rules(tmp_path, monkeypatch, controller):
    selected = tmp_path / 'rules.json'
    original = dictionary(selected, 250)
    real_open = formats._open_json_file
    reads, streams = [], []
    class Reader:
        def __init__(self, path):
            self.stream = real_open(path)
            streams.append(self.stream)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            value = self.stream.read(size)
            reads.append(len(value))
            return value
    monkeypatch.setattr(formats, '_open_json_file', Reader)
    before = controller.project
    with pytest.raises(InterruptedError):
        controller.review_dictionary(selected, cancelled=lambda: bool(reads))
    assert reads == [65536] and streams[0].closed
    assert selected.read_bytes() == original and controller.project == before


@pytest.mark.parametrize('change', ['same-size-write', 'replace', 'rules', 'digest', 'encoding'])
def test_review_cannot_accept_changed_bytes_or_forged_conversion(tmp_path, controller, change):
    selected = tmp_path / 'rules.json'
    original = dictionary(selected)
    review = controller.review_dictionary(selected)
    before = controller.project
    if change == 'same-size-write':
        selected.write_bytes(original.replace(b'word0', b'other'))
    elif change == 'replace':
        other = tmp_path / 'replacement.json'
        other.write_bytes(original)
        os.replace(other, selected)
    elif change == 'rules':
        altered = replace(review.captured.dictionary, rules=(PronunciationRule('word0', 'forged'),))
        review = replace(review, captured=replace(review.captured, dictionary=altered))
    elif change == 'digest':
        review = replace(review, captured=replace(review.captured, sha256='0' * 64))
    else:
        review = replace(review, captured=replace(review.captured, encoding='cp1251'))
    with pytest.raises(ValueError):
        controller.accept_dictionary(review)
    assert controller.project == before and controller.project.rules == ()


@pytest.mark.parametrize('change', ['pending-text', 'rules', 'identity', 'root', 'guard'])
def test_review_is_bound_to_current_reading_owner(tmp_path, controller, change):
    path = tmp_path / 'rules.json'
    dictionary(path)
    review = controller.review_dictionary(path)
    if change == 'pending-text':
        controller.set_text('Edited after review')
    elif change == 'rules':
        controller.set_rules((PronunciationRule('old', 'retained'),))
    elif change == 'identity':
        controller.project = new_project('word0 original')
    elif change == 'root':
        other = tmp_path / 'other'
        other.mkdir()
        controller.store = NarrationStore(other)
    else:
        def closed():
            raise ValueError('Reading scope closed')
        controller.guard = closed
    before = controller.project
    with pytest.raises(ValueError):
        controller.accept_dictionary(review)
    assert controller.project == before


def test_last_conversion_callback_cannot_replace_file_after_validation(tmp_path):
    path = tmp_path / 'words.dic'
    original = b'cat=kitten\n'
    path.write_bytes(original)
    observed = []
    def count():
        observed.append(True)
        return False
    formats.read_dictionary(path, cancelled=count)
    final_call = len(observed)
    calls = []
    def mutate_final():
        calls.append(True)
        if len(calls) == final_call:
            path.write_bytes(b'cat=broken\n')
        return False
    with pytest.raises(ValueError, match='changed'):
        formats.read_dictionary(path, cancelled=mutate_final)
    assert len(calls) == final_call and path.read_bytes() == b'cat=broken\n'


def test_hard_link_is_not_a_reviewable_dictionary(tmp_path):
    selected = tmp_path / 'rules.json'
    dictionary(selected)
    alias = tmp_path / 'alias.json'
    os.link(selected, alias)
    with pytest.raises(ValueError, match='links'):
        formats.read_dictionary(selected)


def test_oversize_file_rejected_before_open(tmp_path, monkeypatch):
    selected = tmp_path / 'rules.json'
    selected.write_bytes(b'x' * (MAX_DICTIONARY_BYTES + 1))
    monkeypatch.setattr(formats, '_open_json_file',
                        lambda *_: pytest.fail('Oversize dictionary was opened.'))
    with pytest.raises(ValueError):
        formats.read_dictionary(selected)


def test_review_alone_and_cancelled_accept_leave_saved_rules_exact(tmp_path, controller):
    path = tmp_path / 'rules.dic'
    path.write_bytes(b'word0=spoken\n')
    saved = controller.store.load(controller.project.id)
    review = controller.review_dictionary(path)
    assert controller.store.load(controller.project.id) == saved
    with pytest.raises(InterruptedError):
        controller.accept_dictionary(review, cancelled=lambda: True)
    assert controller.store.load(controller.project.id) == saved
    assert controller.project == saved[0] and not controller.dirty

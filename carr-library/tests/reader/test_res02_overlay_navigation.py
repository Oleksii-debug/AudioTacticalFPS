"""Synthetic ZIP/XML tests for synchronized-reader navigation, not audio inference."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from carr_library.reader import media_overlay as overlay


class Stop(InterruptedError):
    pass


class Gate:
    stopped = False

    def __call__(self):
        if self.stopped:
            raise Stop('cancelled')


def archive_for(kind, *, body=None):
    tag = 'section' if kind == 'epub' else 'div'
    if body is None:
        body = '<p id="line">за́мок <em>English</em> 42</p>'
    content = (f'<html xmlns="{overlay.XHTML}"><body><{tag} id="ch">'
               f'<h2>Розділ</h2>{body}</{tag}></body></html>').encode()
    if kind == 'daisy':
        content = overlay.HTML_DTD + b'\n' + content
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr('EPUB/content.xhtml' if kind == 'epub' else 'content.html', content)
        archive.writestr('EPUB/package.opf',
            f'<package xmlns="{overlay.OPF}"><metadata><title xmlns="{overlay.DC}">'
            'Книга</title></metadata></package>')
    return ZipFile(stream)


def proof(text='за́мок English 42', identity='line'):
    return {'title': 'Книга', 'intervals': [{'chapter': 'ch', 'id': identity,
            'text_sha256': sha256(text.encode()).hexdigest(), 'start': 0.0}]}


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
def test_exact_mixed_text(kind):
    with archive_for(kind) as archive:
        title, chapters, intervals = overlay._navigation(archive, proof(), kind, Gate())
    assert title == 'Книга'
    assert chapters == ({'id': 'ch', 'title': 'Розділ', 'first_interval': 0},)
    assert intervals[0]['text'] == 'за́мок English 42'


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
def test_missing_measured_identity(kind):
    with archive_for(kind) as archive, pytest.raises(ValueError, match='missing'):
        overlay._navigation(archive, proof(identity='absent'), kind, Gate())


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
def test_duplicate_measured_identity(kind):
    body = '<p id="line">wrong</p><p id="line">за́мок English 42</p>'
    with archive_for(kind, body=body) as archive, pytest.raises(ValueError, match='Duplicate'):
        overlay._navigation(archive, proof(), kind, Gate())


def test_cancel_before_metadata():
    class NoIO:
        def getinfo(self, name):
            pytest.fail('metadata read after cancellation')
    gate = Gate()
    gate.stopped = True
    with pytest.raises(Stop):
        overlay._document(NoIO(), 'content', gate)


def test_cancel_after_metadata():
    gate = Gate()
    with archive_for('epub') as archive:
        class StopOnMetadata:
            def getinfo(self, name):
                value = archive.getinfo(name)
                gate.stopped = True
                return value

            def open(self, name):
                pytest.fail('member opened after cancellation')
        with pytest.raises(Stop):
            overlay._document(StopOnMetadata(), 'EPUB/content.xhtml', gate)


@pytest.mark.parametrize('boundary', ['open', 'eof'])
def test_cancel_at_member_boundary(boundary):
    gate = Gate()
    with archive_for('epub') as archive:
        class Reader:
            def __enter__(self):
                self.stream = archive.open('EPUB/content.xhtml')
                if boundary == 'open':
                    gate.stopped = True
                return self

            def __exit__(self, *exc):
                self.stream.close()

            def read(self, size):
                if gate.stopped:
                    pytest.fail('read after cancellation')
                data = self.stream.read(size)
                if not data and boundary == 'eof':
                    gate.stopped = True
                return data

        class Wrapper:
            getinfo = archive.getinfo
            def open(self, name):
                return Reader()

        with pytest.raises(Stop):
            overlay._document(Wrapper(), 'EPUB/content.xhtml', gate)


def test_cancel_during_parse(monkeypatch):
    gate = Gate()
    parse = overlay.SafeET.fromstring
    def stop_after_parse(*args, **kwargs):
        result = parse(*args, **kwargs)
        gate.stopped = True
        return result
    monkeypatch.setattr(overlay.SafeET, 'fromstring', stop_after_parse)
    with archive_for('epub') as archive, pytest.raises(Stop):
        overlay._document(archive, 'EPUB/content.xhtml', gate)


def test_cancel_during_package_title(monkeypatch):
    gate = Gate()
    original = overlay._document
    def stop_after_package(*args, **kwargs):
        result = original(*args, **kwargs)
        if args[1] == 'EPUB/package.opf':
            gate.stopped = True
        return result
    monkeypatch.setattr(overlay, '_document', stop_after_package)
    with archive_for('epub') as archive, pytest.raises(Stop):
        overlay._navigation(archive, proof(), 'epub', gate)


def test_wrong_digest_is_refused():
    with archive_for('epub') as archive, pytest.raises(ValueError, match='differs'):
        overlay._navigation(archive, proof('wrong'), 'epub', Gate())

"""Native FFmetadata chapter boundaries, display titles and selective revision."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest
from carr_library.audio import ffmpeg as audio, production
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import ProductionPlan, Scene, Pause


# Expected titles are explicit, not computed with the serializer under test.
TITLES = [
    ('normal', 'Normal chapter', 'Normal chapter'),
    ('uk', 'Ки́їв — розділ', 'Ки́їв — розділ'),
    ('symbols', 'a=б;#c', 'a=б;#c'),
    ('interior-slash', r'Path\chapter', r'Path\chapter'),
    ('slash', 'Path\\', 'Path\\ '),
    ('two-slashes', 'Path\\\\', 'Path\\\\ '),
    ('three-slashes', 'Path\\\\\\', 'Path\\\\\\ '),
    ('only-slash', '\\', '\\ '),
    ('slash-with-space', 'Path\\ ', 'Path\\ '),
    ('slash-tab', 'Path\\\t', 'Path\\\t'),
    ('cr', 'First\rSecond', 'First\nSecond'),
    ('crlf', 'First\r\nSecond', 'First\nSecond'),
    ('lf', 'First\nSecond', 'First\nSecond'),
    ('slash-cr', 'First\\\rSecond', 'First\\\nSecond'),
    ('terminal-cr', 'First\\\r', 'First\\\n'),
    ('fake-header', 'Name\n[CHAPTER]\nSTART=99\nEND=100', 'Name\n[CHAPTER]\nSTART=99\nEND=100'),
    ('terminal-newline', 'Name\n', 'Name\n'),
    ('mixed', '  名;#=\rTitle\\', '  名;#=\nTitle\\ '),
    ('leading', '  Chapter  ', '  Chapter  '),
    ('long', 'ї' * 499 + '\\', 'ї' * 499 + '\\ '),
]


def plan_for(title, position, rate):
    names = ['First', 'Middle', 'Last']
    if position != 0:
        names[position - 1] = title
    # Real validated models, not a stand-in for plan or scene title validation.
    plan = production.parse_script('# First\nNarrator: First.\n# Middle\nNarrator: Middle.\n# Last\nNarrator: Last.', title='Project')
    return replace(plan, title=title if position == 0 else plan.title,
                   scenes=tuple(replace(s, title=n) for s, n in zip(plan.scenes, names)),
                   sample_rate=rate)


def chapter_rows(plan):
    # Use distinct exact integer frame boundaries, including non-ms alignment.
    rate = plan.sample_rate
    edges = [0, rate + 13, 2 * rate + 29, 3 * rate + 47]
    return [{'title': s.title, 'start_frame': a, 'end_frame': b}
            for s, a, b in zip(plan.scenes, edges, edges[1:])]


@pytest.fixture(scope='module')
def ffprobe():
    binary = shutil.which('ffprobe')
    if not binary:
        pytest.skip('Local ffprobe is unavailable')
    return binary


def inspect(ffprobe, path, *, demuxer=None):
    args = [ffprobe, '-v', 'error']
    if demuxer:
        args += ['-f', demuxer]
    return json.loads(subprocess.check_output([*args, '-show_chapters', '-show_format', '-of', 'json', str(path)], timeout=15))


@pytest.mark.parametrize('rate', [8000, 22050, 48000])
@pytest.mark.parametrize('position', [0, 1, 2, 3], ids=['project', 'first', 'middle', 'last'])
@pytest.mark.parametrize('case', TITLES, ids=[t[0] for t in TITLES])
def test_native_metadata_roundtrip(tmp_path, ffprobe, case, position, rate):
    _, title, expected = case
    plan = plan_for(title, position, rate)
    rows = chapter_rows(plan)
    before = plan.to_dict()
    path = tmp_path / 'chapters.ffmeta'
    payload = production._chapter_metadata_document(plan.title, rows, rate)
    assert '\x00' not in payload  # do not exploit C-string termination
    path.write_text(payload, encoding='utf-8', newline='\n')
    result = inspect(ffprobe, path, demuxer='ffmetadata')
    assert len(result['chapters']) == 3
    assert result['format']['tags']['title'] == (expected if position == 0 else plan.title)
    for i, (actual, row) in enumerate(zip(result['chapters'], rows), 1):
        assert actual['time_base'] == f'1/{rate}'
        assert (actual['start'], actual['end']) == (row['start_frame'], row['end_frame'])
        assert actual['tags']['title'] == (expected if position == i else row['title'])
    assert plan.to_dict() == before
    assert ProductionPlan.from_dict(before).to_dict() == before


@pytest.mark.parametrize('case', TITLES, ids=[t[0] for t in TITLES])
@pytest.mark.parametrize('position', [0, 2], ids=['project', 'middle'])
def test_selective_completed_revision(case, position):
    _, title, expected = case
    plan = plan_for(title, position, 22050)
    before = plan.to_dict()
    revision = production._chapter_metadata_revision(plan)
    assert revision == (1 if expected != title.replace('\r', '') else None)
    assert plan.to_dict() == before


@pytest.mark.parametrize('stop_at', [1, 2, 13, 25, 26])
@pytest.mark.parametrize('operation', ['revision', 'document'])
def test_long_chapter_metadata_cancel(stop_at, operation):
    # 24 real typed scenes: start, mid-scan, final scene and before return.
    plan = plan_for('Project', 0, 22050)
    plan = replace(plan, scenes=tuple(Scene(f'scene-{i}', f'Chapter {i}', (Pause(f'pause-{i}', 1),)) for i in range(24)))
    rows = [{'title': s.title, 'start_frame': i * 22050, 'end_frame': (i + 1) * 22050} for i, s in enumerate(plan.scenes)]
    calls = 0
    def stop():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(RenderCancelled):
        if operation == 'revision':
            production._chapter_metadata_revision(plan, cancelled=stop)
        else:
            production._chapter_metadata_document(plan.title, rows, 22050, cancelled=stop)
    assert calls == stop_at


@pytest.mark.parametrize('rate', [22050, 48000])
@pytest.mark.parametrize('case', [TITLES[4], TITLES[10], TITLES[15], TITLES[17]], ids=['slash', 'cr', 'header', 'mixed'])
def test_real_mp3_chapters(tmp_path, ffprobe, rate, case):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    _, title, expected = case
    plan = plan_for(title, 0, rate)
    plan = replace(plan, scenes=tuple(replace(s, title=title if i == 1 else s.title) for i, s in enumerate(plan.scenes)))
    rows = chapter_rows(plan)
    source = tmp_path / 'master.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01' * rows[-1]['end_frame'])
    original = sha256(source.read_bytes()).hexdigest()
    metadata = tmp_path / 'chapters.ffmeta'
    metadata.write_text(production._chapter_metadata_document(plan.title, rows, rate), encoding='utf-8', newline='\n')
    output = tmp_path / 'master.mp3'
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-f', 'wav', '-i', str(source), '-f', 'ffmetadata', '-i', str(metadata), '-map_metadata', '1', '-map_chapters', '1', '-map', '0:a:0', '-c:a', 'libmp3lame', '-b:a', '192k', '-f', 'mp3', '-n', str(output)], check=True, timeout=30)
    data = inspect(ffprobe, output, demuxer='mp3')
    assert data['format']['tags']['title'] == expected
    assert len(data['chapters']) == 3
    for i, (actual, row) in enumerate(zip(data['chapters'], rows)):
        assert abs(float(actual['start_time']) - row['start_frame'] / rate) <= .001
        assert abs(float(actual['end_time']) - row['end_frame'] / rate) <= .001
        assert actual['tags']['title'] == (expected if i == 1 else row['title'])
    assert sha256(source.read_bytes()).hexdigest() == original


@pytest.mark.parametrize('rate', [22050, 48000])
def test_product_transcode_24_chapters(tmp_path, ffprobe, rate):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    plan = plan_for('Project\\', 0, rate)
    cases = (TITLES * 2)[:24]
    plan = replace(plan, scenes=tuple(Scene(f'scene-{i}', case[1], (Pause(f'pause-{i}', 1),))
                                      for i, case in enumerate(cases)))
    rows = [{'title': s.title, 'start_frame': i * rate + i, 'end_frame': (i + 1) * (rate + 1)}
            for i, s in enumerate(plan.scenes)]
    original_plan = plan.to_dict()
    plan_path = tmp_path / 'project.json'
    production.save_plan(plan, plan_path)
    assert production.load_plan(plan_path).to_dict() == original_plan
    source = tmp_path / 'master.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01' * rows[-1]['end_frame'])
    original = sha256(source.read_bytes()).hexdigest()
    metadata = tmp_path / 'chapters.ffmeta'
    metadata.write_text(production._chapter_metadata_document(plan.title, rows, rate), encoding='utf-8', newline='\n')
    meta_before = sha256(metadata.read_bytes()).hexdigest()
    output = tmp_path / 'master.mp3'
    audio.transcode(source, output, ffmpeg=Path(binary).absolute(), format='mp3', metadata=metadata)
    data = inspect(ffprobe, output, demuxer='mp3')
    assert data['format']['tags']['title'] == 'Project\\ '
    assert len(data['chapters']) == 24
    for actual, row, case in zip(data['chapters'], rows, cases):
        assert abs(float(actual['start_time']) - row['start_frame'] / rate) <= .001
        assert abs(float(actual['end_time']) - row['end_frame'] / rate) <= .001
        assert actual['tags']['title'] == case[2]
    assert sha256(source.read_bytes()).hexdigest() == original
    assert sha256(metadata.read_bytes()).hexdigest() == meta_before
    assert production.load_plan(plan_path).to_dict() == original_plan
    assert audio.wav_info(source).frames == rows[-1]['end_frame']
    raw = subprocess.check_output([binary, '-v', 'error', '-nostdin', '-f', 'mp3', '-i', str(output),
                                   '-map', '0:a:0', '-f', 's16le', '-acodec', 'pcm_s16le', '-'], timeout=30)
    decoded_frames = len(raw) // 2
    # This is a listening copy, not the authoritative PCM timeline. The tested
    # same-rate Linux FFmpeg decoder adds at most 46 frames (cf. RES-04 #453).
    assert 0 <= decoded_frames - rows[-1]['end_frame'] <= 46
    print(f'24 chapters, rate={rate}, PCM={rows[-1]["end_frame"]}, MP3={decoded_frames}')


def id3v23_chapter_table(path):
    """Independent, strict test reader of the actual top-level ID3 frames."""
    with path.open('rb') as stream:
        header = stream.read(10)
        assert header[:5] == b'ID3\x03\x00'
        assert header[5] == 0  # generated tags have no extended header/unsync
        assert all(byte < 128 for byte in header[6:10])
        extent = 0
        for byte in header[6:10]:
            extent = (extent << 7) | byte
        assert extent <= 16 * 1024 ** 2
        payload = stream.read(extent)
    assert len(payload) == extent
    cursor, chapters, toc = 0, [], None
    while cursor < len(payload) and payload[cursor:cursor + 4] != b'\0' * 4:
        assert cursor + 10 <= len(payload)
        tag = payload[cursor:cursor + 4]
        size = int.from_bytes(payload[cursor + 4:cursor + 8], 'big')
        end = cursor + 10 + size
        assert 0 < size and end <= len(payload)
        frame = payload[cursor + 10:end]
        if tag == b'CTOC':
            assert toc is None
            element, rest = frame.split(b'\0', 1)
            assert element and rest[0] == 3  # top-level and ordered
            count = rest[1]
            children = rest[2:].split(b'\0')
            assert children[-1] == b''
            toc = children[:-1]
            assert count == len(toc)
        elif tag == b'CHAP':
            element, rest = frame.split(b'\0', 1)
            assert element and len(rest) >= 16
            chapters.append((element, int.from_bytes(rest[:4], 'big'), int.from_bytes(rest[4:8], 'big')))
        cursor = end
    assert toc is not None
    assert toc == [c[0] for c in chapters]
    assert len(set(toc)) == len(toc)
    return chapters


# A bounded but meaningful matrix: title byte thresholds, multilingual titles,
# supported project rates, and TOC counts on either side of the v2.4 size bug.
LONG_TITLES = [
    ('short', 'Short chapter'), ('ascii95', 'a' * 95), ('ascii96', 'a' * 96),
    ('ascii200', 'a' * 200), ('ascii224', 'a' * 224), ('ascii500', 'a' * 500),
    ('uk50', 'ї' * 50), ('uk100', 'ї' * 100), ('uk500', 'ї' * 500),
    ('emoji500', '😀' * 500),
]


def pcm_and_metadata(tmp_path, count, rate, title):
    source = tmp_path / 'master.wav'
    step = rate // 10  # 100 ms exactly for the selected project rates
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01' * (count * step))
    rows = [{'title': title if i == count // 2 else f'Chapter {i}',
             'start_frame': i * step, 'end_frame': (i + 1) * step} for i in range(count)]
    metadata = tmp_path / 'chapters.ffmeta'
    metadata.write_text(production._chapter_metadata_document('Project', rows, rate), encoding='utf-8', newline='\n')
    return source, metadata, rows


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('count', [3, 32])
@pytest.mark.parametrize('case', LONG_TITLES, ids=[t[0] for t in LONG_TITLES])
def test_mp3_native_tag_geometry(tmp_path, ffprobe, rate, count, case):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    _, title = case
    source, metadata, rows = pcm_and_metadata(tmp_path, count, rate, title)
    hashes = [sha256(p.read_bytes()).hexdigest() for p in (source, metadata)]
    output = tmp_path / 'master.mp3'
    audio.transcode(source, output, ffmpeg=Path(binary).absolute(), format='mp3', metadata=metadata)
    actual = inspect(ffprobe, output, demuxer='mp3')['chapters']
    table = id3v23_chapter_table(output)
    assert len(actual) == len(table) == count
    for i, (row, decoded, tag) in enumerate(zip(rows, actual, table)):
        assert (tag[1], tag[2]) == (i * 100, (i + 1) * 100)
        assert decoded['tags']['title'] == row['title']
        assert abs(float(decoded['start_time']) - row['start_frame'] / rate) <= .001
        assert abs(float(decoded['end_time']) - row['end_frame'] / rate) <= .001
    assert hashes == [sha256(p.read_bytes()).hexdigest() for p in (source, metadata)]
    assert audio.wav_info(source).frames == rows[-1]['end_frame']


@pytest.mark.parametrize('count', [1, 26, 27, 100, 254, 255])
def test_flat_mp3_table_boundary(tmp_path, ffprobe, count):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    source, metadata, rows = pcm_and_metadata(tmp_path, count, 8000, 'ї' * 500)
    output = tmp_path / 'master.mp3'
    audio.transcode(source, output, ffmpeg=Path(binary).absolute(), format='mp3', metadata=metadata)
    actual = inspect(ffprobe, output, demuxer='mp3')['chapters']
    assert len(id3v23_chapter_table(output)) == len(actual) == count
    assert [item['tags']['title'] for item in actual] == [row['title'] for row in rows]


@pytest.mark.parametrize('count', [256, 257, 512])
def test_m4b_alternative_for_larger_books(tmp_path, ffprobe, count):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    source, metadata, rows = pcm_and_metadata(tmp_path, count, 8000, 'Ки́їв')
    output = tmp_path / 'master.m4b'
    audio.transcode(source, output, ffmpeg=Path(binary).absolute(), format='m4b', metadata=metadata)
    actual = inspect(ffprobe, output)['chapters']
    assert len(actual) == count
    assert [item['tags']['title'] for item in actual] == [row['title'] for row in rows]
    assert audio.wav_info(source).frames == rows[-1]['end_frame']


@pytest.mark.parametrize('format', ['mp3', 'wav', 'flac', 'm4b'])
@pytest.mark.parametrize('count', [1, 255, 256, 512])
def test_render_admission_retains_editable_large_plan(tmp_path, format, count):
    plan = plan_for('Project', 0, 22050)
    plan = replace(plan, output_format=format, scenes=tuple(Scene(f'scene-{i}', f'Chapter {i}', (Pause(f'pause-{i}', 1),)) for i in range(count)))
    original = plan.to_dict()
    plan_path = tmp_path / 'project.json'
    production.save_plan(plan, plan_path)
    plan = production.load_plan(plan_path)
    class Admitted(Exception):
        pass
    def guard():
        raise Admitted
    root = tmp_path / 'render'
    if format == 'mp3' and count > 255:
        with pytest.raises(ValueError, match='at most 255 chapters'):
            production.render_project(plan, root, engine=None, ffmpeg=None, source_guard=guard)
    else:
        with pytest.raises(Admitted):
            production.render_project(plan, root, engine=None, ffmpeg=None, source_guard=guard)
    assert not root.exists()
    assert production.load_plan(plan_path).to_dict() == original


@pytest.mark.parametrize('format', ['mp3', 'wav', 'flac', 'm4a', 'm4b', 'aac', 'aiff', 'opus', 'ogg', 'wma'])
@pytest.mark.parametrize('title', ['Title', 'Title\\', 'Title\rNext'])
def test_encoded_recipe_revision(format, title):
    plan = replace(plan_for(title, 0, 22050), output_format=format)
    result = production._chapter_metadata_revision(plan)
    assert result == (2 if format == 'mp3' else 1 if title != 'Title' else None)


# Reuse the actual two-chapter local FFmpeg fixture from publication acceptance.
from tests.audio.test_publication import rendered, _export as export_test_book


def test_epub_v2_exact_chapter_navigation_and_smil_graph(rendered, tmp_path, monkeypatch):
    """Actual exported archive; corrupt only XML hierarchy, not PCM or receipts."""
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import publishing

    _, _, tone, service, result = rendered
    original = tmp_path / 'exact-structure.epub'
    export_test_book(service, result, original)
    accepted = publishing.inspect_epub(original)
    assert accepted['schema'] == 'resonance-epub/2'
    assert len(tone.calls) == 2
    ns = '{' + publishing.XHTML + '}'
    smil = '{' + publishing.SMIL + '}'
    textref = '{' + publishing.OPS + '}textref'
    old_hash = sha256(original.read_bytes()).hexdigest()
    cases = (
        ('EPUB/nav.xhtml', 'missing-chapter'),
        ('EPUB/nav.xhtml', 'reversed-chapters'),
        ('EPUB/nav.xhtml', 'missing-toc'),
        ('EPUB/overlay.smil', 'nested-sequence'),
        ('EPUB/overlay.smil', 'wrong-textref'),
        ('EPUB/overlay.smil', 'wrong-par-id'),
        ('EPUB/content.xhtml', 'moved-interval'),
    )
    for member_name, fault in cases:
        target = tmp_path / (fault + '.epub')
        with ZipFile(original) as source, ZipFile(target, 'x') as output:
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename == member_name:
                    root = ET.fromstring(raw)
                    if fault in ('missing-chapter', 'reversed-chapters', 'missing-toc'):
                        body = root.find(ns + 'body')
                        nav = body.find(ns + 'nav')
                        listing = nav.find(ns + 'ol')
                        assert len(listing) >= 3
                        if fault == 'missing-chapter':
                            listing.remove(listing[0])
                        elif fault == 'reversed-chapters':
                            first = listing[0]
                            listing.remove(first)
                            listing.insert(1, first)
                        else:
                            body.remove(nav)
                    elif fault in ('nested-sequence', 'wrong-textref', 'wrong-par-id'):
                        body = root.find(smil + 'body')
                        assert len(body) >= 2
                        if fault == 'nested-sequence':
                            second = body[1]
                            body.remove(second)
                            body[0].append(second)
                        elif fault == 'wrong-textref':
                            body[0].set(textref, body[1].get(textref))
                        else:
                            body[0][0].set('id', 'wrong-interval')
                    else:
                        body = root.find(ns + 'body')
                        first, second = body.findall(ns + 'section')[:2]
                        paragraph = next(p for p in first.findall(ns + 'p')
                                         if any(span.get('id') for span in p.iter(ns + 'span')))
                        first.remove(paragraph)
                        second.insert(1, paragraph)
                    raw = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                output.writestr(info, raw)
        mutated_hash = sha256(target.read_bytes()).hexdigest()
        # The previous verifier is exactly the current path with the new
        # v2 structural check removed. Prove the old false acceptance on disk.
        with monkeypatch.context() as legacy:
            legacy.setattr(publishing, '_epub_v2_structure', lambda *args: None)
            legacy.setattr(publishing, '_epub_v2_package', lambda *args: None)
            assert publishing.inspect_epub(target) == accepted
        with pytest.raises(ValueError, match='EPUB (navigation|overlay|chapter) structure'):
            publishing.inspect_epub(target)
        assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == old_hash
    assert publishing.inspect_epub(original) == accepted
    assert len(tone.calls) == 2


@pytest.mark.parametrize('count', [1, 64, 4096])
def test_daisy_chapter_targets_single_pass(count):
    from carr_library.audio.daisy import _chapter_targets

    class Counted(list):
        visits = 0

        def __iter__(self):
            for row in super().__iter__():
                self.visits += 1
                yield row

    chapters = [{'id': f'chapter-{i}', 'title': f'Розділ {i}'} for i in range(count)]
    rows = Counted({'chapter': ch['id'], 'id': f'line-{i}-{j}'}
                   for i, ch in enumerate(chapters) for j in range(2))
    checks = []
    actual = _chapter_targets({'title': 'Книга', 'chapters': chapters}, rows,
                              lambda: checks.append(True))
    assert actual == [('title', 'Книга', 'heading')] + [
        (ch['id'], ch['title'], f'par-line-{i}-0') for i, ch in enumerate(chapters)]
    assert rows.visits == 2 * count
    assert len(checks) == 3 * count


@pytest.mark.parametrize('stop_at', [1, 100, 8193, 9000])
def test_daisy_chapter_target_cancellation(stop_at):
    from carr_library.audio.daisy import _chapter_targets, AudioCancelled

    chapters = [{'id': f'chapter-{i}', 'title': str(i)} for i in range(4096)]
    rows = [{'chapter': ch['id'], 'id': f'line-{i}-{j}'}
            for i, ch in enumerate(chapters) for j in range(2)]
    checks = 0

    def check():
        nonlocal checks
        checks += 1
        if checks == stop_at:
            raise AudioCancelled('cancelled')

    with pytest.raises(AudioCancelled):
        _chapter_targets({'title': 'Book', 'chapters': chapters}, rows, check)
    assert checks == stop_at


@pytest.mark.parametrize('rows,chapters,message', [
    ([{'id': 'line-1'}], [{'id': 'chapter-1', 'title': 'One'}], 'interval chapter'),
    ([{'id': 'line-1', 'chapter': []}], [{'id': 'chapter-1', 'title': 'One'}], 'interval chapter'),
    ([{'id': 'line-1', 'chapter': 'chapter-1'}], [{'id': 'chapter-2', 'title': 'Two'}], 'no measured audio target'),
    ([{'id': 'line-1', 'chapter': 'chapter-1'}], [None], 'chapter provenance'),
])
def test_daisy_chapter_target_invalid_provenance(rows, chapters, message):
    from carr_library.audio.daisy import _chapter_targets
    with pytest.raises(ValueError, match=message):
        _chapter_targets({'title': 'Book', 'chapters': chapters}, rows, lambda: None)


def test_daisy_real_archive_cancel_during_chapter_target_index(rendered, tmp_path, monkeypatch):
    from carr_library.audio import daisy
    _, _, tone, service, result = rendered
    output = tmp_path / 'daisy-chapter-index.zip'
    export_test_book(service, result, output, kind='daisy')
    accepted = daisy.inspect_daisy(output)
    original_hash = sha256(output.read_bytes()).hexdigest()
    original_index = daisy._chapter_targets
    stop = False
    checks = 0

    def injected(provenance, intervals, check):
        def stop_inside_index():
            nonlocal stop, checks
            checks += 1
            if checks == 2:
                stop = True
            check()
        return original_index(provenance, intervals, stop_inside_index)

    with monkeypatch.context() as patch:
        patch.setattr(daisy, '_chapter_targets', injected)
        with pytest.raises(daisy.AudioCancelled):
            daisy.inspect_daisy(output, cancelled=lambda: stop)
    assert checks == 2
    assert sha256(output.read_bytes()).hexdigest() == original_hash
    assert daisy.inspect_daisy(output) == accepted
    assert len(tone.calls) == 2


@pytest.mark.parametrize('fault', [
    'moved-interval', 'reversed-chapters', 'reversed-paragraphs', 'wrong-heading',
    'missing-heading', 'nested-chapter', 'wrong-role', 'wrong-paragraph-class', 'extra-paragraph',
    'body-text', 'title-tail', 'notice-tail', 'chapter-text', 'chapter-tail',
    'heading-tail', 'paragraph-text', 'paragraph-tail', 'role-tail', 'interval-tail',
])
def test_daisy_v2_exact_chapter_content_graph(rendered, tmp_path, monkeypatch, fault):
    """Alter only content hierarchy or labels, leaving the measured audio intact."""
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import daisy

    _, _, tone, service, result = rendered
    original = tmp_path / 'exact-daisy.zip'
    export_test_book(service, result, original, kind='daisy')
    accepted = daisy.inspect_daisy(original)
    assert accepted['schema'] == 'resonance-daisy-2.02/2'
    original_hash = sha256(original.read_bytes()).hexdigest()
    ns = '{' + daisy.XHTML + '}'
    target = tmp_path / (fault + '.zip')
    with ZipFile(original) as source, ZipFile(target, 'x') as output:
        for info in source.infolist():
            raw = source.read(info.filename)
            if info.filename == 'content.html':
                root = ET.fromstring(raw.replace(daisy.HTML_DTD, b'', 1))
                body = root.find(ns + 'body')
                first, second = body.findall(ns + 'div')
                if fault == 'moved-interval':
                    paragraph = first[1]
                    first.remove(paragraph)
                    second.append(paragraph)
                elif fault == 'reversed-chapters':
                    body.remove(first)
                    body.append(first)
                elif fault == 'reversed-paragraphs':
                    paragraph = first[1]
                    first.remove(paragraph)
                    first.append(paragraph)
                elif fault == 'wrong-heading':
                    first[0].text = 'Unrelated chapter title'
                elif fault == 'missing-heading':
                    first.remove(first[0])
                elif fault == 'nested-chapter':
                    body.remove(second)
                    first.append(second)
                elif fault == 'wrong-role':
                    first[1][0].text = 'Wrong speaker: '
                elif fault == 'wrong-paragraph-class':
                    first[1].set('class', 'audio-interval')
                elif fault == 'extra-paragraph':
                    ET.SubElement(first, ns + 'p').text = 'Unexpected text'
                else:
                    spoken = first[1]
                    node, field = {
                        'body-text': (body, 'text'), 'title-tail': (body[0], 'tail'),
                        'notice-tail': (body[1], 'tail'), 'chapter-text': (first, 'text'),
                        'chapter-tail': (first, 'tail'), 'heading-tail': (first[0], 'tail'),
                        'paragraph-text': (spoken, 'text'), 'paragraph-tail': (spoken, 'tail'),
                        'role-tail': (spoken[0], 'tail'), 'interval-tail': (spoken[-1], 'tail'),
                    }[fault]
                    setattr(node, field, ' Незв’язаний текст')
                raw = daisy._serialize(root, daisy.HTML_DTD)
            output.writestr(info, raw)
    mutated_hash = sha256(target.read_bytes()).hexdigest()
    # With only the new structure guard bypassed, the prior verifier
    # accepts these real archives: per-ID hashes alone are insufficient.
    with monkeypatch.context() as legacy:
        legacy.setattr(daisy, '_daisy_v2_structure', lambda *args: None)
        assert daisy.inspect_daisy(target) == accepted
    with pytest.raises(ValueError, match='DAISY chapter structure'):
        daisy.inspect_daisy(target)
    assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == original_hash
    assert daisy.inspect_daisy(original) == accepted
    assert len(tone.calls) == 2


def test_daisy_v2_content_graph_cancellation(rendered, tmp_path, monkeypatch):
    from carr_library.audio import daisy

    _, _, tone, service, result = rendered
    target = tmp_path / 'chapter-content-cancel.zip'
    export_test_book(service, result, target, kind='daisy')
    accepted = daisy.inspect_daisy(target)
    before = sha256(target.read_bytes()).hexdigest()
    original = daisy._daisy_v2_structure
    stopped = False
    visits = 0

    def injected(content, provenance, intervals, check):
        def stop_inside_content():
            nonlocal stopped, visits
            visits += 1
            if visits == len(intervals) + 2:
                stopped = True
            check()
        return original(content, provenance, intervals, stop_inside_content)

    with monkeypatch.context() as patch:
        patch.setattr(daisy, '_daisy_v2_structure', injected)
        with pytest.raises(daisy.AudioCancelled):
            daisy.inspect_daisy(target, cancelled=lambda: stopped)
    assert visits == len(accepted['intervals']) + 2
    assert sha256(target.read_bytes()).hexdigest() == before
    assert daisy.inspect_daisy(target) == accepted
    assert len(tone.calls) == 2


@pytest.mark.parametrize('fault', [
    'title-nested', 'title-class', 'notice-nested', 'notice-mismatch',
    'notice-empty', 'notice-class', 'notice-provenance-missing',
    'notice-provenance-blank', 'notice-provenance-wrong-type',
])
def test_daisy_v2_header_binding(rendered, tmp_path, fault):
    """The visible disclaimer must match retained metadata, with exact leaf markup."""
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import daisy

    _, _, tone, service, result = rendered
    original = tmp_path / 'header-original.zip'
    export_test_book(service, result, original, kind='daisy')
    accepted = daisy.inspect_daisy(original)
    assert accepted['schema'] == 'resonance-daisy-2.02/2'
    original_hash = sha256(original.read_bytes()).hexdigest()
    ns = '{' + daisy.XHTML + '}'
    target = tmp_path / (fault + '.zip')
    with ZipFile(original) as source, ZipFile(target, 'x') as output:
        for info in source.infolist():
            raw = source.read(info.filename)
            if info.filename == 'content.html':
                root = ET.fromstring(raw.replace(daisy.HTML_DTD, b'', 1))
                title, notice = root.find(ns + 'body')[:2]
                assert notice.text == accepted['timing_notice']
                if fault == 'title-nested':
                    ET.SubElement(title, ns + 'span').text = title.text
                    title.text = None
                    assert ''.join(title.itertext()) == accepted['title']
                elif fault == 'title-class':
                    title.set('class', 'role')
                elif fault == 'notice-nested':
                    ET.SubElement(notice, ns + 'span').text = notice.text
                    notice.text = None
                elif fault == 'notice-mismatch':
                    notice.text = 'Unsupported word-alignment claim'
                elif fault in ('notice-empty', 'notice-provenance-missing'):
                    notice.text = None
                elif fault == 'notice-class':
                    notice.set('class', 'role')
                elif fault == 'notice-provenance-blank':
                    notice.text = ' \n'
                raw = daisy._serialize(root, daisy.HTML_DTD)
            elif info.filename == 'provenance.json' and fault.startswith('notice-provenance-'):
                value = json.loads(raw)
                if fault == 'notice-provenance-missing':
                    del value['timing_notice']
                elif fault == 'notice-provenance-blank':
                    value['timing_notice'] = ' \n'
                else:
                    value['timing_notice'] = 7
                raw = daisy.encode(value)
            output.writestr(info, raw)
    mutated_hash = sha256(target.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='DAISY chapter structure'):
        daisy.inspect_daisy(target)
    assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == original_hash
    assert daisy.inspect_daisy(original) == accepted
    assert len(tone.calls) == 2


@pytest.mark.parametrize('fault', [
    'wrong-creator', 'missing-creator', 'depth', 'multimedia', 'generator',
    'extra-meta', 'wrong-doc-title', 'wrong-xml-lang', 'duplicate-head', 'body-text',
    'heading-text', 'heading-tail', 'link-tail', 'nested-link-label',
    'wrong-heading-class', 'link-in-head', 'head-text',
])
def test_daisy_v2_ncc_exact_navigation(rendered, tmp_path, monkeypatch, fault):
    """Keep all measured audio intact while corrupting the visible navigation."""
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import daisy

    _, _, tone, service, result = rendered
    original = tmp_path / 'ncc-original.zip'
    export_test_book(service, result, original, kind='daisy')
    accepted = daisy.inspect_daisy(original)
    assert accepted['schema'] == 'resonance-daisy-2.02/2'
    original_hash = sha256(original.read_bytes()).hexdigest()
    ns = '{' + daisy.XHTML + '}'
    target = tmp_path / (fault + '.zip')
    with ZipFile(original) as source, ZipFile(target, 'x') as output:
        for info in source.infolist():
            raw = source.read(info.filename)
            if info.filename == 'ncc.html':
                root = ET.fromstring(raw.replace(daisy.HTML_DTD, b'', 1))
                head, body = root
                def meta(name):
                    return head.find(ns + 'meta[@name="' + name + '"]')
                if fault == 'wrong-creator':
                    meta('dc:creator').set('content', 'Wrong author')
                elif fault == 'missing-creator':
                    head.remove(meta('dc:creator'))
                elif fault in ('depth', 'multimedia', 'generator'):
                    name = {'depth': 'ncc:depth', 'multimedia': 'ncc:multimediaType',
                            'generator': 'ncc:generator'}[fault]
                    meta(name).set('content', 'wrong')
                elif fault == 'extra-meta':
                    ET.SubElement(head, ns + 'meta', name='ncc:unexpected', content='false')
                elif fault == 'wrong-doc-title':
                    head[0].text = 'Wrong title'
                elif fault == 'wrong-xml-lang':
                    root.set('{http://www.w3.org/XML/1998/namespace}lang', 'en')
                elif fault == 'duplicate-head':
                    ET.SubElement(root, ns + 'head')
                elif fault == 'body-text':
                    body.text = 'Extra'
                elif fault == 'heading-text':
                    body[0].text = 'Extra'
                elif fault == 'heading-tail':
                    body[0].tail = 'Extra'
                elif fault == 'link-tail':
                    body[0][0].tail = 'Extra'
                elif fault == 'nested-link-label':
                    link = body[0][0]
                    ET.SubElement(link, ns + 'span').text = link.text
                    link.text = None
                elif fault == 'wrong-heading-class':
                    body[1].set('class', 'title')
                elif fault == 'link-in-head':
                    ET.SubElement(head, ns + 'link', href='master.mp3', rel='related', type='audio/mpeg')
                else:
                    head.text = 'Extra'
                raw = daisy._serialize(root, daisy.HTML_DTD)
            output.writestr(info, raw)
    mutated_hash = sha256(target.read_bytes()).hexdigest()
    # The exact prior checks are still present; bypass only the new guard.
    with monkeypatch.context() as legacy:
        legacy.setattr(daisy, '_daisy_v2_ncc', lambda *args: None)
        assert daisy.inspect_daisy(target) == accepted
    with pytest.raises(ValueError, match='DAISY v2 navigation'):
        daisy.inspect_daisy(target)
    assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == original_hash
    assert daisy.inspect_daisy(original) == accepted
    assert len(tone.calls) == 2


def test_daisy_v2_ncc_empty_creator(rendered, tmp_path):
    from carr_library.audio import daisy
    _, _, tone, service, result = rendered
    target = tmp_path / 'ncc-no-creator.zip'
    export_test_book(service, result, target, kind='daisy', creator='')
    assert daisy.inspect_daisy(target)['creator'] == ''
    assert len(tone.calls) == 2


def test_epub_v2_readable_content_binding(rendered, tmp_path, monkeypatch):
    """Mutate actual EPUB XML without changing measured speech or audio hashes."""
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import publishing

    _, _, tone, service, result = rendered
    original = tmp_path / 'readable-binding.epub'
    export_test_book(service, result, original)
    accepted = publishing.inspect_epub(original)
    assert accepted['schema'] == 'resonance-epub/2'
    ns = '{' + publishing.XHTML + '}'
    old_hash = sha256(original.read_bytes()).hexdigest()
    cases = (
        ('EPUB/content.xhtml', 'body-text'),
        ('EPUB/content.xhtml', 'extra-paragraph'),
        ('EPUB/content.xhtml', 'section-tail'),
        ('EPUB/content.xhtml', 'heading-tail'),
        ('EPUB/content.xhtml', 'notice'),
        ('EPUB/content.xhtml', 'speaker'),
        ('EPUB/content.xhtml', 'role-tail'),
        ('EPUB/content.xhtml', 'paragraph-text'),
        ('EPUB/content.xhtml', 'speech-tail'),
        ('EPUB/content.xhtml', 'nested-speech'),
        ('EPUB/content.xhtml', 'paragraph-class'),
        ('EPUB/nav.xhtml', 'chapter-label'),
        ('EPUB/nav.xhtml', 'source-label'),
        ('EPUB/nav.xhtml', 'nav-text'),
        ('EPUB/nav.xhtml', 'nav-heading'),
        ('EPUB/nav.xhtml', 'nav-link-tail'),
    )
    for member_name, fault in cases:
        target = tmp_path / (fault + '.epub')
        with ZipFile(original) as source, ZipFile(target, 'x') as output:
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename == member_name:
                    root = ET.fromstring(raw)
                    body = root.find(ns + 'body')
                    if member_name == 'EPUB/content.xhtml':
                        section = body.find(ns + 'section')
                        para = next(p for p in section.findall(ns + 'p')
                                    if p.get('class') == 'spoken')
                        label, speech = para
                        if fault == 'body-text':
                            body.text = 'Unmeasured preface'
                        elif fault == 'extra-paragraph':
                            ET.SubElement(section, ns + 'p').text = 'Unmeasured passage'
                        elif fault == 'section-tail':
                            section.tail = 'Unmeasured chapter tail'
                        elif fault == 'heading-tail':
                            section[0].tail = 'Unmeasured heading tail'
                        elif fault == 'notice':
                            body[1].text = 'False synchronization claim'
                        elif fault == 'speaker':
                            label.text = 'Different speaker:'
                        elif fault == 'role-tail':
                            label.tail = 'Unmeasured role suffix'
                        elif fault == 'paragraph-text':
                            para.text = 'Unmeasured paragraph prefix'
                        elif fault == 'speech-tail':
                            speech.tail = 'Unmeasured speech suffix'
                        elif fault == 'nested-speech':
                            ET.SubElement(speech, ns + 'span').text = speech.text
                            speech.text = None
                        else:
                            para.set('class', 'audio-interval')
                    else:
                        nav = body.find(ns + 'nav')
                        listing = nav.find(ns + 'ol')
                        if fault == 'chapter-label':
                            listing[0][0].text = 'Different chapter'
                        elif fault == 'source-label':
                            listing[-1][0].text = 'Different source'
                        elif fault == 'nav-text':
                            nav.text = 'Unmeasured navigation prefix'
                        elif fault == 'nav-heading':
                            nav[0].text = 'Different contents'
                        else:
                            listing[0][0].tail = 'Unmeasured navigation suffix'
                    raw = publishing._xml(root)
                output.writestr(info, raw)
        mutated_hash = sha256(target.read_bytes()).hexdigest()
        with monkeypatch.context() as legacy:
            legacy.setattr(publishing, '_epub_v2_content', lambda *args: None)
            legacy.setattr(publishing, '_epub_v2_package', lambda *args: None)
            assert publishing.inspect_epub(target) == accepted, fault
        with pytest.raises(ValueError, match='EPUB content binding'):
            publishing.inspect_epub(target)
        assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == old_hash
    assert publishing.inspect_epub(original) == accepted
    assert len(tone.calls) == 2


def test_epub_v2_exact_source_page_binding(rendered, tmp_path, monkeypatch):
    """A matching first pre is insufficient when the readable source page lies."""
    import xml.etree.ElementTree as ET
    from copy import deepcopy
    from zipfile import ZipFile
    from carr_library.audio import publishing

    _, _, tone, service, result = rendered
    original = tmp_path / 'exact-source.epub'
    export_test_book(service, result, original)
    accepted = publishing.inspect_epub(original)
    assert accepted['schema'] == 'resonance-epub/2'
    ns = '{' + publishing.XHTML + '}'
    old_hash = sha256(original.read_bytes()).hexdigest()
    cases = ('root-text', 'extra-body', 'head-title', 'head-meta', 'head-tail',
             'body-text', 'body-tail', 'heading', 'notice', 'proof',
             'extra-paragraph', 'pre-tail', 'pre-id', 'pre-class',
             'nested-pre', 'duplicate-pre', 'formatting')
    for fault in cases:
        target = tmp_path / (fault + '.epub')
        with ZipFile(original) as source, ZipFile(target, 'x') as output:
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename == 'EPUB/source.xhtml':
                    root = ET.fromstring(raw)
                    head, body = root
                    if fault == 'root-text':
                        root.text = 'Foreign text'
                    elif fault == 'extra-body':
                        ET.SubElement(root, ns + 'body')
                    elif fault == 'head-title':
                        head[0].text = 'Wrong title'
                    elif fault == 'head-meta':
                        head[1].set('charset', 'latin1')
                    elif fault == 'head-tail':
                        head.tail = 'Foreign text'
                    elif fault == 'body-text':
                        body.text = 'Foreign text'
                    elif fault == 'body-tail':
                        body.tail = 'Foreign text'
                    elif fault == 'heading':
                        body[0].text = 'Wrong source title'
                    elif fault == 'notice':
                        body[1].text = 'False synchronization claim'
                    elif fault == 'proof':
                        body[2].text = 'Source job: another job'
                    elif fault == 'extra-paragraph':
                        ET.SubElement(body, ns + 'p').text = 'Foreign text'
                    elif fault == 'pre-tail':
                        body[3].tail = 'Foreign text'
                    elif fault == 'pre-id':
                        body[3].set('id', 'another')
                    elif fault == 'pre-class':
                        body[3].set('class', 'another')
                    elif fault == 'nested-pre':
                        ET.SubElement(body[3], ns + 'span').text = body[3].text
                        body[3].text = None
                    elif fault == 'duplicate-pre':
                        body.append(deepcopy(body[3]))
                    elif fault == 'formatting':
                        for node in (root, head, body):
                            node.text = '\n  '
                        for node in (*head, *body, head, body):
                            node.tail = '\n  '
                    else:
                        raise AssertionError(fault)
                    raw = publishing._xml(root)
                output.writestr(info, raw)
        mutated_hash = sha256(target.read_bytes()).hexdigest()
        with monkeypatch.context() as legacy:
            legacy.setattr(publishing, '_epub_v2_source', lambda *args: None)
            legacy.setattr(publishing, '_epub_v2_package', lambda *args: None)
            assert publishing.inspect_epub(target) == accepted, fault
        if fault == 'formatting':
            assert publishing.inspect_epub(target) == accepted
        else:
            with pytest.raises(ValueError, match='EPUB source binding'):
                publishing.inspect_epub(target)
        assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == old_hash
    assert publishing.inspect_epub(original) == accepted
    assert len(tone.calls) == 2


def test_epub_v2_exact_package_binding(rendered, tmp_path, monkeypatch):
    """Retain measured audio while corrupting package identity or reader metadata."""
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import publishing

    _, _, tone, service, result = rendered
    original = tmp_path / 'exact-package.epub'
    export_test_book(service, result, original)
    accepted = publishing.inspect_epub(original)
    assert accepted['schema'] == 'resonance-epub/2'
    ns, opf, dc = ('{' + uri + '}' for uri in (publishing.XHTML, publishing.OPF, publishing.DC))
    xml_lang = '{http://www.w3.org/XML/1998/namespace}lang'
    old_hash = sha256(original.read_bytes()).hexdigest()
    cases = (
        ('META-INF/container.xml', 'container-media'),
        ('META-INF/container.xml', 'container-version'),
        ('EPUB/package.opf', 'unique-id'),
        ('EPUB/package.opf', 'package-prefix'),
        ('EPUB/package.opf', 'metadata-title'),
        ('EPUB/package.opf', 'identifier'),
        ('EPUB/package.opf', 'source-hash'),
        ('EPUB/package.opf', 'modified'),
        ('EPUB/package.opf', 'access-mode'),
        ('EPUB/package.opf', 'active-class'),
        ('EPUB/package.opf', 'summary'),
        ('EPUB/package.opf', 'false-hazard'),
        ('EPUB/package.opf', 'extra-meta'),
        ('EPUB/package.opf', 'duplicate-creator'),
        ('EPUB/package.opf', 'manifest-extra-attr'),
        ('EPUB/package.opf', 'manifest-nested'),
        ('EPUB/package.opf', 'spine-linear'),
        ('EPUB/package.opf', 'spine-direction'),
        ('EPUB/nav.xhtml', 'doc-lang'),
        ('EPUB/source.xhtml', 'doc-xml-lang'),
        ('EPUB/content.xhtml', 'head-title'),
        ('EPUB/nav.xhtml', 'head-meta'),
        ('EPUB/content.xhtml', 'extra-head'),
        ('EPUB/package.opf', 'formatting'),
    )
    for member_name, fault in cases:
        target = tmp_path / (fault + '.epub')
        with ZipFile(original) as source, ZipFile(target, 'x') as output:
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename == member_name:
                    root = ET.fromstring(raw)
                    if fault == 'container-media':
                        root[0][0].set('media-type', 'text/html')
                    elif fault == 'container-version':
                        root.set('version', '9')
                    elif member_name == 'EPUB/package.opf':
                        metadata, manifest, spine = root
                        def meta(name):
                            return metadata.find(opf + 'meta[@property="' + name + '"]')
                        if fault == 'unique-id':
                            root.set('unique-identifier', 'unbound')
                        elif fault == 'package-prefix':
                            root.set('prefix', 'schema: https://wrong.invalid/')
                        elif fault == 'metadata-title':
                            metadata.find(dc + 'title').text = 'Wrong title'
                        elif fault == 'identifier':
                            metadata.find(dc + 'identifier').text = 'urn:uuid:bad'
                        elif fault == 'source-hash':
                            metadata.find(dc + 'source').text = 'urn:sha256:' + 'b' * 64
                        elif fault == 'modified':
                            meta('dcterms:modified').text = 'wrong'
                        elif fault == 'access-mode':
                            meta('schema:accessMode').text = 'visual'
                        elif fault == 'active-class':
                            meta('media:active-class').text = 'wrong'
                        elif fault == 'summary':
                            meta('schema:accessibilitySummary').text = 'Fully certified'
                        elif fault == 'false-hazard':
                            meta('schema:accessibilityHazard').text = 'none'
                        elif fault == 'extra-meta':
                            ET.SubElement(metadata, opf + 'meta', property='schema:accessibilityFeature').text = 'braille'
                        elif fault == 'duplicate-creator':
                            for name in ('First', 'Second'):
                                ET.SubElement(metadata, dc + 'creator').text = name
                        elif fault == 'manifest-extra-attr':
                            manifest[0].set('fallback', 'audio')
                        elif fault == 'manifest-nested':
                            ET.SubElement(manifest[0], opf + 'item')
                        elif fault == 'spine-linear':
                            spine[1].set('linear', 'yes')
                        elif fault == 'spine-direction':
                            spine.set('page-progression-direction', 'rtl')
                        elif fault == 'formatting':
                            for node in root.iter():
                                if len(node):
                                    node.text = '\n  '
                                node.tail = '\n '
                            metadata[:] = list(reversed(list(metadata)))
                            manifest[:] = list(reversed(list(manifest)))
                    elif fault == 'doc-lang':
                        root.set('lang', 'fr')
                    elif fault == 'doc-xml-lang':
                        root.set(xml_lang, 'fr')
                    elif fault == 'head-title':
                        root[0][0].text = 'Wrong title'
                    elif fault == 'head-meta':
                        root[0][1].set('charset', 'latin1')
                    elif fault == 'extra-head':
                        ET.SubElement(root, ns + 'head')
                    else:
                        raise AssertionError(fault)
                    raw = publishing._xml(root)
                output.writestr(info, raw)
        mutated_hash = sha256(target.read_bytes()).hexdigest()
        with monkeypatch.context() as legacy:
            legacy.setattr(publishing, '_epub_v2_package', lambda *args: None)
            assert publishing.inspect_epub(target) == accepted, fault
        if fault == 'formatting':
            assert publishing.inspect_epub(target) == accepted
        else:
            with pytest.raises(ValueError, match='EPUB package binding'):
                publishing.inspect_epub(target)
        assert sha256(target.read_bytes()).hexdigest() == mutated_hash
    assert sha256(original.read_bytes()).hexdigest() == old_hash
    assert publishing.inspect_epub(original) == accepted
    assert len(tone.calls) == 2


def test_epub_v2_exact_provenance_envelope(rendered, tmp_path, monkeypatch):
    """Reject ambiguous provenance without changing the measured audio or original."""
    import json
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    from carr_library.audio import publishing

    _, _, tone, service, result = rendered
    original = tmp_path / 'exact-envelope.epub'
    export_test_book(service, result, original)
    accepted = publishing.inspect_epub(original)
    assert accepted['schema'] == 'resonance-epub/2'
    old_hash = sha256(original.read_bytes()).hexdigest()
    cases = ('root-tag', 'root-attr', 'root-text', 'extra-sibling', 'duplicate',
             'node-attr', 'node-child', 'node-tail', 'float-size', 'formatting')
    for fault in cases:
        target = tmp_path / ('envelope-' + fault + '.epub')
        with ZipFile(original) as source, ZipFile(target, 'x') as output:
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename == 'META-INF/metadata.xml':
                    root = ET.fromstring(raw)
                    node = root[0]
                    if fault == 'root-tag':
                        root.tag = 'metadata'
                    elif fault == 'root-attr':
                        root.set('href', 'outside.xml')
                    elif fault == 'root-text':
                        root.text = 'unbound metadata'
                    elif fault == 'extra-sibling':
                        ET.SubElement(root, 'unbound').text = 'extra'
                    elif fault == 'duplicate':
                        ET.SubElement(root, node.tag, format='application/json').text = '{}'
                    elif fault == 'node-attr':
                        node.set('href', 'outside.xml')
                    elif fault == 'node-child':
                        ET.SubElement(node, 'unbound').text = 'extra'
                    elif fault == 'node-tail':
                        node.tail = 'unbound metadata'
                    elif fault == 'float-size':
                        data = json.loads(node.text)
                        data['audio']['identity']['size'] = float(data['audio']['identity']['size'])
                        node.text = json.dumps(data, ensure_ascii=False)
                    else:
                        ET.indent(root)
                    raw = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                output.writestr(info, raw)
        with monkeypatch.context() as legacy:
            legacy.setattr(publishing, '_epub_v2_metadata', lambda *args: None)
            assert publishing.inspect_epub(target) == accepted, fault
        if fault == 'formatting':
            assert publishing.inspect_epub(target) == accepted
        else:
            with pytest.raises(ValueError, match='EPUB (provenance envelope|audio identity)'):
                publishing.inspect_epub(target)
    assert sha256(original.read_bytes()).hexdigest() == old_hash
    assert publishing.inspect_epub(original) == accepted

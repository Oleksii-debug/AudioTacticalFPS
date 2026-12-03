from dataclasses import asdict, replace

import pytest
from carr_library.audio import production as p
from carr_library.audio.models import Delivery, digest


def spoken(script):
    sources = {}
    plan = p.parse_script(script, _line_sources=sources)
    return plan, sources


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r', '\u2028', '\u2029', '\x85'])
@pytest.mark.parametrize('kind', ['take', 'delivery'])
def test_reselect_preserves_exact_source(ending, kind):
    source = ending.join(['# Глава', '[role A voice="local:a" language=uk]',
                          '  [take "дубль один.wav"]  ',
                          '  [delivery gain=0.90 profile=dry]  ',
                          '[language uk]', 'A: Приві́т!', 'B: Hello?'])
    old, lines = spoken(source)
    line = next(n for n, (event, *_) in lines.items() if event.role == 'A')
    edit = p.replace_line_take if kind == 'take' else p.replace_line_delivery
    value = 'дубль один.wav' if kind == 'take' else Delivery(profile='dry', gain=.9)
    result = edit(source, line, value)
    assert result == source
    assert p.parse_script(result).source_sha256 == old.source_sha256


@pytest.mark.parametrize('kind, value', [('take', 'new.wav'), ('delivery', Delivery('question')), ('language', 'uk')])
def test_cannot_commit_edit_beyond_script_admission(monkeypatch, kind, value):
    source = 'A: Сло́во\nB: Other line'
    original_text = p.text
    # Keep the actual parser and validation; lower only its 16 MiB admission
    # threshold to make the boundary regression cheap and deterministic.
    def bounded(value, name, maximum=4096, **kwargs):
        if name == 'Script':
            maximum = len(source)
        return original_text(value, name, maximum, **kwargs)
    monkeypatch.setattr(p, 'text', bounded)
    assert p.parse_script(source).original_script == source
    with pytest.raises(ValueError, match='Script must be text'):
        getattr(p, 'replace_line_' + kind)(source, 1, value)


@pytest.mark.parametrize('separator', ['\x85', '\u2028', '\u2029'])
def test_take_must_be_representable_in_one_script_line(separator):
    with pytest.raises(ValueError):
        p.replace_line_take('A: Hi', 1, f'a{separator}b.wav')


@pytest.mark.parametrize('kind,value,field', [
    ('take', "дубль два.wav", 'selected_take'),
    ('delivery', Delivery('ironic', tempo=.91), 'delivery'),
    ('language', 'pl', 'language'),
    ('take', None, 'selected_take'),
    ('delivery', None, 'delivery'),
    ('language', None, 'language'),
])
def test_one_edit_and_saved_plan_roundtrip(tmp_path, kind, value, field):
    source = '\r\n'.join([
        '[role A voice=local:a language=uk pan=left]',
        '[role B voice=local:b language=en pan=right]',
        '# Перша глава', '[delivery profile=statement]', 'A: Віта́ю.',
        '[delivery profile=question]', 'B: Really?',
        '[clip reaction.wav id=reaction start=0 track=sfx]',
        '# Друга глава', '[delivery profile=exclamation]', 'A: Чудо́во!',
        '[take "дубль один.wav"]', '[delivery profile=dry]', '[language uk]',
        'A: Та́к.', '[delivery profile=ironic]', 'B: Of course.',
        '[output format=mp3 sample_rate=24000 stems=true]',
    ])
    before, sources = spoken(source)
    n, target = next((n, info[0]) for n, info in sources.items() if info[0].text == 'Та́к.')
    result = getattr(p, 'replace_line_' + kind)(source, n, value)
    after, _ = spoken(result)
    old_events = {e.id: e for s in before.scenes for e in s.events}
    new_events = {e.id: e for s in after.scenes for e in s.events}
    assert old_events.keys() == new_events.keys()
    assert new_events[target.id] == replace(target, **{field:value})
    assert {k:digest(asdict(e)) for k,e in old_events.items() if k != target.id} == {k:digest(asdict(e)) for k,e in new_events.items() if k != target.id}
    assert before.roles == after.roles
    assert [s.clips for s in before.scenes] == [s.clips for s in after.scenes]
    assert after.output_format == 'mp3' and after.sample_rate == 24000 and after.export_stems
    path = tmp_path / 'plan.json'
    p.save_plan(after, path)
    restored = p.load_plan(path)
    assert restored == after and restored.original_script == result
    assert before.original_script == source


@pytest.mark.parametrize('kind,value', [('take', 'a.wav'), ('delivery', Delivery('dry')), ('language', 'uk')])
def test_revalidation_keeps_voice_and_locale(monkeypatch, kind, value):
    real = p.parse_script
    seen = []
    def record(script, **kwargs):
        seen.append((script, kwargs.get('voice'), kwargs.get('language')))
        return real(script, **kwargs)
    monkeypatch.setattr(p, 'parse_script', record)
    source = 'A: Привіт!'
    updated = getattr(p, 'replace_line_' + kind)(source, 1, value, voice='local:test', language='pl')
    assert seen == [(source, 'local:test', 'pl'), (updated, 'local:test', 'pl')]


def test_no_take_to_clear_remains_explicit_error():
    with pytest.raises(ValueError, match='already uses voice synthesis'):
        p.replace_line_take('A: Hello', 1, None)


def test_24_chapter_project_reopen_and_independent_edits(tmp_path):
    import hashlib
    import wave
    from array import array

    assets = tmp_path / 'assets'
    assets.mkdir()
    for index in range(25):
        path = assets / f'take-{index:02}.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(array('h', [index * 100] * 240).tobytes())
    def asset_hashes():
        return {f.name: (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns)
                for f in assets.iterdir()}
    retained = asset_hashes()
    parts = ['[role A voice=local:a language=uk pan=left]',
             '[role B voice=local:b language=en pan=right]',
             '[output format=wav sample_rate=24000 stems=true]']
    for index in range(24):
        parts += [f'# Глава {index+1}', '[delivery profile=statement]',
                  f'A: Сло́во {index}.', '[delivery profile=question]', 'B: Really?',
                  '[delivery profile=exclamation]', 'A: Чудо́во!',
                  f'[take take-{index:02}.wav]', '[delivery profile=dry]',
                  f'A: Та́к {index}.', '[delivery profile=ironic]', 'B: Of course.',
                  f'[clip take-{index:02}.wav id=reaction-{index} start=0 track=sfx]']
    original = '\r\n'.join(parts)
    old, sources = spoken(original)
    assert len(old.scenes) == 24 and sum(len(s.events) for s in old.scenes) == 120
    n, target = next((n, info[0]) for n, info in sources.items() if info[0].text == 'Та́к 12.')
    take_edit = p.replace_line_take(original, n, 'take-24.wav')
    take_plan = p.parse_script(take_edit)
    assert take_plan.scenes[12].events[3] == replace(target, selected_take='take-24.wav')
    text_edit = take_edit.replace('A: Сло́во 7.', 'A: Но́ве слово 7.', 1)
    final = p.parse_script(text_edit)
    def hashes(plan):
        return {e.id: digest(asdict(e)) for scene in plan.scenes for e in scene.events}
    initial_hashes, take_hashes, final_hashes = hashes(old), hashes(take_plan), hashes(final)
    assert {k for k in initial_hashes if initial_hashes[k] != take_hashes[k]} == {target.id}
    assert {k for k in take_hashes if take_hashes[k] != final_hashes[k]} == {old.scenes[7].events[0].id}
    assert all(before.clips == after.clips for before, after in zip(old.scenes, final.scenes))
    for name, plan in [('original', old), ('take-edit', take_plan), ('text-edit', final)]:
        path = tmp_path / (name + '.json')
        p.save_plan(plan, path)
        assert p.load_plan(path) == plan
    assert p.load_plan(tmp_path / 'original.json').original_script == original
    assert asset_hashes() == retained

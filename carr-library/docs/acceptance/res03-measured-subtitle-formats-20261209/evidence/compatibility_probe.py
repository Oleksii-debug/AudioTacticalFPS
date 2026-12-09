"""Run unchanged once against exact baseline sources, then current sources."""
import hashlib
import json
import os
from pathlib import Path
import sys

from carr_library.audio import production
from carr_library.audio.publishing import PublicationService
from tests.audio.test_production import FFMPEG, ToneEngine

evidence = Path(__file__).parent
root = evidence / 'legacy-render'
root.mkdir(exist_ok=True)
mode = sys.argv[1]
def hashes(directory):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.iterdir()) if p.is_file()}

engine = ToneEngine()
if mode == 'baseline':
    plan = production.parse_script('[output sample_rate=8000]\n# Перша глава\n'
        '[role Alice voice=fixture:a]\nAlice: Незмінний текст & <v test>.\n[pause 0.1]\n'
        '# Second chapter\n[role Bob voice=fixture:b]\nBob: A different line.')
    production.save_plan(plan, root / 'owner-saved-plan.json')
    result = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert len(engine.calls) == 2 and 'subtitle_formats_revision' not in result
    old_dir = Path(result['output']).parent
    payload = {'base_sha': '54e6d3ab3e253afae12063f768c1f546d968acae',
        'source': str(production.__file__),
        'source_sha256': hashlib.sha256(Path(production.__file__).read_bytes()).hexdigest(),
        'run_key': result['run_key'], 'files': hashes(old_dir),
        'cache_files': hashes(root / 'cache'), 'synthesis_calls': len(engine.calls),
        'plan_file_sha256': hashlib.sha256((root / 'owner-saved-plan.json').read_bytes()).hexdigest(),
        'source_sha256_in_plan': plan.source_sha256}
    (evidence / 'baseline-result.json').write_text(json.dumps(payload, indent=2), encoding='utf-8')
    print(json.dumps({'mode': mode, 'status': 'PASS', 'calls': len(engine.calls), 'run_key': result['run_key']}))
elif mode == 'current':
    baseline = json.loads((evidence / 'baseline-result.json').read_bytes())
    old_dir = root / 'renders' / baseline['run_key']
    plan = production.load_plan(root / 'owner-saved-plan.json')
    assert plan.source_sha256 == baseline['source_sha256_in_plan']
    old = production._verified_output(old_dir, baseline['run_key'], lambda: False, plan=plan)
    assert old is not None and 'subtitle_formats_revision' not in old
    old_source = PublicationService(root, private_root=root)._source(
        baseline['run_key'], lambda: None, lambda message: None)
    assert old_source[0].to_dict() == plan.to_dict()
    result = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert engine.calls == [] and result['run_key'] != baseline['run_key']
    assert result['subtitle_formats_revision'] == 1
    current_dir = Path(result['output']).parent
    current_files = hashes(current_dir)
    assert set(current_files) == set(baseline['files']) | {'subtitles.vtt', 'subtitles.lrc'}
    for name, checksum in baseline['files'].items():
        if name != 'complete.json':
            assert current_files[name] == checksum, name
    assert hashes(old_dir) == baseline['files']
    assert hashes(root / 'cache') == baseline['cache_files']
    assert hashlib.sha256((root / 'owner-saved-plan.json').read_bytes()).hexdigest() == baseline['plan_file_sha256']
    again = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert engine.calls == [] and again['output'] == result['output']
    assert hashes(current_dir) == current_files
    checked = PublicationService(root, private_root=root)._source(
        result['run_key'], lambda: None, lambda message: None)
    assert {'subtitles.srt', 'subtitles.vtt', 'subtitles.lrc'} <= checked[2].keys()
    payload = {'status': 'PASS', 'base_sha': baseline['base_sha'],
        'current_source': str(production.__file__),
        'current_source_sha256': hashlib.sha256(Path(production.__file__).read_bytes()).hexdigest(),
        'old_run_key': baseline['run_key'], 'new_run_key': result['run_key'],
        'new_synthesis_calls': len(engine.calls), 'original_cache_files': len(baseline['cache_files']),
        'cache_bytes_unchanged': True, 'old_complete_output_unchanged': True,
        'old_typed_plan_unchanged': True, 'all_shared_output_bytes_unchanged': True,
        'new_subtitle_files': ['subtitles.vtt', 'subtitles.lrc'],
        'old_and_current_publication_source_readback': 'PASS', 'files': current_files}
    (evidence / 'compatibility-result.json').write_text(json.dumps(payload, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in payload.items() if key != 'files'}, indent=2))
else:
    raise SystemExit('Choose baseline or current.')

"""Full authored episode through the real local Studio controller.

Public pinned Piper is the default CI route. An explicit local-only route uses
two approved OmniVoice reference profiles outside the checkout. An automated
functional run is not a human listening or physical-device verdict.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
import wave

from qualify_piper_studio import ObservedRegistry, sha, write
from res03_import_probe import probe_imports
from res03_clone_inputs import admit_pair, private_paths, select_pair
from res03_mp3_receipt import require_exact_mp3_geometry
from res03_stem_receipt import require_episode_stems, require_dialogue_pan

RATE = 24000
PROFILES = ('question', 'statement', 'dry', 'exclamation', 'ironic', 'statement')
# Independently authored, unique dialogue. The public director route uses
# all three Ukrainian speakers; the legacy/manual clone route retains two.
CHAPTERS = (
    ('Початок подорожі', (
        'Чи пам’ятаєш ти, чому ми вирушаємо до старої бібліотеки?',
        'Там зберігається щоденник мандрівника, який розповідав про наш край.',
        'Ключ у мене. Двері відчинені. Можна заходити.',
        'Нарешті ми побачимо залу, про яку стільки чули!',
        'Звісно, пил у цій кімнаті теж має поважну історію.',
        'Спершу запишемо назву книжки, а потім уважно переглянемо її сторінки.',
    )),
    ('Знахідка', (
        'Ти бачиш цей запис на першій сторінці, поруч із маленьким малюнком?',
        'Автор описав дорогу вздовж річки та зустріч із давніми друзями.',
        'Дата зазначена. Назва міста є. Запис зберігся.',
        'Яка несподіванка, тут навіть є опис давнього мосту!',
        'О, звичайно, мандрівникові було зовсім не важко йти під дощем.',
        'Ми прочитаємо уривок уголос, а оригінал залишимо недоторканим.',
    )),
    ('Звуки міста', (
        'Як ти гадаєш, які звуки він почув, коли прийшов до міста?',
        'Він згадував дзвони, тихі розмови, кроки й шум води під мостом.',
        'Запис готовий. Додамо коротку паузу після цього речення.',
        'Послухай, як оживає ця розповідь у нашій уяві!',
        'Мабуть, навіть тоді хтось запізнювався на дуже важливу зустріч.',
        'Кожна репліка залишиться окремою, щоб її можна було виправити.',
    )),
    ('Повернення', (
        'Чи зможемо ми продовжити роботу завтра, якщо зупинимо запис сьогодні?',
        'Так, збережемо всі готові глави та відкриємо той самий проєкт.',
        'Перевірено. Попередні записи залишилися на своїх місцях.',
        'Чудово, тепер наша перша завершена історія готова до прослуховування!',
        'Залишилося всього нічого, лише ще раз уважно почути кожне слово.',
        'Дякуємо за подорож. Нехай ця книжка знайде свого нового слухача.',
    )),
)
# A second material group exercises longer checkpoint reuse, without repeating
# any dialogue from the original four-chapter fixture.
EXTENDED_CHAPTERS = (
    ('Радіостудія', (
        'Чи чути мене в навушниках, коли я говорю звичайним голосом?',
        'Сьогодні ми записуємо радіопередачу про роботу міської обсерваторії.',
        'Мікрофон готовий. Рівень сигналу стабільний. Починаємо запис.',
        'Який чудовий краєвид відкривається з даху обсерваторії!',
        'Авжеж, зорі напевно спеціально чекали на нашого ведучого.',
        'Після короткого вступу ми запросимо до розмови чергового астронома.',
    )),
    ('Розмова про зорі', (
        'Чому деякі зорі здаються яскравішими за інші на нічному небі?',
        'Видима яскравість залежить від властивостей зорі та відстані до неї.',
        'Запитання записано. Відповідь є. Наступний фрагмент готовий.',
        'Подумати тільки, яке довге минуле приховане у світлі далеких зір!',
        'Звичайно, було б дуже зручно вимкнути хмари однією кнопкою.',
        'Записана розмова залишиться доступною для тих, хто пропустив ефір.',
    )),
    ('Відкрита лекція', (
        'Як пояснити слухачеві рух планет без малюнків і складних схем?',
        'Можна описати напрямок руху словами та порівняти тривалість обертання.',
        'Приклад підготовлено. Терміни перевірено. Переходимо до пояснення.',
        'Ось тепер навіть складна схема стала зрозумілою без зображення!',
        'Так, звісно, усі небесні тіла чемно рухаються за нашим розкладом.',
        'Наприкінці лекції залишимо час для запитань і короткого підсумку.',
    )),
    ('Архів передачі', (
        'Де слухач зможе знайти окрему частину цієї передачі наступного тижня?',
        'Ми підготуємо розділи, текстову розшифровку та повний звуковий запис.',
        'Назви звірено. Доріжки збережено. Архів можна перевіряти.',
        'Нарешті всі випуски матимуть власні назви й точні часові позначки!',
        'Яка дрібниця, перевірити кілька десятків реплік перед публікацією.',
        'На цьому завершимо ефір і збережемо матеріали для наступної програми.',
    )),
)

EDIT_INDEX = 8
EDITED = 'Дата зазначена. Назва міста є. Оригінал надійно збережено.'
STRESS_INDEX = 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument('--manifest', type=Path, help='Public Piper manifest')
    source_group.add_argument('--clone-manifests', nargs=2, type=Path, metavar=('A', 'B'),
                              help='Two approved private OmniVoice manifests (local only)')
    parser.add_argument('--authorized-personal-noncommercial', action='store_true',
                        help='Confirm both reference permissions and model use terms')
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--kernel-offline', action='store_true')
    parser.add_argument('--fixture', choices=('historical', 'extended'),
                        default='extended', help='historical: 4 chapters; extended: 8 chapters')
    parser.add_argument('--authorize-local-director', action='store_true',
                        help='Explicitly authorize one real public local Qwen selected-source proposal')
    args = parser.parse_args()
    if args.authorize_local_director and (args.clone_manifests or args.kernel_offline or args.fixture != 'extended'):
        parser.error('The director gate requires the extended public fixture and numeric-loopback runtime.')
    chapters = CHAPTERS if args.fixture == 'historical' else CHAPTERS + EXTENDED_CHAPTERS
    fixture_lines = [line for _, lines in chapters for line in lines]
    assert all(len(lines) == len(PROFILES) for _, lines in chapters)
    assert len({title for title, _ in chapters}) == len(chapters)
    assert len(set(fixture_lines)) == len(fixture_lines)
    assert all(line.strip() and '\n' not in line for line in fixture_lines)
    clone_mode = args.clone_manifests is not None
    if clone_mode:
        if os.environ.get('GITHUB_ACTIONS') or os.environ.get('CI'):
            parser.error('Private reference qualification must run locally, not in CI.')
        if not args.authorized_personal_noncommercial:
            parser.error('Private cloning requires explicit reference consent and personal noncommercial use.')
        from carr_library.audio.model_manifest import local_path
        args.ffmpeg = local_path(args.ffmpeg)
        if not args.ffmpeg.is_file():
            parser.error('Choose an existing reviewed local FFmpeg executable.')
        args.clone_manifests, root = private_paths(
            args.clone_manifests, args.output, Path(__file__).resolve().parents[2], local_path)
        language = 'uk'
    else:
        if args.authorized_personal_noncommercial:
            parser.error('The consent switch is only for the private clone route.')
        args.ffmpeg = args.ffmpeg.resolve(strict=True)
        root = args.output.resolve()
        language = 'uk-UA'
    root.mkdir(parents=True, exist_ok=False)
    report = {'status': 'RUNNING', 'phases': [], 'human_listening': 'NOT_RUN',
              'physical_microphone': 'NOT_RUN', 'NVDA': 'NOT_RUN',
              'voice_cloning': 'NOT_RUN', 'installed_application': 'NOT_RUN',
              'kernel_offline': False, 'fixture': args.fixture,
              'engine_route': 'private_omnivoice' if clone_mode else 'public_piper',
              'private_artifacts': clone_mode, 'mp3_geometry': [], 'mp3_exact': 'NOT_RUN',
              'planned_chapters': len(chapters), 'planned_lines': len(fixture_lines)}
    started = time.monotonic()
    registry = None

    def phase(name, **details):
        report['phases'].append({'name': name, 'status': 'PASS', **details})
        write(root / 'result.json', report)
        print(name + ': PASS ' + json.dumps(details, ensure_ascii=False), flush=True)

    try:
        product = Path(__file__).resolve().parents[1]
        report['source_commit'] = subprocess.check_output(
            ['git', '-C', str(product), 'rev-parse', 'HEAD'], text=True).strip()
        report['harness_sha256'] = sha(__file__)
        if clone_mode:
            report['private_manifest_sha256'] = [sha(path) for path in args.clone_manifests]
        else:
            report['runtime_manifest_sha256'] = sha(args.manifest)
        report['ffmpeg_sha256'] = sha(args.ffmpeg)
        if args.kernel_offline:
            from verify_offline import deny_network
            deny_network()
            report['kernel_offline'] = True

        from carr_library.audio.backup import backup_project, restore_project
        from carr_library.audio.ffmpeg import wav_info
        from carr_library.audio.jobs import RenderCancelled
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.audio.production import replace_line_take
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
        from carr_library.ui.audio_studio import StudioController
        sys.path.insert(0, str(product / 'docs/reference/kx47/studio-fixture'))
        from verify_selective_render import (
            line_events, verify_caption_identity, verify_chapter_pcm,
            verify_line_timing, verify_srt_cues,
        )

        library = root / 'library'
        library.mkdir()
        store = EngineProfileStore(library)
        if clone_mode:
            manifests, inventories = admit_pair(args.clone_manifests, LocalModelManifest.load)
            if [m.manifest_sha256 for m in manifests] != report['private_manifest_sha256']:
                raise ValueError('Private manifest changed during admission.')
            report['runtime_inventory'] = inventories
            report['model'] = [m.cache_identity() for m in manifests]
            profiles = tuple(store.register(m.path, name=f'Private reference {i + 1}',
                                            expected_sha256=m.manifest_sha256)
                             for i, m in enumerate(manifests))
            registry = ObservedRegistry(configured_voice_registry(library, ffmpeg=args.ffmpeg))
            voices = select_pair(registry.voices(refresh=True), profiles)
            reaction_voice = voices[0]
        else:
            manifest = LocalModelManifest.load(args.manifest, engine='piper')
            manifests = (manifest,)
            inventories = (manifest.verify(require_complete=True),)
            report['runtime_inventory'] = inventories[0]
            report['model'] = manifest.cache_identity()
            profile = store.register(args.manifest, name='Reviewed public Piper')
            registry = ObservedRegistry(configured_voice_registry(library, ffmpeg=args.ffmpeg))
            voices = sorted((v for v in registry.voices(refresh=True)
                             if v.engine == 'local-' + profile.id), key=lambda v: v.id)
            assert len(voices) == 3 and all(v.languages == ('uk-UA',) for v in voices)
            reaction_voice = voices[2]
        report['voices'] = [v.id for v in voices]

        audio = root / 'audio'
        assets = audio / 'assets'
        assets.mkdir(parents=True)
        # Three separate real synthesis calls, excluded from the render count.
        registry.synthesize('Ой, дивись!', assets / 'reaction.wav',
                            voice=reaction_voice.id, language=language)
        speaking_roles = ('Lada', 'Mykyta', 'Narrator') if args.authorize_local_director else ('Lada', 'Mykyta')
        take_voice = voices[EDIT_INDEX % len(PROFILES) % len(speaking_roles)].id
        # OmniVoice exposes volume only; tempo/pitch belong to Studio processing.
        # Distinct volume takes prove selection, not independently qualified prosody.
        controls = ({'volume': .65}, {'volume': 1.0}) if clone_mode else ({'rate': -2}, {'rate': 2})
        report['alternate_take_controls'] = controls
        for name, settings in zip(('take-a.wav', 'take-b.wav'), controls):
            registry.synthesize(EDITED, assets / name, voice=take_voice,
                                language=language, **settings)
        assert sha(assets / 'take-a.wav') != sha(assets / 'take-b.wav')
        prep_calls = len(registry.calls)
        assert prep_calls == 3
        report['stage_evidence'] = []
        previous_render_calls = 0

        def record_stage(name, expected_calls, no_reuse_calls, result=None, timeline=None):
            nonlocal previous_render_calls
            total = len(registry.calls) - prep_calls
            observed = total - previous_render_calls
            assert observed == expected_calls, (name, observed, expected_calls)
            assert 0 <= observed <= no_reuse_calls
            snapshot = []
            if timeline is not None:
                for event in line_events(timeline):
                    snapshot.append({key: event[key] for key in ('event_id', 'sha256', 'frames')}
                                    | {'selected_take': event.get('selected_take')})
                assert len(snapshot) == len(fixture_lines)
                assert len({row['event_id'] for row in snapshot}) == len(snapshot)
            report['stage_evidence'].append({
                'stage': name, 'observed_new_calls': observed,
                'hypothetical_no_reuse_calls': no_reuse_calls,
                'run_key': result['run_key'] if result is not None else None,
                'line_events': snapshot,
            })
            previous_render_calls = total
        phase('real_public_clip_and_alternate_takes', calls=prep_calls,
              asset_sha256={p.name: sha(p) for p in sorted(assets.glob('*.wav'))})

        roles = []
        expected = []
        profiles = []
        rows = ['[output format=mp3 sample_rate=24000 stems=true disk_budget_mb=4096]',
                f'[role Lada voice={voices[0].id} language={language} pan=left]',
                f'[role Mykyta voice={voices[1].id} language={language} pan=right]',
                '[master mix=.5]', '[master-effect limiter ceiling_db=-1]']
        if args.authorize_local_director:
            # The third registered speaker is a real dialogue role, not just a clip.
            rows.insert(1, f'[role Narrator voice={voices[2].id} language={language} pan=center]')
        for chapter_index, (title, lines) in enumerate(chapters):
            rows.append('# ' + title)
            if chapter_index == 0:
                rows.append('[music mood=calm tempo=90 gain=0.03 seed=19]')
            for index, text in enumerate(lines):
                role = speaking_roles[index % len(speaking_roles)]
                if chapter_index == index == 0:
                    rows.append('[clip reaction.wav id=reaction track=sfx start=0.25 gain_db=-12]')
                rows += ['[delivery profile=' + PROFILES[index] + ']', role + ': ' + text]
                if args.authorize_local_director and chapter_index == index == 0:
                    rows.append('[pause 0.1]')
                expected.append(text)
                roles.append(role)
                profiles.append(PROFILES[index])
        original_text = '\n'.join(rows) + '\n'
        source = root / 'authored-episode.txt'
        # Keep the authored LF bytes exact on both Windows and Linux.
        source.write_bytes(original_text.encode('utf-8'))
        source_hash = sha(source)

        def controller():
            return StudioController(private_root=library, registry=registry, ffmpeg=args.ffmpeg)

        studio, import_cases = probe_imports(controller, root / 'import-fixtures', source, original_text)
        phase('existing_file_import_handler', cases=import_cases,
              native_dialog='NOT_RUN', native_keyboard='NOT_RUN', NVDA='NOT_RUN')
        studio.configure(title='Подорож до старої бібліотеки', input_kind='script',
                         voice=voices[0].id, language=language, output_dir=audio)
        retained_director = None
        if args.authorize_local_director:
            from res06_directed_episode import open_directed_episode
            report['director'] = {}
            studio, retained_director = open_directed_episode(studio, root=root, library=library,
                registry=registry, ffmpeg=args.ffmpeg, audio=audio, language=language,
                report=report['director'])
            phase('actual_qwen_selected_source_manual_parity')
        stress = expected[STRESS_INDEX].replace('пам’ятаєш', 'пам’ята́єш')
        assert stress != expected[STRESS_INDEX]
        assert studio.edit_script(studio.script.replace(expected[STRESS_INDEX], stress),
                                  reason='Explicit authored stress copy')
        expected[STRESS_INDEX] = stress
        saved = studio.save(root / 'episode.json')
        studio = controller().open(saved)
        assert studio.draft.source_text == original_text and stress in studio.script
        if retained_director is None:
            assert studio.source_reference['bytes_sha256'] == source_hash
            assert studio.source_reference['filename'] == source.name
        else:
            # Detached assistant plans own the exact selected text, not the manual file locator.
            assert studio.source_reference is None and sha(source) == source_hash
            retained_director()
        phase('original_and_stress_copy_save_reopen', original_sha256=source_hash, lines=len(expected))

        stop = False

        def progress(message):
            nonlocal stop
            if str(message).startswith('Chapter 2 is complete'):
                stop = True

        try:
            studio.render(cancelled=lambda: stop, on_status=progress)
        except (RenderCancelled, InterruptedError):
            assert stop
        else:
            raise AssertionError('Expected Stop after the second chapter checkpoint')
        first_calls = len(registry.calls) - prep_calls
        assert first_calls == 12, first_calls
        assert json.loads((audio / 'render-journal.json').read_text(encoding='utf-8'))['state'] == 'cancelled'
        assert not list((audio / 'renders').glob('*/complete.json'))
        record_stage('cancel', first_calls, first_calls)
        phase('actual_speech_cancel_after_two_chapters', synthesis_calls=first_calls)

        studio = controller().open(saved)

        def verify(result, stage):
            assert result['status'] == 'complete'
            folder = Path(result['output']).parent
            assert Path(result['output']).name == 'master.mp3'
            receipt = json.loads((folder / 'complete.json').read_text(encoding='utf-8'))
            for row in receipt['files']:
                path = folder / row['name']
                assert path.stat().st_size == row['size'] and sha(path) == row['sha256']
            timeline = json.loads((folder / 'timeline.json').read_text(encoding='utf-8'))
            master = wav_info(folder / 'master.wav')
            assert (master.rate, master.channels, master.frames) == (RATE, 2, result['frames'])
            assert len(timeline['chapters']) == len(chapters)
            assert [chapter['title'] for chapter in timeline['chapters']] == [item[0] for item in chapters]
            verify_chapter_pcm(folder, timeline['chapters'], RATE)
            verify_caption_identity(timeline['lines'], expected, roles)
            verify_line_timing(timeline)
            verify_srt_cues((folder / 'subtitles.srt').read_text(encoding='utf-8'), timeline['lines'], RATE)
            assert [row['delivery']['profile'] for row in line_events(timeline)] == profiles
            assert len(timeline['scenes'][0]['clips']) == 1
            assert timeline['scenes'][0]['clips'][0]['source_sha256'] == sha(assets / 'reaction.wav')
            assert len(result['stems']) >= 4
            for path in result['stems']:
                item = wav_info(path)
                assert (item.rate, item.channels, item.frames) == (RATE, 2, master.frames)
            routing = require_episode_stems(folder, receipt, timeline, RATE, master.frames,
                                            dialogue_roles=len(speaking_roles))
            if args.authorize_local_director:
                placements = {'Lada': 'left', 'Mykyta': 'right', 'Narrator': 'center'}
                pan = require_dialogue_pan(folder, receipt, timeline, RATE, master.frames, placements)
                report.setdefault('dialogue_pan', []).append(dict(stage=stage, roles=pan))
            report.setdefault('stem_routing', []).append(dict(stage=stage, run_key=result['run_key'], intervals=routing))
            decoded = root / 'verify-decoded.wav'
            subprocess.run([str(args.ffmpeg), '-nostdin', '-v', 'error', '-xerror',
                            '-protocol_whitelist', 'file', '-f', 'mp3', '-i', result['output'],
                            '-map', '0:a:0', '-vn', '-sn', '-dn', '-c:a', 'pcm_s16le',
                            '-n', str(decoded)], check=True, timeout=120)
            try:
                item = wav_info(decoded)
                geometry = {'stage': stage, 'run_key': result['run_key'],
                            'expected_rate': RATE, 'expected_channels': 2,
                            'master_frames': master.frames, 'decoded_rate': item.rate,
                            'decoded_channels': item.channels, 'decoded_frames': item.frames,
                            'frame_delta': item.frames - master.frames,
                            'exact': (item.rate, item.channels, item.frames) == (RATE, 2, master.frames)}
                report['mp3_geometry'].append(geometry)
                write(root / 'result.json', report)
                print('MP3 decoded geometry: ' + json.dumps(geometry), flush=True)
                if not geometry['exact']:
                    report['mp3_exact'] = 'FAIL'
                    print('MP3 exact geometry: FAIL; continue independent WAV and project checks', flush=True)
                # A frame-count mismatch is independent of the authoritative WAV
                # timeline; do not silently mark the complete run PASS later.
                assert (item.rate, item.channels) == (RATE, 2) and item.frames > 0
            finally:
                decoded.unlink()
            assert not result['measurements']['clipped']
            return timeline, folder

        result = studio.render()
        before, _ = verify(result, 'resume')
        assert len(registry.calls) - prep_calls == len(expected)
        record_stage('resume', len(expected) - first_calls, len(expected), result, before)
        phase('resume_real_episode', new_synthesis_calls=len(expected) - first_calls,
              avoided_calls=first_calls, frames=result['frames'], seconds=result['frames'] / RATE)
        minimum_seconds = 180 if args.fixture == 'extended' else 60
        assert result['frames'] >= minimum_seconds * RATE, 'Expected a full authored episode, not a short probe'

        def changed_only(a, b):
            a, b = line_events(a), line_events(b)
            assert len(a) == len(b) == len(expected)
            assert a[EDIT_INDEX]['sha256'] != b[EDIT_INDEX]['sha256']
            assert all(x['sha256'] == y['sha256'] for i, (x, y) in enumerate(zip(a, b))
                       if i != EDIT_INDEX)

        assert studio.edit_script(studio.script.replace(expected[EDIT_INDEX], EDITED))
        expected[EDIT_INDEX] = EDITED
        studio.save()
        studio = controller().open(saved)
        edited = studio.render()
        after, _ = verify(edited, 'text_edit')
        changed_only(before, after)
        assert len(registry.calls) - prep_calls == len(expected) + 1
        record_stage('text_edit', 1, len(expected), edited, after)
        phase('one_text_edit', new_synthesis_calls=1, unchanged_lines=len(expected) - 1)

        def take(name):
            line = next(i for i, text in enumerate(studio.script.splitlines(), 1)
                        if text == roles[EDIT_INDEX] + ': ' + EDITED)
            assert studio.edit_script(replace_line_take(studio.script, line, name,
                                                        voice=take_voice, language=language))
            studio.save()
            studio.open(saved)
            result = studio.render()
            timeline, folder = verify(result, name)
            assert line_events(timeline)[EDIT_INDEX]['selected_take'] == {
                'asset': name, 'source_sha256': sha(assets / name)}
            record_stage(name, 0, len(expected) - 1, result, timeline)
            return result, timeline, folder

        _, selected, _ = take('take-a.wav')
        final, replaced, folder = take('take-b.wav')
        changed_only(after, selected)
        changed_only(selected, replaced)
        assert len(registry.calls) - prep_calls == len(expected) + 1
        phase('select_and_replace_real_take', new_synthesis_calls=0,
              unchanged_lines=len(expected) - 1)

        again = studio.render()
        assert again['run_key'] == final['run_key'] and len(registry.calls) - prep_calls == len(expected) + 1
        replayed, _ = verify(again, 'replay')
        assert line_events(replayed) == line_events(replaced)
        record_stage('replay', 0, len(expected) - 1, again, replayed)
        line = replaced['lines'][EDIT_INDEX]
        service = studio._publication_service(bind_plan=True)
        master, start, end = service.review_line_playback(final['run_key'], line['event_id'])
        assert (start, end) == (line['start_frame'] / RATE, line['end_frame'] / RATE)
        excerpt = root / 'selected-dialogue.wav'
        service.export_dialogue_line(final['run_key'], line['event_id'], excerpt)
        with wave.open(str(master), 'rb') as src, wave.open(str(excerpt), 'rb') as out:
            src.setpos(line['start_frame'])
            frames = line['end_frame'] - line['start_frame']
            assert out.getnframes() == frames and out.readframes(frames) == src.readframes(frames)
        phase('exact_replay_and_dialogue_excerpt', new_synthesis_calls=0, excerpt_frames=frames)

        # Keep the reviewed audio and authored fixture for human listening.
        # In clone mode the entire output tree is private; never publish it.
        # The delivery subdirectory excludes model weights, profiles and caches.
        delivery = root / 'delivery'
        delivery.mkdir()
        for row in json.loads((folder / 'complete.json').read_text(encoding='utf-8'))['files']:
            name = Path(row['name'])
            assert len(name.parts) == 1 and not name.is_absolute()
            shutil.copy2(folder / name, delivery / name)
            assert sha(delivery / name) == row['sha256']
        shutil.copy2(folder / 'complete.json', delivery / 'complete.json')
        shutil.copy2(source, delivery / source.name)
        shutil.copy2(excerpt, delivery / excerpt.name)
        studio.export_reading_copy(delivery / 'reading-copy.txt')
        assert studio.draft.source_text == original_text and sha(source) == source_hash

        archive = root / 'episode-backup.zip'
        backup_project(saved, archive, project_dir=audio)
        audio.rename(root / 'original-audio-detached')
        assert not audio.exists()
        restored = restore_project(archive, root / 'restored')
        restored_studio = controller().open(restored['project_file'])
        assert restored_studio.plan() == studio.plan()
        assert Path(restored['project_dir']).resolve().is_relative_to((root / 'restored').resolve())
        restored_result = restored_studio.render()
        # Verify against the restored public assets, not the detached source.
        assets = Path(restored['project_dir']) / 'assets'
        restored_timeline, restored_folder = verify(restored_result, 'restore')
        assert restored_result['run_key'] == final['run_key']
        assert line_events(restored_timeline) == line_events(replaced)
        for row in json.loads((restored_folder / 'complete.json').read_text(encoding='utf-8'))['files']:
            assert sha(delivery / row['name']) == row['sha256']
        assert not audio.exists() and len(registry.calls) - prep_calls == len(expected) + 1
        assert tuple(m.verify(require_complete=True) for m in manifests) == inventories
        if clone_mode:
            assert [sha(path) for path in args.clone_manifests] == report['private_manifest_sha256']
        record_stage('restore', 0, len(expected) - 1, restored_result, restored_timeline)
        if retained_director is not None:
            retained_director()
            assert restored_studio.draft.source_text == original_text
            phase('director_proposal_and_manual_original_unchanged_after_restore')
        phase('independent_restore_without_resynthesis', new_synthesis_calls=0,
              files=restored['files'], bytes=restored['bytes'])
        stages = report['stage_evidence']
        assert [row['stage'] for row in stages] == [
            'cancel', 'resume', 'text_edit', 'take-a.wav', 'take-b.wav', 'replay', 'restore']
        observed = sum(row['observed_new_calls'] for row in stages)
        assert observed == len(registry.calls) - prep_calls == len(expected) + 1
        no_reuse = sum(row['hypothetical_no_reuse_calls'] for row in stages)
        report['cache_accounting'] = {
            'observed_render_calls': observed,
            'hypothetical_no_reuse_calls': no_reuse,
            'hypothetical_avoided_calls': no_reuse - observed,
            'assumptions': ('Same stop boundary; disable both per-line and completed-render reuse; '
                            'retain imported takes without synthesizing those lines; '
                            'exclude the three separately counted preparation calls. '
                            'Counterfactual only, not a second measured execution.'),
        }
        if args.authorize_local_director:
            from collections import Counter
            expected_counts = Counter({voices[i].id: roles.count(role)
                                       for i, role in enumerate(speaking_roles)})
            expected_counts[take_voice] += 1  # one edited line; exclude three asset calls
            observed_counts = Counter(call['voice'] for call in registry.calls[prep_calls:])
            assert len(expected_counts) == 3 and observed_counts == expected_counts
            report['dialogue_voice_calls'] = dict(observed_counts)
            report['dialogue_role_lines'] = dict(Counter(roles))
        if clone_mode:
            report['voice_cloning'] = 'EXECUTED_REFERENCE_PROFILE_NOT_QUALITY_QUALIFIED'
        report.update(frames=final['frames'], sample_rate=RATE,
                      duration_seconds=final['frames'] / RATE, chapters=len(chapters),
                      lines=len(expected), render_synthesis_calls=len(expected) + 1,
                      public_asset_synthesis_calls=prep_calls,
                      delivery_sha256={p.name: sha(p) for p in sorted(delivery.iterdir())})
        report['independent_non_mp3_checks'] = 'PASS'
        report['mp3_exact'] = 'FAIL'
        require_exact_mp3_geometry(report['mp3_geometry'], [row['stage'] for row in stages[1:]],
                                   expected_run_keys=[row['run_key'] for row in stages[1:]])
        report.update(status='PASS', mp3_exact='PASS')
    except Exception as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        (root / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
    finally:
        if registry is not None:
            report['actual_synthesis_calls'] = registry.calls
        report['elapsed_seconds'] = time.monotonic() - started
        write(root / 'result.json', report)


if __name__ == '__main__':
    main()

"""Qualify the elected backup_merge on genuine retained model results.

This is a new, source-bound recovery observation. It neither reuses another
merger's PASS nor performs ASR, translation, OCR, voice or provider inference.
"""
from contextlib import ExitStack, closing
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
import subprocess
import sys
from unittest.mock import patch
import zipfile

SOURCE = 'e5a135a5f51c7272051a21c65957ed278a4c89f5'
ORIGINAL_RUN = 48317896528
ORIGINAL_ARTIFACT = 16296090208
ORIGINAL_SHA256 = 'a113c710ce94f1624bb5c90f81886aff82ee4837354079125664148fedbfb422'
ORIGINAL_BYTES = 36087827
ASR = '491859a552d243688b54f5c6e696efa3'
COMPLETION = '5adeffc125132efdcbfe0aa3a74e0288d4844ab57d6f3b647f46e451d1d714ad'


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def inventory(root):
    result = {}
    for path in sorted(root.rglob('*')):
        assert not path.is_symlink()
        if path.is_file():
            result[path.relative_to(root).as_posix()] = digest(path)
    return result


def normalized(value):
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True))


def intake(archive, destination):
    assert archive.stat().st_size == ORIGINAL_BYTES
    assert digest(archive) == ORIGINAL_SHA256
    destination.mkdir()
    with zipfile.ZipFile(archive) as source:
        files = [row for row in source.infolist() if not row.is_dir()]
        assert len(files) == 602 and sum(row.file_size for row in files) == 60976334
        names = set()
        for row in source.infolist():
            name = PurePosixPath(row.filename)
            assert name.parts and not name.is_absolute() and '..' not in name.parts
            assert '\\' not in row.filename and ':' not in row.filename
            assert not stat.S_ISLNK(row.external_attr >> 16)
            assert row.filename not in names
            names.add(row.filename)
            target = destination.joinpath(*name.parts)
            if row.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as stream:
                    stream.write(source.read(row))
    assert len(inventory(destination)) == 602
    assert (destination / 'tested-commit.txt').read_text(encoding='utf-8-sig').strip() == '19af54795b964e31cce5337248550e41f63af11c'
    assert (destination / 'source-tree.txt').read_text(encoding='utf-8-sig').strip() == '73cbe40e7350e6a367efdd2d41273ecd6f84c6c2'


def run(repository, archive, work, output):
    repository = repository.resolve(strict=True)
    project = repository / 'carr-library'
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repository, text=True).strip()
    assert actual == SOURCE
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library/src'], cwd=repository, text=True).strip()
    sys.path[:0] = [str(project / 'src'), str(project)]
    from carr_library import library_backup as backup
    from carr_library import backup_merge as merge
    from carr_library import backup_merge_catalog as catalog
    from carr_library import backup_merge_history as history
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    from carr_library.assistant.translation import TranslationService
    from carr_library.audio import capture_process
    from carr_library.audio.engines import VoiceRegistry
    from carr_library.audio.voice_profiles import ManagedVoiceEngine
    from carr_library.ingest import worker
    from carr_library.providers import DirectTransport
    from carr_library.transcription_backup import verify_saved_completion
    from carr_library.transcription_service import TranscriptionService
    from carr_library.transcription_state import read_definition

    work.mkdir(parents=True, exist_ok=False)
    original = work / 'original'
    intake(archive, original)
    original_hashes = inventory(original)
    graph = original / 'graphs/v1-direct'
    metadata = json.loads((graph / 'receipt.json').read_bytes())
    assert len(metadata['sidecars']) == 115 and len(metadata['originals']) == 3
    assert len(metadata['translation_jobs']) == 5
    source_before = {path.relative_to(project).as_posix(): digest(path)
                     for base in (project / 'src', project / 'bootstrap')
                     for path in sorted(base.rglob('*.py'))}
    denied = []

    def forbidden(*args, **kwargs):
        denied.append('model/worker/gateway')
        raise AssertionError('Elected merge attempted a model, provider or worker')

    def audit(event, arguments):
        if (event == 'subprocess.Popen' or event.startswith('socket.')
                or event in ('os.system', 'os.exec', 'os.posix_spawn')):
            denied.append(event)
            raise AssertionError('Elected merge attempted process/network access: ' + event)

    with ExitStack() as stack:
        for owner, name in ((worker, '_invoke'), (capture_process, 'start_owned_process'),
                (subprocess, 'Popen'), (DirectTransport, 'post'), (DirectTransport, 'get'),
                (TranscriptionService, 'run'), (TranslationService, 'resume'),
                (VoiceRegistry, 'synthesize'), (ManagedVoiceEngine, 'synthesize'),
                (ManagedVoiceEngine, 'synthesize_admitted')):
            stack.enter_context(patch.object(owner, name, forbidden))
        sys.addaudithook(audit)
        # A separate ordinary restored branch adds an authored workspace/source
        # and a conflicting editable note; original model receipts stay exact.
        first = graph / 'backup'
        first_sha = metadata['backup_sha256']
        branch = LibraryApp(backup.restore_backup(first, work / 'authored-branch', first_sha))
        workspace = branch.create_workspace('Independent public merge addition')
        topic = branch.create_topic(workspace, 'Independent reviewed note')
        added = branch.add_text(workspace, 'Additional source',
            'Independent typed snapshot contribution. Public synthetic source.')
        hit, = branch.search(workspace, 'Independent')
        note = branch.save_hit(workspace, topic, hit.ref, hit.revision, 'Additional explicit note.')
        added_evidence = branch.evidence(workspace, topic)[0]
        old_group = metadata['evidence'][0]
        old_note = branch.evidence(old_group['workspace'], old_group['topic'])[0]
        changed_note = 'Reviewed branch note; retain the original in the merged library.'
        with branch.evidence_transaction(old_group['workspace']) as evidence:
            evidence.edit_note(old_group['topic'], old_note.evidence_id, changed_note)
        second = work / 'authored-snapshot'
        second_sha = backup.create_backup(branch, second)
        second_hashes = inventory(second)
        destination = work / 'merged'
        args = (first, first_sha, second, second_sha, destination)
        review = merge.preview_merge(*args)
        assert not review['blockers']
        assert len(review['conflicts']) == 1, review['conflicts']
        conflict, = review['conflicts']
        assert conflict['kind'] == 'catalog' and conflict['label'].startswith('research_evidence:')
        assert conflict['second_preview'] == {'note': changed_note}
        decisions = {conflict['id']: 'first'}
        receipt = merge.merge_backups(*args, review_sha256=review['review_sha256'], decisions=decisions)
        assert receipt['verified'] is True and receipt['execution_resumed'] is False
        assert receipt['credentials_copied'] is False
        merged = LibraryApp(receipt['root'])

        def verify(app):
            for relative, expected in metadata['sidecars'].items():
                assert digest(app.root / relative) == expected, relative
            for relative, expected in metadata['originals'].items():
                assert digest(app.assets_dir / relative) == expected, relative
            assert app.evidence(workspace, topic)[0] == added_evidence
            assert app.search(workspace, 'Independent')[0].quote == hit.quote
            for row in metadata['evidence']:
                assert normalized([asdict(item) for item in app.evidence(row['workspace'], row['topic'])]) == row['items']
            transcription = TranscriptionService(app.root)
            job = app.root / 'transcription-jobs' / ASR
            completion = verify_saved_completion(job, read_definition(job))
            assert completion['historical'] is True and completion['runtime_current_verified'] is False
            assert completion['input_count'] == 3 and completion['output_count'] == 12
            assert completion['completion_sha256'] == COMPLETION
            for row in completion['outputs']:
                result = Path(completion['results_root']) / row['path']
                assert digest(result) == row['sha256']
                reading = transcription.reading_copy(ASR, row['path'])
                assert reading.original_text == reading.current_text == result.read_text(encoding='utf-8-sig')
            assistant = AssistantService(app)
            assert set(assistant.store.identities()) == set(metadata['assistant_jobs'])
            for identity in metadata['assistant_jobs']:
                assert assistant.get(identity).status == 'attention'
                try:
                    assistant.resume(identity)
                except PermissionError as error:
                    assert 'review and submit' in str(error)
                else:
                    raise AssertionError('Restored assistant authority was accepted')
            assert not (app.root / 'api-connections.json').exists()
            assert not (app.root / 'api-operations.sqlite').exists()
            history.validate_state_tree(app.root)
            archive = app.root / history.DIRECTORY / receipt['history_sha256']
            manifest = json.loads((archive / 'manifest.json').read_bytes())
            assert manifest['inputs'] == [first_sha, second_sha]
            assert manifest['review_sha256'] == review['review_sha256']
            assert manifest['decisions'] == decisions
            losing = [row for row in manifest['entries'] if row['kind'] == 'catalog']
            assert len(losing) == 1 and losing[0]['source'] == 'second'
            retained = json.loads((archive / 'files' / losing[0]['sha256']).read_bytes())
            assert retained['table'] == 'research_evidence' and retained['record']['note'] == changed_note

        verify(merged)
        final = work / 'merged-snapshot'
        checksum = backup.create_backup(merged, final)
        backup.verify_backup(final, checksum)
        catalog_counts = {}
        with closing(catalog.read_database(first / 'library.sqlite')) as before, \
                closing(catalog.read_database(final / 'library.sqlite')) as after:
            for table in catalog.TABLES:
                old = dict(catalog.rows(before, table))
                current = dict(catalog.rows(after, table))
                assert all(current[key] == row for key, row in old.items()), table.name
                catalog_counts[table.name] = len(old)
        reopened = LibraryApp(backup.restore_backup(final, work / 'reopened', checksum))
        verify(reopened)
        assert inventory(original) == original_hashes and inventory(second) == second_hashes
        assert not denied
    source_after = {path.relative_to(project).as_posix(): digest(path)
                    for base in (project / 'src', project / 'bootstrap')
                    for path in sorted(base.rglob('*.py'))}
    assert source_after == source_before
    loaded = {}
    for name, module in tuple(sys.modules.items()):
        path = getattr(module, '__file__', None)
        if path is not None:
            path = Path(path).resolve()
            if path.is_relative_to(project) and path.suffix == '.py':
                loaded[name] = {'path': path.relative_to(repository).as_posix(), 'sha256': digest(path)}
    result = dict(schema='elected-backup-merge-genuine-graph/1', status='PASS',
        tested_source=SOURCE, source_tree=tree, helper_sha256=digest(Path(__file__)),
        original_run=ORIGINAL_RUN, original_artifact=ORIGINAL_ARTIFACT,
        original_zip_sha256=ORIGINAL_SHA256, original_zip_bytes=ORIGINAL_BYTES,
        original_model_graph_case='v1-direct', original_receipt_sha256=digest(graph / 'receipt.json'),
        source_inventory=source_after, loaded_modules=loaded, source_unchanged=True,
        retained_originals=3, retained_sidecars=115, historical_asr_inputs=3, historical_asr_outputs=12,
        historical_asr_reading_copies=12, retained_translation_jobs=5, exact_original_citations=True,
        old_catalog_rows=catalog_counts, added_workspace=workspace, added_evidence=note,
        added_asset=added['asset'], explicit_note_choice='first', losing_note_retained=True,
        authenticated_history_survives_rebackup=True, both_inputs_unchanged=True,
        final_snapshot_sha256=checksum, old_assistant_authority_refused=True,
        merge_receipt=receipt, automatic_execution=False, network='AUDIT_DENIED',
        subprocess='AUDIT_DENIED', model_gateway_workers='TRIPWIRES',
        fresh_inference='NOT_RUN', original_model_receipts_rewritten=False,
        application_build='NOT_RUN', application_install='NOT_RUN', python=sys.version)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items()
                     if key not in ('source_inventory', 'loaded_modules')}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run(*(Path(value) for value in sys.argv[1:]))

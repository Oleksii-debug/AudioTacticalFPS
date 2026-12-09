"""Exercise real Zotero with two synthetic editions before/after library restore.

Run from carr-library with PYTHONPATH=src:. and the normal academic dependencies.
Supply an already acquired official Linux Zotero runtime and a NEW output path.
Nothing is installed, no account is used, and no existing profile is opened.
This verifies the typed academic route. It does not claim native Microsoft Word
or a lossless mapping of generic catalog records to Zotero item types.
"""
from __future__ import annotations

import argparse
import configparser
import ctypes
from dataclasses import asdict
from datetime import datetime, timezone
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.request


TITLE = 'Дослідження — Štúdia'
AUTHORS = ('Шевченко, Олена',)
PRIVATE = 'PRIVATE_READING_NOTE_MUST_STAY_LOCAL'
MAX_REPLY = 4 * 1024 * 1024


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def source_identity():
    project = Path(__file__).resolve().parents[1]
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=project, text=True).strip()
    assert not git('diff', '--name-only', 'HEAD', '--', 'src', 'bootstrap', 'pyproject.toml',
                   'scripts/qualify_res11_actual_zotero.py'), 'Commit the tested source first.'
    return {'commit': git('rev-parse', 'HEAD'),
            'source_tree': git('rev-parse', 'HEAD:carr-library/src'),
            'harness_sha256': digest(Path(__file__)), 'python': sys.version}


def deny_outbound_connections():
    """Add process-local kernel restrictions inherited by the owned Zotero child.

    Incoming loopback HTTP still works on accepted sockets. All connect calls
    and IPv4/IPv6 datagram/raw creation fail. This is deliberately stricter than
    disabling sync in preferences; it does not change any host sandbox setting.
    """
    class Compare(ctypes.Structure):
        _fields_ = [('arg', ctypes.c_uint), ('op', ctypes.c_int),
                    ('a', ctypes.c_uint64), ('b', ctypes.c_uint64)]

    library = ctypes.CDLL('libseccomp.so.2', use_errno=True)
    library.seccomp_init.argtypes = [ctypes.c_uint32]
    library.seccomp_init.restype = ctypes.c_void_p
    library.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    library.seccomp_syscall_resolve_name.restype = ctypes.c_int
    library.seccomp_rule_add_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
        ctypes.c_int, ctypes.c_uint, ctypes.POINTER(Compare)]
    library.seccomp_rule_add_array.restype = ctypes.c_int
    library.seccomp_load.argtypes = [ctypes.c_void_p]
    library.seccomp_load.restype = ctypes.c_int
    library.seccomp_release.argtypes = [ctypes.c_void_p]
    context = library.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError('Cannot create the additional outbound restriction.')
    try:
        def deny(name, comparisons):
            number = library.seccomp_syscall_resolve_name(name.encode('ascii'))
            if number < 0:
                raise RuntimeError(f'Cannot resolve syscall {name}.')
            result = library.seccomp_rule_add_array(context, 0x50000 | errno.EPERM,
                number, len(comparisons), (Compare * len(comparisons))(*comparisons))
            if result:
                raise RuntimeError(f'Cannot restrict {name}: {result}.')

        deny('connect', [])
        for family in (socket.AF_INET, socket.AF_INET6):
            for kind in (2, 3, 4, 5, 6, 10):
                deny('socket', [Compare(0, 4, int(family), 0), Compare(1, 7, 0xf, kind)])
        for family in (17, 44):  # AF_PACKET, AF_XDP
            deny('socket', [Compare(0, 4, family, 0)])
        if library.seccomp_load(context):
            raise RuntimeError('Cannot activate the additional outbound restriction.')
    finally:
        library.seccomp_release(context)
    probes = {}
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            descriptor = socket.socket(family, socket.SOCK_DGRAM)
        except OSError as error:
            assert error.errno == errno.EPERM
            probes[f'datagram_{family.name}'] = 'EPERM'
        else:
            descriptor.close()
            raise AssertionError('The outbound datagram restriction was ineffective.')
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as descriptor:
        try:
            descriptor.connect(('127.0.0.1', 9))
        except OSError as error:
            assert error.errno == errno.EPERM
            probes['connect'] = 'EPERM'
        else:
            raise AssertionError('The outbound connect restriction was ineffective.')
    print('EGRESS_FILTER_ACTIVE ' + json.dumps(probes, sort_keys=True), flush=True)


class Zotero:
    def __init__(self, binary, root):
        self.binary, self.root = binary, root
        root.mkdir()
        (root / 'profile').mkdir()
        (root / 'data').mkdir()
        with socket.socket() as available:
            available.bind(('127.0.0.1', 0))
            self.port = available.getsockname()[1]
        preferences = {
            'extensions.zotero.useDataDir': True,
            'extensions.zotero.dataDir': str(root / 'data'),
            'extensions.zotero.httpServer.enabled': True,
            'extensions.zotero.httpServer.localAPI.enabled': True,
            'extensions.zotero.httpServer.port': self.port,
            'extensions.zotero.sync.autoSync': False,
            'extensions.zotero.automaticScraperUpdates': False,
            'extensions.zotero.firstRun2': False,
            'extensions.zotero.firstRunGuidance': False,
            'extensions.update.enabled': False,
            'app.update.auto': False, 'app.update.enabled': False,
            'toolkit.telemetry.enabled': False,
            'datareporting.policy.dataSubmissionEnabled': False,
            'network.proxy.type': 0,
        }
        (root / 'profile' / 'user.js').write_text(''.join(
            f'user_pref({json.dumps(key)}, {json.dumps(value)});\n'
            for key, value in preferences.items()), encoding='utf-8')
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.process, self.log = None, None
        self.starts, self.stops = 0, []

    def request(self, path, body=None, *, content_type='text/plain'):
        request = urllib.request.Request(f'http://127.0.0.1:{self.port}' + path, body,
            headers={'Content-Type': content_type, 'X-Zotero-Connector-API-Version': '3',
                     'Zotero-API-Version': '3'})
        with self.opener.open(request, timeout=20) as response:
            result = response.read(MAX_REPLY + 1)
            assert len(result) <= MAX_REPLY and response.status in (200, 201)
            return result

    def start(self):
        assert self.process is None
        self.starts += 1
        environment = os.environ.copy()
        environment['MOZ_HEADLESS'] = '1'
        for name in tuple(environment):
            if name.casefold() in ('http_proxy', 'https_proxy', 'all_proxy'):
                environment.pop(name)
        self.log = (self.root / f'launch-{self.starts}.log').open('w', encoding='utf-8')
        self.process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
            '--child', str(self.binary), str(self.root / 'profile')],
            env=environment, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f'Zotero exited with {self.process.returncode}; see launch log.')
            try:
                self.request('/api/users/0/items')
                break
            except OSError:
                time.sleep(.25)
        else:
            raise TimeoutError('Actual Zotero did not open its configured local API.')
        assert 'EGRESS_FILTER_ACTIVE' in (
            self.root / f'launch-{self.starts}.log').read_text(encoding='utf-8')
        # The local API can answer before bundled translators finish loading.
        # The real Connector readiness call awaits Zotero.Translators.init().
        translators = json.loads(self.request('/connector/getTranslators', b'{}',
                                              content_type='application/json'))
        assert {'RIS', 'CSL JSON'} <= {row['label'] for row in translators}

    def stop(self):
        if self.process is not None:
            if self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait(timeout=5)
            self.stops.append(self.process.returncode)
            self.process = None
            self.log.close()
            self.log = None


def check_private(payload, sources, app):
    for forbidden in (PRIVATE, str(app.root), *(row['marker'] for row in sources),
                      *(row['asset'] for row in sources)):
        assert forbidden.encode('utf-8') not in payload


def roundtrip(app, output, phase, origin, format, payload, expected, sources):
    from carr_library.citations import csl
    from carr_library.citations.word_transport import (
        CitationCluster, CitationRequest, render_interchange,
    )
    from carr_library.ui.academic_library_dialog import AcademicController

    check_private(payload, sources, app)
    workspace = app.create_workspace(f'{phase} returned {origin} to {format}')
    controller = AcademicController(app, workspace)
    preview = controller.preview(payload, format)
    assert len(preview.entries) == 2 and controller.list() == ()
    result = controller.import_selected(preview, (0, 1))
    rows = controller.list()
    assert len(result.imported_ids) == len({row.id for row in rows}) == 2
    assert {(row.edition, row.year) for row in rows} == expected
    for row in rows:
        assert row.title == TITLE and row.authors == AUTHORS and row.item_type == 'book'
        assert row.edition_id is None and not row.notes
    assert app.browse(workspace) == ()
    from carr_library.application import LibraryApp
    assert AcademicController(LibraryApp(app.root), workspace).list() == rows
    details = {'reference_count': 2, 'edition_years': sorted(expected),
        'private_notes_excluded': True, 'external_ids_create_no_source_links': True,
        'reopened_equal': True}
    if format == 'csl-json':
        records = json.loads(payload)
        before = json.dumps(records, ensure_ascii=False, sort_keys=True)
        rendered = csl.render(records, style='apa', locale='uk-UA')
        assert len(rendered.entries) == 2
        for edition, year in expected:
            assert any(edition in item and year in item for item in rendered.entries)
        directory = output / f'{phase}-{origin}-word-format'
        directory.mkdir()
        clusters = tuple(CitationCluster((CitationRequest(row['id']),),
            sha256(f'{phase}-{origin}-{i}'.encode('utf-8')).hexdigest()[:32])
            for i, row in enumerate(records))
        wire = render_interchange(records, style='apa', locale='uk-UA',
                                  citations=clusters, directory=directory)
        assert wire['references'] == records and len(wire['bibliography']) == 2
        assert len(wire['citations']) == 2
        assert json.dumps(records, ensure_ascii=False, sort_keys=True) == before
        details.update(csl_processor='citeproc-js ' + rendered.processor_package_version,
            bibliography=list(rendered.entries), word_format_child='PASS',
            native_word='NOT_RUN: no Windows/Word COM runtime')
    return details


def exchange(app, workspace, controller, binary, output, phase, sources, *, catalog=False):
    expected = {(row.edition, row.year) for row in controller.list()}
    zotero = Zotero(binary, output / f'zotero-{phase}')
    observed, persistence = {}, {}
    try:
        zotero.start()
        assert json.loads(zotero.request('/api/users/0/items')) == []
        payloads = {format: controller.export(format=format).encode('utf-8')
                    for format in ('ris', 'csl-json')}
        if catalog:
            payloads.update({f'catalog-{format}': app.export_bibliography(
                workspace, format=format).encode('utf-8') for format in ('ris', 'csl-json')})
        for origin, payload in payloads.items():
            check_private(payload, sources, app)
            (output / f'{phase}-{origin}-input.txt').write_bytes(payload)
            imported = zotero.request('/connector/import?session=' + phase + '-' + origin, payload)
            (output / f'{phase}-{origin}-zotero-import.json').write_bytes(imported)
            records = json.loads(imported)
            assert len(records) == 2 and len({row['key'] for row in records}) == 2
            keys = ','.join(row['key'] for row in records)
            paths = [f'/api/users/0/items?itemKey={keys}&format={format}'
                     for format in ('ris', 'csljson')]
            returned = dict(zip(('ris', 'csl-json'), (zotero.request(path) for path in paths)))
            for format, result in returned.items():
                (output / f'{phase}-{origin}-returned.{format}').write_bytes(result)
                persistence[paths[0 if format == 'ris' else 1]] = result
            if origin.startswith('catalog-'):
                rows = json.loads(returned['csl-json'])
                observed[origin] = {'status': 'FAIL_EDITION_MAPPING',
                    'expected_editions': sorted(row['edition'] for row in sources),
                    'observed': [{'type': row['type'], 'edition': row.get('edition'),
                                  'note': row.get('note')} for row in rows],
                    'meaning': 'Generic catalog metadata is not a lossless Zotero edition route.'}
                assert {row.get('edition') for row in rows} != {row['edition'] for row in sources}
            else:
                assert all(row['itemType'] == 'book' and row['title'] == TITLE for row in records)
                assert {(row['edition'], row['date']) for row in records} == expected
                observed[origin] = {format: roundtrip(app, output, phase, origin, format,
                    result, expected, sources) for format, result in returned.items()}
        # This is deliberately process termination/restart, not a claimed UI save/close.
        zotero.stop()
        zotero.start()
        for path, before in persistence.items():
            assert zotero.request(path) == before
        observed['persistence'] = {'exports_equal_after_process_restart': len(persistence),
                                  'shutdown': 'owned process group SIGTERM; not a graceful UI close'}
    finally:
        zotero.stop()
    observed['runtime'] = {'starts': zotero.starts, 'exit_codes': zotero.stops,
                          'outbound_restriction_probes': 'PASS each launch'}
    write_json(output / f'{phase}-exchange.json', observed)
    print(json.dumps({'phase': phase, 'typed_book_exchange': 'PASS',
                      'restart_exports_equal': len(persistence)}), flush=True)
    return observed


def qualify(binary, output):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup
    from carr_library.ui.academic_library_dialog import AcademicController

    output.mkdir(parents=True, exist_ok=False)
    ini = configparser.ConfigParser()
    ini.read(binary.parent / 'app' / 'application.ini')
    assert ini['App']['Name'] == 'Zotero'
    report = {'started_utc': datetime.now(timezone.utc).isoformat(),
        'source_identity': source_identity(),
        'runtime': dict(ini['App']), 'runtime_binary_sha256': digest(binary),
        'source_execution': 'ordinary services/controllers from checkout; application not installed',
        'native_word': 'NOT_RUN: Linux host has no licensed Windows/Word COM runtime',
        'D13_B': 'NOT_ADJUDICATED: actual Zotero bridge qualified; Word is optional under original V3-08'}
    app = LibraryApp(output / 'original-library')
    workspace = app.create_workspace('Основна бібліотека — two editions')
    isolated = app.create_workspace('Independent empty library')
    topic = app.create_topic(workspace, 'Точні джерела')
    controller = AcademicController(app, workspace)
    sources = []
    originals = output / 'originals'
    originals.mkdir()
    for number, edition in enumerate(('Перше', 'Друге')):
        marker = f'EXACT_SOURCE_TEXT_{number}_STAYS_LOCAL'
        file = originals / f'джерело-{number}-Štúdia.txt'
        file.write_text(marker + '. Оригінал не змінюється.\n', encoding='utf-8')
        imported = app.import_file(workspace, file, title=TITLE, authors=AUTHORS,
            language='uk', edition=edition, work_id='same-work', edition_id=f'edition-{number}')
        hit, = app.search(workspace, marker)
        assert hit.edition_id == imported['edition'] and hit.verified
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == marker
        app.save_hit(workspace, topic, hit.ref, hit.revision, PRIVATE)
        reference = controller.create(dict(title=TITLE, authors=AUTHORS, item_type='book',
            year='2026', edition=edition, edition_id=imported['edition'], notes=PRIVATE))
        sources.append({**imported, 'marker': marker, 'edition': edition,
            'edition_id': imported['edition'], 'reference_id': reference.id,
            'revision': hit.revision, 'quote': hit.quote, 'ref': hit.ref,
            'original_sha256': digest(file)})
    evidence_before = app.evidence(workspace, topic)
    report['initial'] = exchange(app, workspace, controller, binary, output, 'initial', sources,
                                 catalog=True)
    assert app.evidence(workspace, topic) == evidence_before and app.browse(isolated) == ()
    first = sources[0]
    prior = app.edition_metadata(workspace, first['edition_id'])
    new_revision = app.update_metadata(workspace, first['edition_id'], title=TITLE,
        edition='Третє, виправлене', expected_metadata=prior, selected_fields=('edition',))
    assert new_revision != first['revision']
    old_reference = controller.get(first['reference_id'])
    controller.update(old_reference, {'edition': 'Третє, виправлене', 'year': '2027'})
    fresh_hit, = app.search(workspace, first['marker'])
    assert fresh_hit.revision == new_revision and fresh_hit.quote == first['quote']
    assert app.copy(workspace, first['ref'], first['revision'], 'quote') == first['quote']
    assert app.evidence(workspace, topic) == evidence_before
    app.save_hit(workspace, topic, fresh_hit.ref, fresh_hit.revision, PRIVATE)
    evidence_after = app.evidence(workspace, topic)
    assert len(evidence_after) == 3
    for source in sources:
        assert digest(app.assets.resolve(source['asset'])) == source['original_sha256']
    expected_references = controller.list()
    expected_exports = {format: controller.export(format=format) for format in ('ris', 'csl-json')}
    checksum = app.backup(output / 'backup.zip')
    app.root.rename(output / 'detached-original-library')
    originals.rename(output / 'detached-originals')
    assert not app.root.exists() and not originals.exists()
    restored_root = output / 'Відновлено — Štúdia'
    restore_backup(output / 'backup.zip', restored_root, checksum)
    restored = LibraryApp(restored_root)
    restored_controller = AcademicController(restored, workspace)
    assert restored_controller.list() == expected_references
    assert restored.evidence(workspace, topic) == evidence_after
    assert restored.browse(isolated) == ()
    for format, before in expected_exports.items():
        assert restored_controller.export(format=format) == before
    for source in sources:
        assert digest(restored.assets.resolve(source['asset'])) == source['original_sha256']
        # A transient search-selection token deliberately does not survive a
        # LibraryApp reopen. Reauthenticate the durable saved evidence instead.
        try:
            restored.copy(workspace, source['ref'], source['revision'], 'quote')
        except ValueError as error:
            assert 'Select a result in the active library again.' in str(error)
        else:
            raise AssertionError('A transient search token survived restore.')
        historical, = (row for row in restored.evidence(workspace, topic)
            if row.anchor.identity.edition_id == source['edition_id']
            and row.anchor.identity.revision == source['revision'])
        assert historical.anchor.quote == source['quote']
        assert historical.anchor.metadata.edition == source['edition']
        assert restored.get_notebook_hit(workspace, topic,
            historical.evidence_id).evidence == historical
    restored_hit, = restored.search(workspace, first['marker'])
    assert restored_hit.revision == new_revision
    report['restored'] = exchange(restored, workspace, restored_controller, binary,
                                  output, 'restored', sources)
    assert restored.evidence(workspace, topic) == evidence_after
    report['source_evidence'] = {'status': 'PASS', 'source_editions': 2,
        'saved_evidence_records': 3, 'historical_and_current_revisions_distinct': True,
        'metadata_revision_before': first['revision'], 'metadata_revision_after': new_revision,
        'originals_detached_before_restore': True, 'assets_sha256_verified': 2,
        'saved_evidence_equal_after_restore': True, 'independent_library_empty': True,
        'transient_search_tokens_rejected_after_restore': True,
        'historical_source_mapping': [{'edition_id': row.anchor.identity.edition_id,
            'revision': row.anchor.identity.revision, 'edition_label': row.anchor.metadata.edition,
            'asset_sha256': row.anchor.identity.asset_sha256,
            'quote_sha256': sha256(row.anchor.quote.encode('utf-8')).hexdigest(),
            'locator': asdict(row.anchor.locator)} for row in evidence_after],
        'backup_sha256': checksum,
        'references': [asdict(row) for row in expected_references]}
    # Private notes are tested, but do not replicate them into the summary artifact.
    for row in report['source_evidence']['references']:
        row['notes'] = '[retained locally; excluded from all exchange payloads]'
    assert source_identity() == report['source_identity'], 'Tested source changed during the run.'
    report['finished_utc'] = datetime.now(timezone.utc).isoformat()
    report['status'] = 'PASS_SCOPED_ZOTERO_QUALIFICATION'
    write_json(output / 'report.json', report)
    print(json.dumps({'status': report['status'], 'D13_B': report['D13_B']},
                      ensure_ascii=False), flush=True)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--child':
        binary, profile = (Path(value).resolve(strict=True) for value in sys.argv[2:])
        deny_outbound_connections()
        os.execv(binary, [str(binary), '-app', str(binary.parent / 'app' / 'application.ini'),
            '-no-remote', '-profile', str(profile), '-headless', '-ZoteroDebugText'])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zotero-binary', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    qualify(options.zotero_binary.resolve(strict=True), options.output.absolute())


if __name__ == '__main__':
    main()

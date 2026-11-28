"""Real local Git commits and wheel archives for source/artifact identity."""
import base64
import csv
from hashlib import sha1, sha256
import importlib.util
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('source_wheel_probe', ROOT / 'packaging/source_wheel.py')
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


def git(repo, *args):
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_AUTHOR_NAME='Synthetic Test', GIT_AUTHOR_EMAIL='test@example.invalid',
                       GIT_COMMITTER_NAME='Synthetic Test', GIT_COMMITTER_EMAIL='test@example.invalid')
    return subprocess.check_output(['git', '-C', str(repo), *args], env=environment).decode().strip()


@pytest.fixture
def source(tmp_path):
    repo = tmp_path / 'source repo'
    repo.mkdir()
    git(repo, 'init', '-q')
    project = repo / 'carr-library'
    package = project / 'src/fixture_app'
    package.mkdir(parents=True)
    (project / 'pyproject.toml').write_text('''[project]
name = "fixture-application"
version = "1.0"
license-files = ["LICENSE"]
[project.scripts]
fixture-app = "fixture_app:main"
[tool.setuptools]
packages = ["fixture_app"]
package-dir = {"" = "src"}
[tool.setuptools.package-data]
"*" = ["*.sql", "*.md"]
''', encoding='utf-8')
    (project / 'LICENSE').write_text('Synthetic permissive license.\n')
    (package / '__init__.py').write_text('def main():\n    return "source version one"\n')
    (package / 'schema.sql').write_text('CREATE TABLE evidence (id INTEGER PRIMARY KEY);\n')
    (package / 'README.md').write_text('Synthetic source documentation.\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Synthetic source v1')
    first = git(repo, 'rev-parse', 'HEAD')
    payload = {f'fixture_app/{path.name}': path.read_bytes() for path in package.iterdir()}
    payload.update({
        'fixture_application-1.0.dist-info/METADATA': b'Metadata-Version: 2.4\nName: fixture-application\nVersion: 1.0\n',
        'fixture_application-1.0.dist-info/WHEEL': b'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        'fixture_application-1.0.dist-info/entry_points.txt': b'[console_scripts]\nfixture-app = fixture_app:main\n',
        'fixture_application-1.0.dist-info/licenses/LICENSE': (project / 'LICENSE').read_bytes(),
    })
    (package / '__init__.py').write_text('def main():\n    return "source version two"\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Synthetic source v2, same release version')
    second = git(repo, 'rev-parse', 'HEAD')
    return repo, first, second, payload


def wheel(tmp_path, payload, *, record_mutation=None, extra=None):
    path = tmp_path / 'fixture_application-1.0-py3-none-any.whl'
    record = 'fixture_application-1.0.dist-info/RECORD'
    rows = [[name, 'sha256=' + base64.urlsafe_b64encode(sha256(data).digest()).decode().rstrip('='),
             str(len(data))] for name, data in payload.items()]
    rows.append([record, '', ''])
    if record_mutation:
        record_mutation(rows)
    output = io.StringIO(newline='')
    csv.writer(output, lineterminator='\n').writerows(rows)
    with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
        for name, data in payload.items():
            # Keep deliberately unsafe raw names on Windows too; ZipInfo's
            # constructor otherwise changes backslashes before RECORD checks.
            info = ZipInfo('fixture-placeholder')
            info.filename = info.orig_filename = name
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
        archive.writestr(record, output.getvalue().encode())
        if extra:
            archive.writestr(*extra)
    return path


def test_exact_historical_commit_verified_independently_of_checkout_head(source, tmp_path):
    repo, first, second, payload = source
    candidate = wheel(tmp_path, payload)
    assert git(repo, 'rev-parse', 'HEAD') == second

    evidence = verifier.verify_application_wheel(candidate, repo, first)

    assert evidence['source_commit'] == first
    assert evidence['source_tree'] == git(repo, 'rev-parse', first + '^{tree}')
    assert evidence['source_tree'] != git(repo, 'rev-parse', second + '^{tree}')
    assert evidence['wheel_sha256'] == sha256(candidate.read_bytes()).hexdigest()
    assert evidence['required_runtime_files'] == 2
    assert evidence['payload_files'] == 3


def test_same_version_stale_wheel_cannot_be_labeled_as_new_commit(source, tmp_path):
    repo, first, second, payload = source
    candidate = wheel(tmp_path, payload)
    with pytest.raises(ValueError, match='differs from committed source'):
        verifier.verify_application_wheel(candidate, repo, second)
    payload['fixture_app/__init__.py'] = (repo / 'carr-library/src/fixture_app/__init__.py').read_bytes()
    assert verifier.verify_application_wheel(wheel(tmp_path, payload), repo, second)['source_commit'] == second


@pytest.mark.parametrize('missing', ['fixture_app/__init__.py', 'fixture_app/schema.sql'])
def test_required_runtime_file_cannot_be_omitted_with_updated_record(source, tmp_path, missing):
    repo, first, _, payload = source
    del payload[missing]
    with pytest.raises(ValueError, match='missing committed runtime files'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, first)


def test_modified_runtime_and_data_rejected_even_with_valid_record(source, tmp_path):
    repo, first, _, payload = source
    for name in ('fixture_app/__init__.py', 'fixture_app/README.md'):
        changed = dict(payload, **{name: b'not the committed bytes\n'})
        with pytest.raises(ValueError, match='differs from committed source'):
            verifier.verify_application_wheel(wheel(tmp_path, changed), repo, first)


@pytest.mark.parametrize(('missing', 'reason'), [
    ('fixture_app/README.md', 'missing committed package files'),
    ('fixture_application-1.0.dist-info/licenses/LICENSE', 'missing declared license files')])
def test_declared_documentation_and_license_cannot_be_omitted(source, tmp_path, missing, reason):
    repo, first, _, payload = source
    del payload[missing]
    with pytest.raises(ValueError, match=reason):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, first)


@pytest.mark.parametrize('extra', ['fixture_app/extra.py', 'undeclared_package/__init__.py',
    'fixture_application-1.0.data/scripts/extra.py', 'other-1.0.dist-info/METADATA'])
def test_undeclared_payload_rejected_despite_complete_record(source, tmp_path, extra):
    repo, first, _, payload = source
    payload[extra] = b'not a declared source file\n'
    with pytest.raises(ValueError, match='Undeclared'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, first)


@pytest.mark.parametrize('extra', ['fixture_app/../escaped.py', 'fixture_app\\alias.py',
    'fixture_app/SCHEMA.sql', 'fixture_app/schema.sql.', 'fixture_app/__pycache__/cached.pyc'])
def test_path_alias_and_bytecode_rejected(source, tmp_path, extra):
    repo, first, _, payload = source
    payload[extra] = b'not safe payload\n'
    candidate = wheel(tmp_path, payload)
    with ZipFile(candidate) as archive:
        assert extra in {info.orig_filename for info in archive.infolist()}, (
            'The malicious raw ZIP name must survive fixture construction.')
    with pytest.raises(ValueError, match='path|bytecode'):
        verifier.verify_application_wheel(candidate, repo, first)


def test_duplicate_zip_member_rejected(source, tmp_path):
    repo, first, _, payload = source
    with pytest.warns(UserWarning, match='Duplicate name'):
        candidate = wheel(tmp_path, payload, extra=('fixture_app/__init__.py', b'duplicate'))
    with pytest.raises(ValueError, match='Duplicate or aliased'):
        verifier.verify_application_wheel(candidate, repo, first)


def test_zip_symlink_rejected(source, tmp_path):
    repo, first, _, payload = source
    symlink = ZipInfo('fixture_app/link')
    symlink.create_system = 3
    symlink.external_attr = 0o120777 << 16
    candidate = wheel(tmp_path, payload, extra=(symlink, '../outside'))
    with pytest.raises(ValueError, match='regular'):
        verifier.verify_application_wheel(candidate, repo, first)


@pytest.mark.parametrize('mutation', [lambda rows: rows.pop(0),
    lambda rows: rows.append(rows[0]), lambda rows: rows[0].__setitem__(1, 'sha256=wrong')])
def test_record_must_be_complete_unique_and_correct(source, tmp_path, mutation):
    repo, first, _, payload = source
    with pytest.raises(ValueError, match='RECORD'):
        verifier.verify_application_wheel(wheel(tmp_path, payload, record_mutation=mutation), repo, first)


@pytest.mark.parametrize('identity', ['HEAD', '01234567', '0' * 40])
def test_commit_identity_must_resolve_exactly_and_locally(source, tmp_path, identity):
    repo, _, _, payload = source
    with pytest.raises(ValueError, match='commit'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, identity)


def test_metadata_identity_and_entry_points_are_bound_to_committed_project(source, tmp_path):
    repo, first, _, payload = source
    metadata = 'fixture_application-1.0.dist-info/METADATA'
    for content in (b'Name: wrong-project\nVersion: 1.0\n',
                    b'Name: fixture-application\nName: fixture-application\nVersion: 1.0\n',
                    b'Name: fixture-application\nVersion: 2.0\n'):
        changed = dict(payload, **{metadata: content})
        with pytest.raises(ValueError, match='METADATA'):
            verifier.verify_application_wheel(wheel(tmp_path, changed), repo, first)
    payload['fixture_application-1.0.dist-info/entry_points.txt'] = b'[console_scripts]\nfixture-app = wrong:main\n'
    with pytest.raises(ValueError, match='entry points'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, first)


def test_actual_sdist_keeps_ci_helpers_and_runtime_without_private_payloads(tmp_path, record_property):
    # Copy only tracked public sources. Never build alongside a user's models,
    # books, recordings or a previous egg-info manifest in their checkout.
    tracked = subprocess.check_output(
        ['git', 'ls-files', '-z', '--', '.'], cwd=ROOT, timeout=30,
    ).decode('utf-8').split('\0')[:-1]
    assert 0 < len(tracked) < 10000
    with TemporaryDirectory(prefix='carr-sdist-', dir=tmp_path) as directory:
        project = Path(directory) / 'source'
        project.mkdir()
        total = 0
        for name in tracked:
            relative = Path(name)
            assert not relative.is_absolute() and '..' not in relative.parts
            source_path = ROOT / relative
            info = source_path.lstat()
            assert stat.S_ISREG(info.st_mode), name
            total += info.st_size
            assert total <= 64 * 1024 * 1024
            destination = project / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, destination)

        configuration = tomllib.loads((project / 'pyproject.toml').read_text('utf-8'))
        admitted, _ = verifier._inventory(
            configuration, {f'carr-library/{name}': None for name in tracked},
        )
        required = {name.removeprefix('carr-library/') for name in admitted.values()}
        required.update(configuration['project']['license-files'])
        required.update({
            'scripts/ci_check.py',
            'scripts/ocr_catalog_smoke.py',
            'scripts/windows_academic_smoke.py',
            'scripts/windows_audio_smoke.py',
            'scripts/windows_installer_launchers_smoke.py',
            'scripts/windows_ocr_languages_smoke.py',
            'scripts/windows_v3_reading_smoke.py',
            'bootstrap/semantic_compat/test_probe.py',
            'bootstrap/semantic_compat/probe.py',
            'src/carr_library/extract/ocr-model-catalog.json',
        })
        required.update(name for name in tracked
                        if name.startswith('scripts/') and name.endswith('.py'))
        assert required <= set(tracked)

        # Synthetic untracked payloads exercise the real manifest exclusion;
        # they contain no user data and are removed with this temporary tree.
        excluded = {
            'private-books/synthetic-private.txt',
            'models/synthetic-model.safetensors',
            'audio-renders/synthetic-output.wav',
            'scripts/synthetic-recording.wav',
            'scripts/__pycache__/synthetic.pyc',
            'bootstrap/semantic_compat/synthetic-model.onnx',
            'src/carr_library/audio/synthetic-recording.wav',
        }
        for name in excluded:
            destination = project / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b'Synthetic exclusion fixture.\n')
        environment = dict(os.environ, PIP_NO_INDEX='1', PYTHONNOUSERSITE='1')
        with (project / 'build.log').open('wb+') as log:
            result = subprocess.run(
                [sys.executable, '-I', '-c',
                 'from setuptools.build_meta import build_sdist; build_sdist("dist")'],
                cwd=project, env=environment, stdout=log, stderr=subprocess.STDOUT,
                timeout=90, check=False,
            )
            log.seek(max(0, log.tell() - 8000))
            assert result.returncode == 0, log.read().decode('utf-8', errors='replace')
        archives = list((project / 'dist').glob('*.tar.gz'))
        assert len(archives) == 1
        assert archives[0].stat().st_size <= 16 * 1024 * 1024
        with tarfile.open(archives[0], 'r:gz') as archive:
            members = archive.getmembers()
            assert len(members) < 10000
            assert sum(member.size for member in members) <= 64 * 1024 * 1024
            assert all(member.isdir() or member.isfile() for member in members)
            names = {member.name.partition('/')[2] for member in members if member.isfile()}
            assert required <= names, sorted(required - names)
            assert not excluded.intersection(names)
            for member in members:
                name = member.name.partition('/')[2]
                if name in required:
                    assert archive.extractfile(member).read() == (project / name).read_bytes(), name


        # A source archive intentionally contains development helpers. Building
        # the installed wheel from that same manifest must admit only declared
        # packages/data, even after egg-info has recorded the wider sdist tree.
        with (project / 'wheel-build.log').open('wb+') as log:
            result = subprocess.run(
                [sys.executable, '-I', '-c',
                 'from setuptools.build_meta import build_wheel; build_wheel("wheels")'],
                cwd=project, env=environment, stdout=log, stderr=subprocess.STDOUT,
                timeout=90, check=False,
            )
            log.seek(max(0, log.tell() - 8000))
            assert result.returncode == 0, log.read().decode('utf-8', errors='replace')
        wheels = list((project / 'wheels').glob('*.whl'))
        assert len(wheels) == 1
        with ZipFile(wheels[0]) as archive:
            runtime_names = {name for name in archive.namelist()
                             if '.dist-info/' not in name and not name.endswith('/')}
            assert runtime_names == set(admitted), sorted(runtime_names.symmetric_difference(admitted))
            for destination, source_name in admitted.items():
                assert archive.read(destination) == (project / source_name.removeprefix('carr-library/')).read_bytes()
            assert not excluded.intersection(archive.namelist())


        # Install this genuinely built wheel into a separate host prefix. The
        # helpers remain data, so existing package-origin counts do not change.
        import json
        repository = Path(git(ROOT, 'rev-parse', '--show-toplevel'))
        source_commit = git(ROOT, 'rev-parse', 'HEAD')
        checked = verifier.verify_application_wheel(wheels[0], repository, source_commit)
        assert checked['source_commit'] == source_commit
        prefix = Path(directory) / 'installed-host'
        with (project / 'host-install.log').open('wb+') as log:
            result = subprocess.run(
                [sys.executable, '-I', '-B', '-m', 'pip', '--isolated', 'install',
                 '--no-index', '--no-deps', '--no-compile', '--ignore-installed',
                 '--disable-pip-version-check', '--no-input', '--prefix', str(prefix),
                 str(wheels[0])],
                cwd=project, env=environment, stdout=log, stderr=subprocess.STDOUT,
                timeout=90, check=False,
            )
            log.seek(max(0, log.tell() - 8000))
            assert result.returncode == 0, log.read().decode('utf-8', errors='replace')
        data_root = prefix / 'share/resonance-maintenance'
        expected_paths = set(_MAINTENANCE_HELPER_SOURCES.values())
        actual_paths = {path.relative_to(data_root).as_posix()
                        for path in data_root.rglob('*') if path.is_file()}
        assert actual_paths == expected_paths
        for relative in expected_paths:
            installed = data_root / relative
            assert stat.S_ISREG(installed.lstat().st_mode) and not installed.is_symlink()
            assert installed.read_bytes() == (project / relative).read_bytes()

        # Load the actual installed maintenance module in a fresh interpreter.
        # Its unchanged HERE fallbacks must select only those installed bytes.
        code = r'''
import hashlib, importlib.util, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
expected = json.loads(sys.argv[2])
path = root / 'packaging/windows_installer/maintenance.py'
spec = importlib.util.spec_from_file_location('installed_maintenance_fixture', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert set(module.HELPERS) == set(expected)
rows = {}
for name, source in module.HELPERS.items():
    assert source == root / expected[name]
    rows[name] = {'source': source.relative_to(root).as_posix(),
                  'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
assert pathlib.Path(module.lease_module.__file__) == module.HELPERS['installation_lease.py']
assert pathlib.Path(module.verifier.__file__) == module.HELPERS['bundle_verifier.py']
assert pathlib.Path(module.upgrade_protocol.__file__) == module.HELPERS['managed_installation.py']
assert module.process_source == module.HELPERS['windows_job.py']
process_api = module._process_api()
for item, source in ((process_api.JobProcess, 'windows_job.py'),
                     (process_api.pending_cleanup, 'cleanup.py'),
                     (process_api.AudioCleanupPending, 'capture_types.py')):
    loaded = sys.modules[item.__module__]
    assert pathlib.Path(loaded.__file__) == module.HELPERS[source]
actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
assert actual == set(expected.values())
print(json.dumps({'helpers': rows, 'helper_count': len(rows)}, sort_keys=True))
'''
        raw = subprocess.check_output(
            [sys.executable, '-I', '-B', '-c', code, str(data_root),
             json.dumps(_MAINTENANCE_HELPER_SOURCES, sort_keys=True)],
            cwd=project, env=environment, timeout=30,
        )
        assert len(raw) <= 16384
        loaded = json.loads(raw)
        assert loaded['helper_count'] == 7
        for name, relative in _MAINTENANCE_HELPER_SOURCES.items():
            assert loaded['helpers'][name] == {
                'source': relative, 'sha256': sha256((project / relative).read_bytes()).hexdigest()}
        package_only = tomllib.loads((project / 'pyproject.toml').read_text('utf-8'))
        del package_only['tool']['setuptools']['data-files']
        _, package_required = verifier._inventory(
            package_only, {f'carr-library/{name}': None for name in tracked})
        assert checked['required_runtime_files'] == len(package_required)
        record_property('installed_maintenance_helpers', json.dumps({
            'source_commit': source_commit, 'wheel_sha256': checked['wheel_sha256'],
            'helper_count': loaded['helper_count'], 'helpers': loaded['helpers'],
            'scope': 'Actual offline prefix installation and unchanged maintenance module loading; no native setup process executed.',
        }, sort_keys=True))


def _git_blob_identity(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def test_development_version_matches_package_and_build_metadata():
    import carr_library
    from packaging.version import Version
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    version = project['project']['version']
    assert version == carr_library.__version__ == '0.2.0.dev3'
    assert Version(version).is_devrelease
    assert Version(version) > Version('0.2.0.dev2')


@pytest.mark.parametrize('prefix,count,original_blob', [
    ('windows', 17, '35ea070d13a7d9ed4b097215a5b02353e742711a'),
    ('windows-semantic', 53, 'd899c6fffe7452412ef05e42f1f840c47e4cfa99'),
], ids=['base-17', 'semantic-53'])
def test_development_sbom_relabels_only_root_identity_and_document_revision(
        prefix, count, original_blob):
    import json
    import carr_library
    path = ROOT / 'packaging' / (prefix + '-sbom.cdx.json')
    raw = path.read_bytes()
    document = json.loads(raw)
    if prefix == 'windows-semantic':
        # Bind the separately reviewed FULL extension, then reconstruct the
        # unchanged 53-dependency baseline checked below. These additions are
        # intentional; they are not a side effect of the development relabel.
        # First bind this exact reviewed detector extension. Reconstruct the
        # previous FULL56 bytes before their independent historical oracles.
        assert _git_blob_identity(raw) == 'f51145317865f100341421b517c13061000f5c12'
        assert document['version'] == 6 and len(document['components']) == 57
        detector_ref = 'carr-ocr-py3langid@0.4.0'
        document['components'] = [row for row in document['components']
                                  if row['bom-ref'] != detector_ref]
        document['dependencies'] = [row for row in document['dependencies']
                                    if row['ref'] != detector_ref]
        detector_root = next(row for row in document['dependencies']
                             if row['ref'] == document['metadata']['component']['bom-ref'])
        detector_root['dependsOn'] = [
            ref for ref in detector_root['dependsOn'] if ref != detector_ref]
        document['metadata']['properties'] = [
            row for row in document['metadata']['properties']
            if row['name'] != 'carr:automatic-ocr-addition']
        document['version'] = 5
        raw = (json.dumps(document, indent=2) + '\n').encode('utf-8')
        assert _git_blob_identity(raw) == 'f5fe6bfc73b2d9d65bbe1155663ac3fb98fa6cfb'
        assert document['version'] == 5
        assert len(document['components']) == 56
        additions = {'carr-word-comtypes@1.5.0', 'carr-trusted-tuf@7.0.1',
                     'carr-trusted-securesystemslib@1.6.0'}
        document['components'] = [row for row in document['components']
                                  if row['bom-ref'] not in additions]
        document['dependencies'] = [row for row in document['dependencies']
                                    if row['ref'] not in additions]
        original_root = next(row for row in document['dependencies']
                             if row['ref'] == document['metadata']['component']['bom-ref'])
        original_root['dependsOn'] = [
            ref for ref in original_root['dependsOn'] if ref not in additions]
        document['metadata']['properties'] = [
            row for row in document['metadata']['properties']
            if row['name'] not in {'carr:word-addition', 'carr:trusted-client-additions'}]
        document['version'] = 4
        raw = (json.dumps(document, indent=2) + '\n').encode('utf-8')
    root = document['metadata']['component']
    assert document['version'] == 4
    assert root['version'] == carr_library.__version__
    assert root['bom-ref'] == 'universal-research-library-runtime-1@' + carr_library.__version__
    assert len(document['components']) == count
    assert sum(row['ref'] == root['bom-ref'] for row in document['dependencies']) == 1
    assert raw.count(carr_library.__version__.encode()) == 3
    # The entire prior dependency inventory, hashes, licenses, graph, serial
    # number and original generation timestamp remain exact. Only the root
    # association and document revision are changed; no uv rerun is implied.
    original = raw.replace(carr_library.__version__.encode(), b'0.2.0.dev1')
    original = original.replace(b'  "version": 4,\n', b'  "version": 3,\n', 1)
    assert _git_blob_identity(original) == original_blob


@pytest.mark.parametrize('relative,original_blob', [
    ('windows-cp311.lock', '5e906b9500636d4e580609b50af7c486de8058a0'),
    ('windows-semantic-cp311.lock', '3d2103dff105fd1acbfba5459aaa87225c2c53e1'),
    ('audio-runtime/source-lock.json', '53ab236497ca4644713a86714317198853ac9e17'),
], ids=['base-17-lock', 'semantic-53-lock', 'full-ffmpeg-9.1'])
def test_development_version_preserves_exact_runtime_input_pins(relative, original_blob):
    raw = (ROOT / 'packaging' / relative).read_bytes()
    if relative == 'windows-semantic-cp311.lock':
        # The approved FULL append must be exact; all original 53 pins remain
        # independently bound to their unchanged historical blob below.
        assert _git_blob_identity(raw) == 'e84f00e39ac0eedfb41a322fecaaf4fd88be1de7'
        raw, detector_marker, detector_pin = raw.rpartition(
            b'\n# FULL optional automatic OCR; pinned classifier, not recognition quality.\n')
        assert detector_marker
        assert detector_pin == (b'py3langid==0.4.0 \\\n'
                                b'    --hash=sha256:c25bd038147951ba3a89efe9ec12cc7d2116cb6f311ff8af84ade398a8bc0616\n')
        assert _git_blob_identity(raw) == 'bc0f6d53bd03efe70de25e481839094d5e50eb28'
        raw, marker, _ = raw.partition(
            b'\n# FULL offline Word COM client; does not install Microsoft Word.\n')
        assert marker
    assert _git_blob_identity(raw) == original_blob


_MAINTENANCE_HELPER_SOURCES = {
    'maintenance.py': 'packaging/windows_installer/maintenance.py',
    'bundle_verifier.py': 'packaging/install_windows.py',
    'installation_lease.py': 'src/carr_library/installation_lease.py',
    'managed_installation.py': 'src/carr_library/managed_installation.py',
    'windows_job.py': 'src/carr_library/audio/windows_job.py',
    'cleanup.py': 'src/carr_library/audio/cleanup.py',
    'capture_types.py': 'src/carr_library/audio/capture_types.py',
}


def _maintenance_declaration():
    result = {}
    for source in _MAINTENANCE_HELPER_SOURCES.values():
        directory = 'share/resonance-maintenance/' + Path(source).parent.as_posix()
        result.setdefault(directory, []).append(source)
    return result


def _data_files_table(declaration):
    import json
    return '\n[tool.setuptools.data-files]\n' + ''.join(
        json.dumps(destination) + ' = ' + json.dumps(sources) + '\n'
        for destination, sources in declaration.items())


def _helper_member(source):
    return 'fixture_application-1.0.data/data/share/resonance-maintenance/' + source


@pytest.fixture
def source_with_maintenance(source):
    repo, first, _, original_payload = source
    git(repo, 'checkout', '--detach', first)
    project = repo / 'carr-library'
    configuration = project / 'pyproject.toml'
    configuration.write_text(
        configuration.read_text(encoding='utf-8') + _data_files_table(_maintenance_declaration()),
        encoding='utf-8',
    )
    payload = dict(original_payload)
    for relative in _MAINTENANCE_HELPER_SOURCES.values():
        actual = (ROOT / relative).read_bytes()
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(actual)
        payload[_helper_member(relative)] = actual
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Declare the unchanged external maintenance helper sources')
    return repo, git(repo, 'rev-parse', 'HEAD'), payload


def test_exact_helper_data_is_source_bound_without_changing_package_runtime_count(
        source_with_maintenance, tmp_path):
    repo, commit, payload = source_with_maintenance
    candidate = wheel(tmp_path, payload)
    checked = verifier.verify_application_wheel(candidate, repo, commit)
    assert checked['source_commit'] == commit
    assert checked['required_runtime_files'] == 2
    assert checked['payload_files'] == 3 + 7
    for source in _MAINTENANCE_HELPER_SOURCES.values():
        with ZipFile(candidate) as archive:
            assert archive.read(_helper_member(source)) == (ROOT / source).read_bytes()


@pytest.mark.parametrize('name', tuple(_MAINTENANCE_HELPER_SOURCES))
def test_each_declared_helper_is_required_even_with_a_complete_rewritten_record(
        source_with_maintenance, tmp_path, name):
    repo, commit, payload = source_with_maintenance
    del payload[_helper_member(_MAINTENANCE_HELPER_SOURCES[name])]
    with pytest.raises(ValueError, match='missing committed package files'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, commit)


@pytest.mark.parametrize('name', tuple(_MAINTENANCE_HELPER_SOURCES))
def test_each_helper_payload_must_equal_its_committed_original(
        source_with_maintenance, tmp_path, name):
    repo, commit, payload = source_with_maintenance
    payload[_helper_member(_MAINTENANCE_HELPER_SOURCES[name])] = b'# foreign helper bytes\n'
    with pytest.raises(ValueError, match='differs from committed source'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, commit)


@pytest.mark.parametrize('change', [
    'extra-destination', 'missing-helper', 'duplicate-helper', 'foreign-source', 'scalar-list',
])
def test_other_data_file_recipes_cannot_grant_payload_authority(
        source_with_maintenance, tmp_path, change):
    repo, _, payload = source_with_maintenance
    declaration = _maintenance_declaration()
    key = 'share/resonance-maintenance/src/carr_library'
    if change == 'extra-destination':
        declaration['share/arbitrary-host-code'] = ['packaging/install_windows.py']
    elif change == 'missing-helper':
        declaration[key].pop()
    elif change == 'duplicate-helper':
        declaration[key].append(declaration[key][0])
    elif change == 'foreign-source':
        declaration[key][0] = 'src/carr_library/other_lease.py'
    else:
        declaration[key] = 'src/carr_library/installation_lease.py'
    path = repo / 'carr-library/pyproject.toml'
    prefix = path.read_text(encoding='utf-8').partition('[tool.setuptools.data-files]')[0]
    path.write_text(prefix + _data_files_table(declaration), encoding='utf-8')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Synthetic unsupported helper data declaration')
    commit = git(repo, 'rev-parse', 'HEAD')
    with pytest.raises(ValueError, match='fixed maintenance-helper|exact seven'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, commit)


@pytest.mark.parametrize('extra', [
    'fixture_application-1.0.data/data/share/resonance-maintenance/foreign/maintenance.py',
    'fixture_application-1.0.data/data/share/resonance-maintenance/packaging/windows_installer/extra.py',
])
def test_helper_data_does_not_admit_neighbor_or_same_basename_code(
        source_with_maintenance, tmp_path, extra):
    repo, commit, payload = source_with_maintenance
    payload[extra] = (ROOT / 'packaging/windows_installer/maintenance.py').read_bytes()
    with pytest.raises(ValueError, match='Undeclared'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo, commit)


@pytest.mark.parametrize('mutation', ['missing', 'duplicate', 'wrong-hash'])
def test_helper_data_keeps_the_existing_complete_record_fence(
        source_with_maintenance, tmp_path, mutation):
    repo, commit, payload = source_with_maintenance
    helper = _helper_member('packaging/windows_installer/maintenance.py')
    def alter(rows):
        row = next(value for value in rows if value[0] == helper)
        if mutation == 'missing':
            rows.remove(row)
        elif mutation == 'duplicate':
            rows.append(list(row))
        else:
            row[1] = 'sha256=wrong'
    with pytest.raises(ValueError, match='RECORD'):
        verifier.verify_application_wheel(
            wheel(tmp_path, payload, record_mutation=alter), repo, commit)


def test_data_helpers_require_regular_committed_source_blobs(
        source_with_maintenance, tmp_path):
    repo, _, payload = source_with_maintenance
    relative = 'carr-library/packaging/windows_installer/maintenance.py'
    blob = git(repo, 'hash-object', '-w', relative)
    # An actual Git symlink entry needs no native Windows symlink privilege.
    git(repo, 'update-index', '--cacheinfo', '120000,' + blob + ',' + relative)
    git(repo, 'commit', '-qm', 'Synthetic linked helper source in committed inventory')
    with pytest.raises(ValueError, match='Required regular source file'):
        verifier.verify_application_wheel(wheel(tmp_path, payload), repo,
                                          git(repo, 'rev-parse', 'HEAD'))

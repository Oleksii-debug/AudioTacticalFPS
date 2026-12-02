"""Protected reference exchange boundary with synthetic PCM and controlled store.

Uses the actual ZIP and authenticated envelope owners. The store and its catalog
validators are replaced explicitly to isolate admission/publication sequencing.
"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import voice_profile_exchange as exchange
from carr_library.audio.jobs import file_identity
from carr_library.sync import archive, crypto

PASSWORD = 'synthetic local test password — Ω'


class Store:
    def __init__(self, path):
        self.library_root = path
        self.root = path / 'references'
        self.root.mkdir(parents=True)
        self.profiles = ()
        self.before_writer = lambda: None
        self.inspections = 0
        self.saves = 0

    @contextmanager
    def writer(self, **kwargs):
        self.before_writer()
        yield

    def _expected(self, revision):
        assert revision == 0
        return self.snapshot()

    def snapshot(self):
        return SimpleNamespace(profiles=self.profiles, revision=int(bool(self.profiles)), sha256='fixture',
            profile=lambda identity: next(p for p in self.profiles if p['id'] == identity))

    def inspect_reference(self, path, *, cancelled):
        self.inspections += 1
        return SimpleNamespace(path=path, identity=file_identity(path.stat()),
            size_bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest(),
            audio={'fixture': True})

    def reserve_reference(self, size, *, cancelled):
        assert size > 0

    def _verified_version(self, row, cancelled):
        return self.inspect_reference(self.root / row['reference']['filename'], cancelled=cancelled)

    def _bindings(self):
        return {}

    def _save(self, before, profiles):
        self.saves += 1
        self.profiles = tuple(deepcopy(profiles))
        return self.snapshot()


@pytest.fixture
def store(tmp_path, monkeypatch):
    result = Store(tmp_path / 'бібліотека')
    monkeypatch.setattr(exchange, '_store', lambda value: value)
    monkeypatch.setattr(exchange, 'validate_version', deepcopy)
    monkeypatch.setattr(exchange, 'validate_catalog', deepcopy)
    return result


def make_zip(root, *, name='Голос А', permission=True, extra=False, reference_bytes=None):
    root.mkdir()
    payload = root / 'payload'
    payload.mkdir()
    reference = payload / 'reference.wav'
    if reference_bytes is None:
        with wave.open(str(reference), 'wb') as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(24000)
            out.writeframes(b'\x11\x01\xef\xfe' * 36000)
    else:
        reference.write_bytes(reference_bytes)
    row = dict(version=1, name=name, consent={'protected_export': permission},
               reference=dict(filename='1' * 32 + '.wav', size_bytes=reference.stat().st_size,
                              sha256=sha256(reference.read_bytes()).hexdigest()),
               audio={'fixture': True})
    archive.write_json(payload / archive.INVENTORY,
                       dict(kind=exchange.PACKAGE_KIND, profile_id='a' * 32, version=row))
    if extra:
        (payload / 'extra.txt').write_text('unexpected', encoding='utf-8')
    path = root / 'profile.zip'
    archive.pack_directory(payload, path)
    return path, row


def encrypt(path, destination):
    crypto.encrypt_file(path, destination, PASSWORD)
    return destination


def imported(store, path, **kwargs):
    return exchange.import_profile(store, path, PASSWORD, expected_revision=0, **kwargs)


def assert_clean(store, tmp_path):
    assert store.profiles == () and store.saves == 0
    assert not list(store.root.iterdir())
    assert not list(tmp_path.glob('.voice-transfer-*'))


def test_exact_plaintext_budget_includes_envelope_overhead(tmp_path, store, monkeypatch):
    zipped, row = make_zip(tmp_path / 'src')
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    monkeypatch.setattr(exchange, 'MAX_PACKAGE_BYTES', zipped.stat().st_size)
    assert encrypted.stat().st_size == crypto._serialized_size(zipped.stat().st_size)
    assert encrypted.stat().st_size > exchange.MAX_PACKAGE_BYTES
    progress = []
    result = imported(store, encrypted, on_progress=lambda done, total: progress.append((done, total)))
    assert result['profile']['versions'] == [row]
    assert progress[0] == (0, zipped.stat().st_size)
    assert progress[-1] == (zipped.stat().st_size, zipped.stat().st_size)
    assert (store.root / row['reference']['filename']).read_bytes() == (zipped.parent / 'payload/reference.wav').read_bytes()
    assert not list(tmp_path.glob('.voice-transfer-*'))


def test_no_protected_transfer_consent_is_rejected(tmp_path, store):
    zipped, _ = make_zip(tmp_path / 'src', permission=False)
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    with pytest.raises(ValueError, match='protected-export permission'):
        imported(store, encrypted)
    assert store.inspections == 0
    assert_clean(store, tmp_path)


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor/path replacement injection')
@pytest.mark.parametrize('point', ['before-decrypt', 'after-decrypt'])
def test_ciphertext_replacement_cannot_change_admitted_profile(tmp_path, store, monkeypatch, point):
    zipped, _ = make_zip(tmp_path / 'src')
    alternate, _ = make_zip(tmp_path / 'other', name='Голос Б')
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    replacement = encrypt(alternate, tmp_path / 'other.carrvoice')
    assert encrypted.stat().st_size == replacement.stat().st_size
    if point == 'before-decrypt':
        store.before_writer = lambda: os.replace(replacement, encrypted)
    else:
        original = crypto.decrypt_file
        def changed(*args, **kwargs):
            receipt = original(*args, **kwargs)
            os.replace(replacement, encrypted)
            return receipt
        monkeypatch.setattr(crypto, 'decrypt_file', changed)
    with pytest.raises((ValueError, RuntimeError), match='changed'):
        imported(store, encrypted)
    assert store.inspections == 0
    assert_clean(store, tmp_path)


@pytest.mark.parametrize('kind', ['same-size', 'shorter', 'larger'])
def test_plaintext_is_bound_to_decrypt_receipt(tmp_path, store, monkeypatch, kind):
    zipped, _ = make_zip(tmp_path / 'src')
    name = {'same-size': 'Голос Б', 'shorter': 'Б', 'larger': 'Інший голос Б'}[kind]
    alternate, _ = make_zip(tmp_path / 'other', name=name)
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    if kind == 'same-size':
        assert alternate.stat().st_size == zipped.stat().st_size
    original = crypto.decrypt_file
    def changed(*args, **kwargs):
        receipt = original(*args, **kwargs)
        os.replace(alternate, receipt.path)
        return receipt
    monkeypatch.setattr(crypto, 'decrypt_file', changed)
    with pytest.raises(ValueError, match='changed after decryption'):
        imported(store, encrypted)
    assert store.inspections == 0
    assert_clean(store, tmp_path)


def test_private_archive_is_opened_once(tmp_path, store, monkeypatch):
    zipped, row = make_zip(tmp_path / 'src')
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    original, opens = archive._open_regular, []
    def open_once(path):
        if Path(path).name == 'profile.zip':
            opens.append(Path(path))
        return original(path)
    monkeypatch.setattr(archive, '_open_regular', open_once)
    assert imported(store, encrypted)['profile']['versions'] == [row]
    assert len(opens) == 1


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor/path replacement injection')
def test_replacement_during_archive_preflight_never_imports_new_bytes(tmp_path, store, monkeypatch):
    zipped, row = make_zip(tmp_path / 'src')
    alternate, _ = make_zip(tmp_path / 'other', name='Голос Б')
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    original = archive._preflight
    def changed(stream, size, cancelled):
        count = original(stream, size, cancelled)
        if alternate.exists():
            private, = tmp_path.glob('.voice-transfer-*/profile.zip')
            os.replace(alternate, private)
        return count
    monkeypatch.setattr(archive, '_preflight', changed)
    try:
        result = imported(store, encrypted)
    except ValueError:
        assert_clean(store, tmp_path)
    else:
        # Using the already authenticated descriptor is also safe.
        assert result['profile']['versions'] == [row]


@pytest.mark.parametrize('operation', ['import', 'export'])
def test_cancelled_before_store_admission(tmp_path, monkeypatch, operation):
    def unexpected(_):
        pytest.fail('cancelled operation reached store admission')
    monkeypatch.setattr(exchange, '_store', unexpected)
    with pytest.raises(InterruptedError):
        if operation == 'import':
            imported(None, tmp_path / 'missing', cancelled=lambda: True)
        else:
            exchange.export_profile(None, 'a', tmp_path / 'unused', PASSWORD,
                expected_revision=0, confirm_export=True, cancelled=lambda: True)


def test_late_oversized_envelope_refused_before_decrypt_output(tmp_path, store, monkeypatch):
    source = tmp_path / 'sealed.carrvoice'
    source.write_bytes(b'fixture')
    monkeypatch.setattr(exchange, 'MAX_PACKAGE_BYTES', 128)
    observed = []
    def injected(source, destination, passphrase, *, cancelled, on_progress):
        on_progress(0, 129)
        pytest.fail('oversized authenticated payload was admitted to decryption output')
    monkeypatch.setattr(crypto, 'decrypt_file', injected)
    with pytest.raises(ValueError, match='byte allowance'):
        imported(store, source, on_progress=lambda *values: observed.append(values))
    assert observed == []
    assert_clean(store, tmp_path)


@pytest.mark.parametrize('observations', [(10, 11), (10, 10, 11), (10, 10, 10, 11)])
def test_native_change_time_is_checked_around_unpack(tmp_path, store, monkeypatch, observations):
    zipped, _ = make_zip(tmp_path / 'src')
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    times = iter(observations)
    monkeypatch.setattr(exchange, 'stream_change_time', lambda stream: next(times), raising=False)
    with pytest.raises(ValueError, match='changed during'):
        imported(store, encrypted)
    assert store.inspections == 0
    assert_clean(store, tmp_path)


@pytest.mark.parametrize('damage', ['wrong-password', 'ciphertext', 'extra-file'])
def test_authentication_and_typed_archive_refusals(tmp_path, store, damage):
    zipped, _ = make_zip(tmp_path / 'src', extra=damage == 'extra-file')
    encrypted = encrypt(zipped, tmp_path / 'sealed.carrvoice')
    password = PASSWORD
    if damage == 'wrong-password':
        password = 'different synthetic password'
    if damage == 'ciphertext':
        data = bytearray(encrypted.read_bytes())
        data[len(data) // 2] ^= 1
        encrypted.write_bytes(data)
    with pytest.raises(ValueError):
        exchange.import_profile(store, encrypted, password, expected_revision=0)
    assert_clean(store, tmp_path)


def test_persistent_store_rejects_missing_transfer_consent(tmp_path):
    # The full product fixture validates the actual consent schema and catalog.
    fixtures = pytest.importorskip('tests.audio.test_voice_profile_exchange')
    original_store, reference, saved = fixtures.prepared(tmp_path, export=False)
    encrypted = fixtures.package(tmp_path, saved['profile'], reference)
    receiving_store = fixtures.receiving(tmp_path)
    original = reference.read_bytes()
    with pytest.raises(ValueError, match='protected-export permission'):
        exchange.import_profile(receiving_store, encrypted, fixtures.PASSWORD, expected_revision=0)
    assert receiving_store.snapshot().profiles == ()
    assert not list(receiving_store.root.glob('*.wav'))
    assert not receiving_store.activation_path.exists()
    assert reference.read_bytes() == original
    assert original_store.snapshot().profiles



def export_ready(tmp_path, store):
    zipped, row = make_zip(tmp_path / 'export-source')
    reference = store.root / row['reference']['filename']
    reference.write_bytes((zipped.parent / 'payload/reference.wav').read_bytes())
    store.profiles = (dict(id='a' * 32, state='prepared', versions=[row]),)
    return row, reference


def exported(store, destination, **kwargs):
    return exchange.export_profile(store, 'a' * 32, destination, PASSWORD,
        expected_revision=0, confirm_export=True, **kwargs)


@pytest.mark.parametrize('member', ['reference', 'metadata', 'extra-file'])
def test_export_checks_actual_archived_member_bytes(tmp_path, store, monkeypatch, member):
    row, reference = export_ready(tmp_path, store)
    before = reference.read_bytes()
    original = archive.pack_directory
    def modified(source, destination, **kwargs):
        if member == 'reference':
            target = source / 'reference.wav'
            data = bytearray(target.read_bytes())
            data[-1] ^= 1
            target.write_bytes(data)
        elif member == 'metadata':
            target = source / archive.INVENTORY
            data = target.read_bytes().replace('Голос А'.encode(), 'Голос Б'.encode())
            target.write_bytes(data)
        else:
            (source / 'unapproved.txt').write_text('not a voice package member')
        return original(source, destination, **kwargs)
    monkeypatch.setattr(archive, 'pack_directory', modified)
    destination = tmp_path / 'export.carrvoice'
    with pytest.raises(ValueError):
        exported(store, destination)
    assert not destination.exists() and reference.read_bytes() == before
    assert not list(tmp_path.glob('.voice-transfer-*'))


def test_export_uses_exact_archive_receipt(tmp_path, store, monkeypatch):
    export_ready(tmp_path, store)
    alternate, _ = make_zip(tmp_path / 'other', name='Голос Б')
    original = archive.pack_directory
    def modified(source, destination, **kwargs):
        receipt = original(source, destination, **kwargs)
        assert alternate.stat().st_size == destination.stat().st_size
        os.replace(alternate, destination)
        return receipt
    monkeypatch.setattr(archive, 'pack_directory', modified)
    destination = tmp_path / 'export.carrvoice'
    with pytest.raises(ValueError, match='changed after archiving'):
        exported(store, destination)
    assert not destination.exists()
    assert not list(tmp_path.glob('.voice-transfer-*'))


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor/path replacement injection')
def test_export_rejects_replaced_archive_at_encrypt_dispatch(tmp_path, store, monkeypatch):
    export_ready(tmp_path, store)
    alternate, _ = make_zip(tmp_path / 'other', name='Голос Б')
    original = crypto.encrypt_file
    def modified(source, *args, **kwargs):
        os.replace(alternate, source)
        return original(source, *args, **kwargs)
    monkeypatch.setattr(crypto, 'encrypt_file', modified)
    destination = tmp_path / 'export.carrvoice'
    with pytest.raises((ValueError, RuntimeError), match='changed'):
        exported(store, destination)
    assert not destination.exists()
    assert not list(tmp_path.glob('.voice-transfer-*'))


@pytest.mark.skipif(os.name != 'posix', reason='POSIX same-size mutation injection')
def test_export_callback_mutation_is_refused_before_ciphertext_staging(tmp_path, store, monkeypatch):
    export_ready(tmp_path, store)
    entered = []
    real_enter = crypto._Output.__enter__
    def enter(self):
        entered.append(self.path)
        return real_enter(self)
    monkeypatch.setattr(crypto._Output, '__enter__', enter)
    def progress(done, total):
        if done == 0:
            packed, = tmp_path.glob('.voice-transfer-*/profile.zip')
            data = bytearray(packed.read_bytes())
            data[-1] ^= 1
            packed.write_bytes(data)
    destination = tmp_path / 'export.carrvoice'
    with pytest.raises((ValueError, RuntimeError), match='changed'):
        exported(store, destination, on_progress=progress)
    assert entered == [] and not destination.exists()
    assert not list(tmp_path.glob('.voice-transfer-*'))


@pytest.mark.skipif(os.name != 'posix', reason='POSIX descriptor/path replacement injection')
def test_export_keeps_successful_receipt_after_late_archive_change(tmp_path, store, monkeypatch):
    export_ready(tmp_path, store)
    alternate, _ = make_zip(tmp_path / 'other', name='Голос Б')
    original = crypto.encrypt_file
    def modified(source, *args, **kwargs):
        receipt = original(source, *args, **kwargs)
        os.replace(alternate, source)
        return receipt
    monkeypatch.setattr(crypto, 'encrypt_file', modified)
    destination = tmp_path / 'export.carrvoice'
    result = exported(store, destination)
    assert result['state'] == 'exported'
    assert result['sha256'] == sha256(destination.read_bytes()).hexdigest()
    assert result['cleanup_warning'] == 'RuntimeError'
    assert not list(tmp_path.glob('.voice-transfer-*'))


def test_export_and_reimport_preserve_exact_wav_and_metadata(tmp_path, store):
    row, reference = export_ready(tmp_path, store)
    before = reference.read_bytes()
    destination = tmp_path / 'export.carrvoice'
    progress = []
    receipt = exported(store, destination, on_progress=lambda *values: progress.append(values))
    assert receipt['sha256'] == sha256(destination.read_bytes()).hexdigest()
    assert receipt['size_bytes'] == destination.stat().st_size
    assert receipt['cleanup_warning'] is None
    assert progress[0][0] == 0 and progress[-1][0] == progress[-1][1]
    target = Store(tmp_path / 'receiver')
    result = imported(target, destination)
    assert result['profile']['versions'] == [row]
    assert (target.root / row['reference']['filename']).read_bytes() == before == reference.read_bytes()
    assert not list(tmp_path.glob('.voice-transfer-*'))


def test_export_competing_destination_is_never_overwritten(tmp_path, store):
    export_ready(tmp_path, store)
    destination = tmp_path / 'export.carrvoice'
    def progress(done, total):
        if done == 0:
            destination.write_bytes(b'other user file')
    with pytest.raises(ValueError):
        exported(store, destination, on_progress=progress)
    assert destination.read_bytes() == b'other user file'
    assert not list(tmp_path.glob('.voice-transfer-*'))

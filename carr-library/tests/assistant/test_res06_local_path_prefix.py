import pytest
from carr_library.assistant import models, validation


NONLOCAL = [prefix + tail for prefix in ('//', '\\\\', '/\\', '\\/')
            for tail in ('example.invalid/share/voice.wav', '?/C:/voice.wav')]


@pytest.mark.parametrize('value', NONLOCAL)
def test_live_rejects_nonlocal_before_path_construction(monkeypatch, value):
    def forbidden(*args, **kwargs):
        pytest.fail('A forbidden spelling reached path construction.')
    monkeypatch.setattr(models, 'Path', forbidden)
    with pytest.raises(ValueError, match='local filesystem path'):
        models.local_path(value, must_exist=False)


@pytest.mark.parametrize('value', NONLOCAL)
def test_saved_rejects_nonlocal(value):
    with pytest.raises(ValueError, match='absolute local paths'):
        validation._path(value)


def test_normalized_nonlocal_rejected_before_probe(monkeypatch):
    class Normalized:
        def expanduser(self):
            return self
        def absolute(self):
            return self
        def __str__(self):
            return '//example.invalid/share/voice.wav'
        @property
        def parents(self):
            pytest.fail('A forbidden expanded path reached filesystem probing.')
    monkeypatch.setattr(models, 'Path', lambda value: Normalized())
    with pytest.raises(ValueError, match='local filesystem path'):
        models.local_path('relative.wav', must_exist=False)


@pytest.mark.parametrize('value', ['/private/voice.wav', 'C:/private/voice.wav',
                                  'C:\\private\\voice.wav'])
def test_saved_local_control(value):
    assert validation._path(value).is_absolute()


def test_live_local_control(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / 'voice.wav'
    source.write_bytes(b'local synthetic fixture')
    assert models.local_path('voice.wav') == source.resolve()
    assert models.local_path(source) == source.resolve()


class _WindowsAdmissionComponent:
    """Controlled metadata, not a claim of native Windows execution."""
    def __init__(self, mode, attributes=0, *, missing=False, error=None):
        self.mode = mode
        self.attributes = attributes
        self.missing = missing
        self.error = error
        self.probes = []
        self.parents = ()
        self.anchor = 'C:/'

    def __str__(self):
        return 'C:/library/checkpoint'

    def expanduser(self):
        return self

    def absolute(self):
        return self

    def lstat(self):
        from types import SimpleNamespace
        self.probes.append('lstat')
        if self.error is not None:
            raise self.error
        if self.missing:
            raise FileNotFoundError
        return SimpleNamespace(st_mode=self.mode, st_file_attributes=self.attributes)

    def exists(self):
        self.probes.append('exists')
        return not self.missing and not self.attributes

    def is_symlink(self):
        import stat
        try:
            return stat.S_ISLNK(self.lstat().st_mode)
        except FileNotFoundError:
            return False

    def resolve(self, *, strict):
        self.probes.append(('resolve', strict))
        return self


def _simulate_windows_admission(monkeypatch, path):
    from types import SimpleNamespace
    monkeypatch.setattr(models, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(models, 'Path', lambda value: path)
    monkeypatch.setattr(models, '_windows_drive_type', lambda anchor: 3, raising=False)


def test_windows_admission_inspects_each_component_once(monkeypatch):
    import stat
    path = _WindowsAdmissionComponent(stat.S_IFREG)
    parent = _WindowsAdmissionComponent(stat.S_IFDIR)
    path.parents = (parent,)
    _simulate_windows_admission(monkeypatch, path)
    assert models.local_path('C:/library/checkpoint') is path
    assert path.probes == ['lstat', ('resolve', True), 'exists']
    assert parent.probes == ['lstat']


@pytest.mark.parametrize('on_parent', [False, True])
def test_windows_admission_rejects_dangling_reparse_metadata(monkeypatch, on_parent):
    import stat
    path = _WindowsAdmissionComponent(stat.S_IFREG, 0 if on_parent else 0x400)
    parent = _WindowsAdmissionComponent(stat.S_IFDIR, 0x400 if on_parent else 0)
    path.parents = (parent,)
    _simulate_windows_admission(monkeypatch, path)
    with pytest.raises(ValueError, match='reparse points'):
        models.local_path('C:/library/checkpoint', must_exist=False)
    assert not any(isinstance(probe, tuple) for probe in path.probes)


def test_windows_admission_checks_missing_optional_leaf_and_existing_parent(monkeypatch):
    import stat
    path = _WindowsAdmissionComponent(stat.S_IFREG, missing=True)
    parent = _WindowsAdmissionComponent(stat.S_IFDIR)
    path.parents = (parent,)
    _simulate_windows_admission(monkeypatch, path)
    assert models.local_path('C:/library/checkpoint', must_exist=False) is path
    assert path.probes == ['lstat', ('resolve', False)]
    assert parent.probes == ['lstat']


def test_windows_admission_refuses_metadata_errors_and_symlinks(monkeypatch):
    import stat
    path = _WindowsAdmissionComponent(stat.S_IFLNK, 0x400)
    _simulate_windows_admission(monkeypatch, path)
    with pytest.raises(ValueError, match='Symbolic links'):
        models.local_path('C:/library/checkpoint', must_exist=False)
    path.mode = stat.S_IFREG
    path.error = PermissionError('synthetic denied metadata')
    with pytest.raises(PermissionError, match='denied metadata'):
        models.local_path('C:/library/checkpoint', must_exist=False)


@pytest.mark.parametrize('kind', ['symlink', 'reparse'])
def test_windows_admission_rejects_ancestor_before_descendant(monkeypatch, kind):
    import stat
    child = _WindowsAdmissionComponent(stat.S_IFREG)
    parent = _WindowsAdmissionComponent(
        stat.S_IFLNK if kind == 'symlink' else stat.S_IFDIR,
        0x400 if kind == 'reparse' else 0)
    child.parents = (parent,)
    _simulate_windows_admission(monkeypatch, child)
    with pytest.raises(ValueError, match='Symbolic links|reparse points'):
        models.local_path('C:/library/checkpoint', must_exist=False)
    assert parent.probes == ['lstat']
    assert child.probes == []


def test_windows_admission_refuses_mapped_drive_before_metadata(monkeypatch):
    import stat
    child = _WindowsAdmissionComponent(stat.S_IFREG)
    parent = _WindowsAdmissionComponent(stat.S_IFDIR)
    child.parents = (parent,)
    _simulate_windows_admission(monkeypatch, child)
    queries = []
    def remote(anchor):
        queries.append(anchor)
        return 4  # DRIVE_REMOTE: simulated only, no share mounted or opened.
    monkeypatch.setattr(models, '_windows_drive_type', remote, raising=False)
    with pytest.raises(ValueError, match='mapped network drive'):
        models.local_path('C:/library/checkpoint')
    assert queries == [child.anchor]
    assert child.probes == parent.probes == []


def test_posix_admission_refuses_ancestor_before_descendant(monkeypatch):
    import stat
    from types import SimpleNamespace
    child = _WindowsAdmissionComponent(stat.S_IFREG)
    parent = _WindowsAdmissionComponent(stat.S_IFLNK)
    child.parents = (parent,)
    monkeypatch.setattr(models, 'os', SimpleNamespace(name='posix'))
    monkeypatch.setattr(models, 'Path', lambda value: child)
    with pytest.raises(ValueError, match='Symbolic links'):
        models.local_path('library/checkpoint', must_exist=False)
    assert parent.probes == ['lstat']
    assert child.probes == []

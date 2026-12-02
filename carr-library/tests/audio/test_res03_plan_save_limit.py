import hashlib

import pytest
from carr_library.audio import production as p
from carr_library.audio import jobs


def test_exact_utf8_bound_is_reopenable(tmp_path, monkeypatch):
    plan = p.parse_script('A: Приві́т!\nB: こんにちは')
    encoded = jobs._json_bytes(plan.to_dict())
    monkeypatch.setattr(p, 'MAX_PLAN_JSON_BYTES', len(encoded), raising=False)
    path = tmp_path / 'plan.json'
    p.save_plan(plan, path)
    assert path.read_bytes() == encoded
    assert p.load_plan(path) == plan
    monkeypatch.setattr(p, 'MAX_PLAN_JSON_BYTES', len(encoded) - 1, raising=False)
    with pytest.raises(ValueError, match='too large'):
        p.load_plan(path)


@pytest.mark.parametrize('existing', [False, True])
def test_rejected_plan_does_not_publish_or_replace(tmp_path, monkeypatch, existing):
    old = p.parse_script('A: old')
    new = p.parse_script('A: ' + '語' * 100)
    path = tmp_path / 'plan.json'
    if existing:
        p.save_plan(old, path)
        original = path.read_bytes(), path.stat().st_mtime_ns
    monkeypatch.setattr(p, 'MAX_PLAN_JSON_BYTES', len(jobs._json_bytes(new.to_dict())) - 1, raising=False)
    with pytest.raises(ValueError, match='too large'):
        p.save_plan(new, path)
    if existing:
        assert (path.read_bytes(), path.stat().st_mtime_ns) == original
        assert p.load_plan(path) == old
    else:
        assert not path.exists()
    assert not list(tmp_path.glob('.checkpoint-*'))


def test_actual_default_bound_rejects_large_unicode_plan(tmp_path):
    old = p.parse_script('A: retained')
    path = tmp_path / 'plan.json'
    p.save_plan(old, path)
    old_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    old_mtime = path.stat().st_mtime_ns
    # Less than the 16 Mi-codepoint script limit, but repeated in the saved
    # original and event text, each using three UTF-8 bytes per code point.
    large = p.parse_script('\n'.join('A: ' + '語' * 90000 for _ in range(32)))
    assert len(large.original_script) < 16 * 1024 ** 2
    assert len(jobs._json_bytes(large.to_dict())) > 16 * 1024 ** 2
    with pytest.raises(ValueError, match='too large'):
        p.save_plan(large, path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == old_hash
    assert path.stat().st_mtime_ns == old_mtime
    assert p.load_plan(path) == old
    assert not list(tmp_path.glob('.checkpoint-*'))


@pytest.mark.parametrize('limit', [0, -1, True, 1.5, '8'])
def test_invalid_atomic_limit_before_filesystem(tmp_path, monkeypatch, limit):
    def forbidden(*args, **kwargs):
        pytest.fail('invalid limit must not start filesystem access')
    monkeypatch.setattr(jobs, 'checked_directory', forbidden)
    with pytest.raises(ValueError, match='size limit'):
        jobs.atomic_json(tmp_path / 'x.json', {'x': 1}, limit=limit)


def test_legacy_unbounded_writer_unchanged(tmp_path):
    path = tmp_path / 'state.json'
    value = {'text': 'Український текст'}
    jobs.atomic_json(path, value)
    assert path.read_bytes() == jobs._json_bytes(value)
    assert jobs.read_json(path) == value


def test_bounded_writer_preserves_guard_authority(tmp_path):
    path = tmp_path / 'state.json'
    old = {'text': 'Original'}
    new = {'text': 'Нова редакція'}
    jobs.atomic_json(path, old)
    retained = path.read_bytes(), path.stat().st_mtime_ns
    limit = len(jobs._json_bytes(new))
    checks = 0

    def stop_after_admission():
        nonlocal checks
        checks += 1
        if checks == 3:
            raise RuntimeError('revoked publication')

    with pytest.raises(RuntimeError, match='revoked publication'):
        jobs.atomic_json(path, new, guard=stop_after_admission, limit=limit)
    assert checks == 3
    assert (path.read_bytes(), path.stat().st_mtime_ns) == retained
    assert not list(tmp_path.glob('.checkpoint-*'))

    checks = 0
    def permit():
        nonlocal checks
        checks += 1

    jobs.atomic_json(path, new, guard=permit, limit=limit)
    assert checks >= 3
    assert path.read_bytes() == jobs._json_bytes(new)
    assert jobs.read_json(path, limit=limit) == new

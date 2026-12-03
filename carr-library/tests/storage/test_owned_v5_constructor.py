"""Actual constructor borrowing keeps the genuine V5 owner's native lock."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest.writer_guard import WriterBusy, WriterGuardError, writer_lease
from carr_library.research.academic_library import AcademicLibrary
from .test_owned_v5_backup import v5_app


def test_borrowed_constructor_retains_outer_owner_after_success(v5_app):
    app, workspace, reference = v5_app
    with writer_lease(app.root) as owner:
        reopened = LibraryApp(app.root, writer_owner=owner)
        with reopened.read(workspace) as db:
            assert AcademicLibrary(db, workspace).get(reference.id) == reference
        with pytest.raises(WriterBusy):
            LibraryApp(app.root)
        owner.check(app.root)
    LibraryApp(app.root)


def test_borrowed_constructor_failure_does_not_release_outer_owner(v5_app, monkeypatch):
    app, _, _ = v5_app
    original = LibraryApp._check_database_paths

    def refuse(self):
        raise ValueError('Explicit constructor refusal fixture')

    with writer_lease(app.root) as owner:
        with monkeypatch.context() as temporary:
            temporary.setattr(LibraryApp, '_check_database_paths', refuse)
            with pytest.raises(ValueError, match='constructor refusal'):
                LibraryApp(app.root, writer_owner=owner)
        owner.check(app.root)
        with pytest.raises(WriterBusy):
            LibraryApp(app.root)
        assert LibraryApp._check_database_paths is original
    LibraryApp(app.root)


def test_foreign_and_revoked_constructor_owners_cannot_create_directories(v5_app, tmp_path):
    app, _, _ = v5_app
    foreign = tmp_path / 'never-created'
    with writer_lease(app.root) as owner:
        with pytest.raises(WriterGuardError):
            LibraryApp(foreign, writer_owner=owner)
        assert not foreign.exists()
    with pytest.raises(WriterGuardError):
        LibraryApp(app.root, writer_owner=owner)


def test_constructor_cannot_borrow_a_different_threads_writer_owner(v5_app):
    app, _, _ = v5_app
    with writer_lease(app.root) as owner:
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(LibraryApp, app.root, writer_owner=owner)
            with pytest.raises(WriterGuardError, match='process and thread'):
                future.result(timeout=10)
        owner.check(app.root)

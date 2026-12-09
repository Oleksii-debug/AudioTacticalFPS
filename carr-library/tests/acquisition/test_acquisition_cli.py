"""Headless public DOI workflows use the same local scoped service."""
import json
from types import SimpleNamespace

import pytest

from carr_library.__main__ import main
from carr_library.acquisition.cli import run


@pytest.mark.parametrize('arguments', (
    ['--lookup-doi', '10.5555/example'],
    ['--lookup-doi', '10.5555/example', '--allow-online-doi'],
    ['--lookup-doi', '10.5555/example', '--allow-online-doi', '--workspace', 'one', '--workspace', 'two'],
    ['--allow-online-doi'],
    ['--save-doi-reference'],
    ['--doi-provider', 'crossref'],
    ['--lookup-doi', '10.5555/example', '--allow-online-doi', '--workspace', 'one',
     '--download-source-url', 'https://example.org/file.pdf'],
    ['--lookup-doi', '10.5555/example', '--allow-online-doi', '--workspace', 'one',
     '--unpaywall-email-env', 'INVALID=NAME'],
))
def test_missing_or_ambiguous_consent_is_rejected_before_app_or_network(arguments, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Invalid command must not open a library or start acquisition.')
    monkeypatch.setattr('carr_library.application.LibraryApp', forbidden)
    with pytest.raises(SystemExit) as result:
        main(arguments)
    assert result.value.code == 2
    assert 'error:' in capsys.readouterr().err


def test_document_formats_is_offline_and_does_not_open_a_library(tmp_path, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Format help must not open a library or start acquisition.')

    monkeypatch.setattr('carr_library.application.LibraryApp', forbidden)
    monkeypatch.setattr('carr_library.acquisition.transport.SafeTransport', forbidden)
    data_dir = tmp_path / 'unopened-library'
    assert main(['--data-dir', str(data_dir), '--document-formats']) == 0
    text = capsys.readouterr().out
    assert 'HTML' in text and 'Markdown' in text and 'PowerPoint' in text
    assert 'unverified logical segments' in text
    assert not data_dir.exists()


@pytest.mark.parametrize('arguments', (
    ['--document-formats', '--lookup-doi', '10.5555/example'],
    ['--document-formats', '--allow-online-doi'],
    ['--document-formats', '--doi-provider', 'crossref'],
    ['--document-formats', '--save-doi-reference'],
    ['--document-formats', '--self-test'],
    ['--document-formats', '--backup', 'unused-backup'],
    ['--document-formats', '--restore', 'unused-backup'],
    ['--lookup-doi', '10.5555/example', '--allow-online-doi', '--workspace', 'one', '--self-test'],
))
def test_combined_document_and_acquisition_operations_fail_before_any_action(arguments, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Conflicting operations must fail before opening data or contacting a provider.')

    monkeypatch.setattr('carr_library.application.LibraryApp', forbidden)
    monkeypatch.setattr('carr_library.acquisition.transport.SafeTransport', forbidden)
    with pytest.raises(SystemExit) as result:
        main(arguments)
    assert result.value.code == 2
    assert 'error:' in capsys.readouterr().err


def test_cli_preview_outputs_no_raw_payload_or_contact_email(monkeypatch, capsys):
    from carr_library.acquisition.models import MetadataPreview
    from carr_library.acquisition.service import AcquisitionPreview
    from hashlib import sha256
    payload = b'{"contact":"should-not-be-displayed"}'
    metadata = MetadataPreview(provider='crossref', doi='10.5555/example', title='Synthetic',
        source_url='https://doi.org/10.5555/example', raw_json=payload, raw_sha256=sha256(payload).hexdigest())
    preview = AcquisitionPreview('private-instance-token', 'selected', '10.5555/example',
        metadata, (metadata,), (), (), '2026-11-26T00:00:00Z')
    calls = []
    class App:
        def lookup_doi(self, workspace, doi, **options):
            calls.append((workspace, doi, options))
            return preview
    args = SimpleNamespace(workspaces=['selected'], lookup_doi=preview.doi,
        allow_online_doi=True, doi_provider=['crossref'], unpaywall_email_env='CARR_TEST_CONTACT',
        download_source_url=None, save_doi_reference=False)
    monkeypatch.setenv('CARR_TEST_CONTACT', 'private-contact@example.org')
    assert run(App(), args) == 0
    text = capsys.readouterr().out
    result = json.loads(text)
    assert result['preview']['metadata']['title'] == 'Synthetic'
    assert result['preview']['metadata']['raw_sha256'] == sha256(payload).hexdigest()
    for private in ('should-not-be-displayed', 'raw_json', 'private-instance-token', 'private-contact'):
        assert private not in text
    assert calls == [('selected', preview.doi, dict(online_allowed=True,
        providers=('crossref',), unpaywall_email='private-contact@example.org'))]



@pytest.mark.parametrize('arguments', (
    ['--lookup-isbn', '9780306406157'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn', '--workspace', 'a', '--workspace', 'b'],
    ['--lookup-isbn', '9780306406158', '--allow-online-isbn', '--workspace', 'a'],
    ['--allow-online-isbn'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn', '--workspace', 'a', '--doi-provider', 'crossref'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn', '--workspace', 'a', '--doi-provider', 'openalex'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn', '--workspace', 'a', '--save-doi-reference'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn', '--workspace', 'a',
     '--isbn-select-doi', '10.5555/match', '--download-source-url', 'https://publisher.example/book.pdf'],
    ['--lookup-doi', '10.5555/example', '--allow-online-doi', '--workspace', 'a',
     '--isbn-select-doi', '10.5555/example'],
    ['--lookup-isbn', '9780306406157', '--allow-online-isbn', '--workspace', 'a', '--self-test'],
))
def test_isbn_cli_invalid_or_ambiguous_request_never_opens_library_or_network(arguments, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        raise AssertionError('Invalid ISBN CLI must not open data or contact any provider.')
    monkeypatch.setattr('carr_library.application.LibraryApp', forbidden)
    monkeypatch.setattr('carr_library.acquisition.transport.SafeTransport', forbidden)
    with pytest.raises(SystemExit) as error:
        main(arguments)
    assert error.value.code == 2 and 'error:' in capsys.readouterr().err


def _isbn_cli_arguments(extra=()):
    import argparse
    from carr_library.acquisition.cli import add_arguments, validate_arguments
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', dest='workspaces', action='append')
    add_arguments(parser, parser.add_mutually_exclusive_group())
    args = parser.parse_args(['--lookup-isbn', '0306406152', '--allow-online-isbn',
                              '--workspace', 'selected', *extra])
    validate_arguments(parser, args)
    return args


def _isbn_cli_result():
    from carr_library.acquisition.providers import parse_crossref_isbn
    from carr_library.acquisition.service import AcquisitionPreview, IsbnSearchPreview
    raw = json.dumps({'status': 'ok', 'message-type': 'work-list', 'private-marker': 'RAW-NOT-PRINTED',
        'message': {'total-results': 2, 'items-per-page': 10, 'items': [
            {'DOI': '10.5555/isbn-a', 'ISBN': ['9780306406157'], 'title': ['Book A']},
            {'DOI': '10.5555/isbn-b', 'ISBN': ['9780306406157'], 'title': ['Chapter B']}]}}).encode()
    parsed = parse_crossref_isbn(raw, '0306406152')
    previews = tuple(AcquisitionPreview(f'PRIVATE-TOKEN-{index}', 'selected', row.doi, row,
        (row,), row.locations, row.warnings, '2026-11-28T12:00:00Z') for index, row in enumerate(parsed.records))
    return IsbnSearchPreview(parsed.isbn, parsed.total_results, previews)


def test_isbn_cli_readonly_list_uses_no_implicit_doi_lookup_or_raw_payload(capsys):
    result, calls = _isbn_cli_result(), []
    class App:
        def lookup_isbn(self, *args, **kwargs):
            calls.append((args, kwargs))
            return result
        def lookup_doi(self, *args, **kwargs):
            raise AssertionError('ISBN results cannot trigger an automatic second lookup.')
        def save_doi_reference(self, *args, **kwargs):
            raise AssertionError('An unselected list cannot create references.')
    assert run(App(), _isbn_cli_arguments()) == 0
    raw = capsys.readouterr().out
    output = json.loads(raw)['isbn_search']
    assert output['isbn'] == '9780306406157' and output['returned_results'] == 2
    assert output['total_results_reported'] == 2 and output['provider'] == 'crossref'
    assert 'not a complete book database' in output['coverage']
    assert [row['doi'] for row in output['previews']] == ['10.5555/isbn-a', '10.5555/isbn-b']
    assert calls == [(('selected', '0306406152'), {'online_allowed': True})]
    assert all(value not in raw for value in ('raw_json', 'RAW-NOT-PRINTED', 'PRIVATE-TOKEN'))


def test_isbn_cli_saves_only_the_explicit_exact_current_result(capsys):
    from dataclasses import dataclass
    result, saved = _isbn_cli_result(), []
    @dataclass(frozen=True)
    class Saved:
        id: str
        doi: str
    class App:
        def lookup_isbn(self, *args, **kwargs):
            return result
        def save_doi_reference(self, workspace, preview):
            assert workspace == 'selected' and preview is result.previews[1]
            saved.append(preview)
            return Saved('stored-reference', preview.doi)
    args = _isbn_cli_arguments(('--isbn-select-doi', 'https://doi.org/10.5555/ISBN-B', '--save-doi-reference'))
    assert run(App(), args) == 0 and saved == [result.previews[1]]
    output = json.loads(capsys.readouterr().out)
    assert output['reference']['doi'] == output['preview']['doi'] == '10.5555/isbn-b'


def test_isbn_cli_missing_selected_doi_refuses_without_saving_or_substituting_first_result(capsys):
    result = _isbn_cli_result()
    class App:
        def lookup_isbn(self, *args, **kwargs): return result
        def save_doi_reference(self, *args, **kwargs):
            raise AssertionError('No substitute first result may be saved.')
    args = _isbn_cli_arguments(('--isbn-select-doi', '10.5555/not-returned', '--save-doi-reference'))
    with pytest.raises(ValueError, match='fresh ISBN result'):
        run(App(), args)
    assert capsys.readouterr().out == ''


def test_openalex_cli_choice_uses_the_existing_explicit_arguments_and_preview(capsys):
    import argparse
    from carr_library.acquisition.cli import add_arguments, validate_arguments
    from carr_library.acquisition.providers import parse_openalex
    from carr_library.acquisition.service import AcquisitionPreview
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', dest='workspaces', action='append')
    add_arguments(parser, parser.add_mutually_exclusive_group())
    args = parser.parse_args(['--lookup-doi', '10.5555/example', '--allow-online-doi',
                              '--workspace', 'selected', '--doi-provider', 'openalex'])
    validate_arguments(parser, args)
    raw = b'{"id":"https://openalex.org/W555","doi":"https://doi.org/10.5555/example","title":"Public proposal"}'
    metadata = parse_openalex(raw, args.lookup_doi)
    preview = AcquisitionPreview('not-exported-token', 'selected', metadata.doi, metadata,
        (metadata,), (), metadata.warnings, '2026-11-28T12:00:00Z')
    calls = []
    class App:
        def lookup_doi(self, workspace, doi, **options):
            calls.append((workspace, doi, options))
            return preview
    assert run(App(), args) == 0
    assert calls == [('selected', '10.5555/example', dict(
        online_allowed=True, providers=('openalex',), unpaywall_email=''))]
    output = capsys.readouterr().out
    assert json.loads(output)['preview']['metadata']['provider'] == 'openalex'
    assert 'raw_json' not in output and 'not-exported-token' not in output


def test_openalex_cli_missing_consent_still_precedes_any_library_or_network(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        raise AssertionError('An OpenAlex choice must not bypass explicit online approval.')
    monkeypatch.setattr('carr_library.application.LibraryApp', forbidden)
    with pytest.raises(SystemExit) as result:
        main(['--lookup-doi', '10.5555/example', '--workspace', 'one', '--doi-provider', 'openalex'])
    assert result.value.code == 2
    assert 'explicit --allow-online-doi' in capsys.readouterr().err


@pytest.mark.parametrize('encoding', ('ascii', 'cp1252'))
@pytest.mark.parametrize('lookup', ('doi', 'isbn', 'isbn-selected'))
def test_cli_unicode_metadata_survives_strict_redirected_console(encoding, lookup, monkeypatch):
    """Exercise the real printer, including ISBN's early-return output branch."""
    import argparse
    import io
    import sys

    from carr_library.acquisition.cli import add_arguments, validate_arguments
    from carr_library.acquisition.models import MetadataPreview
    from carr_library.acquisition.service import AcquisitionPreview, IsbnSearchPreview

    title = 'Українська бібліографія — Prameň & AT&T 📚'
    authors = ('Олексій Коваль', 'Ján Šimek')
    abstract = 'Перший рядок.\nDruhý riadok — точний текст.'
    warning = 'Перевірте вибране видання й сторінки.'
    provider_bytes = json.dumps({'title': title, 'private': 'RAW-CONSOLE-NOT-EXPORTED'},
                               ensure_ascii=False).encode('utf-8')
    metadata = MetadataPreview(provider='crossref', doi='10.5555/console',
        title=title, authors=authors, abstract=abstract, language='uk',
        isbn=('9780306406157',), source_url='https://doi.org/10.5555/console',
        raw_json=provider_bytes)
    preview = AcquisitionPreview('PRIVATE-CONSOLE-TOKEN', 'selected', metadata.doi,
        metadata, (metadata,), (), (warning,), '2026-12-03T00:00:00Z')
    isbn_result = IsbnSearchPreview('9780306406157', 1, (preview,))
    mode = 'doi' if lookup == 'doi' else 'isbn'
    identifier = metadata.doi if mode == 'doi' else '0306406152'
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', dest='workspaces', action='append')
    add_arguments(parser, parser.add_mutually_exclusive_group())
    arguments = ['--lookup-' + mode, identifier, '--allow-online-' + mode,
                 '--workspace', 'selected']
    if lookup == 'isbn-selected':
        arguments.extend(('--isbn-select-doi', metadata.doi))
    args = parser.parse_args(arguments)
    validate_arguments(parser, args)
    calls = []

    class App:
        def lookup_doi(self, workspace, doi, **options):
            assert mode == 'doi'
            calls.append(('doi', workspace, doi, options))
            return preview

        def lookup_isbn(self, workspace, isbn, **options):
            assert mode == 'isbn'
            calls.append(('isbn', workspace, isbn, options))
            return isbn_result

        def save_doi_reference(self, *args, **kwargs):
            raise AssertionError('Console preview must not save a reference.')

        def acquire_doi_source(self, *args, **kwargs):
            raise AssertionError('Console preview must not download a source.')

    buffer = io.BytesIO()
    with io.TextIOWrapper(buffer, encoding=encoding, errors='strict', newline='\n') as console:
        with monkeypatch.context() as patch:
            patch.setattr(sys, 'stdout', console)
            assert run(App(), args) == 0
        console.flush()
        encoded = buffer.getvalue()

    assert encoded.isascii()
    output = json.loads(encoded.decode(encoding))
    previews = ([output['preview']] if mode == 'doi'
                else output['isbn_search']['previews'])
    assert len(previews) == 1
    decoded = previews[0]
    assert decoded['metadata']['title'] == title
    assert decoded['metadata']['authors'] == list(authors)
    assert decoded['metadata']['abstract'] == abstract
    assert decoded['metadata']['language'] == 'uk'
    assert decoded['metadata']['raw_sha256'] == metadata.raw_sha256
    assert decoded['provider_records'] == [decoded['metadata']]
    assert decoded['warnings'] == [warning]
    if lookup == 'isbn-selected':
        assert output['preview'] == decoded
    elif mode == 'isbn':
        assert 'preview' not in output
    options = {'online_allowed': True}
    if mode == 'doi':
        options.update(providers=('crossref',), unpaywall_email='')
    assert calls == [(mode, 'selected', identifier, options)]
    for private in (b'raw_json', b'RAW-CONSOLE-NOT-EXPORTED', b'PRIVATE-CONSOLE-TOKEN'):
        assert private not in encoded
    assert metadata.raw_json == provider_bytes

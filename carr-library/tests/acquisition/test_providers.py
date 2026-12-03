"""Provider schema and consent checks using synthetic, offline JSON responses.

These tests exercise real parsers and immutable DTOs. The injected boundary
never opens a socket; passing them is not a live-provider availability claim.
"""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from urllib.parse import unquote, urlsplit

import pytest

from carr_library.acquisition.models import (
    AccessLocation, MetadataPreview, ProviderConfig, ProviderRequest,
    MAX_RESPONSE_BYTES, MAX_TEXT, MAX_AUTHORS, MAX_LOCATIONS,
    normalize_doi, safe_source_url,
)
from carr_library.acquisition.providers import (
    lookup_doi, provider_request, parse_crossref, parse_unpaywall, parse_europe_pmc,
)


DOI = '10.1234/test'


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def crossref(**changes):
    work = dict(DOI=DOI, title=['Точне джерело'], type='journal-article',
        author=[{'given': 'Олексій', 'family': 'Тест'}, {'name': '東京研究会'}],
        issued={'date-parts': [[2024, 5, 9]]},
        created={'date-parts': [[2026, 1, 1]]},
        publisher='Synthetic press', volume='7', issue='2', page='e12–e19',
        language='uk', abstract='<jats:p>Metadata abstract only.</jats:p>',
        **{'container-title': ['Test journal']})
    work.update(changes)
    return {'status': 'ok', 'message-type': 'work', 'message': work}


def unpaywall(**changes):
    record = dict(doi=DOI, title='Test article', year=2024, genre='journal-article',
        journal_name='Synthetic journal', publisher='Synthetic press', is_oa=True,
        oa_locations=[dict(url='https://repository.example/document.pdf',
            url_for_pdf='https://repository.example/document.pdf',
            url_for_landing_page='https://repository.example/record',
            host_type='repository', license='cc-by', version='acceptedVersion')])
    record.update(changes)
    return record


def epmc_record(**changes):
    record = dict(doi=DOI, title='Exact biomedical record', pubYear='2023',
        id='123456', source='MED', isOpenAccess='Y',
        authorList={'author': [{'fullName': 'Petrenko O'}, {'collectiveName': 'Research Group'}]},
        journalInfo={'journal': {'title': 'Journal'}, 'volume': '9', 'issue': '1'},
        pubTypeList={'pubType': ['Journal Article']}, pageInfo='17–23',
        abstractText='Abstract\ntext', language='eng',
        fullTextUrlList={'fullTextUrl': [dict(url='https://europepmc.org/articles/PMC123?pdf=render',
            availability='Open access', availabilityCode='OA', documentStyle='pdf', site='Europe_PMC')]})
    record.update(changes)
    return record


def epmc(*records, count=None):
    return {'hitCount': len(records) if count is None else count,
            'resultList': {'result': list(records)}}


def test_crossref_order_unicode_publication_date_and_exact_raw_provenance():
    raw = b'\n ' + encoded(crossref(ISBN=['9780306406157'])) + b' \n'
    result = parse_crossref(raw, 'https://doi.org/10.1234/TEST')
    assert result.doi == DOI
    assert result.title == 'Точне джерело'
    assert result.authors == ('Олексій Тест', '東京研究会')
    assert result.year == '2024'  # issued, never registration/deposit date
    assert result.item_type == 'article' and result.container_title == 'Test journal'
    assert (result.volume, result.issue, result.pages, result.language) == ('7', '2', 'e12–e19', 'uk')
    assert result.isbn == ('9780306406157',)
    assert result.abstract == '<jats:p>Metadata abstract only.</jats:p>'
    assert result.raw_json == raw and result.raw_sha256 == sha256(raw).hexdigest()
    assert 'raw_json=' not in repr(result)


def test_crossref_does_not_infer_rights_or_copy_version_specific_license():
    record = crossref(link=[{'URL': 'https://publisher.example/article.pdf',
        'content-type': 'application/pdf', 'content-version': 'vor'}],
        license=[{'URL': 'https://creativecommons.org/licenses/by/4.0/',
            'content-version': 'am', 'start': {'date-parts': [[2099, 1, 1]]}}])
    result = parse_crossref(encoded(record), DOI)
    location, = result.locations
    assert location.format == 'pdf' and location.version == 'vor'
    assert location.license == '' and location.reported_open_access is None
    assert any('version-specific' in warning for warning in result.warnings)


def test_crossref_multiple_titles_and_invalid_isbn_are_explicit_not_silent():
    result = parse_crossref(encoded(crossref(title=['First', 'Second'],
        ISBN=['9780306406157', 'invalid'])), DOI)
    assert result.title == 'First' and result.isbn == ('9780306406157',)
    assert any('multiple titles' in warning for warning in result.warnings)
    assert any('checksum' in warning for warning in result.warnings)
    assert b'Second' in result.raw_json and b'invalid' in result.raw_json


def test_missing_fields_are_empty_without_fabricating_authors_year_or_title():
    record = {'status': 'ok', 'message-type': 'work', 'message': {'DOI': DOI}}
    result = parse_crossref(encoded(record), DOI)
    assert (result.title, result.authors, result.year, result.language) == ('', (), '', '')
    assert result.item_type == 'other' and result.locations == ()


@pytest.mark.parametrize('field', ('published', 'published-print', 'published-online'))
def test_publication_year_falls_back_only_to_an_actual_publication_date(field):
    record = crossref(issued=None, **{field: {'date-parts': [[2019, 2]]}})
    assert parse_crossref(encoded(record), DOI).year == '2019'
    record['message']['issued'] = {'date-parts': [[2018]]}
    assert parse_crossref(encoded(record), DOI).year == '2018'


def test_registration_date_cannot_stand_in_for_missing_publication_year():
    assert parse_crossref(encoded(crossref(issued=None)), DOI).year == ''


@pytest.mark.parametrize('value,expected', (
    (' DOI:10.1234/ABC ', '10.1234/abc'),
    ('https://doi.org/10.1234%2FABC%25', '10.1234/abc%'),
    ('10.1234/ÄA', '10.1234/Äa'),
    ('10.1234/äA', '10.1234/äa'),
    ('10.1234/ABC%25', '10.1234/abc%25'),
))
def test_doi_uses_catalog_normalization_without_unicode_case_equivalence(value, expected):
    assert normalize_doi(value) == expected


@pytest.mark.parametrize('value', ('', None, 'not-a-doi', 'https://doi.org/10.1/x?token=secret',
    'https://user:secret@doi.org/10.1/x', 'https://doi.org/10.1/x#fragment'))
def test_invalid_doi_is_rejected(value):
    with pytest.raises((ValueError, TypeError)):
        normalize_doi(value)


@pytest.mark.parametrize('parser,record', (
    (parse_crossref, crossref(DOI='10.1234/wrong')),
    (parse_unpaywall, unpaywall(doi='10.1234/wrong')),
    (parse_europe_pmc, epmc(epmc_record(doi='10.1234/wrong'))),
))
def test_exact_doi_mismatch_never_becomes_a_preview(parser, record):
    with pytest.raises(ValueError, match='DOI|exact match'):
        parser(encoded(record), DOI)


def test_non_ascii_doi_case_is_not_collapsed_to_another_identifier():
    with pytest.raises(ValueError, match='exactly match'):
        parse_crossref(encoded(crossref(DOI='10.1234/ä')), '10.1234/Ä')


def test_unpaywall_reports_active_location_dedupes_best_and_excludes_embargoes():
    record = unpaywall()
    record['best_oa_location'] = dict(record['oa_locations'][0])
    record['oa_locations_embargoed'] = [{'url_for_pdf': 'https://repository.example/future.pdf'}]
    record['z_authors'] = [{'family': 'Stale'}]
    result = parse_unpaywall(encoded(record), DOI)
    location, = result.locations
    assert location.url.endswith('document.pdf') and location.format == 'pdf'
    assert location.license == 'cc-by' and location.version == 'acceptedVersion'
    assert location.reported_open_access is True and location.host_type == 'repository'
    assert result.authors == ()
    assert any('embargoed' in warning for warning in result.warnings)
    assert any('deprecated' in warning for warning in result.warnings)
    assert all('future.pdf' not in item.url for item in result.locations)


@pytest.mark.parametrize('license_value', (None, '', 'implied-oa'))
def test_open_access_does_not_invent_a_license(license_value):
    record = unpaywall()
    record['oa_locations'][0]['license'] = license_value
    result = parse_unpaywall(encoded(record), DOI)
    assert result.locations[0].license == (license_value or '')
    assert any('no explicit reuse license' in warning for warning in result.warnings)


@pytest.mark.parametrize('oa', ('false', 0, None, False))
def test_unpaywall_rejects_invalid_or_contradictory_open_access_flags(oa):
    with pytest.raises(ValueError):
        parse_unpaywall(encoded(unpaywall(is_oa=oa)), DOI)


def test_unpaywall_closed_record_is_valid_metadata_without_sources():
    result = parse_unpaywall(encoded(unpaywall(is_oa=False, oa_locations=[])), DOI)
    assert result.title == 'Test article' and result.locations == ()


def test_europe_pmc_selects_exact_second_record_not_first_search_hit():
    result = parse_europe_pmc(encoded(epmc(epmc_record(doi='10.1234/unrelated'), epmc_record())), DOI)
    assert result.title == 'Exact biomedical record'
    assert result.authors == ('Petrenko O', 'Research Group')
    assert result.year == '2023' and result.item_type == 'article'
    assert (result.volume, result.issue, result.pages) == ('9', '1', '17–23')
    assert result.abstract == 'Abstract\ntext'
    assert result.locations[0].reported_open_access is True
    assert result.locations[0].url == 'https://europepmc.org/articles/PMC123?pdf=render'


def test_europe_pmc_distinguishes_free_subscription_and_unknown_from_oa():
    links = [dict(url=f'https://repository.example/{code or "unknown"}.pdf',
                  documentStyle='pdf', availabilityCode=code)
             for code in ('OA', 'F', 'S', '')]
    result = parse_europe_pmc(encoded(epmc(epmc_record(license='CC BY',
        fullTextUrlList={'fullTextUrl': links}))), DOI)
    assert tuple(item.reported_open_access for item in result.locations) == (True, None, False, None)
    assert all(item.license == '' for item in result.locations)
    assert any('free to read' in warning for warning in result.warnings)
    assert any('record-level' in warning for warning in result.warnings)


def test_europe_pmc_does_not_invent_pdf_links_from_pmcid_or_has_pdf():
    record = epmc_record(pmcid='PMC123', hasPDF='Y', fullTextUrlList=None,
                         authorList=None, authorString='Unstructured A, Names B')
    result = parse_europe_pmc(encoded(epmc(record)), DOI)
    assert result.locations == () and result.authors == ()
    assert any('unstructured author' in warning for warning in result.warnings)


@pytest.mark.parametrize('record', (
    epmc(epmc_record(), count=26),
    epmc(epmc_record(), count=0),
    epmc(epmc_record(), epmc_record()),
    epmc(),
))
def test_europe_pmc_refuses_truncation_no_match_and_ambiguous_versions(record):
    with pytest.raises(ValueError):
        parse_europe_pmc(encoded(record), DOI)


def test_request_endpoints_escape_doi_and_keep_contact_address_out_of_repr():
    doi = '10.1234/a?x=1&b=#c;d'
    config = ProviderConfig(unpaywall_email='reader@example.org', crossref_mailto='reader@example.org')
    for provider in ('crossref', 'unpaywall'):
        request = provider_request(provider, doi, config=config)
        parts = urlsplit(request.endpoint)
        assert not parts.query and not parts.fragment
        assert unquote(parts.path.split('/', 2)[2]) == doi
        assert 'reader@example.org' not in repr(request)
    assert 'reader@example.org' not in repr(config)


def test_europe_pmc_query_escapes_lucene_quotes_and_limits_full_core_results():
    request = provider_request('europe_pmc', '10.1234/a"OR*')
    query = dict(request.query)
    assert query == {'query': 'DOI:"10.1234/a\\"or*"', 'format': 'json',
                     'resultType': 'core', 'pageSize': '25'}
    assert request.endpoint == 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
    result = parse_europe_pmc(encoded(epmc(epmc_record(doi='10.1234/a"OR*'))), '10.1234/a"OR*')
    assert result.doi == '10.1234/a"or*'


@pytest.mark.parametrize('consent', (False, 0, 1, 'yes', 'true', None, object()))
def test_no_lookup_without_literal_per_call_consent(consent):
    called = []
    with pytest.raises(PermissionError):
        lookup_doi('crossref', DOI, consent=consent,
            transport=lambda *args, **kwargs: called.append(args))
    assert called == []


def test_lookup_calls_only_selected_provider_once_and_passes_cancellation():
    calls = []
    cancelled = lambda: False
    def transport(request, *, cancelled):
        calls.append((request, cancelled))
        return encoded(crossref())
    result = lookup_doi('crossref', DOI, transport=transport, consent=True, cancelled=cancelled)
    assert result.provider == 'crossref' and len(calls) == 1
    assert calls[0][0].provider == 'crossref' and calls[0][1] is cancelled


def test_unpaywall_requires_user_contact_before_transport():
    calls = []
    with pytest.raises(ValueError, match='configured contact email'):
        lookup_doi('unpaywall', DOI, consent=True,
            transport=lambda *args, **kwargs: calls.append(args))
    assert calls == []


@pytest.mark.parametrize('email', ('bad', 'user@example.org\n', 'user name@example.org', 1, None))
def test_provider_contact_rejects_invalid_input_without_echoing_it(email):
    with pytest.raises(ValueError) as caught:
        ProviderConfig(unpaywall_email=email)
    if isinstance(email, str):
        assert email not in str(caught.value)


def test_cancellation_before_or_after_transport_never_returns_a_preview():
    calls = []
    with pytest.raises(InterruptedError):
        lookup_doi('crossref', DOI, consent=True, cancelled=lambda: True,
            transport=lambda *args, **kwargs: calls.append(args))
    assert calls == []
    state = [False]
    def transport(request, *, cancelled):
        state[0] = True
        return encoded(crossref())
    with pytest.raises(InterruptedError):
        lookup_doi('crossref', DOI, consent=True, transport=transport, cancelled=lambda: state[0])


@pytest.mark.parametrize('url', (
    'http://repository.example/paper.pdf', 'file:///etc/passwd',
    'https://user:secret@repository.example/paper.pdf',
    'https://127.0.0.1/paper.pdf', 'https://[::1]/paper.pdf',
    'https://localhost/paper.pdf', 'https://storage.internal/paper.pdf',
    'https://repository.example:8443/paper.pdf',
    'https://repository.example/paper.pdf?access_token=secret',
    'https://repository.example/paper.pdf?X-Amz-Signature=secret',
    'https://repository.example/paper.pdf?api_key=secret',
    'https://repository.example/paper.pdf#private',
    'https://repository.example/paper%0aInjected.pdf',
    'https://repository.example/paper.pdf\n',
))
def test_unsafe_source_links_are_rejected_and_never_echoed(url):
    with pytest.raises(ValueError) as caught:
        safe_source_url(url)
    assert url not in str(caught.value) and 'secret' not in str(caught.value)
    result = parse_crossref(encoded(crossref(link=[{'URL': url, 'content-type': 'application/pdf'}])), DOI)
    assert result.locations == ()
    assert any('omitted' in warning for warning in result.warnings)
    assert all(url not in warning and 'secret' not in warning for warning in result.warnings)


@pytest.mark.parametrize('raw', (
    b'', b'\xff', b'[]', b'{"a":1,"a":2}', b'{"a":NaN}',
    b'{"a":Infinity}', b'{not JSON}', b'[' * 40 + b'0' + b']' * 40,
))
def test_malformed_or_ambiguous_json_is_not_accepted(raw):
    with pytest.raises(ValueError):
        parse_crossref(raw, DOI)


def test_exact_response_limit_is_checked_before_json_decoding():
    base = encoded(crossref())
    raw = base + b' ' * (MAX_RESPONSE_BYTES - len(base))
    assert parse_crossref(raw, DOI).raw_json == raw
    with pytest.raises(ValueError, match='2 MiB'):
        parse_crossref(raw + b' ', DOI)


@pytest.mark.parametrize('changes', (
    {'title': ['x' * (MAX_TEXT + 1)]},
    {'author': [{'name': 'Author'}] * (MAX_AUTHORS + 1)},
    {'link': [{'URL': 'https://repository.example/a'}] * (MAX_LOCATIONS + 1)},
    {'title': 'Not an array'}, {'author': 'Not a list'},
    {'volume': {'not': 'text'}}, {'issued': {'date-parts': [[True]]}},
))
def test_excess_or_wrong_type_metadata_is_rejected_instead_of_truncated(changes):
    with pytest.raises(ValueError):
        parse_crossref(encoded(crossref(**changes)), DOI)


def test_dataclasses_are_deeply_immutable_and_digest_binds_exact_bytes():
    raw = encoded(crossref())
    preview = parse_crossref(raw, DOI)
    with pytest.raises(FrozenInstanceError):
        preview.title = 'Changed'
    with pytest.raises(ValueError):
        replace(preview, authors=['Changed'])
    with pytest.raises(ValueError):
        replace(preview, raw_json=b'{}')
    with pytest.raises(ValueError):
        MetadataPreview('crossref', DOI, raw_json=b'{}', raw_sha256='0' * 64)
    assert MetadataPreview('crossref', DOI, raw_json=b'{}').raw_sha256 == sha256(b'{}').hexdigest()


def test_location_identity_binds_all_permission_and_version_claims():
    original = AccessLocation('unpaywall', 'https://repository.example/paper.pdf',
        format='pdf', license='cc-by', version='acceptedVersion', reported_open_access=True)
    assert original.id == replace(original).id and original.host == 'repository.example'
    changed = (replace(original, license='cc-by-nc'), replace(original, version='publishedVersion'),
        replace(original, reported_open_access=None), replace(original, provider='crossref'),
        replace(original, landing_url='https://repository.example/other'),
        replace(original, host_type='publisher'), replace(original, format='html'))
    assert all(item.id != original.id for item in changed)
    with pytest.raises(ValueError):
        replace(original, reported_open_access=1)


def test_provider_request_does_not_allow_unrelated_host_or_arbitrary_queries():
    with pytest.raises(ValueError):
        ProviderRequest('crossref', 'https://attacker.example/works/10.1234%2Ftest')
    with pytest.raises(ValueError):
        ProviderRequest('crossref', 'https://api.crossref.org/members')
    with pytest.raises(ValueError):
        ProviderRequest('crossref', 'https://api.crossref.org/works/10.1234%2Ftest',
                        (('private_document', 'secret'),))


@pytest.mark.parametrize('control', ('\u0080', '\u202e', '\u2066', '\u2028', '\ud800'))
def test_metadata_controls_are_rejected_before_preview_or_catalog_apply(control):
    raw = json.dumps(crossref(title=['Visible' + control + 'name'])).encode('utf-8')
    with pytest.raises(ValueError, match='control'):
        parse_crossref(raw, DOI)


def test_normal_rtl_unicode_names_remain_unchanged():
    name = 'أحمد محمود'
    result = parse_crossref(encoded(crossref(author=[{'name': name}])), DOI)
    assert result.authors == (name,)



def _isbn_page(*records, total=None):
    return {'status': 'ok', 'message-type': 'work-list', 'message': {
        'total-results': len(records) if total is None else total,
        'items-per-page': 10, 'items': list(records)}}


@pytest.mark.parametrize('selected', (
    'ISBN-10: 0-306-40615-2', '978-0-306-40615-7', ' 9780306406157 ', '0306406152'))
def test_isbn_lookup_uses_the_existing_checksum_and_equivalence_key(selected):
    from carr_library.acquisition.models import normalize_lookup_isbn
    from carr_library.acquisition.providers import isbn_request
    assert normalize_lookup_isbn(selected) == '9780306406157'
    query = isbn_request(selected)
    assert query.provider == 'crossref' and query.endpoint == 'https://api.crossref.org/works'
    assert query.query == (('filter', 'isbn:9780306406157'), ('rows', '10'))


def test_isbn_work_list_keeps_each_real_doi_and_exact_raw_response_without_book_or_rights_inference():
    from carr_library.acquisition.providers import parse_crossref_isbn
    first = crossref(ISBN=['0-306-40615-2'], type='book', title=['Entire deposited book'])['message']
    second = crossref(DOI='10.1234/chapter', ISBN=['9780306406157'], type='book-chapter',
        title=['Deposited chapter'], link=[{'URL': 'https://publisher.example/chapter.pdf',
            'content-type': 'application/pdf'}])['message']
    raw = b'\n' + encoded(_isbn_page(first, second)) + b'\n'
    result = parse_crossref_isbn(raw, 'ISBN 0306406152')
    assert result.isbn == '9780306406157' and result.total_results == 2
    assert [row.doi for row in result.records] == [DOI, '10.1234/chapter']
    assert [row.title for row in result.records] == ['Entire deposited book', 'Deposited chapter']
    assert result.records[0].item_type == 'book' and result.records[1].item_type == 'other'
    for row in result.records:
        assert row.raw_json is raw and row.raw_sha256 == sha256(raw).hexdigest()
        assert row.source_url == 'https://api.crossref.org/works?filter=isbn%3A9780306406157&rows=10'
    link, = result.records[1].locations
    assert link.license == '' and link.reported_open_access is None
    assert result.records[1].authors == ('Олексій Тест', '東京研究会')


def test_isbn_empty_and_bounded_first_page_do_not_claim_an_exhaustive_book_database():
    from carr_library.acquisition.providers import parse_crossref_isbn
    empty = parse_crossref_isbn(encoded(_isbn_page()), '9780306406157')
    assert empty.records == () and empty.total_results == 0
    items = [crossref(DOI=f'10.1234/chapter-{index}', ISBN=['9780306406157'])['message']
             for index in range(10)]
    result = parse_crossref_isbn(encoded(_isbn_page(*items, total=500)), '9780306406157')
    assert len(result.records) == 10 and result.total_results == 500
    assert len({row.doi for row in result.records}) == 10


@pytest.mark.parametrize('alter', (
    'wrong-type', 'boolean-count', 'negative-count', 'missing-items', 'partial-page',
    'excess-items', 'duplicate-doi', 'missing-doi', 'invalid-doi', 'wrong-isbn',
    'missing-isbn', 'bad-checksum', 'boolean-page-size', 'changed-page-size', 'not-ok'))
def test_isbn_result_cannot_adopt_mismatching_or_incomplete_provider_identity(alter):
    from carr_library.acquisition.providers import parse_crossref_isbn
    record = crossref(ISBN=['9780306406157'])['message']
    value = _isbn_page(record)
    message = value['message']
    if alter == 'wrong-type': value['message-type'] = 'work'
    elif alter == 'boolean-count': message['total-results'] = True
    elif alter == 'negative-count': message['total-results'] = -1
    elif alter == 'missing-items': del message['items']
    elif alter == 'partial-page': message['total-results'] = 2
    elif alter == 'excess-items':
        message['items'] = [record] * 11
        message['total-results'] = 11
    elif alter == 'duplicate-doi':
        message['items'] = [record, dict(record)]
        message['total-results'] = 2
    elif alter == 'missing-doi': del record['DOI']
    elif alter == 'invalid-doi': record['DOI'] = 'invented-book-identifier'
    elif alter == 'wrong-isbn': record['ISBN'] = ['9781861972712']
    elif alter == 'missing-isbn': del record['ISBN']
    elif alter == 'bad-checksum': record['ISBN'] = ['9780306406158']
    elif alter == 'boolean-page-size': message['items-per-page'] = True
    elif alter == 'changed-page-size': message['items-per-page'] = 1000
    else: value['status'] = 'failed'
    with pytest.raises((ValueError, TypeError)):
        parse_crossref_isbn(encoded(value), '9780306406157')


@pytest.mark.parametrize('query', (
    (('filter', 'isbn:9780306406157'), ('rows', '11')),
    (('filter', 'isbn:9780306406157,has-full-text:true'), ('rows', '10')),
    (('filter', 'isbn:9780306406158'), ('rows', '10')),
    (('filter', 'isbn:0306406152'), ('rows', '10')),
    (('rows', '10'),),
    (('filter', 'isbn:9780306406157'), ('rows', '10'), ('cursor', '*')),
    (('filter', 'isbn:9780306406157'), ('rows', '10'), ('query', 'private text')),
    (('filter', 'isbn:9780306406157'), ('rows', '10'), ('filter', 'isbn:9781861972712')),
))
def test_isbn_request_cannot_broaden_to_fuzzy_query_cursor_or_another_filter(query):
    with pytest.raises(ValueError):
        ProviderRequest('crossref', 'https://api.crossref.org/works', query)


def test_isbn_cancellation_during_actual_second_record_keeps_no_partial_result(monkeypatch):
    from threading import Event
    from carr_library.acquisition import providers
    stop, observed = Event(), []
    actual = providers._crossref_record
    def record(*args, **kwargs):
        result = actual(*args, **kwargs)
        observed.append(result.doi)
        stop.set()
        return result
    monkeypatch.setattr(providers, '_crossref_record', record)
    raw = encoded(_isbn_page(
        crossref(ISBN=['9780306406157'])['message'],
        crossref(DOI='10.1234/second', ISBN=['9780306406157'])['message']))
    with pytest.raises(InterruptedError):
        providers.parse_crossref_isbn(raw, '9780306406157', cancelled=stop.is_set)
    assert observed == [DOI]


@pytest.mark.parametrize('permission', (False, None, 1, 'true'))
def test_isbn_lookup_denial_precedes_the_transport(permission):
    from carr_library.acquisition.providers import lookup_isbn
    calls = []
    def forbidden(*args, **kwargs):
        calls.append(args)
        raise AssertionError('No request without exact boolean consent.')
    with pytest.raises(PermissionError):
        lookup_isbn('9780306406157', transport=forbidden, consent=permission)
    assert calls == []


# OpenAlex uses the same bounded immutable preview and explicit consent boundary.
def openalex_record(**changes):
    location = dict(landing_page_url='https://repository.example/record',
        pdf_url='https://repository.example/paper.pdf', is_oa=True,
        license='cc-by', version='acceptedVersion',
        source={'display_name': 'Synthetic journal', 'type': 'repository',
                'host_organization_name': 'Not necessarily a publisher'})
    value = dict(id='https://openalex.org/W123456789', doi='https://doi.org/' + DOI,
        title='Точне джерело', display_name='Точне джерело', type='article',
        publication_year=2024, language='uk',
        authorships=[{'raw_author_name': 'Олексій Тест',
                      'author': {'display_name': 'Different normalized identity'}},
                     {'author': {'display_name': '東京研究会'}}],
        biblio={'volume': '7', 'issue': '2', 'first_page': 'e12', 'last_page': 'e19'},
        primary_location=location, best_oa_location=location,
        locations=[location], locations_count=1,
        abstract_inverted_index={'source': [1], 'Exact': [0, 2]})
    value.update(changes)
    return value


def test_openalex_exact_raw_order_extent_and_per_copy_claims():
    from carr_library.acquisition.providers import parse_openalex
    raw = b'\n ' + encoded(openalex_record()) + b' \n'
    result = parse_openalex(raw, 'https://doi.org/10.1234/TEST')
    assert result.doi == DOI and result.provider == 'openalex'
    assert result.title == 'Точне джерело'
    assert result.authors == ('Олексій Тест', '東京研究会')
    assert (result.year, result.item_type, result.container_title) == (
        '2024', 'article', 'Synthetic journal')
    assert (result.volume, result.issue, result.pages) == ('7', '2', 'e12–e19')
    assert result.publisher == '' and result.isbn == ()
    assert result.abstract == 'Exact source Exact'
    assert result.raw_json == raw and result.raw_sha256 == sha256(raw).hexdigest()
    assert result.source_url == 'https://api.openalex.org/works/https://doi.org/10.1234%2Ftest'
    location, = result.locations  # primary and best pointers are exact duplicates
    assert (location.version, location.license, location.reported_open_access) == (
        'acceptedVersion', 'cc-by', True)
    assert location.format == 'pdf' and location.host_type == 'repository'
    assert 'raw_json=' not in repr(result)
    assert any('metadata' in warning and 'language' in warning for warning in result.warnings)
    assert any('not a reuse license' in warning for warning in result.warnings)


def test_openalex_missing_fields_and_closed_copies_do_not_inherit_open_rights():
    from carr_library.acquisition.providers import parse_openalex
    closed = dict(pdf_url='https://publisher.example/closed.pdf', is_oa=False,
                  version='publishedVersion', license=None)
    unknown = dict(landing_page_url='https://repository.example/unknown')
    result = parse_openalex(encoded(openalex_record(authorships=[], title=None,
        display_name=None, publication_year=None, biblio={'last_page': '99'},
        primary_location=None, best_oa_location=None, locations=[closed, unknown],
        locations_count=2, abstract_inverted_index=None, language=None,
        open_access={'is_oa': True, 'oa_url': 'https://elsewhere.example/free.pdf'},
        content_urls={'pdf': 'https://content.openalex.org/works/W123.pdf?api_key=PRIVATE'},
        is_retracted=True, is_pulled=True)), DOI)
    assert (result.title, result.authors, result.year, result.pages, result.abstract) == ('', (), '', '', '')
    assert [(copy.reported_open_access, copy.license, copy.format) for copy in result.locations] == [
        (False, '', 'pdf'), (None, '', 'html')]
    assert all('content.openalex.org' not in copy.url and 'elsewhere' not in copy.url
               for copy in result.locations)
    assert any('is_retracted' in warning for warning in result.warnings)
    assert any('is_pulled' in warning for warning in result.warnings)
    assert any('no page extent' in warning for warning in result.warnings)
    assert 'PRIVATE' not in '\n'.join(result.warnings)


@pytest.mark.parametrize('problem', (
    'different-doi', 'invalid-id', 'authors-truncated', 'too-many-authors',
    'too-many-locations', 'incomplete-locations', 'boolean-location-count',
    'false-best-oa', 'string-oa', 'boolean-year', 'invalid-title', 'invalid-status',
))
def test_openalex_refuses_wrong_identity_incomplete_or_untyped_metadata(problem):
    from carr_library.acquisition.providers import parse_openalex
    record = openalex_record()
    if problem == 'different-doi':
        record['doi'] = 'https://doi.org/10.1234/other'
        # A merged/preprint alias is not the requested publication's main DOI.
        record['ids'] = {'doi': 'https://doi.org/' + DOI}
        record['locations'][0]['doi'] = 'https://doi.org/' + DOI
    elif problem == 'invalid-id': record['id'] = 'https://other.example/W123'
    elif problem == 'authors-truncated': record['is_authors_truncated'] = True
    elif problem == 'too-many-authors': record['authorships'] *= MAX_AUTHORS
    elif problem == 'too-many-locations': record['locations'] *= MAX_LOCATIONS + 1
    elif problem == 'incomplete-locations': record['locations_count'] = 2
    elif problem == 'boolean-location-count': record['locations_count'] = True
    elif problem == 'false-best-oa': record['best_oa_location']['is_oa'] = False
    elif problem == 'string-oa': record['locations'][0]['is_oa'] = 'true'
    elif problem == 'boolean-year': record['publication_year'] = True
    elif problem == 'invalid-title': record['title'] = 7
    elif problem == 'invalid-status': record['is_retracted'] = 'false'
    with pytest.raises(ValueError):
        parse_openalex(encoded(record), DOI)


@pytest.mark.parametrize('problem', (
    'duplicate', 'negative', 'boolean', 'gap', 'oversized-position',
    'not-a-list', 'empty-position-list', 'excessive-output',
))
def test_openalex_abstract_positions_are_complete_typed_and_bounded(problem):
    from carr_library.acquisition.providers import parse_openalex
    values = {
        'duplicate': {'a': [0], 'b': [0]},
        'negative': {'a': [-1]}, 'boolean': {'a': [True]},
        'gap': {'a': [1]}, 'oversized-position': {'a': [100_000]},
        'not-a-list': {'a': '0'}, 'empty-position-list': {'a': []},
        'excessive-output': {'a' * 100_000: [0, 1]},
    }
    with pytest.raises(ValueError):
        parse_openalex(encoded(openalex_record(abstract_inverted_index=values[problem])), DOI)


def test_openalex_unsafe_urls_and_missing_license_remain_explicit_claims():
    from carr_library.acquisition.providers import parse_openalex
    record = openalex_record()
    copy = record['locations'][0]
    copy['pdf_url'] = 'https://repository.example/paper.pdf?token=PRIVATE'
    copy['license'] = None
    result = parse_openalex(encoded(record), DOI)
    location, = result.locations
    assert location.url == 'https://repository.example/record' and location.format == 'html'
    assert location.license == '' and location.reported_open_access is True
    assert 'PRIVATE' not in '\n'.join(result.warnings)
    assert any('unsafe' in warning for warning in result.warnings)
    assert any('no explicit reuse license' in warning for warning in result.warnings)


def test_openalex_cancel_during_actual_abstract_reconstruction_never_returns_preview(monkeypatch):
    import carr_library.acquisition.providers as providers
    original = providers._openalex_abstract
    active = False
    checks = 0
    def scan(value, cancelled):
        nonlocal active
        active = True
        return original(value, cancelled)
    def cancelled():
        nonlocal checks
        if active:
            checks += 1
        return checks >= 3
    monkeypatch.setattr(providers, '_openalex_abstract', scan)
    with pytest.raises(InterruptedError, match='cancelled'):
        providers.parse_openalex(encoded(openalex_record()), DOI, cancelled=cancelled)
    assert checks == 3


def test_openalex_keyless_exact_request_cannot_become_search_or_credential_request():
    request = provider_request('openalex', DOI, config=ProviderConfig(
        crossref_mailto='private-crossref@example.org', unpaywall_email='private-unpaywall@example.org'))
    assert request.endpoint == 'https://api.openalex.org/works/https://doi.org/10.1234%2Ftest'
    assert request.query == ()
    for endpoint, query in (
        ('https://api.openalex.org/works', ()),
        (request.endpoint, (('api_key', 'NEVER-READ'),)),
        (request.endpoint, (('mailto', 'private@example.org'),)),
        (request.endpoint, (('cursor', '*'),)),
        ('https://api.openalex.org/works/W123', ()),
        ('https://content.openalex.org/works/https://doi.org/10.1234%2Ftest', ()),
    ):
        with pytest.raises(ValueError):
            ProviderRequest('openalex', endpoint, query)
    calls = []
    for consent in (False, 1):
        with pytest.raises(PermissionError):
            lookup_doi('openalex', DOI, transport=lambda *a, **k: calls.append(a), consent=consent)
    assert calls == []


def test_openalex_conflicting_copy_claims_are_never_coalesced_by_url():
    from carr_library.acquisition.providers import parse_openalex
    record = openalex_record()
    original = record['locations'][0]
    closed = dict(original, is_oa=False, license=None, version='publishedVersion')
    record.update(locations=[original, closed], locations_count=2)
    result = parse_openalex(encoded(record), DOI)
    assert len(result.locations) == 2
    assert {copy.url for copy in result.locations} == {original['pdf_url']}
    assert {(copy.reported_open_access, copy.license, copy.version)
            for copy in result.locations} == {
                (True, 'cc-by', 'acceptedVersion'), (False, '', 'publishedVersion')}
    assert result.locations[0].id != result.locations[1].id

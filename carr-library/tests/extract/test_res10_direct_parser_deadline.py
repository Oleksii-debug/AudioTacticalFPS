"""Direct adapter entry points must reject invalid deadlines before parsing."""
import pytest
from carr_library.extract.document_formats_text import extract_text_document, TEXT_SUFFIXES
from carr_library.extract.document_formats_xml import extract_xml_document, SUPPORTED_SUFFIXES


@pytest.mark.parametrize('extractor,suffix', [(extract_text_document, s) for s in sorted(TEXT_SUFFIXES)] +
                         [(extract_xml_document, s) for s in sorted(SUPPORTED_SUFFIXES)])
@pytest.mark.parametrize('deadline', [10**400, -(10**400), float('inf'), -float('inf'),
                                      float('nan'), True, False, '10', []],
                         ids=['huge-positive', 'huge-negative', 'inf', 'negative-inf',
                              'nan', 'true', 'false', 'string', 'list'])
def test_direct_adapter_rejects_invalid_deadline(extractor, suffix, deadline):
    with pytest.raises(ValueError):
        extractor(b'preview', suffix, deadline=deadline)


@pytest.mark.parametrize('suffix,data,expected', [
    pytest.param('.md', 'Ґрунт та kôň\r\n'.encode('utf-8'), 'Ґрунт та kôň\r\n', id='markdown'),
    pytest.param('.fb2', ('<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
                          '<body><section><p>Ґрунт та kôň</p></section></body></FictionBook>').encode('utf-8'),
                 'Ґрунт та kôň', id='fictionbook'),
])
@pytest.mark.parametrize('stage', ['adapter', 'dispatch'])
@pytest.mark.parametrize('signal,expected_error', [
    ('stop', InterruptedError), ('deadline', TimeoutError),
])
def test_final_digest_settles_control_before_preview_delivery(
        monkeypatch, suffix, data, expected, stage, signal, expected_error):
    from hashlib import sha256
    import time
    from types import SimpleNamespace
    from carr_library.extract import document_formats, document_formats_text, document_formats_xml

    if stage == 'dispatch':
        target = document_formats
        extract = target.extract_document
    elif suffix == '.md':
        target = document_formats_text
        extract = target.extract_text_document
    else:
        target = document_formats_xml
        extract = target.extract_xml_document

    deadline = time.monotonic() + 1000
    clock = [deadline - 100]
    stopped = [False]
    calls = []
    observed = []
    source_digest = sha256(data).hexdigest()

    def controlled_hash(value):
        digest = sha256(value)
        calls.append(value)
        # One-record fixtures: the adapter hashes the record then source;
        # the dispatcher independently hashes source then the record.
        if len(calls) != 2:
            return digest
        assert value == (data if stage == 'adapter' else expected.encode('utf-8'))

        class FinalHash:
            def hexdigest(self):
                result = digest.hexdigest()
                observed.append(result)
                if signal == 'stop':
                    stopped[0] = True
                else:
                    clock[0] = deadline + 1
                return result

        return FinalHash()

    with monkeypatch.context() as context:
        context.setattr(target, 'sha256', controlled_hash)
        context.setattr(target, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
        with pytest.raises(expected_error):
            extract(data, suffix, cancelled=lambda: stopped[0], deadline=deadline)
    assert len(observed) == 1
    assert len(calls) == 2

    # A fresh explicit retry uses the same immutable bytes; no stale success
    # or partial record is returned from the interrupted attempt.
    stopped[0] = False
    clock[0] = deadline - 100
    result = extract(data, suffix, cancelled=lambda: stopped[0], deadline=deadline)
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == source_digest
    record, = result['records']
    assert record['raw_text'] == expected
    assert record['text_sha256'] == sha256(expected.encode('utf-8')).hexdigest()
    assert record['printed_label_verified'] is False
    assert sha256(data).hexdigest() == source_digest

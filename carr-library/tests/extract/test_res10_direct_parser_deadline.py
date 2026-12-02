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

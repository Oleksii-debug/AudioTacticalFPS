"""FictionBook incomplete content must not publish a misleading preview."""
from hashlib import sha256
import pytest

from carr_library.extract import document_formats_xml as module


def parse_body(ns, body):
    budget = module._Budget(max_chars=10000)
    if ns == module.FB2:
        data = f'<FictionBook xmlns="{ns[1:-1]}"><body>{body}</body></FictionBook>'.encode()
        module._fb2(data, budget)
    else:
        data = f'<fb3-body xmlns="{ns[1:-1]}">{body}</fb3-body>'.encode()
        module._fiction_blocks(module._xml(data, budget), ns, budget, {'part': 'fb3/body.xml'})
    return budget


@pytest.mark.parametrize('ns', [module.FB2, module.FB3])
@pytest.mark.parametrize('fragment', [
    '<p clipped="true">truncated</p>',
    '<p>before<emphasis clipped="1">truncated</emphasis>after</p>',
    '<p>before<image clipped="true"/>after</p>',
    '<p>before<paper-page-break clipped="1"/>after</p>',
    '<image clipped="1"/>',
    '<empty-line clipped="true"/>',
    '<section clipped="1"><p>truncated</p></section>',
    '<p>before<clipped/>after</p>',
])
def test_clipped_content_fails_closed(ns, fragment):
    with pytest.raises(ValueError, match='Incomplete FictionBook fragments'):
        parse_body(ns, '<section><p>intact</p>' + fragment + '</section>')


@pytest.mark.parametrize('extra,attrs,message', [
    ('<extension><p>lost</p></extension>', '', 'root structure'),
    ('<x:body xmlns:x="urn:unknown"><x:p>lost</x:p></x:body>', '', 'root structure'),
    ('<clipped/>', '', 'Incomplete FictionBook fragments'),
    ('', ' clipped="true"', 'Incomplete FictionBook fragments'),
])
def test_fb2_rejects_unadmitted_root_content(extra, attrs, message):
    data = f'<FictionBook xmlns="{module.FB2[1:-1]}"{attrs}><body><section><p>intact</p></section></body>{extra}</FictionBook>'.encode()
    with pytest.raises(ValueError, match=message):
        module._fb2(data, module._Budget(max_chars=10000))


@pytest.mark.parametrize('ns', [module.FB2, module.FB3])
def test_ordinary_unicode_text_and_location_stay_intact(ns):
    result = parse_body(ns, '<section><p clipped="false">Ґанок <emphasis>kôň e&#x301;</emphasis><image/> — text.</p><p>Другий</p></section>')
    assert [r['raw_text'] for r in result.records] == ['Ґанок kôň e\u0301 — text.', 'Другий']
    assert [r['logical_locator']['path'] for r in result.records] == [[1, 1], [1, 2]]
    for record in result.records:
        assert record['text_sha256'] == sha256(record['raw_text'].encode()).hexdigest()
        assert record['printed_label_verified'] is False
    assert 'inline_notes_images_not_read' in result.warnings


def test_fb2_metadata_and_second_body_remain_supported():
    data = f'<FictionBook xmlns="{module.FB2[1:-1]}"><stylesheet>css</stylesheet><description><title-info/></description><body><section><p>One</p></section></body><body name="notes"><section><p>Two</p></section></body><binary id="cover">AA==</binary></FictionBook>'.encode()
    budget = module._Budget(max_chars=10000)
    module._fb2(data, budget)
    assert [r['raw_text'] for r in budget.records] == ['One', 'Two']
    assert [r['logical_locator']['body'] for r in budget.records] == [1, 2]

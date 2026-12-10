"""Paired reproduction with an independently generated, original XLSX.

Run from carr-library with its src and bootstrap on PYTHONPATH. XlsxWriter
3.2.9 is an evidence generator only, not a new application dependency.
"""
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from zipfile import ZipFile

import xlsxwriter
from carr_library.extract.document_formats_xml import extract_xml_document


BASE = '59d92dd721e6c7c7152bad87e57087c3a350e45f'
SOURCE = 'carr-library/src/carr_library/extract/document_formats_xml.py'
out = Path(__file__).resolve().parent
root = out.parents[3]
before = subprocess.run(['git', 'show', BASE + ':' + SOURCE], cwd=root,
                        check=True, stdout=subprocess.PIPE).stdout
baseline = ModuleType('carr_library.extract._xlsx_baseline')
baseline.__package__ = 'carr_library.extract'
sys.modules[baseline.__name__] = baseline
exec(compile(before, BASE + ':' + SOURCE, 'exec'), baseline.__dict__)

expected = ['Перед\rПісля', 'Literal _x0041_ and _x000D_',
            '_x005F_x0041_ e\u0301 🙂', 'Unicode Україна 🙂 e\u0301']
stream = BytesIO()
with xlsxwriter.Workbook(stream, {'in_memory': True}) as workbook:
    workbook.set_properties({'title': 'Original synthetic text fidelity cases',
                             'created': datetime(2026, 12, 10)})
    sheet = workbook.add_worksheet('Text')
    for row, value in enumerate(expected):
        sheet.write_string(row, 0, value)
data = stream.getvalue()
old = baseline.extract_xml_document(data, '.xlsx')
new = extract_xml_document(data, '.xlsx')
old_values = [row['raw_text'] for row in old['records']]
new_values = [row['raw_text'] for row in new['records']]
assert old_values != expected and new_values == expected
assert old['provenance']['asset_sha256'] == new['provenance']['asset_sha256'] == sha256(data).hexdigest()
with ZipFile(BytesIO(data)) as archive:
    stored = archive.read('xl/sharedStrings.xml').decode('utf-8')
report = dict(scope='XLSX source text only; no Windows, NVDA or model quality claim',
    baseline_commit=BASE, baseline_source_sha256=sha256(before).hexdigest(),
    tested_source_sha256=sha256((root / SOURCE).read_bytes()).hexdigest(),
    writer=dict(name='XlsxWriter', version=xlsxwriter.__version__),
    python=sys.version, source_bytes=len(data), source_sha256=sha256(data).hexdigest(),
    expected=expected, baseline=old_values, fixed=new_values,
    baseline_matches=[a == b for a, b in zip(expected, old_values)],
    fixed_matches=[a == b for a, b in zip(expected, new_values)],
    stored_shared_strings=stored, source_unchanged=True)
(out / 'original-synthetic.xlsx').write_bytes(data)
(out / 'paired-writer.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(dict(baseline=report['baseline_matches'], fixed=report['fixed_matches'],
                     source_sha256=report['source_sha256']), ensure_ascii=False))

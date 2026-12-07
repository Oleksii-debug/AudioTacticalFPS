"""Diagnostic only: exact lexical validator/worker on different CPython UCD versions."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

SOURCE = Path(__file__).resolve().parents[2] / 'src/carr_library/reader/ukrainian_stress.py'
BLOB = 'eae2c0bc1f590917a985b8386a6184ed0328cc1c'
NAMES = {'ACUTE', 'VOWELS', 'WORD', '_DECOMPOSED', '_WORKER',
         '_opaque_mark', '_lexical_shadow', '_has_marks', '_worker_input', 'validate_stress_result'}

def exact_contract():
    raw = SOURCE.read_bytes()
    blob = hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest()
    assert blob == BLOB, blob
    nodes = []
    found = set()
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign):
            name = node.targets[0].id if isinstance(node.targets[0], ast.Name) else None
        elif isinstance(node, ast.FunctionDef):
            name = node.name
        else:
            name = None
        if name in NAMES:
            nodes.append(node)
            found.add(name)
    assert found == NAMES
    scope = {'json': json, 're': re, 'unicodedata': unicodedata}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), scope)
    return scope

def verdict(scope, original, proposed):
    try:
        return scope['validate_stress_result'](original, proposed) == proposed
    except ValueError:
        return False

def invoke(executable, args, data=None):
    completed = subprocess.run([executable, '-I', '-B', '-X', 'utf8', *args],
                               input=data, capture_output=True, timeout=30)
    if completed.returncode:
        raise RuntimeError(completed.stderr.decode('utf-8', 'replace'))
    return json.loads(completed.stdout)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--validate-stdin', action='store_true')
    args = parser.parse_args()
    scope = exact_contract()
    if args.validate_stdin:
        cases = json.load(sys.stdin)
        print(json.dumps([verdict(scope, a, b) for a, b in cases]))
        return
    assert sys.version_info[:2] == (3, 11)
    assert args.worker and args.output
    new = invoke(str(args.worker), ['-c', (
        'import json,sys,unicodedata as u; '
        'print(json.dumps({"python":sys.version,"version":u.unidata_version,'
        '"major_minor":list(sys.version_info[:2]),'
        '"marks":[i for i in range(0x110000) if u.category(chr(i)).startswith("M")],'
        '"symbols":[i for i in range(0x110000) if u.category(chr(i))[0] in "SP"]}))'
    )])
    assert new['major_minor'] == [3, 14]
    marks = [chr(cp) for cp in new['marks']
             if not unicodedata.category(chr(cp)).startswith('M')
             and not re.fullmatch(r'\w', chr(cp))]
    assert marks, 'No newly recognized marks found'
    symbols = [chr(cp) for cp in new['symbols']
               if unicodedata.category(chr(cp)) == 'Cn']
    assert symbols, 'No newly assigned symbols found'
    words = ['сло' + mark + 'во' for mark in marks]
    cases = [(word, bad) for word in words for bad in
             (word[:3] + '\u0301' + word[3:], word + '\u0301')]
    host = [verdict(scope, a, b) for a, b in cases]
    worker = invoke(str(args.worker), [str(Path(__file__).resolve()), '--validate-stdin'],
                    json.dumps(cases, ensure_ascii=False).encode())
    controls = [('сло\u0483во', 'сло\u0301\u0483во'),
                ('слово', 'сло\u0301во'), ('за\u0301мок', 'за\u0301мо\u0301к')]
    assert [verdict(scope, *row) for row in controls] == [False, True, False]
    assert invoke(str(args.worker), [str(Path(__file__).resolve()), '--validate-stdin'],
                  json.dumps(controls, ensure_ascii=False).encode()) == [False, True, False]
    # The exact embedded worker is executed with a synthetic dictionary that
    # stresses every eligible fragment, not a model or owner dictionary.
    with tempfile.TemporaryDirectory() as temp:
        (Path(temp) / 'ukrainian_word_stress.py').write_text(
            "class Disambiguation: Dictionary=0\n"
            "class OnAmbiguity: Skip=0\n"
            "class StressSymbol: CombiningAcuteAccent=0\n"
            "class Stressifier:\n"
            "    def __init__(self, **kw): pass\n"
            "    def __call__(self, word):\n"
            "        for i,c in enumerate(word):\n"
            "            if c in 'аеєиіїоуюяАЕЄИІЇОУЮЯ': return word[:i+1]+'\\u0301'+word[i+1:]\n"
            "        return word\n", encoding='utf-8')
        passage = ', '.join(words) + ', слово'
        expected = ', '.join(words) + ', сло\u0301во'
        # New punctuation/symbols are opaque to the host although the worker
        # can recognize them as separators. Carry the host positions over the wire.
        symbol_words = [template.format(mark=mark) for mark in symbols
                        for template in ('сло{mark}во', '{mark}слово', 'слово{mark}')]
        passage = ', '.join(symbol_words) + ', ' + passage
        expected = ', '.join(symbol_words) + ', ' + expected
        assert len(passage) <= 24000
        actual = invoke(str(args.worker), ['-S', '-c', scope['_WORKER'], temp, scope['WORD'].pattern],
                        scope['_worker_input'](passage))
    mismatches = [i for i, (a, b) in enumerate(zip(host, worker)) if a and not b]
    receipt = {'status': 'FAIL' if mismatches or any(host) or any(worker) else 'PASS',
               'source_blob': BLOB, 'source_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
               'host_python': sys.version, 'host_ucd': unicodedata.unidata_version,
               'worker_python': new['python'], 'worker_ucd': new['version'],
               'new_marks': len(marks), 'cases': len(cases),
               'new_symbols': len(symbols), 'symbol_word_cases': len(symbol_words),
               'host_admitted_invalid': sum(host), 'worker_admitted_invalid': sum(worker),
               'host_worker_disagreements': len(mismatches),
               'first_codepoints': [f'U+{ord(mark):04X}' for mark in marks[:20]],
               'actual_embedded_worker_preserved': actual == expected,
               'host_accepted_actual_worker': verdict(scope, passage, actual),
               'synthetic_dictionary': True, 'real_kx47_dictionary': 'NOT_RUN',
               'acoustic_nvda': 'NOT_RUN'}
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=True), flush=True)
    assert actual == expected and verdict(scope, passage, actual)
    assert not any(host) and not any(worker), 'A validator accepted an unsupported mark'
    assert not mismatches, 'Host and worker disagree'

if __name__ == '__main__':
    main()

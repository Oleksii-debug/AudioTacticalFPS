"""Frozen diagnostic plan; no checkpoint migration or output rewriting."""
from hashlib import sha1
import importlib.util
import os
from pathlib import Path
import sys

DONOR_BLOB = 'db8f045386dfac4216cc4133aef6dec15f508502'
LOOPBACK_BLOB = '9c90a5d9cce150b1cd07adf66fd9cb5366f7292e'
EN = ('On 24 November 2026, Olena and Mykola inspected a mechanical spring that had fractured during the spring inspection. '
      'The team recorded 17 observations at the workshop, but only three samples passed the verification. '
      'The measured length was 1.25 metres, not 12.5 metres. '
      'Two cranes stood beside the building site, and the engineer asked whether their load limit had been exceeded. '
      'Although the instruments were functioning, the report does not prove that resonance caused the failure. '
      'The original records must remain immutable even if a later technical interpretation is corrected.')
EN_BG = ('Engineering and archive management report. Spring denotes a mechanical component in the first occurrence and the season in the second. '
         'Cranes near the building site are lifting machines. The measurements, identifiers, negation, and original quotation are factual evidence.')
UK_HEAD = 'Значення'
LITERAL = ' A_B-09 '
UK_TAIL = ('є позначкою, а не паролем. Майстер замінив кран на кухні, а не будівельний механізм. '
           'Він знайшов ключ від дверей біля природного джерела. «Оригінал не замінювати», — сказав Микола. '
           'Після перезапуску продовжте з наступного незавершеного розділу.')
UK_CONTROL = ('У старовинному замку є замок на дверях, але двері не були замкнені. Олена внесла 42 євро в банку й потім сіла на березі річки. '
              'Пацієнт не прийняв другу дозу, хоча її йому видали вчасно. Ця примітка не доводить причинно-наслідкового зв’язку.')
UK_BG = ('Mixed technical, archival and clinical note. The building is a castle and the device on the door is a lock. A dose was supplied, but the patient did not take it. '
         'The identifier denotes a technical value. The kitchen fixture is for water. The source of water is natural.')
CASES = (
    ('OLD1', 'en-uk', EN[:509], EN_BG),
    ('OLD2', 'en-uk', EN[510:], EN_BG),
    ('SENT1', 'en-uk', EN[:483], EN_BG),
    ('SENT2', 'en-uk', EN[484:], EN_BG),
    ('LIT1', 'uk-en', UK_HEAD, UK_BG),
    ('LIT2', 'uk-en', UK_TAIL, UK_BG),
    ('WHOLE', 'uk-en', UK_HEAD + LITERAL + UK_TAIL, UK_BG),
    ('CONTROL', 'uk-en', UK_CONTROL, UK_BG),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def blob(path):
    raw = path.read_bytes()
    return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def validate():
    require(EN[509] == EN[483] == ' ', 'Retained separator changed.')
    require(EN[:483].endswith('failure.') and EN[484:].startswith('The original records must remain '), 'Sentence seam changed.')
    require(len({case[0] for case in CASES}) == 8 and all(0 < len(case[2].encode('utf-8')) <= 512 and 0 < len(case[3].encode('utf-8')) <= 2048 for case in CASES), 'Invalid case inventory.')
    require(tuple(len(case[2].encode('utf-8')) for case in CASES) == (509, 71, 483, 97, 16, 447, 471, 433), 'Byte geometry changed.')
    require(CASES[0][2] + ' ' + CASES[1][2] == CASES[2][2] + ' ' + CASES[3][2] == EN, 'Source reconstruction failed.')
    require(CASES[4][2] + LITERAL + CASES[5][2] == CASES[6][2] and CASES[6][2].count('A_B-09') == 1, 'Literal reconstruction failed.')


def load_donor():
    validate()
    path = Path(os.environ['RES09_CONTEXT_PROBE']).resolve(strict=True)
    require(blob(path) == DONOR_BLOB, 'Context controller identity changed.')
    spec = importlib.util.spec_from_file_location('context_probe', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.CASES = CASES
    return module


if __name__ == '__main__':
    load_donor().main()

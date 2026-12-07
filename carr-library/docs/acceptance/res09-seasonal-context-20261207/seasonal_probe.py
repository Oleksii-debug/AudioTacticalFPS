"""Targeted opt-in context diagnostic; never modifies production translation."""
from hashlib import sha1, sha256
import importlib.util
import os
from pathlib import Path
import sys

DONOR_BLOB = 'db8f045386dfac4216cc4133aef6dec15f508502'
EN_LONG = ('On 24 November 2026, Olena and Mykola inspected a mechanical spring that had fractured during the spring inspection. '
           'The team recorded 17 observations at the workshop, but only three samples passed the verification. '
           'The measured length was 1.25 metres, not 12.5 metres. '
           'Two cranes stood beside the building site, and the engineer asked whether their load limit had been exceeded. '
           'Although the instruments were functioning, the report does not prove that resonance caused the failure.')
UK_CONTROL = ('У старовинному замку є замок на дверях, але двері не були замкнені. Олена внесла 42 євро в банку й потім сіла на березі річки. '
              'Пацієнт не прийняв другу дозу, хоча її йому видали вчасно. Ця примітка не доводить причинно-наслідкового зв’язку.')
AMBIGUOUS = 'The spring inspection identified a crack.'
SEASON = 'The inspection took place in the spring season. Ukrainian terminology: spring (season) = весна; spring inspection (seasonal) = весняна перевірка.'
MECHANICAL = 'The inspection concerned a mechanical spring, not the season. Ukrainian terminology: spring (component) = пружина; spring inspection (component) = перевірка пружини.'
LONG_BG = ('The spring that fractured is a mechanical component; the spring inspection was a seasonal inspection. '
           'Ukrainian terminology: mechanical spring = механічна пружина; spring inspection = весняна перевірка; '
           'lifting crane = кран (masculine); resonance = резонанс (masculine). Preserve all dates, measurements and negation.')
CASES = (
    ('LONG', 'en-uk', EN_LONG, LONG_BG),
    ('SHORT', 'en-uk', EN_LONG.split('. ', 1)[0] + '.', LONG_BG),
    ('SEASON', 'en-uk', AMBIGUOUS, SEASON),
    ('MECHANICAL', 'en-uk', AMBIGUOUS, MECHANICAL),
    ('UKCONTROL', 'uk-en', UK_CONTROL, 'A historical castle, a door lock, a financial bank and a riverbank. The patient did not take the supplied dose.'),
    ('UKSEASON', 'uk-en', 'Під час весняної перевірки Олена виявила тріщину в механічній пружині. Звіт не доводить, що резонанс спричинив поломку.', 'The inspection took place in spring; the component was a mechanical spring. Preserve the lack of proven causality.'),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def blob(path):
    raw = path.read_bytes()
    return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def validate():
    require(sha256(EN_LONG.encode()).hexdigest() == 'c4ab606cab9bc842499f08fdd989b3df976fd5514a5593450d7d17a87409941a', 'Historical English source changed.')
    require(sha256(UK_CONTROL.encode()).hexdigest() == '37d5f9e509c7860f546f44ca7a80d9aa18ab2c5393433b51a73fa535d95c88ef', 'Historical Ukrainian source changed.')
    require(len(CASES) == len({row[0] for row in CASES}) == 6, 'Case inventory changed.')
    require(all(row[1] in ('en-uk', 'uk-en') and 0 < len(row[2].encode()) <= 512 and 0 < len(row[3].encode()) <= 2048 for row in CASES), 'Invalid case bounds.')
    require(CASES[2][2] == CASES[3][2] and CASES[2][3] != CASES[3][3], 'Ambiguous contrast changed.')
    require(EN_LONG.startswith(CASES[1][2]), 'Short source changed.')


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

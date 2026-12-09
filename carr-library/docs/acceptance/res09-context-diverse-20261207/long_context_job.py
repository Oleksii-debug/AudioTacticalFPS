"""Diverse document holdout using the exact previously qualified RES-09 controller.

No alternative adapter, no model-output rewriting. Human linguistic review remains
NOT_RUN; this only qualifies real requests, durability and preserved derivatives.
"""
from hashlib import sha1
import importlib.util
import os
from pathlib import Path

DONOR_BLOB = 'db59a905440d15ddb40d60f1e025d1caf933f248'
GATEWAY = '90615002d084019bfb4607e9252c3bbbccf2afbe'
CASES = (
    ('en', 'uk',
     'Laboratory and archive report\n\n'
     'On 24 November 2026, Olena and Mykola inspected a mechanical spring that had fractured during the spring inspection. '
     'The team recorded 17 observations at the workshop, but only three samples passed the verification. '
     'The measured length was 1.25 metres, not 12.5 metres. '
     'Two cranes stood beside the building site, and the engineer asked whether their load limit had been exceeded. '
     'Although the instruments were functioning, the report does not prove that resonance caused the failure. '
     'The original records must remain immutable even if a later technical interpretation is corrected.\n\n'
     'At the archive, Iryna said, “Do not replace the original quotation.” '
     'The value A_B-09 is a label, not a password. The document may be paused, but confirmed portions must not be translated again after restart.',
     'Engineering and archive management report. Spring denotes a mechanical component in the first occurrence and the season in the second. Cranes near the building site are lifting machines. The measurements, identifiers, negation, and original quotation are factual evidence.'),
    ('uk', 'en',
     'Запис наукової лабораторії\n\n'
     'У старовинному замку є замок на дверях, але двері не були замкнені. '
     'Олена внесла 42 євро в банку й потім сіла на березі річки. '
     'Пацієнт не прийняв другу дозу, хоча її йому видали вчасно. '
     'Ця примітка не доводить причинно-наслідкового зв’язку.\n\n'
     'Значення A_B-09 є позначкою, а не паролем. '
     'Майстер замінив кран на кухні, а не будівельний механізм. '
     'Він знайшов ключ від дверей біля природного джерела. '
     '«Оригінал не замінювати», — сказав Микола. Після перезапуску продовжте з наступного незавершеного розділу.',
     'Mixed technical, archival and clinical note. The building is a castle and the device on the door is a lock. A dose was supplied, but the patient did not take it. The identifier denotes a technical value. The kitchen fixture is for water. The source of water is natural.'),
)

def main():
    source = Path(os.environ['RES09_CONTEXT_DONOR'])
    raw = source.read_bytes()
    if sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() != DONOR_BLOB:
        raise ValueError('The retained contextual controller identity changed.')
    if any(len(value.encode('utf-8')) <= 512 or len(background.encode('utf-8')) > 2048
           for _, _, value, background in CASES):
        raise ValueError('A diverse document or its context violates the holdout bounds.')
    spec = importlib.util.spec_from_file_location('qualified_context_job', source)
    controller = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(controller)
    controller.CASES = CASES
    controller.GATEWAY = GATEWAY
    controller.main()

if __name__ == '__main__':
    main()

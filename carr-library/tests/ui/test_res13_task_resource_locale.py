"""Real resource-policy validation messages use the task-view locale boundary."""
import os
from pathlib import Path
import runpy

import pytest
from test_res13_task_policy_integrity import source


@pytest.fixture(scope='module')
def task_text():
    path = Path(os.environ.get('RES13_POLICY_LABEL_SOURCE',
        Path(__file__).resolve().parents[2] / 'src/carr_library/ui/operations_labels.py'))
    return runpy.run_path(str(path))['task_text']


@pytest.mark.parametrize('kwargs,uk', [
    ({'cpu_slots':0}, 'Кількість слотів CPU має бути цілим числом від 1 до 65536.'),
    ({'cpu_slots':65537}, 'Кількість слотів CPU має бути цілим числом від 1 до 65536.'),
    ({'cpu_slots':True}, 'Кількість слотів CPU має бути цілим числом від 1 до 65536.'),
    ({'memory_bytes':-1}, 'Заявлений обсяг пам’яті має бути цілим числом від 0 до 9223372036854775807 байтів.'),
    ({'memory_bytes':2**63}, 'Заявлений обсяг пам’яті має бути цілим числом від 0 до 9223372036854775807 байтів.'),
    ({'disk_bytes':-1}, 'Заявлений обсяг дискового простору має бути цілим числом від 0 до 9223372036854775807 байтів.'),
    ({'disk_bytes':2**63}, 'Заявлений обсяг дискового простору має бути цілим числом від 0 до 9223372036854775807 байтів.'),
    ({'min_free_disk_bytes':-1}, 'Резерв вільного місця на диску має бути цілим числом від 0 до 9223372036854775807 байтів.'),
    ({'min_free_disk_bytes':2**63}, 'Резерв вільного місця на диску має бути цілим числом від 0 до 9223372036854775807 байтів.'),
    ({'max_leases':0}, 'Ліміт активних резервувань має бути цілим числом від 1 до 4096.'),
    ({'max_leases':4097}, 'Ліміт активних резервувань має бути цілим числом від 1 до 4096.'),
    ({'gpu_devices':'invalid'}, 'Список лімітів GPU має містити не більше 64 пар «пристрій — кількість байтів».'),
    ({'gpu_devices':tuple((f'cuda:{i}',1) for i in range(65))}, 'Список лімітів GPU має містити не більше 64 пар «пристрій — кількість байтів».'),
    ({'gpu_devices':(('cuda:0',),)}, 'Для ліміту GPU потрібні точний ідентифікатор пристрою й обсяг пам’яті в байтах.'),
    ({'gpu_devices':(('cuda:0',1,2),)}, 'Для ліміту GPU потрібні точний ідентифікатор пристрою й обсяг пам’яті в байтах.'),
    ({'gpu_devices':(('cuda / private',1),)}, 'Некоректний ідентифікатор GPU; використовуйте стабільний несекретний ідентифікатор пристрою.'),
    ({'gpu_devices':(('Кирилиця',1),)}, 'Некоректний ідентифікатор GPU; використовуйте стабільний несекретний ідентифікатор пристрою.'),
    ({'gpu_devices':(('CUDA:0',1),)}, 'Ідентифікатори GPU мають бути унікальними й записаними малими літерами.'),
    ({'gpu_devices':(('cuda:0',1),('cuda:0',2))}, 'Ідентифікатори GPU мають бути унікальними й записаними малими літерами.'),
    ({'gpu_devices':(('cuda:0',0),)}, 'Заявлений обсяг пам’яті GPU має бути цілим числом від 1 до 9223372036854775807 байтів.'),
    ({'gpu_devices':(('cuda:0',2**63),)}, 'Заявлений обсяг пам’яті GPU має бути цілим числом від 1 до 9223372036854775807 байтів.'),
])
def test_model_errors_localize_without_modifying_canonical_message(source, task_text, kwargs, uk):
    with pytest.raises(ValueError) as error:
        source.ResourceLimits(**kwargs)
    raw = str(error.value)
    assert task_text('uk', raw) == uk
    assert task_text('en', raw) == raw and task_text('xx', raw) == raw
    assert 'private' not in task_text('uk', raw)


@pytest.mark.parametrize('fields,fragment', [
    ({'cpu':0}, 'Кількість слотів CPU'),
    ({'cpu':65537}, 'Кількість слотів CPU'),
    ({'max_leases':0}, 'Ліміт активних резервувань'),
    ({'max_leases':4097}, 'Ліміт активних резервувань'),
    ({'gpu':'cuda:0=0'}, 'Заявлений обсяг пам’яті GPU'),
    ({'gpu':'CUDA:0=2'}, 'Ідентифікатори GPU'),
    ({'gpu':'cuda:0=1\ncuda:0=2'}, 'Ідентифікатори GPU'),
    ({'gpu':'cuda private=1'}, 'Некоректний ідентифікатор GPU'),
    ({'gpu':'cuda:0=9223372036854775807'}, 'Заявлений обсяг пам’яті GPU'),
    ({'gpu':'\n'.join(f'cuda:{i}=1' for i in range(65))}, 'Список лімітів GPU'),
    ({'gpu':'cuda:0=abc'}, 'Вкажіть по одному GPU'),
    ({'gpu':'x'*16385}, 'Введіть список ідентифікаторів GPU'),
    ({'memory_mib':-1}, 'Ліміти ресурсів мають бути цілими числами'),
    ({'disk_gib':True}, 'Ліміти ресурсів мають бути цілими числами'),
])
def test_dialog_input_validation_uses_same_locale(source, task_text, fields, fragment):
    previous = source.ResourceLimits()
    values = source.policy_fields(previous); values.update(fields)
    with pytest.raises((ValueError,TypeError)) as error:
        source.policy_from_fields(**values, previous=previous)
    raw = str(error.value)
    assert fragment in task_text('uk', raw)
    assert task_text('en', raw) == raw


@pytest.mark.parametrize('raw', ['PRIVATE D:/Книга/漢字', 'asr:abc', 'GPU device: cuda:0',
                                 'CPU slots must be an integer between 2 and 65536.',
                                 'prefix: GPU device identifiers must be distinct and lowercase.',
                                 'GPU device identifiers must be distinct and lowercase. external'])
def test_unknown_diagnostic_remains_verbatim(task_text, raw):
    assert task_text('uk', raw) == raw and task_text('en', raw) == raw


def test_schema_and_controller_error_labels(source, task_text):
    with pytest.raises(ValueError) as error:
        source.ResourceLimits.from_dict({})
    assert task_text('uk', str(error.value)) == 'Непідтримувані поля лімітів ресурсів.'
    with pytest.raises(TypeError) as error:
        source.OperationsController().save(None)
    assert task_text('uk', str(error.value)) == 'Використовуйте перевірені локальні ліміти ресурсів.'
    raw = 'The owning workflow did not confirm the control request.'
    assert task_text('uk', raw) == 'Процес завдання не підтвердив приймання запиту керування.'
    assert task_text('en', raw) == raw

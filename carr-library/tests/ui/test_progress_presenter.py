from types import SimpleNamespace
from carr_library.ui.operation_progress import OperationProgress


class Control:
    def __init__(self):
        self.label = self.name = ''
        self.writes = self.value = self.pulses = 0

    def SetLabel(self, label):
        self.label = label
        self.writes += 1

    def SetName(self, name):
        self.name = name

    def SetValue(self, value):
        self.value = value

    def Pulse(self):
        self.pulses += 1


def presenter():
    p = OperationProgress.__new__(OperationProgress)
    p.library = object()
    messages = []
    p.frame = SimpleNamespace(library=p.library, ui_language='en', report=messages.append, messages=messages)
    p.closed = False
    p.gauge, p.label, query = Control(), Control(), Control()
    p._panel_labels = ((query, 'Read current progress', 'Read current operation progress'),)
    p._last_language = p._last_text = p._last_sequence = None
    p._notice_error = ''
    p._started, p.clock = 1, lambda: 8
    p._environment = lambda: None
    p.reporter = SimpleNamespace(event=SimpleNamespace(
        operation_id='op', parent_id=None, title='Import', state='running',
        total=4, completed=2, percent=50, unit='files', phase='', message='',
        total_changed_reason='', eta_seconds=None, sequence=1, terminal=False, text='Import; running; 50%.'))
    p.hub = SimpleNamespace(snapshot=lambda: (p.event,))
    p.notifications = SimpleNamespace(error='', offer=lambda events: None)
    return p, query


def test_switch_language_without_new_event_or_focus():
    p, query = presenter()
    p.tick()
    assert p.label.label == p.event.text
    p.frame.ui_language = 'uk'
    p.tick()
    assert 'Робота триває' in p.label.label
    assert query.label == 'Прочитати поточний перебіг'
    assert 'Перебіг' in p.gauge.name and p.gauge.value == 50
    assert p.frame.messages == []
    p.frame.ui_language = 'en'
    p.tick()
    assert p.label.label == p.event.text
    assert query.name == 'Read current operation progress'


def test_persistent_notice_remains_and_recovery_removes_it():
    p, _ = presenter()
    p.notifications.error = 'Output device unavailable'
    p.tick()
    assert p.label.label.endswith(p.notifications.error)
    p.event.sequence += 1
    p.event.text = 'Import; running; 75%.'
    p.event.percent = 75
    p.tick()
    assert '75%' in p.label.label and p.label.label.endswith(p.notifications.error)
    p.notifications.error = ''
    p.tick()
    assert p.label.label == p.event.text


def test_unchanged_text_does_not_reannounce():
    p, _ = presenter()
    p.tick()
    writes = p.label.writes
    p.tick()
    p.event.sequence += 1
    p.tick()
    assert p.label.writes == writes


def test_idle_notice_recovery():
    p, _ = presenter()
    p.reporter = None
    p.frame.ui_language = 'uk'
    p.notifications.error = 'Output device unavailable'
    p.tick()
    assert p.label.label == 'Немає активної операції. Output device unavailable'
    p.notifications.error = ''
    p.tick()
    assert p.label.label == 'Немає активної операції.'


def test_explicit_query_reports_elapsed_and_error():
    p, _ = presenter()
    p.frame.ui_language = 'uk'
    p.notifications.error = 'Output device unavailable'
    p.read_status()
    assert 'Минуло секунд: 7.' in p.frame.messages[-1]
    assert p.frame.messages[-1].endswith(p.notifications.error)

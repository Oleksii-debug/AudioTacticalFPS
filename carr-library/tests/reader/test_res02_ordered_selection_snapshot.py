"""Guard callbacks must not retarget an already admitted ordered book selection."""
import pytest
from carr_library.reader import book_source as source


@pytest.mark.parametrize('mutation', ['retarget-first', 'retarget-second', 'append',
                                      'remove', 'reverse', 'clear', 'range', 'topic'])
@pytest.mark.parametrize('callback', ['guard', 'cancelled'])
def test_ordered_capture_freezes_selection_before_callbacks(monkeypatch, mutation, callback):
    selections = [dict(workspace='w', edition='a', first=1, last=2, topic='t'),
                  dict(workspace='w', edition='b', first=3, last=4, topic='t')]
    calls = []
    changed = False

    def mutate():
        nonlocal changed
        if changed:
            return False
        changed = True
        if mutation == 'retarget-first':
            selections[0]['edition'] = 'other'
        elif mutation == 'retarget-second':
            selections[1]['edition'] = 'other'
        elif mutation == 'append':
            selections.append(dict(workspace='w', edition='other', first=1, last=2))
        elif mutation == 'remove':
            selections.pop()
        elif mutation == 'reverse':
            selections.reverse()
        elif mutation == 'clear':
            selections.clear()
        elif mutation == 'range':
            selections[0]['first'] = selections[0]['last'] = 7
        elif mutation == 'topic':
            selections[0]['topic'] = 'other-topic'
        return False

    def capture(library, workspace, edition, *, topic, first, last, chapter,
                revision, max_characters, budget):
        calls.append((workspace, edition, first, last, topic))
        return dict(text=edition, title=edition, source_anchor=dict(workspace=workspace,
            edition=edition, revision='r', positions=[dict(ordinal=first), dict(ordinal=last)]))

    monkeypatch.setattr(source, '_capture', capture)
    monkeypatch.setattr(source, '_validate_current', lambda library, item, budget: item)
    result = source.capture_sources(None, selections, max_documents=2, **{callback: mutate})
    assert changed
    assert calls == [('w', 'a', 1, 2, 't'), ('w', 'b', 3, 4, 't')]
    assert [item['text'] for item in result] == ['a', 'b']


def test_ordered_capture_cancellation_never_opens_source(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('A cancelled operation opened a source')
    monkeypatch.setattr(source, '_capture', unexpected)
    with pytest.raises(InterruptedError):
        source.capture_sources(None, [dict(workspace='w', edition='a')], cancelled=lambda: True)

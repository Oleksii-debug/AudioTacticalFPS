"""Portable negative controls for the exact native corpus evidence gate."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import pytest

source = Path(__file__).with_name('native_nvda_voice_corpus_smoke.py')
tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'SpeechObserver']
assert len(classes) == 1
namespace = {'os': os}
exec(compile(ast.Module(body=classes, type_ignores=[]), str(source), 'exec'), namespace)
Observer = namespace['SpeechObserver']
PID = 9123
NAME = 'Voice corpus review status'
HWND = 123456
FOCUS = dict(process_id=os.getpid(), window_handle=HWND, name=NAME)
OTHER = dict(process_id=os.getpid(), window_handle=HWND + 1, name='Other')
PHRASES = ['The reviewed copy is missing', 'Save to a new file']

def f(focus=FOCUS, pid=PID):
    return dict(kind='focus', pid=pid, **focus)

def s(text='The reviewed copy is missing. Save to a new file.', focus=FOCUS, pid=PID, synth='espeak'):
    return dict(kind='synth_speech', pid=pid, synth=synth, focus=focus, text=text)

def d(pid=PID, synth='espeak'):
    return dict(kind='synth_done', pid=pid, synth=synth)

def run(rows, marker=0):
    rows = [dict(row, sequence=i+1) for i,row in enumerate(rows)]
    report = {'speech_checks': []}
    observer = Observer(SimpleNamespace(read_events=lambda _: rows), None, PID, report)
    observer.require(marker, HWND, NAME, PHRASES, lambda predicate, timeout: predicate())
    return report['speech_checks'][0]

@pytest.mark.parametrize('rows', [[f(),s(),d()], [f(),s(PHRASES[0]),s(PHRASES[1]),d()]])
def test_fresh_valid(rows):
    result=run(rows)
    assert result['focus_sequences'][0] < result['speech_sequences'][0]
    assert result['speech_sequences'][-1] < result['synth_done_sequence']

@pytest.mark.parametrize('rows,marker', [
    ([f(pid=77),s(pid=77),d(pid=77)],0),
    ([f(),s(focus=OTHER),d()],0),
    ([f(),s(focus=dict(FOCUS,name='Wrong name')),d()],0),
    ([f(),s(synth='silence'),d()],0),
    ([f(),s(),d()],3),
    ([s(),d()],0),
    ([f(),s()],0),
    ([f(),d(),s()],0),
    ([s(),f(),d()],0),
    ([f(),s(),f(OTHER),d()],0),
    ([f(),s(),s('Other action',focus=OTHER),d()],0),
    ([f(),s(PHRASES[0]),f(OTHER),f(),s(PHRASES[1]),d()],0),
], ids=['foreign-pid','wrong-window','wrong-name','wrong-synth','stale-marker','no-focus','no-completion','completion-before-speech','speech-before-focus','focus-lost-before-done','different-utterance-before-done','split-focus-visits'])
def test_reject_false_evidence(rows,marker):
    with pytest.raises(AssertionError, match='No fresh owned'):
        run(rows,marker)


@pytest.mark.parametrize('rows,marker,accept', [
    ([f()], 0, True),
    ([f(OTHER), f()], 0, True),
    ([f(), f(OTHER)], 0, False),
    ([f()], 1, False),
    ([f(pid=77)], 0, False),
    ([f(focus=dict(FOCUS, process_id=os.getpid()+1))], 0, False),
    ([f(focus=dict(FOCUS, name='Wrong name'))], 0, False),
    ([s(), d()], 0, False),
], ids=['fresh','latest-target','focus-left','stale','foreign-observer',
        'foreign-app','wrong-name','speech-without-focus'])
def test_action_focus_gate(rows, marker, accept):
    report = {'speech_checks': []}
    observer = Observer(SimpleNamespace(read_events=lambda _: rows), None, PID, report)
    if accept:
        observer.await_focus(marker, HWND, NAME, lambda predicate, timeout: predicate())
    else:
        with pytest.raises(AssertionError, match='No fresh owned NVDA action focus'):
            observer.await_focus(marker, HWND, NAME, lambda predicate, timeout: predicate())
    assert report['speech_checks'] == []


@pytest.mark.parametrize('rows', [
    [f(),s(PHRASES[0]),d(),s(PHRASES[1]),d()],
    [f(),s(PHRASES[0]),f(),s(PHRASES[1]),d()],
    [f(),s(),f(),d()],
    [f(),s(PHRASES[0]),d(synth='silence'),s(PHRASES[1]),d()],
    [f(),s(),dict(kind='observer_stopped',pid=PID),d()],
], ids=['split-completions','repeat-same-focus','stale-speech-new-focus',
        'foreign-synth-completion','stopped-observer'])
def test_reject_cross_boundary_evidence(rows):
    with pytest.raises(AssertionError, match='No fresh owned'):
        run(rows)


@pytest.mark.parametrize('rows,expected_focus,expected_speech,expected_done', [
    ([f(),s(PHRASES[0]),s(PHRASES[1]),d()],1,[2,3],4),
    ([f(),s(PHRASES[0]),d(),s(),d()],1,[4],5),
    ([f(),s(PHRASES[0]),f(),s(),d()],3,[4],5),
    ([f(),d(),s(),d()],1,[3],4),
])
def test_exact_evidence_boundaries(rows,expected_focus,expected_speech,expected_done):
    result=run(rows)
    assert result['focus_sequences'] == [expected_focus]
    assert result['speech_sequences'] == expected_speech
    assert result['synth_done_sequence'] == expected_done

"""APSTEP14: independent composition of exact #4170 and #4160 blobs."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
import importlib.util
import sys
import pytest
from carr_library.application import LibraryApp

class Control:
    def __init__(self, value=''):
        self.value, self.items, self.index = value, [], -1
        self.enabled, self.focused = True, False
    def GetValue(self): return self.value
    def SetValue(self, value): self.value = value
    def GetSelection(self): return self.index
    def SetSelection(self, index): self.index = index
    def Append(self, value): self.items.append(value)
    def Clear(self): self.items.clear(); self.index = -1
    def Enable(self, value=True): self.enabled = value
    def Disable(self): self.enabled = False
    def SetFocus(self): self.focused = True

@pytest.fixture
def scenario(tmp_path):
    app = LibraryApp(tmp_path / 'old-library')
    workspace = app.create_workspace('Retained research')
    records = []
    for name in ('First', 'Second'):
        topic = app.create_topic(workspace, name + ' topic')
        phrase = name + ' railway quotation'
        app.add_text(workspace, name + ' source', phrase + ' and context.', authors=(name + ' author',), edition_id=name.lower())
        source, = app.search(workspace, phrase, edition_id=name.lower())
        evidence = app.save_hit(workspace, topic, source.ref, source.revision, note='research marker ' + name)
        app.set_evidence_tags(workspace, topic, evidence, ('Review', name))
        records.append((topic, evidence))
    app = LibraryApp(app.root)
    queue = Queue()
    clipboard = Mock()
    clipboard.Open.return_value = clipboard.SetData.return_value = clipboard.Flush.return_value = True
    wx = SimpleNamespace(Dialog=object, ID_OK=1, ID_CANCEL=2, TheClipboard=clipboard,
                         TextDataObject=lambda text: text, CallAfter=lambda fn, *args: queue.put((fn, args)))
    path = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/notebook_search.py'
    spec = importlib.util.spec_from_file_location('carr_library.ui._ap14_notebook', path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'wx': wx}): spec.loader.exec_module(module)
    dialog = object.__new__(module.NotebookSearchDialog)
    dialog.library = app
    dialog.frame = SimpleNamespace(library=app, active=(workspace, None), _closing=False)
    dialog.workspace, dialog.hits, dialog.open_target = workspace, (), None
    dialog._closed = dialog._busy = False
    dialog._epoch, dialog._cancel, dialog._future = 0, Event(), None
    dialog._executor = ThreadPoolExecutor(max_workers=1)
    for name in ('query', 'field', 'tag', 'archived', 'search', 'cancel', 'items', 'parts', 'quote', 'citation', 'note', 'status', 'copy', 'open'):
        setattr(dialog, name, Control())
    dialog.query.value = 'research marker'
    dialog.tag.value = 'Review'
    dialog.archived.value = False
    dialog.field.index = 2
    dialog.IsModal, dialog.EndModal, dialog.Hide = Mock(return_value=True), Mock(), Mock()
    def finish():
        dialog._future.exception(timeout=5)
        fn,args = queue.get(timeout=5)
        fn(*args)
    def snapshot():
        reopened = LibraryApp(app.root)
        return ({t: reopened.evidence(workspace,t) for t,e in records},
                {e: reopened.evidence_tags(workspace,t,e) for t,e in records},
                {p.relative_to(app.assets_dir).as_posix():p.read_bytes() for p in app.assets_dir.rglob('*') if p.is_file()})
    try: yield SimpleNamespace(app=app, workspace=workspace, records=records, dialog=dialog, module=module, clipboard=clipboard, finish=finish, snapshot=snapshot)
    finally:
        dialog.shutdown()
        dialog._executor.shutdown(wait=True, cancel_futures=True)

@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('action',['copy','open'])
def test_tagged_saved_research_selection_composed(scenario,language,action):
    s=scenario; d=s.dialog; d.frame.ui_language=language
    before=s.snapshot()
    assert len(before[2])>=2
    d.on_search(); s.finish()
    assert len(d.hits)==2 and all('Review' in h.tags for h in d.hits)
    first,second=d.hits
    assert d.note.value==first.evidence.note
    previous=d._future
    d.items.SetSelection(1)
    d.verify_selected(action)
    assert d._future is previous and not d._busy and d.open_target is None
    s.clipboard.SetData.assert_not_called(); d.EndModal.assert_not_called()
    assert d.note.value==second.evidence.note and d.quote.value==second.evidence.anchors[0].quote
    assert d.status.value==d.text('Selection changed. Review the current saved research before copying or opening.')
    assert d.status.focused and s.snapshot()==before
    d.verify_selected(action); s.finish()
    fresh=s.app.get_notebook_hit(s.workspace,*s.module.evidence_key(second))
    assert 'Review' in fresh.tags
    if action=='copy':
        s.clipboard.SetData.assert_called_once_with(s.module.quotation_payload(fresh))
        assert first.evidence.anchors[0].quote not in s.clipboard.SetData.call_args.args[0]
        assert second.evidence.note not in s.clipboard.SetData.call_args.args[0]
    else:
        assert d.open_target==(fresh,0)
        d.EndModal.assert_called_once_with(s.module.wx.ID_OK)
    assert s.snapshot()==before

@pytest.mark.parametrize('language',['en','uk'])
def test_changed_persisted_tag_refuses_old_clipboard_and_retry(scenario,language):
    s=scenario; d=s.dialog; d.frame.ui_language=language
    d.on_search(); s.finish()
    assert len(d.hits)==2
    selected=d.hits[0]; key=s.module.evidence_key(selected)
    # Change only stored tags through ordinary API after original visible review.
    s.app.set_evidence_tags(s.workspace,*key,('Review','Changed'))
    before=s.snapshot()
    d.verify_selected('copy'); s.finish()
    s.clipboard.SetData.assert_not_called()
    assert d.hits==() and d.quote.value==d.note.value==''
    assert d.status.focused and s.snapshot()==before
    d.on_search(); s.finish()
    assert len(d.hits)==2
    index=next(i for i,h in enumerate(d.hits) if s.module.evidence_key(h)==key)
    d.items.SetSelection(index); d.on_selection()
    assert 'Changed' in d.selected().tags
    d.verify_selected('copy'); s.finish()
    fresh=s.app.get_notebook_hit(s.workspace,*key)
    s.clipboard.SetData.assert_called_once_with(s.module.quotation_payload(fresh))
    assert s.snapshot()==before

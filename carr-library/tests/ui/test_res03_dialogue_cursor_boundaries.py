"""Dialogue selection uses the same physical line boundaries as the parser."""
from itertools import product
from types import SimpleNamespace

import pytest

from carr_library.ui import dialogue_take


@pytest.mark.parametrize(
    "sep,tail,header",
    list(product(("\n", "\r", "\r\n", "\x85", "\u2028", "\u2029"), ("", "\t"), ("", "# Chapter"))),
)
def test_current_line_physical_boundaries(monkeypatch, sep, tail, header):
    lines = ([header] if header else []) + ["Guide: Питання?", "Guest: Відповідь." + tail]
    plain = sep.join(lines)
    script = plain + sep
    guest = plain.index("Guest:")

    def current(value, start, end):
        controller = SimpleNamespace(
            input_kind="script",
            draft=SimpleNamespace(assert_source=lambda: None),
            script=value,
            voice="sapi5:default",
            language="uk",
        )
        studio = SimpleNamespace(_capture=lambda: None, controller=controller, script=object())
        monkeypatch.setattr(dialogue_take, "selected_source_offsets", lambda control, source: (start, end))
        return dialogue_take._current_line(studio)

    with pytest.raises(ValueError, match="Place the cursor"):
        current(script, len(script), len(script))

    for value, start, end in (
        (plain, len(plain), len(plain)),
        (script, len(plain), len(plain)),
        (script, guest, guest),
        (script, guest + 7, guest + 12),
    ):
        result = current(value, start, end)
        assert result[2] == len(lines)
        assert result[3].role == "Guest"
        assert result[3].text == "Відповідь."

    with pytest.raises(ValueError, match="Select only one spoken line"):
        current(script, plain.index("Guide:"), guest + 10)



@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['confirm', 'cancel', 'script-change', 'project-change'])
def test_role_stem_choice_preserves_source_and_binds_current_project(tmp_path, monkeypatch, language, action):
    from carr_library.audio.production import parse_script
    from carr_library.ui.audio_studio import StudioController
    from carr_library.ui.studio_labels import studio_text

    source = ('[role Ірина pan=left voice=local:one]\n[role Guest pan=right]\n'
              'Ірина: Точний текст.\nGuest: Same words.')
    private_root = tmp_path / 'library'
    private_root.mkdir()
    controller = StudioController(private_root=private_root)
    controller.new(source, input_kind='script')
    captured, notices, errors, refreshed = [], [], [], []
    studio = SimpleNamespace(controller=controller, parent=SimpleNamespace(ui_language=language),
        dialog=object(), script=object(), busy=False, closed=False, close_pending=False,
        _capture=lambda: None, _refresh_text=lambda: refreshed.append(True),
        _message=lambda value, **kwargs: notices.append(value), _error=errors.append)
    offset = source.index('Ірина:') + 2
    monkeypatch.setattr(dialogue_take, 'selected_source_offsets',
                        lambda control, script: (offset, offset))
    tr = lambda message, **values: studio_text(language, message, **values)

    class Choices:
        def choose(self, parent, title, label, choices):
            captured.append((parent, title, label, choices))
            if action == 'script-change':
                controller.edit_script(source + '\nGuest: Later edit.')
            elif action == 'project-change':
                controller.project_id = 'a' * 32
            return None if action == 'cancel' else 1

    monkeypatch.setattr(dialogue_take, 'NativeDialogs', Choices)
    dialogue_take.show_role_stem_layout(studio)
    assert len(captured) == 1
    parent, title, label, choices = captured[0]
    assert parent is studio.dialog and title == tr('Channels for this role stem')
    assert choices == (tr('Stereo: two channels'), tr('Mono: one channel'))
    assert 'Ірина' in label and (('усереднює' in label) if language == 'uk' else ('averages' in label))
    assert controller.draft.source_text == source
    if action == 'confirm':
        assert not errors and len(refreshed) == len(notices) == 1
        before, after = parse_script(source), controller.plan()
        assert before.scenes == after.scenes
        assert next(role for role in after.roles if role.name == 'Ірина').stem_layout == 'mono'
        assert next(role for role in after.roles if role.name == 'Ірина').pan == -1
        assert next(role for role in after.roles if role.name == 'Guest') == next(
            role for role in before.roles if role.name == 'Guest')
        controller.save_in_library()
        reopened = StudioController(private_root=controller.private_root)
        reopened.open(controller.project_path)
        assert reopened.script == controller.script and reopened.plan() == after
        assert reopened.draft.source_text == source and not reopened.dirty
    elif action == 'cancel':
        assert not errors and not refreshed and not notices and controller.script == source
    else:
        assert len(errors) == 1 and not refreshed and not notices
        assert str(errors[0]) == tr('The script changed while choosing stem channels. Choose the role again.')
        assert all(role.stem_layout == 'stereo' for role in controller.plan().roles)


@pytest.mark.parametrize('state', ['busy', 'closed'])
def test_role_stem_choice_does_not_open_while_unavailable(state):
    studio = SimpleNamespace(busy=state == 'busy', closed=state == 'closed')
    dialogue_take.show_role_stem_layout(studio)

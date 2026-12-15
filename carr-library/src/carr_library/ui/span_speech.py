"""Native speech settings for one exact, source-bound narration selection."""
from dataclasses import replace

from ..audio.models import Role
from ..audio.span_voices import SpanVoices
from ..audio.studio_document import is_book_part
from .live_reading import selected_source_offsets
from .studio_labels import studio_text


def voice_snapshot(rows):
    """Freeze the displayed capability inventory across a modal edit."""
    return tuple((row.get('id'), row.get('name'), row.get('engine'),
                  row.get('available', True), row.get('reason', ''),
                  tuple(row.get('languages') or ()), tuple(row.get('controls') or ()))
                 for row in rows)


def voice_metadata(voice, rows, *, allow_unavailable=False):
    available = [row for row in rows if row.get('available', True)]
    exact = [row for row in available if row.get('id') == voice]
    if len(exact) == 1:
        return exact[0]
    # SAPI's saved default is an adapter alias, not an enumerated token. Its
    # control contract is shared by the installed voices of that same adapter.
    if voice in ('sapi5:default', 'sapi5-32:default'):
        engine = voice.split(':', 1)[0]
        candidates = [row for row in available if row.get('engine') == engine]
        if candidates:
            controls = set(candidates[0].get('controls') or ())
            for row in candidates[1:]:
                controls.intersection_update(row.get('controls') or ())
            return {'id': voice, 'name': voice, 'controls': tuple(sorted(controls))}
    if allow_unavailable:
        # A moved project can retain a voice absent from this installation.
        # Keep explicit Reset available before choosing a replacement voice;
        # this grants no synthesis or nondefault control capability.
        return {'id': voice, 'name': voice, 'controls': (), 'available': False,
                'reason': 'This saved voice is unavailable. Reset its speech settings, then choose another installed voice.'}
    raise ValueError('This selected-text voice is unavailable. Choose an installed voice or reload local voices.')


def require_speech_controls(selection, controls, *, tr=None):
    tr = tr or (lambda message, **values: message.format(**values))
    missing = [name for name, value, default in
               (('rate', selection.rate, 0), ('pitch', selection.pitch, 0),
                ('volume', selection.volume, 1.0))
               if value != default and name not in controls]
    if missing:
        labels = {'rate': 'Speech rate', 'pitch': 'Speech pitch', 'volume': 'Speech volume'}
        raise ValueError(tr('This voice does not support: {controls}. Reset speech settings or choose a supported voice.',
                            controls=', '.join(tr(labels[name]) for name in missing)))


def choose_speech_settings(studio, selection, metadata, selected_text):
    """Keep unsupported controls visible but disabled; never silently reset them."""
    import wx

    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')
    tr = lambda message, **values: studio_text(language, message, **values)
    title = tr('Speech settings for selected text')
    dialog = wx.Dialog(studio.dialog, title=title, size=(680, 560),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    result = None
    accepting = False
    primary = None
    try:
        dialog.SetName(title)
        layout = wx.BoxSizer(wx.VERTICAL)
        supported = tuple(metadata.get('controls') or ())
        labels = {'rate': tr('Speech rate from -10 to 10'),
                  'pitch': tr('Speech pitch from -10 to 10'),
                  'volume': tr('Speech volume from 0 to 100 percent')}
        missing = [labels[name] for name in labels if name not in supported]
        explanation = tr('Voice: {voice}\nSelected text: {text}\n'
                         'These settings are sent to the voice during synthesis. '
                         'Zero rate and pitch, and 100 percent volume, keep its normal settings.',
                         voice=metadata.get('name') or selection.voice,
                         text=selected_text[:160] + ('…' if len(selected_text) > 160 else ''))
        if missing:
            explanation += '\n' + tr('Unavailable for this voice (disabled): {controls}.',
                                      controls='; '.join(missing))
        if metadata.get('reason'):
            explanation += '\n' + tr(metadata['reason'])
        context = wx.TextCtrl(dialog, value=explanation, style=wx.TE_READONLY | wx.TE_MULTILINE)
        context.SetName(tr('Selected text and voice capabilities'))
        layout.Add(context, 1, wx.EXPAND | wx.ALL, 8)
        controls = {}
        original_volume = format(selection.volume * 100, '.15g')
        for name in ('rate', 'pitch', 'volume'):
            layout.Add(wx.StaticText(dialog, label=labels[name]), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            if name == 'volume':
                control = wx.TextCtrl(dialog, value=original_volume)
            else:
                control = wx.SpinCtrl(dialog, min=-10, max=10, initial=getattr(selection, name))
            control.SetName(labels[name])
            control.Enable(name in supported)
            layout.Add(control, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            controls[name] = control

        reset = wx.Button(dialog, label=tr('Reset speech settings'))
        reset.SetName(tr('Reset speech settings'))

        def reset_settings(event):
            nonlocal original_volume
            if accepting or result is not None:
                return
            # Explicit Reset must reach exactly 1.0 even if a near-default
            # saved float happened to display as the same rounded "100".
            original_volume = None
            controls['rate'].SetValue(0)
            controls['pitch'].SetValue(0)
            controls['volume'].SetValue('100')

        reset.Bind(wx.EVT_BUTTON, reset_settings)
        layout.Add(reset, 0, wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        apply = wx.Button(dialog, wx.ID_OK, tr('Apply speech settings'))
        apply.SetName(tr('Apply speech settings'))
        cancel = wx.Button(dialog, wx.ID_CANCEL, tr('Cancel'))
        cancel.SetName(tr('Cancel'))
        buttons.Add(apply, 0, wx.ALL, 8)
        buttons.Add(cancel, 0, wx.ALL, 8)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)

        def accept(event):
            nonlocal result, accepting
            if accepting or result is not None:
                return
            accepting = True
            try:
                try:
                    raw_volume = controls['volume'].GetValue().strip()
                    try:
                        volume = (selection.volume if raw_volume == original_volume
                                  else float(raw_volume) / 100)
                    except ValueError as exc:
                        raise ValueError(tr('Enter speech volume from 0 to 100, using a decimal point.')) from exc
                    if not 0 <= volume <= 1:
                        raise ValueError(tr('Enter speech volume from 0 to 100, using a decimal point.'))
                    settings = {'rate': controls['rate'].GetValue(),
                                'pitch': controls['pitch'].GetValue(), 'volume': volume}
                    Role('Span voice', voice=selection.voice, **settings)
                    require_speech_controls(replace(selection, **settings), supported, tr=tr)
                except ValueError as exc:
                    wx.MessageBox(str(exc), title, wx.OK | wx.ICON_ERROR, parent=dialog)
                    return
                dialog.EndModal(wx.ID_OK)
                result = settings
            finally:
                accepting = False

        apply.Bind(wx.EVT_BUTTON, accept)
        apply.SetDefault()
        dialog.SetAffirmativeId(wx.ID_OK)
        dialog.SetEscapeId(wx.ID_CANCEL)
        dialog.SetSizer(layout)
        next((control for name, control in controls.items() if name in supported), reset).SetFocus()
        return result if dialog.ShowModal() == wx.ID_OK else None
    except BaseException as exc:
        primary = exc
        raise
    finally:
        try:
            dialog.Destroy()
        except BaseException:
            if primary is None:
                raise


def show_span_speech(studio):
    if studio.busy or studio.closed or getattr(studio, 'close_pending', False):
        return
    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')
    tr = lambda message, **values: studio_text(language, message, **values)
    try:
        studio._capture()
        controller, draft = studio.controller, studio.controller.draft
        if controller.input_kind != 'narration' or is_book_part(controller.source_reference) or controller.parser is not None:
            raise ValueError('Selected-span voices require an independent literal narration.')
        source = controller.script
        start, end = selected_source_offsets(studio.script, source)
        if start == end:
            raise ValueError('Select spoken text before choosing its speech settings.')
        record = controller.span_voices or SpanVoices.empty(draft)
        existing = next((item for item in record.selections if (item.start, item.end) == (start, end)), None)
        voice = existing.voice if existing is not None else controller.voice
        revised = record.assign(draft, start, end, voice,
                                language=existing.language if existing is not None else None)
        selection = next(item for item in revised.selections if (item.start, item.end) == (start, end))
        snapshot = voice_snapshot(studio.voice_rows)
        metadata = voice_metadata(voice, studio.voice_rows, allow_unavailable=existing is not None)
        binding = (controller.project_id, controller.input_kind, controller.span_voices,
                   controller.voice, controller.language, getattr(studio, '_save_edit_generation', 0))
        settings = choose_speech_settings(studio, selection, metadata, source[start:end])
        if settings is None:
            return
        if (studio.closed or studio.close_pending or studio.busy or studio.controller is not controller
                or controller.draft is not draft or controller.script != source or studio._script_dirty
                or snapshot != voice_snapshot(studio.voice_rows)
                or selected_source_offsets(studio.script, source) != (start, end)
                or binding != (controller.project_id, controller.input_kind, controller.span_voices,
                               controller.voice, controller.language, getattr(studio, '_save_edit_generation', 0))):
            raise ValueError('The Studio text or project changed. Review selected voices again.')
        updated = replace(selection, **settings)
        require_speech_controls(updated, metadata.get('controls') or (), tr=tr)
        # A no-op must not turn an inherited voice into a fixed assignment,
        # invalidate a completed render or lock the draft against text edits.
        if existing is None and not updated.has_speech_settings:
            studio._message(tr('Speech settings are unchanged. No voice assignment was added.'), focus=True)
            return
        if controller.assign_span_voice(start, end, voice, language=selection.language, **settings):
            studio._changed()
        studio._message(tr('Selected-text speech settings applied. Save the project to retain them.'), focus=True)
    except Exception as exc:
        studio._error(exc)

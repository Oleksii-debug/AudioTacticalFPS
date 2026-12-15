"""Explicit one-shot native clipboard capture for the current narration editor."""


def read_clipboard_text(*, wx_module=None):
    """Capture Unicode text once; neither monitor nor rewrite the clipboard."""
    if wx_module is None:
        import wx as wx_module
    clipboard = wx_module.TheClipboard
    if not clipboard.Open():
        raise ValueError('The clipboard is busy. Close the other clipboard operation and try again.')
    try:
        if not clipboard.IsSupported(wx_module.DataFormat(wx_module.DF_UNICODETEXT)):
            raise ValueError('The clipboard does not contain Unicode text.')
        selected = wx_module.TextDataObject()
        if not clipboard.GetData(selected):
            raise ValueError('Clipboard text could not be captured. Copy it again and retry.')
        text = selected.GetText()
    except BaseException as primary:
        try:
            clipboard.Close()
        except BaseException:
            # Keep the original refusal/interruption, not an unrelated close
            # error. Never retry an uncertain clipboard owner automatically.
            primary.add_note('Clipboard close also failed; no reading copy was opened.')
        raise
    else:
        # Do not publish even captured text unless the close returns normally.
        clipboard.Close()
    # Use the exact current editor validator, including its UTF-8 and size bound.
    from ..reader.narration import new_project
    if type(text) is not str or not text.strip():
        raise ValueError('Copy some text before opening a clipboard reading copy.')
    new_project(text)
    return text

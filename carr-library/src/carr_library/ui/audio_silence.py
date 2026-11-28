"""Native choices and readable findings for the existing Studio worker."""
from pathlib import Path

from ..audio.ffmpeg import SilenceCriteria


def _watch(dialog, wx):
    identity, live = dialog.GetId(), [True]
    def destroyed(event):
        if event.GetId() == identity:
            live[0] = False
        event.Skip()
    dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
    def current():
        try:
            return live[0] and bool(dialog) and not dialog.IsBeingDeleted()
        except (RuntimeError, ReferenceError):
            return False
    return current


def choose_criteria(parent, *, current, wx=None):
    if wx is None:
        import wx
    if not current():
        return None
    dialog = wx.Dialog(parent, title='Long-silence review criteria')
    live = _watch(dialog, wx)
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=(
            'Review intervals where every channel is at or below the selected sample threshold. '
            'Findings require listening and are not an automatic quality verdict.')),
            0, wx.ALL, 8)
        fields = []
        for label, value in (('Sample threshold (dBFS, -192 to 0)', '-50'),
                             ('Minimum interval duration (seconds; greater than 0, up to one year)', '2')):
            layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            field = wx.TextCtrl(dialog, value=value)
            field.SetName(label)
            field.SetMaxLength(64)
            fields.append(field)
            layout.Add(field, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(dialog.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
        dialog.SetSizerAndFit(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        fields[0].SetFocus()
        if dialog.ShowModal() != wx.ID_OK or not live() or not current():
            return None
        return SilenceCriteria(float(fields[0].GetValue()), float(fields[1].GetValue()))
    finally:
        if live():
            dialog.Destroy()


def choose_report_path(parent, *, current, wx=None):
    if wx is None:
        import wx
    if not current():
        return None
    dialog = wx.FileDialog(parent, message='Save new silence review report',
        wildcard='Silence review JSON (*.json)|*.json', defaultFile='silence-review.json',
        style=wx.FD_SAVE)
    live = _watch(dialog, wx)
    try:
        if dialog.ShowModal() != wx.ID_OK or not live() or not current():
            return None
        return Path(dialog.GetPath())
    finally:
        if live():
            dialog.Destroy()


def format_report(report):
    audio, criteria = report['audio'], report['criteria']
    lines = [
        'Long-silence review — findings only',
        report['notice'],
        '',
        f"Threshold: {criteria['threshold_dbfs']:g} dBFS, inclusive in every channel.",
        f"Minimum duration: {criteria['minimum_seconds']:g} seconds "
        f"({criteria['minimum_frames']} frames).",
        f"Measured audio: {audio['frames']} frames at {audio['sample_rate']} Hz; "
        f"{audio['channels']} channels; {audio['duration_seconds']:.6f} seconds.",
        f"Existing peak measurement: {audio['peak']:.8f}; clipped: {audio['clipped']}.",
        f"Completed production: {report['source']['job_id']}",
        f"Master SHA-256: {report['master']['sha256']}",
        f"PCM SHA-256: {report['pcm_sha256']}",
        f"Matching intervals: {report['interval_count']}; shown: {report['retained_count']}; "
        f"omitted: {report['omitted_count']}.",
        '',
    ]
    if not report['interval_count']:
        lines.append('No interval met these criteria. This is not a listening-quality assessment.')
    labels = {'within-scripted-pause': 'inside an explicit scripted pause',
              'partly-scripted-pause': 'partly overlaps an explicit scripted pause',
              'no-scripted-pause-overlap': 'no overlap with an explicit scripted pause'}
    for index, interval in enumerate(report['intervals'], 1):
        lines.append(
            f"{index}. {interval['start_seconds']:.6f}–{interval['end_seconds']:.6f} s; "
            f"duration {interval['duration_seconds']:.6f} s; "
            f"frames [{interval['start_frame']}, {interval['end_frame']}); "
            f"{labels[interval['context']]} "
            f"({interval['scripted_pause_overlap_frames']} overlapping frames).")
    if report['omitted_count']:
        lines.append('The retained list is full. Additional matching intervals were counted but are not shown.')
    lines.extend(('', 'Scripted overlap describes timing only. It does not excuse or diagnose a finding.',
                  'The completed audio, source text and saved render receipts are unchanged.'))
    return '\n'.join(lines)

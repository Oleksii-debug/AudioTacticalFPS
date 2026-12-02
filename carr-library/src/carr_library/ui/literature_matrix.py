"""Keyboard-native comparison of already verified saved evidence.

The dialog filters an immutable view for browsing. Export and evidence editing
are commands returned to the host, which obtains a fresh authorized snapshot.
wx is imported only when a native dialog is constructed.
"""
from dataclasses import dataclass
from .studio_dialog_language import accessible_caption, dialog_translator


_UK = {
    'No tags in these saved evidence items. Add themes through Research, Edit selected evidence tags.':
        'У цих збережених доказах немає міток. Додайте теми через «Дослідження», «Редагувати мітки вибраного доказу».',
    '{tag}: {sources} source versions; {items} evidence items.':
        '{tag}: версій джерел — {sources}; доказів — {items}.',
    'All themes': 'Усі теми',
    'Tag: {tag}': 'Мітка: {tag}',
    ' (no current matches)': ' (зараз немає збігів)',
    'Source: {title}': 'Джерело: {title}',
    'Unknown title': 'Невідома назва',
    'Author: {author}': 'Автор: {author}',
    'Unknown author': 'Невідомий автор',
    'Edition: {edition}; volume: {volume}': 'Видання: {edition}; том: {volume}',
    'unknown': 'невідомо',
    'Topic: {topic}': 'Тема: {topic}',
    'Tags: {tags}': 'Мітки: {tags}',
    '(none)': '(немає)',
    'none': 'немає',
    'Source part {number}. Citation:': 'Частина джерела {number}. Посилання:',
    'Exact quotation:': 'Точна цитата:',
    'Research note, separate from the source:': 'Дослідницька нотатка, окремо від джерела:',
    '(No saved note)': '(Немає збереженої нотатки)',
    'Edition identity: {identity}': 'Ідентифікатор видання: {identity}',
    'Source revision: {revision}': 'Редакція джерела: {revision}',
    'Evidence identity: {identity}': 'Ідентифікатор доказу: {identity}',
    'Compare sources in this topic': 'Порівняти джерела в цій темі',
    'Topic: {topic}\nCompare saved source versions, quotations, research notes and themes. '
    'Each source version remains separate. Exports recheck the source and saved notes.':
        'Тема: {topic}\nПорівняйте збережені версії джерел, цитати, дослідницькі нотатки й теми. '
        'Кожна версія джерела залишається окремою. Експорт повторно перевіряє джерело та збережені нотатки.',
    'Include &subtopics': 'Включити підтеми (&S)',
    'Include subtopics in source comparison': 'Включити підтеми до порівняння джерел',
    'Theme or tag': 'Тема або мітка',
    'Filter source comparison by theme or tag': 'Фільтрувати порівняння джерел за темою або міткою',
    'Source comparison summary': 'Підсумок порівняння джерел',
    'Sources and versions': 'Джерела й версії',
    'Sources and versions in the literature review': 'Джерела й версії в огляді літератури',
    'Saved evidence in the selected source': 'Збережені докази у вибраному джерелі',
    'Saved evidence in the selected comparison source': 'Збережені докази у вибраному джерелі порівняння',
    'Exact source quotations, citations and separate research note':
        'Точні цитати з джерел, посилання й окрема дослідницька нотатка',
    'Themes compared across source versions': 'Теми для порівняння версій джерел',
    '&Open selected evidence and notes': 'Відкрити вибраний доказ і нотатки (&O)',
    'Export comparison as &CSV': 'Експортувати порівняння як CSV (&C)',
    'Export comparison as &Markdown': 'Експортувати порівняння як Markdown (&M)',
    'Export research out&line': 'Експортувати план дослідження (&L)',
    '&Refresh comparison': 'Оновити порівняння (&R)',
    'Close (&X)': 'Закрити (&X)',
    '{number}. {title}; {author}; edition {edition}; volume {volume}; {count} saved evidence items':
        '{number}. {title}; {author}; видання {edition}; том {volume}; збережених доказів — {count}',
    '{sources} source versions; {items} saved evidence items.':
        'Версій джерел — {sources}; збережених доказів — {items}.',
    'No saved evidence matches these options.': 'Немає збережених доказів за цими параметрами.',
    '{number}. {topic}; {locations}; tags: {tags}': '{number}. {topic}; {locations}; мітки: {tags}',
    'Choose a source and a saved evidence item.': 'Виберіть джерело й збережений доказ.',
    'Select an evidence item first.': 'Спочатку виберіть доказ.',
}


@dataclass(frozen=True)
class MatrixCommand:
    kind: str
    include_descendants: bool = True
    tag_filter: str | None = None
    evidence: object | None = None


def visible_sources(matrix, *, include_descendants=True, tag_filter=None):
    """Keep exact edition/revision grouping and separate topic/evidence IDs."""
    result = []
    for source in matrix.sources:
        rows = tuple(row for row in source.evidence
                     if (include_descendants or row.topic_id == matrix.topic_id)
                     and (tag_filter is None or tag_filter in row.tags))
        if rows:
            result.append((source, rows))
    return tuple(result)


def theme_summary(rows, *, tr=None):
    tr = tr or dialog_translator(None, _UK)
    themes = {}
    for source, evidence in rows:
        key = source.edition_id, source.revision_id
        for item in evidence:
            for tag in item.tags:
                sources, items = themes.setdefault(tag, (set(), set()))
                sources.add(key)
                items.add((item.topic_id, item.evidence_id))
    if not themes:
        return tr('No tags in these saved evidence items. Add themes through Research, Edit selected evidence tags.')
    return '\n'.join(tr('{tag}: {sources} source versions; {items} evidence items.',
                        tag=tag, sources=len(sources), items=len(items))
                     for tag, (sources, items) in sorted(themes.items()))


def comparison_tags(matrix, requested=None, *, tr=None):
    """A vanished tag keeps its exact scope instead of becoming All themes."""
    tr = tr or dialog_translator(None, _UK)
    names = (None, *matrix.themes)
    if requested is not None and requested not in names:
        names = (*names, requested)
    labels = [tr('All themes')]
    labels.extend(tr('Tag: {tag}', tag=name) + (tr(' (no current matches)') if name not in matrix.themes else '')
                  for name in names[1:])
    return names, labels


def evidence_text(source, evidence, *, topic_path=None, tr=None):
    tr = tr or dialog_translator(None, _UK)
    parts = [tr('Source: {title}', title=source.title or tr('Unknown title')),
             tr('Author: {author}', author=source.author or tr('Unknown author')),
             tr('Edition: {edition}; volume: {volume}', edition=source.edition or tr('unknown'),
                volume=source.volume or tr('unknown')),
             tr('Topic: {topic}', topic=topic_path or evidence.topic_name),
             tr('Tags: {tags}', tags='; '.join(evidence.tags) or tr('(none)'))]
    for number, (quote, citation) in enumerate(zip(evidence.quotes, evidence.citations), 1):
        parts.extend((tr('Source part {number}. Citation:', number=number), citation, tr('Exact quotation:'), quote))
    parts.extend((tr('Research note, separate from the source:'), evidence.note or tr('(No saved note)'),
                  tr('Edition identity: {identity}', identity=source.edition_id),
                  tr('Source revision: {revision}', revision=source.revision_id),
                  tr('Evidence identity: {identity}', identity=evidence.evidence_id)))
    return '\n\n'.join(parts)


def make_matrix_dialog(parent, matrix, *, include_descendants=True, tag_filter=None):
    import wx
    tr = dialog_translator(parent, _UK)

    class LiteratureMatrixDialog(wx.Dialog):
        def __init__(self):
            super().__init__(parent, title=tr('Compare sources in this topic'), size=(900, 790))
            self.command = None
            self.topic_paths = {section.topic_id: ' / '.join(section.path) for section in matrix.sections}
            self.source_rows = ()
            self.evidence_rows = ()
            layout = wx.BoxSizer(wx.VERTICAL)
            intro = wx.StaticText(self, label=tr(
                'Topic: {topic}\n'
                'Compare saved source versions, quotations, research notes and themes. '
                'Each source version remains separate. Exports recheck the source and saved notes.', topic=matrix.topic_name))
            intro.Wrap(840)
            layout.Add(intro, 0, wx.EXPAND | wx.ALL, 8)
            self.descendants = wx.CheckBox(self, label=tr('Include &subtopics'))
            self.descendants.SetName(tr('Include subtopics in source comparison'))
            self.descendants.SetValue(include_descendants)
            layout.Add(self.descendants, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            layout.Add(wx.StaticText(self, label=tr('Theme or tag')), 0, wx.LEFT | wx.RIGHT, 8)
            self.tag_names, tag_labels = comparison_tags(matrix, tag_filter, tr=tr)
            self.tags = wx.Choice(self, choices=tag_labels)
            self.tags.SetName(tr('Filter source comparison by theme or tag'))
            self.tags.SetSelection(self.tag_names.index(tag_filter) if tag_filter in self.tag_names else 0)
            layout.Add(self.tags, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.summary = wx.TextCtrl(self, style=wx.TE_READONLY)
            self.summary.SetName(tr('Source comparison summary'))
            layout.Add(self.summary, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=tr('Sources and versions')), 0, wx.LEFT | wx.RIGHT, 8)
            self.sources = wx.ListBox(self, style=wx.LB_SINGLE)
            self.sources.SetName(tr('Sources and versions in the literature review'))
            self.sources.SetMinSize((-1, 110))
            layout.Add(self.sources, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            layout.Add(wx.StaticText(self, label=tr('Saved evidence in the selected source')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            self.evidence = wx.ListBox(self, style=wx.LB_SINGLE)
            self.evidence.SetName(tr('Saved evidence in the selected comparison source'))
            self.evidence.SetMinSize((-1, 85))
            layout.Add(self.evidence, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            self.details = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.details.SetName(tr('Exact source quotations, citations and separate research note'))
            self.details.SetMinSize((-1, 150))
            layout.Add(self.details, 2, wx.EXPAND | wx.ALL, 8)
            self.themes = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.themes.SetName(tr('Themes compared across source versions'))
            self.themes.SetMinSize((-1, 60))
            layout.Add(self.themes, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            buttons = wx.WrapSizer(wx.HORIZONTAL)
            self.open_button = wx.Button(self, label=tr('&Open selected evidence and notes'))
            self.open_button.SetName(accessible_caption(tr('&Open selected evidence and notes')))
            self.open_button.Bind(wx.EVT_BUTTON, lambda event: self.finish('open_evidence'))
            buttons.Add(self.open_button, 0, wx.ALL, 4)
            for label, action in (
                    ('Export comparison as &CSV', 'matrix_csv'),
                    ('Export comparison as &Markdown', 'matrix_markdown'),
                    ('Export research out&line', 'outline'),
                    ('&Refresh comparison', 'refresh')):
                button = wx.Button(self, label=tr(label))
                button.SetName(accessible_caption(tr(label)))
                button.Bind(wx.EVT_BUTTON, lambda event, kind=action: self.finish(kind))
                buttons.Add(button, 0, wx.ALL, 4)
            close = wx.Button(self, wx.ID_CANCEL, tr('Close (&X)'))
            close.SetName(accessible_caption(tr('Close (&X)')))
            buttons.Add(close, 0, wx.ALL, 4)
            layout.Add(buttons, 0, wx.EXPAND | wx.ALL, 4)
            self.SetSizer(layout)
            self.SetMinSize((740, 700))
            self.SetEscapeId(wx.ID_CANCEL)
            self.sources.Bind(wx.EVT_LISTBOX, self.on_source)
            self.evidence.Bind(wx.EVT_LISTBOX, self.on_evidence)
            self.descendants.Bind(wx.EVT_CHECKBOX, self.refilter)
            self.tags.Bind(wx.EVT_CHOICE, self.refilter)
            self.refilter()
            (self.sources if self.source_rows else self.summary).SetFocus()

        def chosen_tag(self):
            selected = self.tags.GetSelection()
            return self.tag_names[selected] if 0 <= selected < len(self.tag_names) else None

        def refilter(self, event=None):
            self.source_rows = visible_sources(matrix,
                include_descendants=self.descendants.GetValue(), tag_filter=self.chosen_tag())
            self.sources.Clear()
            for number, (source, rows) in enumerate(self.source_rows, 1):
                self.sources.Append(tr('{number}. {title}; {author}; edition {edition}; volume {volume}; {count} saved evidence items',
                    number=number, title=source.title or tr('Unknown title'), author=source.author or tr('Unknown author'),
                    edition=source.edition or tr('unknown'), volume=source.volume or tr('unknown'), count=len(rows)))
            count = sum(len(rows) for source, rows in self.source_rows)
            self.summary.ChangeValue(tr('{sources} source versions; {items} saved evidence items.',
                                       sources=len(self.source_rows), items=count)
                                     if count else tr('No saved evidence matches these options.'))
            self.themes.ChangeValue(theme_summary(self.source_rows, tr=tr))
            if self.source_rows:
                self.sources.SetSelection(0)
            self.on_source()

        def on_source(self, event=None):
            selected = self.sources.GetSelection()
            self.evidence_rows = self.source_rows[selected][1] if 0 <= selected < len(self.source_rows) else ()
            self.evidence.Clear()
            for number, row in enumerate(self.evidence_rows, 1):
                self.evidence.Append(tr('{number}. {topic}; {locations}; tags: {tags}', number=number,
                    topic=self.topic_paths.get(row.topic_id, row.topic_name), locations='; '.join(row.locations),
                    tags='; '.join(row.tags) or tr('none')))
            if self.evidence_rows:
                self.evidence.SetSelection(0)
            self.on_evidence()

        def on_evidence(self, event=None):
            selected, source_index = self.evidence.GetSelection(), self.sources.GetSelection()
            valid = 0 <= selected < len(self.evidence_rows) and 0 <= source_index < len(self.source_rows)
            self.open_button.Enable(valid)
            self.details.ChangeValue(evidence_text(self.source_rows[source_index][0], self.evidence_rows[selected],
                                      topic_path=self.topic_paths.get(self.evidence_rows[selected].topic_id), tr=tr)
                                     if valid else tr('Choose a source and a saved evidence item.'))
            self.details.SetInsertionPoint(0)

        def finish(self, kind):
            selected = self.evidence.GetSelection()
            evidence = self.evidence_rows[selected] if 0 <= selected < len(self.evidence_rows) else None
            if kind == 'open_evidence' and evidence is None:
                self.summary.ChangeValue(tr('Select an evidence item first.'))
                self.summary.SetFocus()
                return
            self.command = MatrixCommand(kind, self.descendants.GetValue(), self.chosen_tag(), evidence)
            self.EndModal(wx.ID_OK)

    return LiteratureMatrixDialog()

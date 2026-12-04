"""Select an exact catalog edition for the existing source search controls."""
from ..catalog.read_views import get_edition
from .search_labels import search_caption


def edition_search_summary(edition, caption):
    if edition is None:
        return caption('All editions allowed by the current search filters. '
                       'To select one, choose it in Books and Collections, then Research, Search selected edition.')
    unknown = caption('Not specified')
    return caption('{title}\nAuthors: {authors}\nEdition: {edition}; language: {language}; volume: {volume}',
                   title=edition.title or unknown, authors='; '.join(edition.authors) or unknown,
                   edition=edition.edition or unknown, language=edition.language or unknown,
                   volume=edition.volume or unknown)


def search_selected_edition(frame):
    """Reauthorize the current catalog row, then focus its exact scoped search.

    A notebook page change retains an unsaved research note. The source-search
    service checks this edition ID independently on every search and page.
    """
    def caption(message):
        return search_caption(message, getattr(frame, 'ui_language', 'en'))

    try:
        if frame.working or frame.busy:
            raise ValueError(caption('An operation is already running. Wait or choose Cancel current operation.'))
        if frame.active is None:
            raise ValueError(caption('Select an edition in Books and Collections first.'))
        workspace = frame._workspace()
        book, library, active = frame.book, frame.library, frame.active
        if book is None or book.GetPageCount() < 2:
            raise ValueError(caption('Select an edition in Books and Collections first.'))
        catalog = book.GetPage(1)
        if catalog.workspace != workspace or not catalog.ready:
            raise ValueError(caption('Refresh Books and Collections before selecting an edition for search.'))
        selection = catalog._selection()
        identity = selection[2]
        if identity is None or identity not in catalog.rows:
            raise ValueError(caption('Select an edition in Books and Collections first.'))
        with catalog.transaction() as service:
            current = get_edition(service, identity)
            if current != catalog.rows[identity]:
                raise ValueError(caption('The selected edition changed. Refresh Books and Collections and select it again.'))
        if (frame.library is not library or frame.book is not book or frame.active != active
                or catalog._selection() != selection):
            raise ValueError(caption('The library or selected edition changed. Select it again.'))
        search = book.GetPage(0)
        if (search.bound_library is not library or search.bound_workspace != workspace
                or search.bound_topic != active[1]):
            raise ValueError(caption('The library changed. Open its Search section again.'))
        # ChangeSelection does not invoke scope teardown or a note-discard flow.
        book.ChangeSelection(0)
        search.set_selected_edition(current)
        return True
    except Exception as error:
        frame.report(caption('Edition search was not selected: {error}').format(error=error))
        return False

"""Native ordered book reviews over current managed Studio jobs."""
from dataclasses import asdict
from pathlib import Path
import threading

from ..audio.book_audio import BookAudioService, BookReview
from ..audio.book_batch import BookBatchService, BookBatchReview, select_books, validate_plans
from ..audio.book_plan import SplitOptions, capture_plan, MODES, FORMATS
from ..audio.models import Role
from .research_actions import localize_dialog_buttons
from .studio_dialog_language import dialog_translator


HELP = (
    'Select a retained source in Books and Collections, then use Add selected book. '
    'Each row freezes its own literal source, split, voice and format. Move up/down sets exact execution order. '
    'Changing the settings below affects only the next captured review. Replace selected review recaptures that book.\n\n'
    'Preview shows all exact output names and starts no speech. Prepare retains ordinary Studio projects. '
    'Run is separate: completed production receipts and files are rechecked before reuse. '
    'Pause or Cancel stops this invocation; existing managed parts remain available for an explicit later Run. '
    'No output permission is retained in a saved batch. Choose and review the destination again after reopening.\n\n'
    'Limits: 32 books, 256 parts, eight million selected characters in total; two million per book. '
    'Character/page/heading boundaries are exact source ranges, not duration estimates. '
    'A source-bound part stays immutable; use a separate reading copy for performance edits. '
    'Complete library backup retains book plans, originals and managed audio together.\n\n'
    'Measured duration splitting uses one already completed selected Book part. Enter the part number, '
    'maximum milliseconds and a new ZIP path, then Preview measured parts and separately Publish. '
    'Its RIFF/RF64 PCM frames are copied exactly without a live voice or decoder. A split inside a speech '
    'line retains approximate whole-line text scope; it never invents word timing. '
    'Verify measured publication uses a saved receipt and the explicitly selected existing ZIP after restore.'
)


_UK = {
    "Reviewed books — ordered audio batch": "Перевірені книжки — впорядкований пакет озвучення",
    "Reviewed multi-book audio workspace": "Робоче місце перевірки озвучення кількох книжок",
    "Batch title": "Назва пакета",
    "Reviewed books in execution order": "Перевірені книжки в порядку виконання",
    "Explicit local voice for the next review": "Явно вибраний локальний голос для наступного перегляду",
    "Language for the next review": "Мова для наступного перегляду",
    "Speech rate from -10 to 10": "Темп мовлення від -10 до 10",
    "Speech pitch from -10 to 10": "Висота голосу від -10 до 10",
    "Speech volume from 0 to 1": "Гучність мовлення від 0 до 1",
    "Stereo position from -1 left to 1 right": "Стереопозиція від -1 ліворуч до 1 праворуч",
    "Split mode for the next review": "Режим поділу для наступного перегляду",
    "Characters per part when using characters mode": "Символів у частині для режиму characters",
    "Isolated regular expression when using regex mode": "Ізольований регулярний вираз для режиму regex",
    "Ignore case for regex": "Не враховувати регістр у регулярному виразі",
    "Explicit case-insensitive matching": "Явне зіставлення без урахування регістру",
    "Part filename template": "Шаблон імен файлів частин",
    "Output format for the next review": "Формат результату для наступного перегляду",
    "Sample rate for the next review": "Частота дискретизації для наступного перегляду",
    "First source position; blank means first": "Початкова позиція в джерелі; порожнє поле означає початок",
    "Last source position; blank means last": "Кінцева позиція в джерелі; порожнє поле означає кінець",
    "Completed part number for measured splitting": "Номер завершеної частини для поділу за виміряною тривалістю",
    "Maximum measured part duration in milliseconds": "Максимальна виміряна тривалість частини в мілісекундах",
    "Measured PCM part filename template": "Шаблон імен файлів виміряних частин PCM",
    "Explicit measured publication ZIP path": "Явно вибраний шлях ZIP для публікації виміряних частин",
    "Exact review, progress and retained result": "Точний перегляд, перебіг і збережений результат",
    "Refresh local voices": "Оновити локальні голоси",
    "Add selected library book": "Додати вибрану книжку з бібліотеки",
    "Replace selected review": "Замінити вибраний перегляд",
    "Move up": "Перемістити вгору",
    "Move down": "Перемістити вниз",
    "Remove reviewed book": "Вилучити перевірену книжку",
    "Choose output for selected book": "Вибрати місце результатів для вибраної книжки",
    "Choose output for all books": "Вибрати місце результатів для всіх книжок",
    "Preview exact batch": "Переглянути точний пакет",
    "Prepare managed parts": "Підготувати керовані частини",
    "Run or resume": "Запустити або продовжити",
    "Pause": "Призупинити",
    "Cancel invocation": "Скасувати цей запуск",
    "Choose new measured ZIP": "Вибрати новий ZIP виміряних частин",
    "Preview measured PCM parts": "Переглянути виміряні частини PCM",
    "Publish reviewed measured parts": "Опублікувати перевірені виміряні частини",
    "Verify measured publication": "Перевірити публікацію виміряних частин",
    "Open saved batch": "Відкрити збережений пакет",
    "New batch": "Новий пакет",
    "Open selected part in Audio Studio": "Відкрити вибрану частину в Аудіостудії",
    "Help": "Довідка",
    "Close": "Закрити",
    "PREPARED — Run is a separate action.": "ПІДГОТОВЛЕНО — запуск виконується окремою дією.",
    "PREVIEW — no audio has started.": "ПОПЕРЕДНІЙ ПЕРЕГЛЯД — озвучення не розпочато.",
    "Review SHA-256: ": "SHA-256 перегляду: ",
    "Voice: %s; language: %s; format: %s; rate: %s": "Голос: %s; мова: %s; формат: %s; частота: %s",
    "Speech rate: %s; pitch: %s; volume: %s; pan: %s; effects: %s": "Темп мовлення: %s; висота: %s; гучність: %s; стереопозиція: %s; ефектів: %s",
    "Split: %s; exact parts: %d": "Поділ: %s; точних частин: %d",
    "%d. Characters %d..%d; %s": "%d. Символи %d..%d; %s",
    "MEASURED PREVIEW — no output has been published.": "ПЕРЕГЛЯД ВИМІРЯНИХ ЧАСТИН — результат не опубліковано.",
    "Approval SHA-256: ": "SHA-256 погодження: ",
    "%d exact frames; %d Hz; stereo PCM16.": "%d точних кадрів; %d Гц; стерео PCM16.",
    "%d. Frames %d..%d; %.6f seconds; %s": "%d. Кадри %d..%d; %.6f секунди; %s",
    "%d. %s; %s; %s; %d parts%s": "%d. %s; %s; %s; частин: %d%s",
    "; output not reviewed": "; місце результатів не перевірено",
    "The operation stopped. Existing managed parts and accepted exports are retained.": "Операцію зупинено. Наявні керовані частини й погоджені експорти збережено.",
    "Book operation could not start. Wait for the current desktop operation.": "Не вдалося розпочати операцію з книжками. Дочекайтеся завершення поточної операції програми.",
    "Choose an existing reviewed item.": "Виберіть наявний перевірений елемент.",
    "Retained source preview: %d exact parts. Choose an output parent and Preview entire batch.": "Перегляд збереженого джерела: точних частин — %d. Виберіть папку результатів і перегляньте весь пакет.",
    "Capturing exact retained book source and split": "Збереження точного джерела книжки та його поділу",
    "Choose exact current source bookmarks.": "Виберіть точні закладки поточної версії джерела.",
    "Book split bookmarks": "Закладки для поділу книжки",
    "Reading current bookmark choices": "Читання доступних закладок",
    "Invocation ": "Запуск ",
    ". Completed parts keep their verified receipts.\n": ". Завершені частини зберігають перевірені квитанції.\n",
    "Retained completions reused: %d; these are not new synthesis or engine qualification.\n": "Повторно використано збережених результатів: %d; це не новий синтез і не перевірка рушія.\n",
    "Running reviewed book batch": "Виконання перевіреного пакета книжок",
    "Preparing managed book parts": "Підготовка керованих частин книжок",
    "Reviewing exact ordered book destinations": "Перегляд точних місць результатів у заданому порядку",
    "Measured PCM publication ": "Публікація виміряних частин PCM ",
    ". Receipt: ": ". Квитанція: ",
    "Publishing exact retained PCM frames": "Публікація точних збережених кадрів PCM",
    "Reviewing exact completed PCM frames": "Перегляд точних завершених кадрів PCM",
    "Saved measured publication receipts": "Збережені квитанції публікації виміряних частин",
    "Verifying existing measured archive and receipt": "Перевірка наявного архіву виміряних частин і квитанції",
    "Exact measured publication verified: ": "Точну публікацію виміряних частин перевірено: ",
    "\nNo new synthesis or runtime qualification.": "\nНовий синтез або перевірку середовища виконання не проводили.",
    "Reading saved measured publication metadata": "Читання збережених метаданих публікації виміряних частин",
    "Stop requested; waiting for the owned worker and current publication to settle.": "Запитано зупинку; очікування завершення керованого працівника й поточної публікації.",
    "Explicitly choose a local voice and language. No first voice is selected automatically.": "Явно виберіть локальний голос і мову. Перший голос не вибирається автоматично.",
    "Discovering current local voice profiles": "Пошук поточних локальних голосових профілів",
    "Choose an existing external export parent": "Виберіть наявну зовнішню папку для експорту",
    "Choose a new measured PCM archive": "Виберіть новий архів виміряних частин PCM",
    "Measured PCM ZIP (*.zip)|*.zip": "ZIP виміряних частин PCM (*.zip)|*.zip",
    "Saved ordered book batches": "Збережені впорядковані пакети книжок",
    "Opening retained book plans": "Відкриття збережених планів книжок",
    "Listing retained book batch reviews": "Читання списку збережених переглядів пакетів книжок",
    "Managed book part": "Керована частина книжки",
    "Opening the source-bound managed part": "Відкриття керованої частини, прив’язаної до джерела",
    "Saved reviews opened. Explicitly choose new output parents and Preview before Run.": "Збережені перегляди відкрито. Явно виберіть нові папки результатів і виконайте перегляд перед запуском.",
    "Closing after the owned book operation settles; existing receipts are retained.": "Вікно закриється після завершення керованої операції з книжкою; наявні квитанції збережено.",
    "Book batch could not open: {error}": "Не вдалося відкрити пакет книжок: {error}",
    "The selected reviewed book changed. Select it again.": "Вибрана перевірена книжка змінилася. Виберіть її знову.",
    "Move one reviewed book up or down.": "Перемістіть одну перевірену книжку вгору або вниз.",
    "Add reviewed books and explicitly choose every output parent first.": "Спочатку додайте перевірені книжки й явно виберіть кожну папку результатів.",
    "The selection changed while reviewing. Preview the current order again.": "Вибір змінився під час перегляду. Перегляньте поточний порядок знову.",
    "The returned review belongs to another ordered selection.": "Отриманий перегляд належить іншій впорядкованій добірці.",
    "The returned book review differs from the exact selected plan or output.": "Отриманий перегляд книжки відрізняється від точного вибраного плану або місця результатів.",
    "The returned book review has inconsistent output destinations.": "Отриманий перегляд книжки містить неузгоджені місця результатів.",
    "Opening retained book plans was stopped.": "Відкриття збережених планів книжок зупинено.",
    "Select an existing library first.": "Спочатку виберіть наявну бібліотеку.",
    "The active library changed. Reopen the book review in its original scope.": "Активна бібліотека змінилася. Відкрийте перегляд книжок у початковій бібліотеці й темі.",
    "Choose a reviewed book.": "Виберіть перевірену книжку.",
    "Wait for or stop the current operation first.": "Спочатку дочекайтеся завершення поточної операції або зупиніть її.",
    "The book operation was not accepted or is no longer current.": "Операцію з книжкою не прийнято або вона більше не є поточною.",
    "Book operation stopped before starting.": "Операцію з книжкою зупинено до її початку.",
    "Refresh local voices and explicitly select one before capture.": "Перед збереженням джерела оновіть локальні голоси та явно виберіть один із них.",
    "Select a retained source in Books and Collections first.": "Спочатку виберіть збережене джерело в розділі «Книжки й колекції».",
    "Select a retained source first.": "Спочатку виберіть збережене джерело.",
    "The reviewed order changed during source capture.": "Порядок перевірених книжок змінився під час збереження джерела.",
    "The selected book changed during capture. Select and review it again.": "Вибрана книжка змінилася під час збереження джерела. Виберіть і перевірте її знову.",
    "This source has no current reading bookmarks.": "Це джерело не має закладок поточної версії.",
    "Preview the exact current batch first.": "Спочатку перегляньте точний поточний пакет.",
    "Prepare the exact reviewed managed parts before Run.": "Перед запуском підготуйте точні перевірені керовані частини.",
    "Enter or choose an explicit ZIP path before measured review or verification.": "Перед переглядом або перевіркою виміряних частин введіть чи виберіть явний шлях ZIP.",
    "The selected Book, measured settings or destination changed. Preview again.": "Вибрана книжка, параметри виміряних частин або місце результату змінилися. Виконайте перегляд знову.",
    "Preview these exact measured frames and destination before Publish.": "Перед публікацією перегляньте ці точні виміряні кадри й місце результату.",
    "Choose a new measured ZIP filename; completed output is never overwritten.": "Виберіть нове ім’я ZIP виміряних частин; завершений результат ніколи не перезаписується.",
    "Wait for or stop the current book operation.": "Дочекайтеся завершення поточної операції з книжками або зупиніть її.",
    "Finish the current desktop operation first.": "Спочатку завершіть поточну операцію програми.",
    HELP: (
        "Виберіть збережене джерело в розділі «Книжки й колекції», а потім натисніть «Додати вибрану книжку з бібліотеки». Кожен рядок зберігає власне дослівне джерело, поділ, голос і формат. Команди «Перемістити вгору» та «Перемістити вниз» задають точний порядок виконання. Зміна параметрів нижче стосується лише наступного перегляду. Команда «Замінити вибраний перегляд» повторно зберігає джерело цієї книжки.\n\n"
        "Перегляд показує всі точні імена вихідних файлів і не запускає озвучення. Підготовка зберігає звичайні проєкти Аудіостудії. Запуск виконується окремо: перед повторним використанням перевіряються квитанції завершення й файли. Призупинення або скасування зупиняє цей запуск; наявні керовані частини залишаються доступними для окремого пізнішого запуску. Збережений пакет не містить дозволу на запис результатів. Після повторного відкриття знову виберіть і перевірте місце результатів.\n\n"
        "Обмеження: 32 книжки, 256 частин, загалом вісім мільйонів вибраних символів; два мільйони на книжку. Межі символів, сторінок і заголовків є точними діапазонами джерела, а не оцінками тривалості. Частина, прив’язана до джерела, залишається незмінною; для виконавських правок використовуйте окрему копію для читання. Повна резервна копія бібліотеки разом зберігає плани книжок, оригінали та кероване аудіо.\n\n"
        "Поділ за виміряною тривалістю використовує одну вже завершену вибрану частину книжки. Введіть номер частини, максимальну тривалість у мілісекундах і новий шлях ZIP, потім перегляньте виміряні частини й окремо опублікуйте їх. Кадри PCM у RIFF/RF64 копіюються точно, без активного голосу чи декодера. Якщо межа проходить усередині репліки, зберігається приблизна прив’язка до тексту цілої репліки; часові межі слів не вигадуються. Перевірка публікації виміряних частин використовує збережену квитанцію та явно вибраний наявний ZIP після відновлення."
    ),
}


class BookWorkspace:
    """Portable review policy; native controls never act through a stale row index."""
    def __init__(self, service):
        self.service = service
        self.rows = []
        self.title = 'Book audio batch'
        self.batch = self.reviewed = None
        self.generation = 0

    def invalidate(self, *, selection_changed=False):
        self.generation += 1
        self.reviewed = None
        if selection_changed:
            self.batch = None

    def set_title(self, title):
        if title != self.title:
            self.title = title
            self.invalidate(selection_changed=True)

    def add(self, plan, *, replace_id=None):
        if replace_id is None:
            proposed = [*self.rows, {'plan': plan, 'output': None}]
        else:
            index = self.index(replace_id)
            proposed = [dict(row) for row in self.rows]
            proposed[index] = {'plan': plan, 'output': proposed[index]['output']}
        select_books(tuple(row['plan'] for row in proposed), title=self.title)
        self.rows = proposed
        self.invalidate(selection_changed=True)

    def index(self, identity):
        matches = [index for index, row in enumerate(self.rows) if row['plan'].id == identity]
        if len(matches) != 1:
            raise ValueError('The selected reviewed book changed. Select it again.')
        return matches[0]

    def move(self, identity, offset):
        if type(offset) is not int or offset not in (-1, 1):
            raise ValueError('Move one reviewed book up or down.')
        index = self.index(identity)
        target = index + offset
        if not 0 <= target < len(self.rows):
            return
        self.rows[index], self.rows[target] = self.rows[target], self.rows[index]
        self.invalidate(selection_changed=True)

    def remove(self, identity):
        del self.rows[self.index(identity)]
        self.invalidate(selection_changed=True)

    def output(self, path, identity=None):
        output = Path(path)
        if identity is None:
            for row in self.rows:
                row['output'] = output
        else:
            self.rows[self.index(identity)]['output'] = output
        self.invalidate()

    def snapshot(self):
        if not self.rows or any(row['output'] is None for row in self.rows):
            raise ValueError('Add reviewed books and explicitly choose every output parent first.')
        plans = tuple(row['plan'] for row in self.rows)
        if self.batch is None:
            self.batch = select_books(plans, title=self.title)
        validate_plans(self.batch, plans)
        return self.generation, self.batch, plans, tuple(row['output'] for row in self.rows)

    def accept_review(self, snapshot, reviewed):
        generation, batch, plans, outputs = snapshot
        if generation != self.generation or self.snapshot()[1:] != snapshot[1:]:
            raise ValueError('The selection changed while reviewing. Preview the current order again.')
        if (not isinstance(reviewed, BookBatchReview) or reviewed.batch_sha256 != batch.fingerprint
                or type(reviewed.books) is not tuple or len(reviewed.books) != len(plans)):
            raise ValueError('The returned review belongs to another ordered selection.')
        destinations = set()
        for plan, output, review in zip(plans, outputs, reviewed.books):
            if (not isinstance(review, BookReview) or review.plan_sha256 != plan.fingerprint
                    or type(review.output_parent) is not str or Path(review.output_parent) != output
                    or type(review.prepared) is not bool or type(review.destinations) is not tuple
                    or len(review.destinations) != len(plan.parts)):
                raise ValueError('The returned book review differs from the exact selected plan or output.')
            for name in review.destinations:
                if (type(name) is not str or not name or Path(name).parent != output
                        or name.casefold() in destinations):
                    raise ValueError('The returned book review has inconsistent output destinations.')
                destinations.add(name.casefold())
        self.reviewed = reviewed

    def load_selection(self, identity, *, cancelled=lambda: False):
        def check():
            if cancelled():
                raise InterruptedError('Opening retained book plans was stopped.')
        check()
        batch = self.service.load(identity)
        check()
        plans = self.service.plans(batch, cancelled=cancelled)
        check()
        plans = validate_plans(batch, plans)
        check()
        return batch, plans

    def load(self, identity, *, cancelled=lambda: False):
        self.open_selection(*self.load_selection(identity, cancelled=cancelled))

    def open_selection(self, batch, plans):
        plans = validate_plans(batch, plans)
        self.rows = [{'plan': plan, 'output': None} for plan in plans]
        self.title, self.batch = batch.title, batch
        self.invalidate()


def review_text(batch, plans, reviewed, *, translate=None):
    tr = translate if translate is not None else lambda message: message
    lines = [tr('PREPARED — Run is a separate action.' if reviewed.prepared else 'PREVIEW — no audio has started.'),
             batch.title, tr('Review SHA-256: ') + reviewed.fingerprint]
    for number, (plan, review) in enumerate(zip(plans, reviewed.books), 1):
        lines += ['', '%d. %s' % (number, plan.source['title']),
                  tr('Voice: %s; language: %s; format: %s; rate: %s') %
                  (plan.role.voice, plan.role.language, plan.format, plan.sample_rate),
                  tr('Speech rate: %s; pitch: %s; volume: %s; pan: %s; effects: %s') %
                  (plan.role.rate, plan.role.pitch, plan.role.volume, plan.role.pan, len(plan.role.effects)),
                  tr('Split: %s; exact parts: %d') % (plan.options.mode, len(plan.parts))]
        for index, (part, destination) in enumerate(zip(plan.parts, review.destinations), 1):
            lines.append(tr('%d. Characters %d..%d; %s') % (index, part.start, part.end, destination))
        lines += plan.source['warnings']
    return '\n'.join(lines)


def duration_text(review, *, translate=None):
    tr = translate if translate is not None else lambda message: message
    pcm = review['content']['pcm']
    lines = [tr('MEASURED PREVIEW — no output has been published.'),
        tr('Approval SHA-256: ') + review['approval_sha256'], review['output'],
        tr('%d exact frames; %d Hz; stereo PCM16.') % (pcm['frames'], pcm['sample_rate']),
        review['content']['notice']]
    for part in review['content']['parts']:
        lines.append(tr('%d. Frames %d..%d; %.6f seconds; %s') % (
            part['index'], part['start_frame'], part['end_frame'],
            part['frames'] / pcm['sample_rate'], part['name']))
    return '\n'.join(lines)


class BookBatchDialog:
    def __init__(self, frame, *, service=None, wx_module=None):
        if wx_module is None:
            import wx as wx_module
        wx = self.wx = wx_module
        self.frame, self.library, self.scope = frame, frame.library, frame.active
        tr = self._text
        if self.scope is None:
            raise ValueError('Select an existing library first.')
        self.books = service or BookAudioService(self.library, self.scope[0])
        self.groups = BookBatchService(self.books)
        self.state = BookWorkspace(self.groups)
        self.cancel = threading.Event()
        self.alive, self.busy, self.closing = True, False, False
        self.action = 'pause'
        self.operation_token = 0
        self.displayed = ()
        self.voices = ()
        self.measured, self.duration_generation = None, 0
        self.dialog = wx.Dialog(frame, title=tr('Reviewed books — ordered audio batch'), size=(980, 850),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(tr('Reviewed multi-book audio workspace'))
        self.dialog_id = self.dialog.GetId()
        self.body = wx.ScrolledWindow(self.dialog, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        self.body.SetScrollRate(0, 12)
        layout = wx.BoxSizer(wx.VERTICAL)
        def field(caption, factory=wx.TextCtrl, **kwargs):
            caption = tr(caption)
            layout.Add(wx.StaticText(self.body, label=caption), 0, wx.ALL, 3)
            item = factory(self.body, **kwargs)
            item.SetName(caption.replace('&', ''))
            layout.Add(item, 0, wx.EXPAND | wx.ALL, 3)
            return item
        self.title = field('Batch title', value=self.state.title)
        self.selected = field('Reviewed books in execution order', wx.ListBox, choices=[])
        self.voice = field('Explicit local voice for the next review', wx.Choice, choices=[])
        self.language = field('Language for the next review', value='uk')
        self.voice_rate = field('Speech rate from -10 to 10', value='0')
        self.pitch = field('Speech pitch from -10 to 10', value='0')
        self.volume = field('Speech volume from 0 to 1', value='1')
        self.pan = field('Stereo position from -1 left to 1 right', value='0')
        self.mode = field('Split mode for the next review', wx.Choice, choices=list(MODES))
        self.mode.SetSelection(0)
        self.characters = field('Characters per part when using characters mode', value='10000')
        self.pattern = field('Isolated regular expression when using regex mode', value='')
        self.pattern.SetMaxLength(1000)
        self.ignore_case = field('Ignore case for regex', wx.CheckBox, label=tr('Explicit case-insensitive matching'))
        self.template = field('Part filename template', value='{index:04d} - {book} - {part}')
        self.format = field('Output format for the next review', wx.Choice, choices=list(FORMATS))
        self.format.SetSelection(0)
        self.rate = field('Sample rate for the next review', wx.Choice,
                          choices=['8000', '16000', '22050', '24000', '44100', '48000', '96000'])
        self.rate.SetSelection(5)
        self.first = field('First source position; blank means first', value='')
        self.last = field('Last source position; blank means last', value='')
        self.duration_index = field('Completed part number for measured splitting', value='1')
        self.duration_ms = field('Maximum measured part duration in milliseconds', value='600000')
        self.duration_template = field('Measured PCM part filename template', value='{index:04d} - {book} - {part}')
        self.duration_output = field('Explicit measured publication ZIP path', value='')
        for control in (self.duration_index, self.duration_ms, self.duration_template, self.duration_output):
            control.Bind(wx.EVT_TEXT, self.duration_changed)
        self.report_box = field('Exact review, progress and retained result', style=wx.TE_MULTILINE | wx.TE_READONLY,
                                value=tr(HELP))
        self.report_box.SetMinSize((-1, 230))
        self.buttons = {}
        for definitions in (
                [('voices', 'Refresh local voices'), ('add', 'Add selected library book'),
                 ('replace', 'Replace selected review')],
                [('up', 'Move up'), ('down', 'Move down'), ('remove', 'Remove reviewed book'),
                 ('output', 'Choose output for selected book'), ('all_outputs', 'Choose output for all books')],
                [('preview', 'Preview exact batch'), ('prepare', 'Prepare managed parts'),
                 ('run', 'Run or resume'), ('pause', 'Pause'), ('cancel', 'Cancel invocation')],
                [('duration_choose', 'Choose new measured ZIP'), ('duration_review', 'Preview measured PCM parts'),
                 ('duration_publish', 'Publish reviewed measured parts'), ('duration_verify', 'Verify measured publication')],
                [('saved', 'Open saved batch'), ('new', 'New batch'), ('studio', 'Open selected part in Audio Studio'),
                 ('help', 'Help'), ('close', 'Close')]):
            row = wx.WrapSizer(wx.HORIZONTAL)
            for key, label in definitions:
                label = tr(label)
                button = wx.Button(self.body, wx.ID_CANCEL if key == 'close' else wx.ID_ANY, label)
                button.SetName(label)
                button.Bind(wx.EVT_BUTTON, lambda event, key=key: self.dispatch(key))
                self.buttons[key] = button
                row.Add(button, 0, wx.ALL, 3)
            layout.Add(row, 0, wx.EXPAND)
        self.body.SetSizer(layout)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(self.body, 1, wx.EXPAND)
        self.dialog.SetSizer(outer)
        self.title.Bind(wx.EVT_TEXT, self.changed_title)
        self.selected.Bind(wx.EVT_LISTBOX, self.duration_changed)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self.dialog.Bind(wx.EVT_WINDOW_DESTROY, self.destroyed)
        self.controls()

    def _text(self, message, **values):
        return dialog_translator(self.frame, _UK)(message, **values)

    def guard(self):
        if (not self.alive or getattr(self.frame, '_closing', False)
                or self.frame.library is not self.library or self.frame.active != self.scope):
            raise ValueError('The active library changed. Reopen the book review in its original scope.')

    def stopped(self):
        return (self.cancel.is_set() or not self.alive or self.closing
                or self.frame.cancel_event.is_set() or getattr(self.frame, '_closing', False)
                or self.frame.library is not self.library or self.frame.active != self.scope)

    def report(self, message):
        if self.alive and not getattr(self.frame, '_closing', False):
            self.report_box.ChangeValue(str(message))

    def controls(self):
        if not self.alive:
            return
        for key, button in self.buttons.items():
            button.Enable(not self.busy or key in ('pause', 'cancel', 'close'))
        self.buttons['prepare'].Enable(not self.busy and self.state.reviewed is not None)
        self.buttons['run'].Enable(not self.busy and self.state.reviewed is not None and self.state.reviewed.prepared)
        valid_measured = False
        if not self.busy and self.measured is not None:
            try:
                valid_measured = self.measured[0] == self._duration_snapshot()
            except (ValueError, TypeError, OverflowError):
                pass
        self.buttons['duration_publish'].Enable(not self.busy and valid_measured)
        for key in ('pause', 'cancel'):
            self.buttons[key].Enable(self.busy)
        for item in (self.title, self.selected, self.voice, self.language, self.voice_rate, self.pitch, self.volume,
                     self.pan, self.mode, self.characters,
                     self.pattern, self.ignore_case, self.template, self.format, self.rate, self.first, self.last,
                      self.duration_index, self.duration_ms, self.duration_template, self.duration_output):
            item.Enable(not self.busy)

    def selection(self):
        index = self.selected.GetSelection()
        if not 0 <= index < len(self.displayed):
            raise ValueError('Choose a reviewed book.')
        identity = self.displayed[index]
        self.state.index(identity)
        return identity

    def render(self, keep=None):
        self.displayed = tuple(row['plan'].id for row in self.state.rows)
        self.selected.SetItems([self._text('%d. %s; %s; %s; %d parts%s') %
            (index, row['plan'].source['title'], row['plan'].role.voice, row['plan'].format,
             len(row['plan'].parts), self._text('; output not reviewed') if row['output'] is None else '')
            for index, row in enumerate(self.state.rows, 1)])
        self.selected.SetSelection(self.displayed.index(keep) if keep in self.displayed else self.wx.NOT_FOUND)
        self.controls()

    def changed_title(self, event=None):
        if not self.busy:
            self.state.set_title(self.title.GetValue())
            self.controls()
        if event is not None:
            event.Skip()

    def begin(self, label, operation, done, *, accept_after_stop=False):
        self.guard()
        if self.closing or self.busy or self.frame.working or getattr(self.frame, 'busy', False):
            raise ValueError('Wait for or stop the current operation first.')
        self.busy, self.action = True, 'pause'
        self.operation_token += 1
        token = self.operation_token
        self.operation_finished = False
        acknowledged = False
        self.cancel.clear()
        try:
            self.controls()
        except BaseException:
            self.busy = False
            self.operation_finished = True
            raise
        def work():
            try:
                if acknowledged or token != self.operation_token:
                    raise InterruptedError('The book operation was not accepted or is no longer current.')
                self.guard()
                if self.stopped():
                    raise InterruptedError('Book operation stopped before starting.')
                return operation()
            finally:
                # The main frame intentionally suppresses its result callbacks
                # after a scope/window change. Independently acknowledge that
                # this owned operation has released its files and native work.
                try:
                    self.wx.CallAfter(self._worker_settled, token)
                except RuntimeError:
                    pass
        def settled(value=None, error=None):
            nonlocal acknowledged
            if acknowledged or token != self.operation_token:
                return
            acknowledged = True
            self.operation_finished = True
            self.busy = False
            if not self.alive:
                return
            if (self.closing or getattr(self.frame, '_closing', False)
                    or self.frame.library is not self.library or self.frame.active != self.scope):
                self.dispose()
                return
            try:
                self.guard()
                if error is not None:
                    self.report(self._text(str(error)))
                elif accept_after_stop or not self.stopped():
                    done(value)
                else:
                    self.report(self._text('The operation stopped. Existing managed parts and accepted exports are retained.'))
            except Exception as exc:
                if self.alive and token == self.operation_token:
                    self.report(self._text(str(exc)))
            # A result handler may open another operation or close the view.
            # The older acknowledgement must never move its focus or controls.
            if self.alive and token == self.operation_token:
                self.controls()
                if self.alive and token == self.operation_token and not self.busy:
                    self.report_box.SetFocus()
        try:
            accepted = self.frame.run_job(self._text(label), work, done=lambda value: settled(value),
                                          failed=lambda error: settled(error=error))
        except BaseException:
            acknowledged = True
            if token == self.operation_token:
                self.busy = False
                self.operation_finished = True
                self.controls()
            raise
        if (accepted is None or accepted is False) and not acknowledged:
            acknowledged = True
            if token == self.operation_token:
                self.busy = False
                self.operation_finished = True
                self.report(self._text('Book operation could not start. Wait for the current desktop operation.'))
                self.controls()

    def _worker_settled(self, token):
        if not self.alive or token != self.operation_token:
            return
        self.operation_finished = True
        if (self.closing or getattr(self.frame, '_closing', False)
                or self.frame.library is not self.library or self.frame.active != self.scope):
            self.busy = False
            self.dispose()

    def _progress(self, token, message):
        if (self.alive and self.busy and token == self.operation_token
                and not self.stopped() and not getattr(self, 'operation_finished', False)):
            self.report(message)

    def _choices(self, title, labels):
        wx = self.wx
        prompt = wx.SingleChoiceDialog(self.dialog, self._text('Choose an existing reviewed item.'),
            self._text(title), labels)
        try:
            localize_dialog_buttons(prompt, self.frame, wx)
            if prompt.ShowModal() != wx.ID_OK:
                return None
            selected = prompt.GetSelection()
        finally:
            prompt.Destroy()
        self.guard()
        return selected if 0 <= selected < len(labels) else None

    def settings(self):
        index = self.voice.GetSelection()
        if not 0 <= index < len(self.voices):
            raise ValueError('Refresh local voices and explicitly select one before capture.')
        voice = self.voices[index]
        role = Role('Narrator', voice=voice['id'], language=self.language.GetValue().strip(),
                    rate=int(self.voice_rate.GetValue()), pitch=int(self.pitch.GetValue()),
                    volume=float(self.volume.GetValue()), pan=float(self.pan.GetValue()))
        options = SplitOptions(mode=self.mode.GetStringSelection(), characters=int(self.characters.GetValue()),
            pattern=self.pattern.GetValue(), ignore_case=self.ignore_case.GetValue(),
            name_template=self.template.GetValue())
        def position(control):
            return None if not control.GetValue().strip() else int(control.GetValue())
        return dict(options=options, role=role, format=self.format.GetStringSelection(),
                    sample_rate=int(self.rate.GetStringSelection()), first=position(self.first), last=position(self.last))

    def capture(self, replace=False):
        settings = self.settings()
        identity = self.selection() if replace else None
        if replace:
            plan = self.state.rows[self.state.index(identity)]['plan']
            anchor = plan.source['source_anchor']
            edition, revision, topic = anchor['edition'], anchor['revision'], plan.source['source_topic']
        else:
            panel = self.frame.book.GetPage(1) if self.frame.book is not None else None
            if panel is None or panel.workspace != self.scope[0] or not panel.ready:
                raise ValueError('Select a retained source in Books and Collections first.')
            selected = panel._selection()
            edition = selected[2]
            if edition is None:
                raise ValueError('Select a retained source first.')
            revision, topic = None, None
        generation = self.state.generation
        def create(bookmark_ids=None):
            def work():
                from ..operations import ResourceBroker, ResourceRequest
                broker = ResourceBroker.for_app(self.library.root, cancelled=self.stopped)
                with broker.reserve(ResourceRequest(cpu_slots=1, memory_bytes=256 * 1024**2),
                                    operation_id='document:' + __import__('uuid').uuid4().hex,
                                    cancelled=self.stopped, timeout=60) as lease:
                    return capture_plan(self.library, self.scope[0], edition, **settings,
                        revision=revision, topic=topic, bookmark_ids=bookmark_ids,
                        cancelled=lease.cancelled, guard=self.guard)
            def accepted(plan):
                if self.state.generation != generation:
                    raise ValueError('The reviewed order changed during source capture.')
                if not replace and (self.frame.book.GetPage(1) is not panel or panel._selection() != selected):
                    raise ValueError('The selected book changed during capture. Select and review it again.')
                self.state.add(plan, replace_id=identity)
                self.render(plan.id)
                self.report(self._text('Retained source preview: %d exact parts. Choose an output parent and Preview entire batch.') % len(plan.parts))
            self.begin('Capturing exact retained book source and split', work, accepted)
        if settings['options'].mode != 'bookmarks':
            create()
            return
        from ..audio.book_landmarks import available_bookmarks
        def choose(rows):
            wx = self.wx
            valid = [row['bookmark'] for row in rows if row['current_revision']]
            if not valid:
                raise ValueError('This source has no current reading bookmarks.')
            prompt = wx.MultiChoiceDialog(self.dialog, self._text('Choose exact current source bookmarks.'),
                self._text('Book split bookmarks'), [item.label for item in valid])
            try:
                localize_dialog_buttons(prompt, self.frame, wx)
                if prompt.ShowModal() != wx.ID_OK:
                    return
                indices = tuple(prompt.GetSelections())
            finally:
                prompt.Destroy()
            self.guard()
            if not indices:
                return
            create([valid[index].id for index in indices])
        self.begin('Reading current bookmark choices',
            lambda: available_bookmarks(self.library, self.scope[0], edition, topic=topic,
                                        revision=revision, cancelled=self.stopped), choose)

    def preview(self, prepare=False, run=False):
        snapshot = self.state.snapshot()
        _, batch, plans, outputs = snapshot
        approved = self.state.reviewed
        if (prepare or run) and approved is None:
            raise ValueError('Preview the exact current batch first.')
        if run and not approved.prepared:
            raise ValueError('Prepare the exact reviewed managed parts before Run.')
        if not prepare and not run:
            self.state.reviewed = None
        def completed(value):
            if run:
                reused = sum(bool(item.get('retained_completion')) for row in value['books']
                             for item in row['items'])
                self.report(self._text('Invocation ') + value['status'] + self._text('. Completed parts keep their verified receipts.\n') +
                            (self._text('Retained completions reused: %d; these are not new synthesis or engine qualification.\n') % reused) +
                            str(value['stored']))
            else:
                self.state.accept_review(snapshot, value)
                self.report(review_text(batch, plans, value, translate=self._text))
        if run:
            token = self.operation_token + 1
            operation = lambda: self.groups.run(batch.id, outputs, approval=approved.fingerprint,
                cancelled=self.stopped, cancel_action=lambda: self.action, guard=self.guard,
                progress=lambda message: self.wx.CallAfter(self._progress, token, message))
        elif prepare:
            operation = lambda: self.groups.prepare(batch, outputs, plans=plans, approval=approved.fingerprint,
                                                    cancelled=self.stopped, guard=self.guard)
        else:
            operation = lambda: self.groups.review(batch, outputs, plans=plans,
                                                   cancelled=self.stopped, guard=self.guard)
        self.begin('Running reviewed book batch' if run else 'Preparing managed book parts' if prepare
                   else 'Reviewing exact ordered book destinations', operation, completed, accept_after_stop=run)

    def duration_changed(self, event=None):
        self.duration_generation += 1
        self.measured = None
        if hasattr(self, 'buttons') and self.buttons:
            self.controls()
        if event is not None:
            event.Skip()

    def _duration_snapshot(self):
        self.guard()
        identity = self.selection()
        plan = self.state.rows[self.state.index(identity)]['plan']
        index, maximum = int(self.duration_index.GetValue()), int(self.duration_ms.GetValue())
        plan.job_id(index)
        from ..audio.measured_audio import options
        template, output = self.duration_template.GetValue(), self.duration_output.GetValue().strip()
        options(maximum, template)
        if not output:
            raise ValueError('Enter or choose an explicit ZIP path before measured review or verification.')
        return (self.state.generation, self.duration_generation, identity, plan.fingerprint,
                index, maximum, template, output)

    def _duration_guard(self, snapshot):
        self.guard()
        if (snapshot[:2] != (self.state.generation, self.duration_generation)
                or self.state.rows[self.state.index(snapshot[2])]['plan'].fingerprint != snapshot[3]):
            raise ValueError('The selected Book, measured settings or destination changed. Preview again.')

    def measured_action(self, publish=False):
        snapshot = self._duration_snapshot()
        _, _, identity, _, index, maximum, template, output = snapshot
        if publish:
            if self.measured is None or self.measured[0] != snapshot:
                raise ValueError('Preview these exact measured frames and destination before Publish.')
            _, approval, reviewed = self.measured
        else:
            from ..research.export_file import capture_export_destination
            approval = capture_export_destination(output, private_root=self.library.root)
            if not approval.require_absent:
                raise FileExistsError('Choose a new measured ZIP filename; completed output is never overwritten.')
            self.measured = None
            reviewed = None
        token = self.operation_token + 1
        arguments = dict(maximum_ms=maximum, name_template=template, cancelled=self.stopped,
            guard=lambda: self._duration_guard(snapshot), destination_approval=approval,
            progress=lambda message: self.wx.CallAfter(self._progress, token, message))
        def work():
            if publish:
                return self.books.publish_duration(identity, index, output,
                    review_sha256=reviewed['approval_sha256'], **arguments)
            return self.books.review_duration(identity, index, output, **arguments)
        def accepted(value):
            if publish:
                self.measured = None
                message = (self._text('Measured PCM publication ') + value['status'] + self._text('. Receipt: ') + value['id']
                    + '\n' + value['output'] + '\n' + value['notice'])
                if value.get('cleanup_warning'):
                    message += '\n' + value['cleanup_warning']
                self.report(message)
            else:
                self._duration_guard(snapshot)
                self.measured = (snapshot, approval, value)
                self.report(duration_text(value, translate=self._text))
        self.begin('Publishing exact retained PCM frames' if publish else 'Reviewing exact completed PCM frames',
                   work, accepted, accept_after_stop=publish)

    def verify_measured(self):
        snapshot = self._duration_snapshot()
        identity, index, selected = snapshot[2], snapshot[4], snapshot[7]
        def listed(rows):
            self._duration_guard(snapshot)
            position = self._choices('Saved measured publication receipts',
                [row['created'] + ' — ' + row['status'] + ' — ' + row['id'] for row in rows])
            if position is None:
                return
            receipt_id = rows[position]['id']
            def verify():
                self._duration_guard(snapshot)
                return self.books.verify_duration(identity, index, receipt_id, output=selected,
                                                   cancelled=self.stopped)
            self.begin('Verifying existing measured archive and receipt', verify,
                lambda row: self.report(self._text('Exact measured publication verified: ') + row['id']
                    + '\n' + row['output'] + self._text('\nNo new synthesis or runtime qualification.')))
        self.begin('Reading saved measured publication metadata',
                   lambda: self.books.duration_publications(identity, index), listed)

    def dispatch(self, key):
        try:
            if key == 'close':
                self.close()
                return
            if key in ('pause', 'cancel'):
                if not self.alive or not self.busy or self.closing:
                    return
                self.action = key
                self.cancel.set()
                self.report(self._text('Stop requested; waiting for the owned worker and current publication to settle.'))
                return
            self.guard()
            if self.busy:
                raise ValueError('Wait for or stop the current book operation.')
            if key == 'help':
                self.report(self._text(HELP))
            elif key in ('add', 'replace'):
                self.capture(replace=key == 'replace')
            elif key == 'voices':
                def loaded(values):
                    self.voices = tuple(value for value in values if value.get('available', True))
                    self.voice.SetItems([value['name'] + ' — ' + value['id'] for value in self.voices])
                    self.voice.SetSelection(self.wx.NOT_FOUND)
                    self.report(self._text('Explicitly choose a local voice and language. No first voice is selected automatically.'))
                from .audio_studio import StudioController
                controller = StudioController(private_root=self.library.root, registry=self.books.engine)
                def discover():
                    try:
                        return controller.voices(cancelled=self.stopped)
                    finally:
                        if controller._owns_registry:
                            cleanup = getattr(controller.registry, 'close', None)
                            if callable(cleanup):
                                cleanup()
                self.begin('Discovering current local voice profiles', discover, loaded)
            elif key in ('up', 'down', 'remove'):
                identity = self.selection()
                if key == 'remove':
                    self.state.remove(identity)
                else:
                    self.state.move(identity, -1 if key == 'up' else 1)
                self.render(identity)
            elif key in ('output', 'all_outputs'):
                identity = self.selection() if key == 'output' else None
                prompt = self.wx.DirDialog(self.dialog, self._text('Choose an existing external export parent'),
                                            style=self.wx.DD_DEFAULT_STYLE | self.wx.DD_DIR_MUST_EXIST)
                try:
                    localize_dialog_buttons(prompt, self.frame, self.wx)
                    if prompt.ShowModal() != self.wx.ID_OK:
                        return
                    path = prompt.GetPath()
                finally:
                    prompt.Destroy()
                self.guard()
                from ..audio.book_export import output_parent
                parent, _ = output_parent(path, self.library.root)
                self.state.output(parent, identity)
                self.render(identity)
            elif key in ('preview', 'prepare', 'run'):
                self.preview(prepare=key == 'prepare', run=key == 'run')
            elif key == 'duration_choose':
                prompt = self.wx.FileDialog(self.dialog, self._text('Choose a new measured PCM archive'),
                    wildcard=self._text('Measured PCM ZIP (*.zip)|*.zip'), style=self.wx.FD_SAVE)
                try:
                    localize_dialog_buttons(prompt, self.frame, self.wx)
                    if prompt.ShowModal() != self.wx.ID_OK:
                        return
                    selected = prompt.GetPath()
                finally:
                    prompt.Destroy()
                self.guard()
                self.duration_output.SetValue(selected)
            elif key in ('duration_review', 'duration_publish'):
                self.measured_action(publish=key == 'duration_publish')
            elif key == 'duration_verify':
                self.verify_measured()
            elif key == 'saved':
                def chosen(values):
                    index = self._choices('Saved ordered book batches', [value.title for value in values])
                    if index is not None:
                        identity = values[index].id
                        self.begin('Opening retained book plans',
                            lambda: self.state.load_selection(identity, cancelled=self.stopped),
                            self._opened)
                self.begin('Listing retained book batch reviews',
                           lambda: self.groups.saved(cancelled=self.stopped), chosen)
            elif key == 'new':
                self.measured = None
                self.duration_generation += 1
                self.state = BookWorkspace(self.groups)
                self.title.ChangeValue(self.state.title)
                self.render()
                self.report(self._text(HELP))
            elif key == 'studio':
                plan = self.state.rows[self.state.index(self.selection())]['plan']
                index = self._choices('Managed book part', [part.label for part in plan.parts])
                if index is not None:
                    _, document, _ = self.books.managed.paths(plan.job_id(index + 1))
                    from .audio_studio import StudioController, AudioStudioDialog
                    def opened(controller):
                        AudioStudioDialog(self.frame, controller).show()
                    self.begin('Opening the source-bound managed part',
                        lambda: StudioController(private_root=self.library.root).open(document), opened)
        except Exception as exc:
            self.report(self._text(str(exc)))

    def _opened(self, values):
        batch, plans = values
        self.state.open_selection(batch, plans)
        self.measured = None
        self.duration_generation += 1
        self.title.ChangeValue(batch.title)
        self.render()
        self.report(self._text('Saved reviews opened. Explicitly choose new output parents and Preview before Run.'))

    def close(self, event=None):
        if self.busy:
            self.closing = True
            self.cancel.set()
            if getattr(self, 'operation_finished', False):
                self.busy = False
                self.dispose()
                return
            self.report(self._text('Closing after the owned book operation settles; existing receipts are retained.'))
            if event is not None and event.CanVeto():
                event.Veto()
                return
            if event is not None:
                event.Skip()
            return
        self.dispose()

    def dispose(self):
        if self.alive:
            self.alive = False
            self.cancel.set()
            self.books.close()
            self.dialog.Destroy()

    def destroyed(self, event):
        if event.GetId() == self.dialog_id and self.alive:
            self.alive = False
            self.cancel.set()
            self.books.close()
        event.Skip()

    def show(self):
        self.dialog.Show()
        self.selected.SetFocus()
        return self


class BookBatchActions:
    def __init__(self, frame):
        self.frame = frame
        self.views = []

    def open(self, event=None):
        try:
            if getattr(self.frame, '_closing', False) or self.frame.working or getattr(self.frame, 'busy', False):
                raise ValueError('Finish the current desktop operation first.')
            view = BookBatchDialog(self.frame).show()
            self.views = [item for item in self.views if item.alive] + [view]
            return view
        except Exception as exc:
            tr = dialog_translator(self.frame, _UK)
            self.frame.report(tr('Book batch could not open: {error}', error=tr(str(exc))))


def install_book_batch_actions(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'book_batch_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() in ('audio', 'audio studio')), None)
    if menu is None:
        raise ValueError('Install the shared Audio menu before book batch actions.')
    actions = BookBatchActions(frame)
    item = menu.Append(wx.ID_ANY, 'Review multiple books for audio...')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec('audio.book-batch', 'Review multiple books for audio', 'main'), item)
    frame.book_batch_actions = actions
    return actions

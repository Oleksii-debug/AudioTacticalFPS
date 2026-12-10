"""Native ordered book reviews over current managed Studio jobs."""
from dataclasses import asdict
from pathlib import Path
import re
import threading

from ..audio.book_audio import BookAudioService, BookReview, accepted_book_exports
from ..audio.book_batch import BookBatchService, BookBatchReview, select_books, validate_plans
from ..audio.book_plan import SplitOptions, capture_plan, MODES, FORMATS
from ..audio.builtin_effect_presets import builtin_effect_presets
from ..audio.models import Role
from .studio_dialog_language import accessible_caption, dialog_language, dialog_translator


_EXPORT_FAILURE_UK = {
    'The invocation failed after {count} confirmed part exports.':
        'Операція завершилася помилкою. Підтверджених експортів частин: {count}.',
    'Completed files remain available. Review the batch before retrying.':
        'Готові файли залишаються доступними. Перед повторною спробою перевірте добірку книг.',
}


HELP = (
    'Select a retained source in Books and Collections, then use Add selected book. '
    'Each row freezes its own literal source, split, voice, effect preset and format. Move up/down sets exact execution order. '
    'Changing the settings below affects only the next captured review. Replace selected review recaptures that book.\n\n'
    'Choose a built-in effect preset or load a saved Studio preset, then review its numeric steps. '
    'No effect preset keeps the original unprocessed voice settings. Add or Replace captures the selected '
    'name and effects for that book; saved reviews do not reload a changed preset file.\n\n'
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


_BOOK_UK = {
    **_EXPORT_FAILURE_UK,
    HELP: (
        'Виберіть збережене джерело в розділі «Книги та колекції», а потім додайте вибрану книгу. '
        'Кожен рядок фіксує власний дослівний текст джерела, поділ, голос, пресет ефектів і формат. Переміщення вгору '
        'або вниз задає точний порядок виконання. Зміна налаштувань нижче впливає лише на наступний '
        'збережений перегляд. Заміна вибраного перегляду повторно фіксує цю книгу.\n\n'
        'Виберіть вбудований пресет ефектів або завантажте збережений пресет студії та перевірте його числові '
        'параметри. Варіант «Без пресета ефектів» зберігає початкові налаштування голосу без обробки. '
        'Додавання або заміна фіксує назву й ефекти для цієї книги; збережені перегляди не перечитують '
        'змінений файл пресета.\n\n'
        'Попередній перегляд показує всі точні назви результатів і не запускає мовлення. Підготовка '
        'зберігає звичайні проєкти студії. Запуск є окремою дією: перед повторним використанням '
        'перевіряються квитанції та файли завершених результатів. Пауза або скасування зупиняють '
        'поточний запуск; наявні керовані частини залишаються доступними для окремого наступного '
        'запуску. Збережена добірка не зберігає дозволу на виведення. Після повторного відкриття '
        'знову виберіть і перевірте місце призначення.\n\n'
        'Межі: 32 книги, 256 частин, вісім мільйонів вибраних символів загалом; два мільйони на книгу. '
        'Межі за символами, сторінками або заголовками задають точні діапазони джерела, а не оцінки '
        'тривалості. Пов’язана з джерелом частина залишається незмінною; для виконавських правок '
        'використовуйте окрему копію для читання. Повна резервна копія бібліотеки разом зберігає '
        'плани книг, оригінали та кероване аудіо.\n\n'
        'Поділ за виміряною тривалістю використовує одну вже завершену вибрану частину книги. '
        'Введіть номер частини, максимальну тривалість у мілісекундах і новий шлях ZIP, перегляньте '
        'виміряні частини, а потім окремо опублікуйте їх. Кадри RIFF/RF64 PCM копіюються точно, '
        'без живого голосу чи декодера. Поділ усередині мовленнєвого рядка зберігає приблизний '
        'текстовий діапазон усього рядка; він не вигадує часових міток слів. Перевірка виміряної '
        'публікації використовує збережену квитанцію та явно вибраний наявний ZIP після відновлення.'),
    'Reviewed books — ordered audio batch': 'Переглянуті книги — впорядкована аудіодобірка',
    'Reviewed multi-book audio workspace': 'Аудіопростір переглянутої добірки книг',
    'Batch title': 'Назва добірки',
    'Reviewed books in execution order': 'Переглянуті книги в порядку виконання',
    'Explicit local voice for the next review': 'Явно вибраний локальний голос для наступного перегляду',
    'Language for the next review': 'Мова для наступного перегляду',
    'Speech rate from -10 to 10': 'Темп мовлення від -10 до 10',
    'Speech pitch from -10 to 10': 'Висота голосу від -10 до 10',
    'Speech volume from 0 to 1': 'Гучність мовлення від 0 до 1',
    'Stereo position from -1 left to 1 right': 'Стереопозиція від -1 ліворуч до 1 праворуч',
    'Effect preset for the next review': 'Пресет ефектів для наступного перегляду',
    'Selected effect preset preview': 'Перегляд вибраного пресета ефектів',
    'No effect preset': 'Без пресета ефектів',
    'Saved effect chain': 'Збережений ланцюжок ефектів',
    'Effect preset: %s': 'Пресет ефектів: %s',
    'From file: %s': 'З файлу: %s',
    'No audio effects.': 'Без звукових ефектів.',
    'Load saved effect preset...': 'Завантажити збережений пресет ефектів…',
    'Load a saved Studio effect preset': 'Завантажити збережений пресет ефектів студії',
    'Reading selected effect preset': 'Читання вибраного пресета ефектів',
    'Choose a validated effect preset.': 'Виберіть перевірений пресет ефектів.',
    'Effect presets (*.json)|*.json': 'Пресети ефектів (*.json)|*.json',
    'Choose an effect preset or explicitly choose No effect preset.':
        'Виберіть пресет ефектів або явно виберіть «Без пресета ефектів».',
    'The preset could not be loaded. Choose a preset again before capturing a book.':
        'Не вдалося завантажити пресет. Перед фіксацією книги виберіть пресет знову.',
    'Preset checked. Review the steps, then Add or Replace the book review.':
        'Пресет перевірено. Перегляньте параметри, а потім додайте або замініть перегляд книги.',
    'Split mode for the next review': 'Режим поділу для наступного перегляду',
    'Characters per part when using characters mode': 'Символів у частині для поділу за символами',
    'Isolated regular expression when using regex mode': 'Ізольований регулярний вираз для режиму regex',
    'Ignore case for regex': 'Ігнорувати регістр для регулярного виразу',
    'Explicit case-insensitive matching': 'Явний пошук без урахування регістру',
    'Part filename template': 'Шаблон назви файлу частини',
    'Output format for the next review': 'Формат результату для наступного перегляду',
    'Sample rate for the next review': 'Частота дискретизації для наступного перегляду',
    'First source position; blank means first': 'Перша позиція джерела; порожнє поле означає початок',
    'Last source position; blank means last': 'Остання позиція джерела; порожнє поле означає кінець',
    'Completed part number for measured splitting': 'Номер завершеної частини для виміряного поділу',
    'Maximum measured part duration in milliseconds': 'Максимальна виміряна тривалість частини в мілісекундах',
    'Measured PCM part filename template': 'Шаблон назви файлу виміряної частини PCM',
    'Explicit measured publication ZIP path': 'Явний шлях ZIP виміряної публікації',
    'Exact review, progress and retained result': 'Точний перегляд, перебіг і збережений результат',
    'Refresh local voices': 'Оновити локальні голоси',
    'Add selected library book': 'Додати вибрану книгу бібліотеки',
    'Replace selected review': 'Замінити вибраний перегляд',
    'Move up': 'Перемістити вгору', 'Move down': 'Перемістити вниз',
    'Remove reviewed book': 'Вилучити переглянуту книгу',
    'Choose output for selected book': 'Вибрати місце виведення для вибраної книги',
    'Choose output for all books': 'Вибрати місце виведення для всіх книг',
    'Preview exact batch': 'Переглянути точну добірку',
    'Prepare managed parts': 'Підготувати керовані частини',
    'Run or resume': 'Запустити або продовжити', 'Pause': 'Пауза',
    'Cancel invocation': 'Скасувати запуск',
    'Choose new measured ZIP': 'Вибрати новий виміряний ZIP',
    'Preview measured PCM parts': 'Переглянути виміряні частини PCM',
    'Publish reviewed measured parts': 'Опублікувати переглянуті виміряні частини',
    'Verify measured publication': 'Перевірити виміряну публікацію',
    'Open saved batch': 'Відкрити збережену добірку', 'New batch': 'Нова добірка',
    'Open selected part in Audio Studio': 'Відкрити вибрану частину в аудіостудії',
    'Help': 'Довідка', 'Close': 'Закрити', 'OK': 'Гаразд', 'Cancel': 'Скасувати',
    'PREPARED — Run is a separate action.': 'ПІДГОТОВЛЕНО — запуск є окремою дією.',
    'PREVIEW — no audio has started.': 'ПОПЕРЕДНІЙ ПЕРЕГЛЯД — аудіо не запущено.',
    'Review SHA-256: ': 'SHA-256 перегляду: ',
    'Voice: %s; language: %s; format: %s; rate: %s': 'Голос: %s; мова: %s; формат: %s; частота: %s',
    'Speech rate: %s; pitch: %s; volume: %s; pan: %s; effects: %s':
        'Темп мовлення: %s; висота: %s; гучність: %s; стереопозиція: %s; ефектів: %s',
    'Split: %s; exact parts: %d': 'Поділ: %s; точних частин: %d',
    '%d. Characters %d..%d; %s': '%d. Символи %d..%d; %s',
    '%d. %s; %s; %s; %d parts%s': '%d. %s; %s; %s; %d частин%s',
    '; output not reviewed': '; місце виведення не перевірено',
    'MEASURED PREVIEW — no output has been published.': 'ВИМІРЯНИЙ ПЕРЕГЛЯД — результат не опубліковано.',
    'Approval SHA-256: ': 'SHA-256 схвалення: ',
    '%d exact frames; %d Hz; stereo PCM16.': '%d точних кадрів; %d Гц; стерео PCM16.',
    '%d. Frames %d..%d; %.6f seconds; %s': '%d. Кадри %d..%d; %.6f секунд; %s',
    'Select an existing library first.': 'Спершу виберіть наявну бібліотеку.',
    'The active library changed. Reopen the book review in its original scope.':
        'Активна бібліотека змінилася. Відкрийте перегляд книги знову в початковій області.',
    'Choose a reviewed book.': 'Виберіть переглянуту книгу.',
    'The selected reviewed book changed. Select it again.': 'Вибрана переглянута книга змінилася. Виберіть її знову.',
    'Move one reviewed book up or down.': 'Перемістіть одну переглянуту книгу вгору або вниз.',
    'Add reviewed books and explicitly choose every output parent first.':
        'Спершу додайте переглянуті книги та явно виберіть кожну батьківську папку результатів.',
    'The selection changed while reviewing. Preview the current order again.':
        'Під час перегляду вибір змінився. Перегляньте поточний порядок знову.',
    'The returned review belongs to another ordered selection.': 'Отриманий перегляд належить іншому впорядкованому вибору.',
    'The returned book review differs from the exact selected plan or output.':
        'Отриманий перегляд книги відрізняється від точного вибраного плану або місця виведення.',
    'The returned book review has inconsistent output destinations.':
        'Отриманий перегляд книги містить неузгоджені місця призначення.',
    'Opening retained book plans was stopped.': 'Відкриття збережених планів книг зупинено.',
    'Wait for or stop the current operation first.': 'Спершу дочекайтеся завершення поточної операції або зупиніть її.',
    'The book operation was not accepted or is no longer current.': 'Операцію з книгою не прийнято або вона вже не є поточною.',
    'Book operation stopped before starting.': 'Операцію з книгою зупинено до початку.',
    'The operation stopped. Existing managed parts and accepted exports are retained.':
        'Операцію зупинено. Наявні керовані частини та прийняті експорти збережено.',
    'Book operation could not start. Wait for the current desktop operation.':
        'Операцію з книгою не вдалося почати. Дочекайтеся завершення поточної операції програми.',
    'Choose an existing reviewed item.': 'Виберіть наявний переглянутий елемент.',
    'Refresh local voices and explicitly select one before capture.':
        'Перед фіксацією оновіть локальні голоси та явно виберіть один із них.',
    'Select a retained source in Books and Collections first.': 'Спершу виберіть збережене джерело в розділі «Книги та колекції».',
    'Select a retained source first.': 'Спершу виберіть збережене джерело.',
    'The reviewed order changed during source capture.': 'Під час фіксації джерела переглянутий порядок змінився.',
    'The selected book changed during capture. Select and review it again.':
        'Під час фіксації вибрана книга змінилася. Виберіть і перегляньте її знову.',
    'Retained source preview: %d exact parts. Choose an output parent and Preview entire batch.':
        'Перегляд збереженого джерела: %d точних частин. Виберіть батьківську папку результатів і перегляньте всю добірку.',
    'Capturing exact retained book source and split': 'Фіксація точного збереженого джерела книги та поділу',
    'This source has no current reading bookmarks.': 'Це джерело не має поточних закладок читання.',
    'Choose exact current source bookmarks.': 'Виберіть точні поточні закладки джерела.',
    'Book split bookmarks': 'Закладки для поділу книги',
    'Reading current bookmark choices': 'Читання поточного вибору закладок',
    'Preview the exact current batch first.': 'Спершу перегляньте точну поточну добірку.',
    'Prepare the exact reviewed managed parts before Run.': 'Перед запуском підготуйте точні переглянуті керовані частини.',
    'Invocation {status}. Completed parts keep their verified receipts.\n':
        'Запуск: {status}. Завершені частини зберігають перевірені квитанції.\n',
    'Retained completions reused: %d; these are not new synthesis or engine qualification.\n':
        'Повторно використано збережених результатів: %d; це не новий синтез і не кваліфікація рушія.\n',
    'Running reviewed book batch': 'Виконання переглянутої добірки книг',
    'Preparing managed book parts': 'Підготовка керованих частин книг',
    'Reviewing exact ordered book destinations': 'Перегляд точних місць призначення книг у заданому порядку',
    'Enter or choose an explicit ZIP path before measured review or verification.':
        'Перед виміряним переглядом або перевіркою введіть чи виберіть явний шлях ZIP.',
    'The selected Book, measured settings or destination changed. Preview again.':
        'Вибрана книга, параметри вимірювання або місце призначення змінилися. Повторіть перегляд.',
    'Preview these exact measured frames and destination before Publish.':
        'Перед публікацією перегляньте ці точні виміряні кадри та місце призначення.',
    'Choose a new measured ZIP filename; completed output is never overwritten.':
        'Виберіть нову назву виміряного ZIP; завершений результат ніколи не перезаписується.',
    'Measured PCM publication {status}. Receipt: {receipt}': 'Виміряна публікація PCM: {status}. Квитанція: {receipt}',
    'Publishing exact retained PCM frames': 'Публікація точних збережених кадрів PCM',
    'Reviewing exact completed PCM frames': 'Перегляд точних завершених кадрів PCM',
    'Saved measured publication receipts': 'Збережені квитанції виміряних публікацій',
    'Verifying existing measured archive and receipt': 'Перевірка наявного виміряного архіву та квитанції',
    'Exact measured publication verified: {receipt}\n{output}\nNo new synthesis or runtime qualification.':
        'Точну виміряну публікацію перевірено: {receipt}\n{output}\nБез нового синтезу чи кваліфікації середовища виконання.',
    'Reading saved measured publication metadata': 'Читання збережених метаданих виміряних публікацій',
    'Stop requested; waiting for the owned worker and current publication to settle.':
        'Запитано зупинку; очікуємо завершення власного робочого процесу та поточної публікації.',
    'Wait for or stop the current book operation.': 'Дочекайтеся завершення поточної операції з книгою або зупиніть її.',
    'Explicitly choose a local voice and language. No first voice is selected automatically.':
        'Явно виберіть локальний голос і мову. Перший голос не вибирається автоматично.',
    'Discovering current local voice profiles': 'Пошук поточних профілів локальних голосів',
    'Choose an existing external export parent': 'Виберіть наявну зовнішню батьківську папку експорту',
    'Choose a new measured PCM archive': 'Виберіть новий виміряний архів PCM',
    'Measured PCM ZIP (*.zip)|*.zip': 'Виміряний ZIP PCM (*.zip)|*.zip',
    'Saved ordered book batches': 'Збережені впорядковані добірки книг',
    'Opening retained book plans': 'Відкриття збережених планів книг',
    'Listing retained book batch reviews': 'Отримання списку збережених переглядів добірок книг',
    'Managed book part': 'Керована частина книги',
    'Opening the source-bound managed part': 'Відкриття керованої частини, пов’язаної з джерелом',
    'Saved reviews opened. Explicitly choose new output parents and Preview before Run.':
        'Збережені перегляди відкрито. Перед запуском явно виберіть нові батьківські папки результатів і виконайте перегляд.',
    'Closing after the owned book operation settles; existing receipts are retained.':
        'Закриття після завершення власної операції з книгою; наявні квитанції зберігаються.',
    'Finish the current desktop operation first.': 'Спершу завершіть поточну операцію програми.',
    'Book batch could not open: {error}': 'Не вдалося відкрити добірку книг: {error}',
    'Book %s/%s: %s': 'Книга %s/%s: %s',
    'Part %s/%s: checking the current managed production.': 'Частина %s/%s: перевірка поточного керованого результату.',
    'Retained completion reused; no new synthesis or engine qualification.':
        'Збережений результат використано повторно; без нового синтезу чи кваліфікації рушія.',
}


def _progress_text(message, tr):
    # These are service-owned progress envelopes. Their opaque detail remains literal.
    book = re.fullmatch(r'Book ([0-9]+)/([0-9]+): ([\s\S]*)', message)
    detail = book[3] if book else message
    part = re.fullmatch(r'Part ([0-9]+)/([0-9]+): checking the current managed production\.', detail)
    detail = (tr('Part %s/%s: checking the current managed production.') % (part[1], part[2])
              if part else tr(detail))
    return tr('Book %s/%s: %s') % (book[1], book[2], detail) if book else detail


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


def preset_text(name, effects, *, tr=lambda value: value, language='en'):
    from .audio_effects import effect_summary
    title = name or tr('Saved effect chain' if effects else 'No effect preset')
    lines = [tr('Effect preset: %s') % title]
    lines += [f'{index}. {effect_summary(effect, language)}' for index, effect in enumerate(effects, 1)]
    return '\n'.join(lines if effects else [*lines, tr('No audio effects.')])


def review_text(batch, plans, reviewed, *, tr=lambda value: value, language='en'):
    lines = [tr('PREPARED — Run is a separate action.' if reviewed.prepared else 'PREVIEW — no audio has started.'),
             batch.title, tr('Review SHA-256: ') + reviewed.fingerprint]
    for number, (plan, review) in enumerate(zip(plans, reviewed.books), 1):
        lines += ['', '%d. %s' % (number, plan.source['title']),
                  tr('Voice: %s; language: %s; format: %s; rate: %s') %
                  (plan.role.voice, plan.role.language, plan.format, plan.sample_rate),
                  tr('Speech rate: %s; pitch: %s; volume: %s; pan: %s; effects: %s') %
                  (plan.role.rate, plan.role.pitch, plan.role.volume, plan.role.pan, len(plan.role.effects)),
                  preset_text(plan.preset_name, plan.role.effects, tr=tr, language=language),
                  tr('Split: %s; exact parts: %d') % (plan.options.mode, len(plan.parts))]
        for index, (part, destination) in enumerate(zip(plan.parts, review.destinations), 1):
            lines.append(tr('%d. Characters %d..%d; %s') % (index, part.start, part.end, destination))
        lines += plan.source['warnings']
    return '\n'.join(lines)


def duration_text(review, *, tr=lambda value: value):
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
        tr = self.tr = dialog_translator(frame, _BOOK_UK)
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
        self.builtin_effect_presets = builtin_effect_presets()
        self.effect_presets = self.builtin_effect_presets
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
            if 'label' in kwargs:
                kwargs['label'] = tr(kwargs['label'])
            layout.Add(wx.StaticText(self.body, label=caption), 0, wx.ALL, 3)
            item = factory(self.body, **kwargs)
            item.SetName(accessible_caption(caption))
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
        self.effect_preset = field('Effect preset for the next review', wx.Choice,
            choices=[tr('No effect preset'), *(preset.name for preset in self.effect_presets)])
        self.effect_preset.SetSelection(0)
        self.effect_preset_preview = field('Selected effect preset preview',
            value=preset_text('', (), tr=tr, language=dialog_language(frame)),
            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 100))
        self.mode = field('Split mode for the next review', wx.Choice, choices=list(MODES))
        self.mode.SetSelection(0)
        self.characters = field('Characters per part when using characters mode', value='10000')
        self.pattern = field('Isolated regular expression when using regex mode', value='')
        self.pattern.SetMaxLength(1000)
        self.ignore_case = field('Ignore case for regex', wx.CheckBox, label='Explicit case-insensitive matching')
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
                [('voices', 'Refresh local voices'), ('load_preset', 'Load saved effect preset...'),
                 ('add', 'Add selected library book'),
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
                button.SetName(accessible_caption(label))
                button.Bind(wx.EVT_BUTTON, lambda event, key=key: self.dispatch(key))
                self.buttons[key] = button
                row.Add(button, 0, wx.ALL, 3)
            layout.Add(row, 0, wx.EXPAND)
        self.body.SetSizer(layout)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(self.body, 1, wx.EXPAND)
        self.dialog.SetSizer(outer)
        self.title.Bind(wx.EVT_TEXT, self.changed_title)
        self.effect_preset.Bind(wx.EVT_CHOICE, lambda event: self.dispatch('preset_changed'))
        self.selected.Bind(wx.EVT_LISTBOX, self.duration_changed)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self.dialog.Bind(wx.EVT_WINDOW_DESTROY, self.destroyed)
        self.controls()

    def guard(self):
        if (not self.alive or getattr(self.frame, '_closing', False)
                or self.frame.library is not self.library or self.frame.active != self.scope):
            raise ValueError('The active library changed. Reopen the book review in its original scope.')

    def stopped(self):
        return (self.cancel.is_set() or not self.alive or self.closing
                or self.frame.cancel_event.is_set() or getattr(self.frame, '_closing', False)
                or self.frame.library is not self.library or self.frame.active != self.scope)

    def _text(self, message, **values):
        tr = getattr(self, 'tr', None) or dialog_translator(self.frame, _BOOK_UK)
        return tr(message, **values)

    def report(self, message):
        if self.alive and not getattr(self.frame, '_closing', False):
            self.report_box.ChangeValue(self._text(str(message)))

    def controls(self):
        if not self.alive:
            return
        enabled = {key: not self.busy or key in ('pause', 'cancel', 'close') for key in self.buttons}
        enabled['prepare'] = not self.busy and self.state.reviewed is not None
        enabled['run'] = not self.busy and self.state.reviewed is not None and self.state.reviewed.prepared
        valid_measured = False
        if not self.busy and self.measured is not None:
            try:
                valid_measured = self.measured[0] == self._duration_snapshot()
            except (ValueError, TypeError, OverflowError):
                pass
        enabled['duration_publish'] = not self.busy and valid_measured
        for key in ('pause', 'cancel'):
            enabled[key] = self.busy
        states = [(button, enabled[key]) for key, button in self.buttons.items()]
        for item in (self.title, self.selected, self.voice, self.language, self.voice_rate, self.pitch, self.volume,
                     self.pan, self.effect_preset, self.mode, self.characters,
                     self.pattern, self.ignore_case, self.template, self.format, self.rate, self.first, self.last,
                      self.duration_index, self.duration_ms, self.duration_template, self.duration_output):
            states.append((item, not self.busy))
        losing_focus = any(not value and control.HasFocus() for control, value in states)
        for control, value in states:
            if value:
                control.Enable(True)
        if losing_focus:
            self.report_box.SetFocus()
        for control, value in states:
            if not value:
                control.Enable(False)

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

    def _owned_focus(self):
        find = getattr(getattr(self.wx, 'Window', None), 'FindFocus', None)
        focused = find() if callable(find) else None
        current = focused
        try:
            while current is not None:
                if current is self.dialog:
                    return focused
                parent = getattr(current, 'GetParent', None)
                current = parent() if callable(parent) else None
        except RuntimeError:
            pass
        return None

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
            busy_focus = self._owned_focus()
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
                    accepted = accepted_book_exports(error)
                    if accepted:
                        tr = self._text
                        self.report(str(error) + '\n' +
                            tr('The invocation failed after {count} confirmed part exports.',
                               count=accepted['accepted_parts']) + '\n' +
                            '\n'.join(accepted['accepted_destinations']) + '\n' +
                            tr('Completed files remain available. Review the batch before retrying.'))
                    else:
                        self.report(error)
                elif accept_after_stop or not self.stopped():
                    done(value)
                else:
                    self.report('The operation stopped. Existing managed parts and accepted exports are retained.')
            except Exception as exc:
                if self.alive and token == self.operation_token:
                    self.report(exc)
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
                self.report('Book operation could not start. Wait for the current desktop operation.')
                self.controls()
        elif (not acknowledged and busy_focus is not None and self.alive and self.busy
                and not self.closing and token == self.operation_token
                and not getattr(self.frame, '_closing', False)
                and self.frame.library is self.library and self.frame.active == self.scope):
            # The shared executor reports its title in the main-frame status.
            # Keep this modeless operation's enabled successor in its own
            # dialog, without overriding a later callback or another focus.
            try:
                if (self.wx.Window.FindFocus() is getattr(self.frame, 'status', None)
                        and busy_focus.IsEnabled() and busy_focus.IsShown()):
                    busy_focus.SetFocus()
            except RuntimeError:
                pass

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
            self.report(_progress_text(str(message), self._text))

    def _choices(self, title, labels):
        wx = self.wx
        prompt = wx.SingleChoiceDialog(self.dialog, self._text('Choose an existing reviewed item.'), self._text(title), labels)
        for identity, caption in ((wx.ID_OK, 'OK'), (wx.ID_CANCEL, 'Cancel')):
            button = prompt.FindWindow(identity)
            button.SetLabel(self._text(caption))
            button.SetName(self._text(caption))
        try:
            if prompt.ShowModal() != wx.ID_OK:
                return None
            selected = prompt.GetSelection()
        finally:
            prompt.Destroy()
        self.guard()
        return selected if 0 <= selected < len(labels) else None

    def selected_effect_preset(self):
        index = self.effect_preset.GetSelection()
        if not 0 <= index <= len(self.effect_presets):
            raise ValueError('Choose an effect preset or explicitly choose No effect preset.')
        return self.effect_presets[index - 1] if index else None

    def preset_changed(self):
        preset = self.selected_effect_preset()
        name = preset.name if preset else ''
        if preset and self.effect_preset.GetSelection() > len(self.builtin_effect_presets):
            name = self._text('From file: %s') % name
        self.effect_preset_preview.ChangeValue(preset_text(
            name, preset.effects if preset else (),
            tr=self._text, language=dialog_language(self.frame)))

    def load_effect_preset(self):
        from ..audio.effect_editing import EffectPreset, load_preset
        prompt = self.wx.FileDialog(self.dialog, self._text('Load a saved Studio effect preset'),
            wildcard=self._text('Effect presets (*.json)|*.json'),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if prompt.ShowModal() != self.wx.ID_OK:
                return
            path = prompt.GetPath()
        finally:
            prompt.Destroy()
        self.guard()
        # Reading a user-selected file belongs to the existing owned worker,
        # not the native event loop. Do not change the choice after Stop,
        # scope revocation, or close: begin() fences the completion callback.
        def read():
            try:
                preset = load_preset(path)
                if not isinstance(preset, EffectPreset):
                    raise ValueError('Choose a validated effect preset.')
                return preset, None
            except Exception as error:
                return None, error

        def loaded(result):
            preset, error = result
            if error is not None:
                # A confirmed invalid replacement must not leave the previous
                # preset silently selected for a new capture. Existing saved
                # book reviews and available choices are not changed.
                self.effect_preset.SetSelection(self.wx.NOT_FOUND)
                self.effect_preset_preview.ChangeValue(self._text(
                    'The preset could not be loaded. Choose a preset again before capturing a book.'))
                raise error
            self.effect_presets = (*self.builtin_effect_presets, preset)
            # Keep custom origin audible even when its name matches a built-in or dry choice.
            self.effect_preset.SetItems([self._text('No effect preset'),
                                       *(item.name for item in self.builtin_effect_presets),
                                       self._text('From file: %s') % preset.name])
            self.effect_preset.SetSelection(len(self.effect_presets))
            self.preset_changed()
            self.report('Preset checked. Review the steps, then Add or Replace the book review.')

        self.begin('Reading selected effect preset', read, loaded)

    def settings(self):
        index = self.voice.GetSelection()
        if not 0 <= index < len(self.voices):
            raise ValueError('Refresh local voices and explicitly select one before capture.')
        voice = self.voices[index]
        preset = self.selected_effect_preset()
        role = Role('Narrator', voice=voice['id'], language=self.language.GetValue().strip(),
                    rate=int(self.voice_rate.GetValue()), pitch=int(self.pitch.GetValue()),
                    volume=float(self.volume.GetValue()), pan=float(self.pan.GetValue()),
                    effects=preset.effects if preset else ())
        options = SplitOptions(mode=self.mode.GetStringSelection(), characters=int(self.characters.GetValue()),
            pattern=self.pattern.GetValue(), ignore_case=self.ignore_case.GetValue(),
            name_template=self.template.GetValue())
        def position(control):
            return None if not control.GetValue().strip() else int(control.GetValue())
        return dict(options=options, role=role, format=self.format.GetStringSelection(),
                    preset_name=preset.name if preset else '',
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
            for identity, caption in ((wx.ID_OK, 'OK'), (wx.ID_CANCEL, 'Cancel')):
                button = prompt.FindWindow(identity)
                button.SetLabel(self._text(caption))
                button.SetName(self._text(caption))
            try:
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
                self.report(self._text('Invocation {status}. Completed parts keep their verified receipts.\n', status=value['status']) +
                            (self._text('Retained completions reused: %d; these are not new synthesis or engine qualification.\n') % reused) +
                            str(value['stored']))
            else:
                self.state.accept_review(snapshot, value)
                self.report(review_text(batch, plans, value, tr=self._text,
                                       language=dialog_language(self.frame)))
        if run:
            token = self.operation_token + 1
            operation = lambda: self.groups.run(batch.id, outputs, approval=approved.fingerprint,
                cancelled=self.stopped, content_cancelled=self.stopped,
                cancel_action=lambda: self.action, guard=self.guard,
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
                message = (self._text('Measured PCM publication {status}. Receipt: {receipt}',
                                     status=value['status'], receipt=value['id'])
                    + '\n' + value['output'] + '\n' + value['notice'])
                if value.get('cleanup_warning'):
                    message += '\n' + value['cleanup_warning']
                self.report(message)
            else:
                self._duration_guard(snapshot)
                self.measured = (snapshot, approval, value)
                self.report(duration_text(value, tr=self._text))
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
                lambda row: self.report(self._text('Exact measured publication verified: {receipt}'
                    '\n{output}\nNo new synthesis or runtime qualification.', receipt=row['id'], output=row['output'])))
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
                self.report('Stop requested; waiting for the owned worker and current publication to settle.')
                return
            self.guard()
            if self.busy:
                raise ValueError('Wait for or stop the current book operation.')
            if key == 'help':
                self.report(HELP)
            elif key in ('add', 'replace'):
                self.capture(replace=key == 'replace')
            elif key == 'preset_changed':
                self.preset_changed()
            elif key == 'load_preset':
                self.load_effect_preset()
            elif key == 'voices':
                def loaded(values):
                    self.voices = tuple(value for value in values if value.get('available', True))
                    self.voice.SetItems([value['name'] + ' — ' + value['id'] for value in self.voices])
                    self.voice.SetSelection(self.wx.NOT_FOUND)
                    self.report('Explicitly choose a local voice and language. No first voice is selected automatically.')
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
                self.report(HELP)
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
            self.report(exc)

    def _opened(self, values):
        batch, plans = values
        self.state.open_selection(batch, plans)
        self.measured = None
        self.duration_generation += 1
        self.title.ChangeValue(batch.title)
        self.render()
        self.report('Saved reviews opened. Explicitly choose new output parents and Preview before Run.')

    def close(self, event=None):
        if self.busy:
            self.closing = True
            self.cancel.set()
            if getattr(self, 'operation_finished', False):
                self.busy = False
                self.dispose()
                return
            self.report('Closing after the owned book operation settles; existing receipts are retained.')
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
        tr = dialog_translator(self.frame, _BOOK_UK)
        try:
            if getattr(self.frame, '_closing', False) or self.frame.working or getattr(self.frame, 'busy', False):
                raise ValueError('Finish the current desktop operation first.')
            view = BookBatchDialog(self.frame).show()
            self.views = [item for item in self.views if item.alive] + [view]
            return view
        except Exception as exc:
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

"""Native prepared audio conversion and explicit video-soundtrack selection."""
import os
from pathlib import Path
from threading import Event

from ..audio.media_conversion import MediaConversionService
from ..audio.media_types import (ConversionAllowance, ConversionPreset, MediaChoice,
                                MediaInspection, MAX_ITEMS, text)
from ..audio.models import FORMATS, SAMPLE_RATES
from ..backup_files import local_path, regular
from .transcription_dialog import TranscriptionSession, _error_text
from .studio_dialog_language import dialog_translator, accessible_caption

_MEDIA_UK = {
    "Local media": "Локальні медіафайли",
    "All files": "Усі файли",
    "FFmpeg executable": "Виконуваний файл FFmpeg",
    "Converted audio": "Перетворене аудіо",
    "Inspected local audio streams": "Перевірено локальні аудіопотоки",
    "Retained the reviewed original": "Збережено перевірений оригінал",
    "Converting the selected audio stream": "Перетворення вибраного аудіопотоку",
    "Verified an audio result": "Перевірено аудіорезультат",
    "{name} — audio stream {index} → {format}": "{name} — аудіопотік {index} → {format}",
    "{name} — {count} audio track(s)": "{name} — кількість аудіопотоків: {count}",
    " — stream {index} → {format}": " — потік {index} → {format}",
    "#{index} — {codec} — {rate} Hz — {channels} channel(s)": "#{index} — {codec} — {rate} Гц — кількість каналів: {channels}",
    "{bytes} bytes; {seconds} seconds per item; {threads} worker threads": "{bytes} байтів; {seconds} секунд на файл; робочих потоків: {threads}",
    "Prepared originals and settings are frozen. Start or resume checks the selected local processor.": "Підготовлені оригінали й параметри зафіксовано. Запуск або продовження перевіряє вибраний локальний рушій.",
    "Verified {completed}/{total} outputs against retained originals, settings and actual audio bytes.": "Перевірено {completed}/{total} результатів за збереженими оригіналами, параметрами й фактичними байтами аудіо.",
    "{path} — {bytes} bytes — {frames} decoded frames": "{path} — {bytes} байтів — декодованих кадрів: {frames}",
    "WMA can omit decoded audio frames; exact source duration is not qualified. For exact frame preservation choose WAV or FLAC at the original sample rate.": "WMA може пропускати декодовані аудіокадри; точну тривалість джерела не підтверджено. Для точного збереження кадрів виберіть WAV або FLAC із початковою частотою дискретизації.",
    "AAC-family decoded frame counts may include codec padding and do not prove presentation duration.": "Кількість декодованих кадрів сімейства AAC може містити доповнення кодека й не підтверджує тривалість відтворення.",
    "prepared": "підготовлено",
    "running": "виконується",
    "paused": "призупинено",
    "cancelled": "скасовано",
    "failed": "помилка",
    "complete": "завершено",
    "Choose output audio format.": "Виберіть вихідний аудіоформат.",
    "Choose output sample rate, hz.": "Виберіть частоту дискретизації виходу, Гц.",
    "Choose output channels.": "Виберіть вихідні канали.",
    "Choose lossless pcm bit depth.": "Виберіть розрядність PCM без втрат.",
    "Inspect the explicitly chosen media before selecting streams.": "Перевірте явно вибрані медіафайли перед вибором потоків.",
    "Select one inspected media input.": "Виберіть один перевірений медіафайл.",
    "Review a typed output preset.": "Перегляньте профіль виходу.",
    "Select each audio track explicitly; these inputs have multiple tracks.": "Явно виберіть кожен аудіопотік: ці файли мають кілька потоків.",
    "Explicitly apply an audio stream and output preset to every input.": "Явно застосуйте аудіопотік і профіль виходу до кожного файла.",
    "Audio and video conversion": "Перетворення аудіо й відео",
    "Prepared media conversion workspace": "Робоче середовище підготовленого перетворення медіа",
    "Job title": "Назва завдання",
    "Media conversion": "Перетворення медіа",
    "Selected installed FFmpeg; empty uses the current local runtime": "Вибраний установлений FFmpeg; порожнє поле означає поточний локальний рушій",
    "Prepared processor identity; Resume requires the same bytes": "Ідентичність підготовленого рушія; продовження потребує тих самих байтів",
    "Exact prepared resource allowance": "Точні підготовлені ліміти ресурсів",
    "Add &files...": "Додати файли... (&F)",
    "Add folder...": "Додати папку...",
    "Remove input": "Видалити вхідний файл",
    "Choose installed FFmpeg...": "Вибрати встановлений FFmpeg...",
    "&Inspect streams": "Перевірити потоки (&I)",
    "Selected media inputs and explicit stream choices": "Вибрані медіафайли й явно визначені потоки",
    "Audio stream of selected input": "Аудіопотік вибраного файла",
    "Explicit audio stream; video streams cannot be selected": "Явно вибраний аудіопотік; відеопотоки вибирати не можна",
    "Output audio format": "Вихідний аудіоформат",
    "Output sample rate, Hz": "Частота дискретизації виходу, Гц",
    "Output channels": "Вихідні канали",
    "Lossless PCM bit depth": "Розрядність PCM без втрат",
    "Compressed bitrate, kbit/s": "Бітрейт стиснення, кбіт/с",
    "Output title tag": "Мітка назви вихідного файла",
    "Output artist tag": "Мітка виконавця вихідного файла",
    "Output album tag": "Мітка альбому вихідного файла",
    "24-bit PCM applies to WAV, AIFF and FLAC. Opus and WMA require an explicit 48000 Hz choice. Compressed audio may include codec padding; WMA may also omit decoded frames. Exact WMA duration is not qualified.": "24-бітний PCM застосовується до WAV, AIFF і FLAC. Для Opus і WMA явно виберіть 48000 Гц. Стиснене аудіо може містити доповнення кодека; WMA також може пропускати декодовані кадри. Точну тривалість WMA не підтверджено.",
    "&Apply to selected input": "Застосувати до вибраного файла (&A)",
    "Apply to all single-track inputs": "Застосувати до всіх файлів з одним аудіопотоком",
    "Saved named media conversion presets": "Збережені іменовані профілі перетворення медіа",
    "Use saved preset": "Використати збережений профіль",
    "Save named preset...": "Зберегти іменований профіль...",
    "Job disk allowance, MiB": "Ліміт диска для завдання, МіБ",
    "Per-item encode and verification time, seconds": "Час кодування й перевірки одного файла, секунди",
    "FFmpeg worker threads": "Робочі потоки FFmpeg",
    "The shared resource coordinator reserves declared capacity. RAM/VRAM usage is not measured. No source is changed or downloaded.": "Спільний координатор ресурсів резервує заявлену місткість. Використання RAM/VRAM не вимірюється. Джерела не змінюються й не завантажуються.",
    "Saved prepared media conversion jobs": "Збережені підготовлені завдання перетворення медіа",
    "Verified converted audio output files": "Перевірені вихідні аудіофайли",
    "Media conversion status and file progress": "Стан перетворення медіа й перебіг обробки файлів",
    "&New job": "Нове завдання (&N)",
    "Refresh saved &jobs": "Оновити збережені завдання (&J)",
    "Review saved job": "Переглянути збережене завдання",
    "&Prepare retained originals": "Підготувати збережені оригінали (&P)",
    "&Start or resume": "Запустити або продовжити (&S)",
    "Pa&use": "Призупинити (&U)",
    "S&top": "Зупинити (&T)",
    "&Verify outputs": "Перевірити вихідні файли (&V)",
    "&Export new folder...": "Експортувати в нову папку... (&E)",
    "&Close": "Закрити (&C)",
    "Choose local audio or video files": "Виберіть локальні аудіо- або відеофайли",
    "Choose one media folder; subfolders are not scanned": "Виберіть одну папку медіа; підпапки не скануються",
    "Choose an installed FFmpeg with a sibling FFprobe": "Виберіть установлений FFmpeg із FFprobe в тій самій папці",
    "Choose a new unique preset name": "Виберіть нову унікальну назву профілю",
    "Save media preset": "Зберегти медіапрофіль",
    "Choose the parent of a new export folder": "Виберіть батьківську папку для нової папки експорту",
    "New output folder name; existing folders are refused": "Назва нової вихідної папки; наявні папки не приймаються",
    "Export verified audio": "Експортувати перевірене аудіо",
    "Reading selected media filenames": "Читання назв вибраних медіафайлів",
    "Inspecting selected audio and video": "Перевірка вибраного аудіо й відео",
    "Reading saved media preset": "Читання збереженого медіапрофілю",
    "Saving typed media preset": "Збереження перевіреного медіапрофілю",
    "Reading saved media jobs": "Читання збережених медіазавдань",
    "Reviewing prepared media inputs": "Перегляд підготовлених медіафайлів",
    "Retaining reviewed media originals": "Збереження перевірених медіаоригіналів",
    "Converting reviewed local media": "Перетворення перевірених локальних медіафайлів",
    "Verifying saved media outputs": "Перевірка збережених результатів перетворення",
    "Exporting independent verified audio files": "Експорт незалежних перевірених аудіофайлів",
    "Selected local executables are checked by exact bytes before any conversion.": "Перед перетворенням перевіряються точні байти вибраних локальних програм.",
    "Select an audio track and apply a preset for every input. Video is not copied into audio outputs.": "Виберіть аудіопотік і застосуйте профіль до кожного файла. Відео не копіюється у вихідне аудіо.",
    "Choose media, inspect streams, review output choices, then Prepare.": "Виберіть медіафайли, перевірте потоки та вихідні параметри, потім натисніть «Підготувати».",
    "Select a saved media job first.": "Спочатку виберіть збережене медіазавдання.",
    "Pause requested; completed outputs remain available for Resume.": "Запитано паузу; завершені результати залишаються доступними для продовження.",
    "Verified audio and provenance exported to the selected new folder.": "Перевірене аудіо та відомості про походження експортовано у вибрану нову папку.",
    "Local media only. Inspect and review explicit audio streams, then Prepare. Start is separate.": "Лише локальні медіафайли. Перевірте й явно виберіть аудіопотоки, потім підготуйте. Запуск виконується окремо.",
    "Applied the reviewed preset to {count} single-track inputs. Multi-track inputs still require explicit selection.": "Перевірений профіль застосовано до файлів з одним аудіопотоком: {count}. Для багатопотокових файлів потрібен явний вибір.",
    "Loaded {name}. Apply it explicitly to the selected inputs.": "Завантажено {name}. Явно застосуйте профіль до вибраних файлів.",
    "Saved {name}. Existing presets were not replaced.": "Збережено {name}. Наявні профілі не замінено.",
    "Audio and video conversion could not open: {details}": "Не вдалося відкрити перетворення аудіо й відео: {details}",
    "Explicitly choose one audio track.": "Явно виберіть один аудіопотік.",
    "Select an inspected input.": "Виберіть перевірений вхідний файл.",
    "Choose New job before changing retained inputs.": "Перед зміною збережених файлів виберіть «Нове завдання».",
    "Choose New job before changing prepared settings.": "Перед зміною підготовлених параметрів виберіть «Нове завдання».",
    "The selected preset changed; refresh it.": "Вибраний профіль змінився; оновіть його.",
    "Choose at most 1000 explicit input files.": "Явно виберіть не більше 1000 вхідних файлів.",
    "Media conversion must use the selected library.": "Перетворення медіа має використовувати вибрану бібліотеку.",
    "Stopped. Prepared inputs and completed files remain available for review.": "Зупинено. Підготовлені файли й завершені результати залишаються доступними для перегляду.",
    "A local file could not be accessed: {details}": "Не вдалося отримати доступ до локального файла: {details}",
    "check the selected files and available space.": "перевірте вибрані файли й доступне місце.",
    "The local media operation could not complete.": "Не вдалося завершити локальну медіаоперацію.",
    "The media item exceeded its selected time allowance.": "Перевищено вибраний ліміт часу на обробку медіафайла.",
    "Choose files explicitly from a folder with more than 4096 entries.": "Явно виберіть файли з папки, що містить понад 4096 елементів.",
    "Choose at most 1000 explicit media files per job.": "Явно виберіть не більше 1000 медіафайлів на завдання.",
    "The selected media folder changed; choose it again.": "Вибрана папка медіа змінилася; виберіть її повторно.",
    "No supported media filenames were found directly in that folder.": "У цій папці не знайдено підтримуваних медіафайлів.",
    "Choose one of the existing supported audio formats.": "Виберіть один із наявних підтримуваних аудіоформатів.",
    "Choose a supported output sample rate.": "Виберіть підтримувану частоту дискретизації виходу.",
    "Choose 16-bit or 24-bit integer PCM.": "Виберіть 16-бітний або 24-бітний цілочисловий PCM.",
    "PCM bit depth applies only to WAV, AIFF or FLAC outputs.": "Розрядність PCM застосовується лише до вихідних форматів WAV, AIFF або FLAC.",
    "The existing Opus and WMAv2 profiles require 48000 Hz; choose that rate explicitly.": "Наявні профілі Opus і WMAv2 потребують 48000 Гц; явно виберіть цю частоту.",
    "Mono Opus supports at most 256 kbit/s; choose a lower bitrate or stereo.": "Моно Opus підтримує не більше 256 кбіт/с; виберіть нижчий бітрейт або стерео.",
    "MP3 does not support 96000 Hz; choose a lower sample rate.": "MP3 не підтримує 96000 Гц; виберіть нижчу частоту дискретизації.",
    "The selected media library has changed; reopen the tool.": "Вибрана медіабібліотека змінилася; відкрийте інструмент повторно.",
    "Choose between one and 1000 explicit local media files.": "Явно виберіть від одного до 1000 локальних медіафайлів.",
    "Inspect and explicitly select a stream for every media input.": "Перевірте й явно виберіть потік для кожного вхідного медіафайла.",
    "Increase the job allowance to retain inputs and create verified outputs.": "Збільште ліміт завдання, щоб зберегти вхідні файли й створити перевірені результати.",
    "Inspect all selected media with the same installed processor.": "Перевірте всі вибрані медіафайли тим самим установленим рушієм.",
    "A retained media file has changed size.": "Розмір збереженого медіафайла змінився.",
    "Retained media bytes differ from their verified checksum.": "Байти збереженого медіафайла не відповідають перевіреній контрольній сумі.",
    "The copied media differs from the exact reviewed inspection.": "Скопійований медіафайл не відповідає точним даним попередньої перевірки.",
    "A previously acknowledged media output is missing.": "Раніше підтверджений вихідний медіафайл відсутній.",
    "The remaining job disk allowance cannot hold another verified result.": "Залишку дискового ліміту завдання недостатньо для ще одного перевіреного результату.",
    "Choose a new output folder outside the private library.": "Виберіть нову вихідну папку за межами приватної бібліотеки.",
    "Finish the media batch before exporting its complete results.": "Завершіть пакет медіафайлів перед експортом усіх його результатів.",
    "The selected export parent changed; choose it again.": "Вибрана батьківська папка експорту змінилася; виберіть її повторно.",
    "Install the shared Tools menu before media conversion.": "Перед перетворенням медіа встановіть спільне меню інструментів.",
}


_CHOICES = {'format': FORMATS, 'sample_rate': SAMPLE_RATES, 'channels': (1, 2),
            'pcm_bits': (16, 24)}
_LABELS = {'format': 'Output audio format', 'sample_rate': 'Output sample rate, Hz',
           'channels': 'Output channels', 'pcm_bits': 'Lossless PCM bit depth',
           'bitrate_kbps': 'Compressed bitrate, kbit/s', 'title': 'Output title tag',
           'artist': 'Output artist tag', 'album': 'Output album tag'}
_SUFFIXES = frozenset(('.wav', '.wave', '.flac', '.mp3', '.ogg', '.opus', '.m4a',
    '.m4b', '.mp4', '.mov', '.mkv', '.webm', '.aac', '.aif', '.aiff', '.wma',
    '.wmv', '.asf', '.avi', '.mpg', '.mpeg', '.ts', '.m2ts'))


def preset_from_controls(fields):
    value = {}
    for name in ConversionPreset.__dataclass_fields__:
        if name in _CHOICES:
            index = fields[name].GetSelection()
            if type(index) is not int or not 0 <= index < len(_CHOICES[name]):
                raise ValueError('Choose ' + _LABELS[name].lower() + '.')
            value[name] = _CHOICES[name][index]
        else:
            value[name] = fields[name].GetValue()
    return ConversionPreset(**value).validate_encoder()


def apply_preset(fields, preset):
    if type(preset) is not ConversionPreset:
        raise ValueError('Review a typed media preset.')
    for name, value in preset.to_dict().items():
        if name in _CHOICES:
            fields[name].SetSelection(_CHOICES[name].index(value))
        else:
            fields[name].SetValue(value)


def folder_inputs(path, *, cancelled=lambda: False):
    """One explicit folder; no recursive crawl, playlist expansion or links."""
    if cancelled():
        raise InterruptedError('Media folder selection stopped.')
    directory = local_path(path, exists=True)
    before = regular(directory, directory=True)
    values = []
    with os.scandir(directory) as entries:
        for count, entry in enumerate(entries, 1):
            if cancelled():
                raise InterruptedError('Media folder selection stopped.')
            if count > 4096:
                raise ValueError('Choose files explicitly from a folder with more than 4096 entries.')
            selected = Path(entry.path)
            if selected.suffix.casefold() not in _SUFFIXES:
                continue
            regular(local_path(selected, root=directory, exists=True))
            values.append(str(selected))
            if len(values) > MAX_ITEMS:
                raise ValueError('Choose at most 1000 explicit media files per job.')
    if cancelled():
        raise InterruptedError('Media folder selection stopped.')
    after = regular(directory, directory=True)
    if cancelled():
        raise InterruptedError('Media folder selection stopped.')
    if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
        raise ValueError('The selected media folder changed; choose it again.')
    if not values:
        raise ValueError('No supported media filenames were found directly in that folder.')
    result = tuple(sorted(values, key=lambda value: (Path(value).name.casefold(), value)))
    if cancelled():
        raise InterruptedError('Media folder selection stopped.')
    return result


class MediaSetup:
    """A reviewed in-memory selection; preparation freezes a separate job."""
    def __init__(self):
        self.inspections, self.choices = (), {}

    def inspected(self, values):
        values = tuple(values)
        if not 1 <= len(values) <= MAX_ITEMS or any(type(row) is not MediaInspection for row in values):
            raise ValueError('Inspect the explicitly chosen media before selecting streams.')
        self.inspections, self.choices = values, {}

    def choose(self, index, stream, preset):
        if type(index) is not int or not 0 <= index < len(self.inspections):
            raise ValueError('Select one inspected media input.')
        choice = MediaChoice(self.inspections[index], stream, preset)
        self.choices[index] = choice
        return choice

    def single_streams(self, preset):
        if type(preset) is not ConversionPreset:
            raise ValueError('Review a typed output preset.')
        selected = [index for index, row in enumerate(self.inspections) if len(row.streams) == 1]
        if not selected:
            raise ValueError('Select each audio track explicitly; these inputs have multiple tracks.')
        for index in selected:
            self.choose(index, self.inspections[index].streams[0].index, preset)
        return len(selected)

    def frozen_choices(self):
        if not self.inspections or set(self.choices) != set(range(len(self.inspections))):
            raise ValueError('Explicitly apply an audio stream and output preset to every input.')
        return tuple(self.choices[index] for index in range(len(self.inspections)))


def _duration_note(formats, translate=lambda message: message):
    formats = frozenset(formats)
    notes = []
    if formats.intersection(('wma', 'wmav2')):
        notes.append('WMA can omit decoded audio frames; exact source duration is not qualified. '
                     'For exact frame preservation choose WAV or FLAC at the original sample rate.')
    if formats.intersection(('aac', 'm4a', 'm4b')):
        notes.append('AAC-family decoded frame counts may include codec padding and do not prove presentation duration.')
    return (' ' + ' '.join(translate(note) for note in notes)) if notes else ''


class MediaConversionDialog:
    def __init__(self, frame, *, service=None):
        import wx
        self.wx, self.frame = wx, frame
        self.root = Path(frame.library.root).absolute()
        self.service = service or MediaConversionService(self.root)
        if Path(self.service.library_root).absolute() != self.root:
            raise ValueError('Media conversion must use the selected library.')
        self.setup, self.sources = MediaSetup(), ()
        self.current_job = self.definition = self.summary = None
        self.rows, self.preset_names = (), ()
        self.fields, self.buttons = {}, {}
        self.dialog = wx.Dialog(frame, title=self._t('Audio and video conversion'), size=(980, 900),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self._t('Prepared media conversion workspace'))
        try:
            self._build()
            self.session = self._make_session(self._finish_close)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _t(self, message, **values):
        if message == 'The local transcription operation could not complete.':
            message = 'The local media operation could not complete.'
        return dialog_translator(self.frame, _MEDIA_UK)(message, **values)

    def _make_session(self, close):
        # Keep the existing operation lifetime and generic session messages,
        # but use the owning media dialog for its errors and empty diagnostics.
        session = TranscriptionSession(self.frame, dispatch=self.wx.CallAfter,
            changed=self.controls, report=lambda message: self.report(self._t(message)),
            close=close, request_stop=self._request_stop)
        shared_translate = session.t

        def translate(message, **values):
            if (message in _MEDIA_UK or
                    message == 'The local transcription operation could not complete.'):
                return self._t(message, **values)
            return shared_translate(message, **values)

        session.t = translate
        return session

    def _build(self):
        wx = self.wx
        layout = wx.BoxSizer(wx.VERTICAL)
        body = wx.ScrolledWindow(self.dialog, style=wx.VSCROLL)
        body.SetScrollRate(0, 12)
        content = wx.BoxSizer(wx.VERTICAL)
        def field(label, value='', readonly=False):
            label = self._t(label)
            content.Add(wx.StaticText(body, label=label), 0, wx.ALL, 3)
            control = wx.TextCtrl(body, value=value, style=wx.TE_READONLY if readonly else 0)
            control.SetName(accessible_caption(label))
            content.Add(control, 0, wx.EXPAND | wx.ALL, 3)
            return control
        def buttons(names, parent, sizer):
            row = wx.WrapSizer(wx.HORIZONTAL)
            for name, label in names:
                label = self._t(label)
                button = wx.Button(parent, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=label)
                button.SetName(accessible_caption(label).replace('...', ''))
                self.buttons[name] = button
                row.Add(button, 0, wx.ALL, 3)
            sizer.Add(row, 0, wx.EXPAND)
        self.title = field('Job title', self._t('Media conversion'))
        self.title.SetMaxLength(200)
        self.runtime = field('Selected installed FFmpeg; empty uses the current local runtime', readonly=True)
        if self.service.ffmpeg is not None:
            self.runtime.ChangeValue(str(self.service.ffmpeg))
        self.identity = field('Prepared processor identity; Resume requires the same bytes', readonly=True)
        self.frozen_allowance = field('Exact prepared resource allowance', readonly=True)
        buttons((('files', 'Add &files...'), ('folder', 'Add folder...'),
                 ('remove', 'Remove input'), ('runtime', 'Choose installed FFmpeg...'),
                 ('inspect', '&Inspect streams')), body, content)
        self.source_list = wx.ListBox(body, style=wx.LB_SINGLE, size=(-1, 95))
        self.source_list.SetName(self._t('Selected media inputs and explicit stream choices'))
        content.Add(self.source_list, 0, wx.EXPAND | wx.ALL, 3)
        content.Add(wx.StaticText(body, label=self._t('Audio stream of selected input')), 0, wx.ALL, 3)
        self.stream = wx.Choice(body)
        self.stream.SetName(self._t('Explicit audio stream; video streams cannot be selected'))
        content.Add(self.stream, 0, wx.EXPAND | wx.ALL, 3)
        grid = wx.FlexGridSizer(cols=2, vgap=4, hgap=8)
        grid.AddGrowableCol(1, 1)
        for name in ConversionPreset.__dataclass_fields__:
            grid.Add(wx.StaticText(body, label=self._t(_LABELS[name])), 0, wx.ALIGN_CENTER_VERTICAL)
            if name in _CHOICES:
                control = wx.Choice(body, choices=[str(value).upper() if name == 'format' else str(value)
                                                   for value in _CHOICES[name]])
            elif name == 'bitrate_kbps':
                control = wx.SpinCtrl(body, min=32, max=320, initial=192)
            else:
                control = wx.TextCtrl(body)
                control.SetMaxLength(500)
            control.SetName(self._t(_LABELS[name]))
            self.fields[name] = control
            grid.Add(control, 1, wx.EXPAND)
        content.Add(grid, 0, wx.EXPAND | wx.ALL, 4)
        content.Add(wx.StaticText(body, label=self._t('24-bit PCM applies to WAV, AIFF and FLAC. '
            'Opus and WMA require an explicit 48000 Hz choice. Compressed audio may include codec padding; '
            'WMA may also omit decoded frames. Exact WMA duration is not qualified.')),
            0, wx.ALL, 3)
        buttons((('apply', '&Apply to selected input'),
                 ('all_single', 'Apply to all single-track inputs')), body, content)
        self.preset_list = wx.Choice(body)
        self.preset_list.SetName(self._t('Saved named media conversion presets'))
        content.Add(self.preset_list, 0, wx.EXPAND | wx.ALL, 3)
        buttons((('preset_load', 'Use saved preset'), ('preset_save', 'Save named preset...')), body, content)
        allowance = wx.FlexGridSizer(cols=2, vgap=4, hgap=8)
        allowance.AddGrowableCol(1, 1)
        self.disk = wx.SpinCtrl(body, min=1, max=1048576, initial=4096)
        self.timeout = wx.SpinCtrlDouble(body, min=.05, max=31536000, initial=3600, inc=60)
        self.timeout.SetDigits(2)
        self.threads = wx.SpinCtrl(body, min=1, max=64, initial=2)
        for label, control in (('Job disk allowance, MiB', self.disk),
                               ('Per-item encode and verification time, seconds', self.timeout),
                               ('FFmpeg worker threads', self.threads)):
            label = self._t(label)
            control.SetName(label)
            allowance.Add(wx.StaticText(body, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            allowance.Add(control, 1, wx.EXPAND)
        content.Add(allowance, 0, wx.EXPAND | wx.ALL, 4)
        content.Add(wx.StaticText(body, label=self._t('The shared resource coordinator reserves declared capacity. '
            'RAM/VRAM usage is not measured. No source is changed or downloaded.')), 0, wx.ALL, 3)
        body.SetSizer(content)
        layout.Add(body, 1, wx.EXPAND | wx.ALL, 3)
        self.jobs_list = wx.ListBox(self.dialog, size=(-1, 65))
        self.jobs_list.SetName(self._t('Saved prepared media conversion jobs'))
        layout.Add(self.jobs_list, 0, wx.EXPAND | wx.ALL, 3)
        self.outputs = wx.ListBox(self.dialog, size=(-1, 60))
        self.outputs.SetName(self._t('Verified converted audio output files'))
        layout.Add(self.outputs, 0, wx.EXPAND | wx.ALL, 3)
        self.status = wx.TextCtrl(self.dialog, style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 55))
        self.status.SetName(self._t('Media conversion status and file progress'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 3)
        buttons((('new', '&New job'), ('refresh', 'Refresh saved &jobs'),
                 ('load', 'Review saved job'), ('prepare', '&Prepare retained originals'),
                 ('start', '&Start or resume'), ('pause', 'Pa&use'),
                 ('stop', 'S&top'), ('verify', '&Verify outputs'),
                 ('export', '&Export new folder...'), ('close', '&Close')), self.dialog, layout)
        self.dialog.SetSizer(layout)
        self.dialog.SetEscapeId(wx.ID_CLOSE)
        apply_preset(self.fields, ConversionPreset())

    def _bind(self):
        methods = {'files': self.add_files, 'folder': self.add_folder,
            'remove': self.remove, 'runtime': self.choose_runtime, 'inspect': self.inspect,
            'apply': self.apply, 'all_single': self.apply_all_single,
            'preset_load': self.load_preset, 'preset_save': self.save_preset,
            'new': self.new, 'refresh': self.refresh, 'load': self.load,
            'prepare': self.prepare, 'start': self.start, 'pause': self.pause,
            'stop': lambda event: self.session.stop(), 'verify': self.verify,
            'export': self.export, 'close': self.close}
        for name, method in methods.items():
            self.buttons[name].Bind(self.wx.EVT_BUTTON, method)
        self.source_list.Bind(self.wx.EVT_LISTBOX, self.show_input)
        self.jobs_list.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.preset_list.Bind(self.wx.EVT_CHOICE, lambda event: self.controls())
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)
        native_id = self.dialog.GetId()
        def destroyed(event):
            if event.GetId() == native_id:
                self.session.closed = True
                self.session.cancel.set()
            event.Skip()
        self.dialog.Bind(self.wx.EVT_WINDOW_DESTROY, destroyed)

    def report(self, message):
        if not self.session.closed:
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        editing = idle and self.current_job is None
        for control in (self.title, self.disk, self.timeout, self.threads, self.stream, *self.fields.values()):
            control.Enable(editing)
        for name in ('files', 'folder', 'preset_save'):
            self.buttons[name].Enable(editing)
        self.buttons['remove'].Enable(editing and self.source_list.GetSelection() >= 0)
        self.buttons['inspect'].Enable(editing and bool(self.sources))
        self.buttons['apply'].Enable(editing and bool(self.setup.inspections) and self.source_list.GetSelection() >= 0)
        self.buttons['all_single'].Enable(editing and any(len(row.streams) == 1 for row in self.setup.inspections))
        self.buttons['preset_load'].Enable(editing and self.preset_list.GetSelection() >= 0)
        self.preset_list.Enable(editing)
        for name in ('runtime', 'new', 'refresh'):
            self.buttons[name].Enable(idle)
        self.source_list.Enable(idle)
        self.jobs_list.Enable(idle)
        self.buttons['load'].Enable(idle and 0 <= self.jobs_list.GetSelection() < len(self.rows))
        ready = bool(self.setup.inspections) and len(self.setup.choices) == len(self.setup.inspections)
        self.buttons['prepare'].Enable(editing and ready)
        self.buttons['start'].Enable(idle and self.current_job is not None)
        self.buttons['verify'].Enable(idle and self.current_job is not None)
        self.buttons['export'].Enable(idle and self.summary is not None
                                      and self.summary['completed'] == self.summary['total'])
        running = self.session.busy and self.session.kind == 'run' and not self.session.cancel.is_set()
        self.buttons['pause'].Enable(running)
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())

    def add_paths(self, paths):
        self.session.guard()
        if self.session.busy or self.current_job is not None:
            raise ValueError('Choose New job before changing retained inputs.')
        chosen = list(self.sources)
        for path in paths:
            value = str(Path(path).absolute())
            if value not in chosen:
                chosen.append(value)
            if len(chosen) > MAX_ITEMS:
                raise ValueError('Choose at most 1000 explicit input files.')
        self.sources, self.setup = tuple(chosen), MediaSetup()
        self.source_list.SetItems(list(self.sources))
        self.stream.SetItems([])
        self.controls()

    def _choose_local_input(self, factory, read, apply, *, editing, still_current=lambda: True):
        # Native picker entry and destruction can dispatch queued callbacks.
        # A late result must not alter a new draft or an admitted worker's
        # processor, even while the owning library and dialog are unchanged.
        generation = self.session.generation
        job, definition = self.current_job, self.definition
        setup, sources = self.setup, self.sources
        runtime = self.service.ffmpeg

        def current():
            return (self.session.current() and not self.session.close_requested
                    and not self.session.busy and not getattr(self.frame, 'working', False)
                    and self.session.generation == generation
                    and self.current_job == job and self.definition is definition
                    and self.setup is setup and self.sources is sources
                    and self.service.ffmpeg == runtime
                    and (not editing or job is None) and still_current())

        if (getattr(self, '_input_modal', False) or getattr(self, '_export_modal', False)
                or not current()):
            return
        self._input_modal = True
        try:
            picker = factory()
            try:
                if not current() or picker.ShowModal() != self.wx.ID_OK or not current():
                    return
                selected = read(picker)
            finally:
                picker.Destroy()
            if current():
                apply(selected)
        except Exception as error:
            if current():
                self.report(self._t(_error_text(error, self._t)))
        finally:
            self._input_modal = False

    def add_files(self, event=None):
        self._choose_local_input(lambda: self.wx.FileDialog(self.dialog, self._t('Choose local audio or video files'),
            wildcard=self._t('Local media') + '|*.wav;*.flac;*.mp3;*.ogg;*.opus;*.m4a;*.m4b;*.mp4;*.mov;*.mkv;*.webm;*.aac;*.aiff;*.aif;*.wma;*.wmv;*.avi;*.mpeg;*.mpg;*.ts|' + self._t('All files') + '|*.*',
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST | self.wx.FD_MULTIPLE),
            lambda picker: tuple(picker.GetPaths()), self.add_paths, editing=True)

    def add_folder(self, event=None):
        def scan(selected):
            self.session.submit(self._t('Reading selected media filenames'),
                lambda: folder_inputs(selected, cancelled=self.session.stopped),
                self.add_paths, kind='folder')

        self._choose_local_input(lambda: self.wx.DirDialog(self.dialog,
            self._t('Choose one media folder; subfolders are not scanned'),
            style=self.wx.DD_DEFAULT_STYLE | self.wx.DD_DIR_MUST_EXIST),
            lambda picker: picker.GetPath(), scan, editing=True)

    def remove(self, event=None):
        if self.session.busy or self.current_job is not None:
            return
        index = self.source_list.GetSelection()
        if 0 <= index < len(self.sources):
            self.sources = self.sources[:index] + self.sources[index + 1:]
            self.setup = MediaSetup()
            self.source_list.SetItems(list(self.sources))
            self.stream.SetItems([])
            self.controls()

    def choose_runtime(self, event=None):
        def apply(selected):
            self.service.ffmpeg = selected
            self.runtime.ChangeValue(selected)
            if self.current_job is None:
                self.setup = MediaSetup()
                self.source_list.SetItems(list(self.sources))
                self.stream.SetItems([])
            self.controls()
            self.report(self._t('Selected local executables are checked by exact bytes before any conversion.'))

        self._choose_local_input(lambda: self.wx.FileDialog(self.dialog,
            self._t('Choose an installed FFmpeg with a sibling FFprobe'),
            wildcard=self._t('FFmpeg executable') + '|ffmpeg.exe;ffmpeg|' + self._t('All files') + '|*.*',
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST),
            lambda picker: picker.GetPath(), apply, editing=False)

    def _progress(self, generation, done, total, phase):
        if self.session.current() and self.session.busy and generation == self.session.generation:
            self.report(str(done) + '/' + str(total) + ': ' + self._t(str(phase)))

    def progress(self):
        observer = getattr(self.frame, 'operation_progress', None)
        token = getattr(getattr(observer, 'event', None), 'token', None)
        generation = self.session.generation
        def advanced(done, total, phase):
            if observer is not None:
                observer.update(done, total, phase, token=token)
            self.wx.CallAfter(self._progress, generation, done, total, phase)
        return advanced

    def inspect(self, event=None):
        if self.current_job is not None:
            return
        paths = self.sources
        def ready(values):
            self.setup.inspected(values)
            self._input_labels()
            self.source_list.SetSelection(0)
            self.show_input()
            self.report(self._t('Select an audio track and apply a preset for every input. Video is not copied into audio outputs.'))
        self.session.submit(self._t('Inspecting selected audio and video'),
            lambda: self.service.inspect(paths, cancelled=self.session.stopped, progress=self.progress()),
            ready, kind='inspect', total=len(paths))

    def _input_labels(self):
        if self.definition is not None:
            labels = [self._t('{name} — audio stream {index} → {format}', name=row['name'],
                index=row['stream_index'], format=row['preset']['format'].upper())
                for row in self.definition['inputs']]
        else:
            labels = []
            for index, row in enumerate(self.setup.inspections):
                choice = self.setup.choices.get(index)
                label = self._t('{name} — {count} audio track(s)', name=Path(row.path).name, count=len(row.streams))
                if choice is not None:
                    label += self._t(' — stream {index} → {format}', index=choice.stream_index, format=choice.preset.format.upper())
                labels.append(label)
        selected = self.source_list.GetSelection()
        self.source_list.SetItems(labels)
        if 0 <= selected < len(labels):
            self.source_list.SetSelection(selected)
        self.controls()

    def show_input(self, event=None):
        index = self.source_list.GetSelection()
        if self.definition is not None and 0 <= index < len(self.definition['inputs']):
            row = self.definition['inputs'][index]
            streams = row['streams']
            self.stream.SetItems([self._stream_label(stream) for stream in streams])
            self.stream.SetSelection(next(n for n, stream in enumerate(streams) if stream['index'] == row['stream_index']))
            apply_preset(self.fields, ConversionPreset.from_dict(row['preset']))
        elif 0 <= index < len(self.setup.inspections):
            row = self.setup.inspections[index]
            self.stream.SetItems([self._stream_label(stream.to_dict()) for stream in row.streams])
            choice = self.setup.choices.get(index)
            self.stream.SetSelection(next(n for n, stream in enumerate(row.streams) if stream.index == choice.stream_index)
                                     if choice is not None else 0 if len(row.streams) == 1 else -1)
            if choice is not None:
                apply_preset(self.fields, choice.preset)
        else:
            self.stream.SetItems([])
        self.controls()

    def _stream_label(self, row):
        return (self._t('#{index} — {codec} — {rate} Hz — {channels} channel(s)',
                index=row['index'], codec=row['codec'], rate=row['sample_rate'], channels=row['channels']) + (' — ' + row['language'] if row['language'] else '') +
                (' — ' + row['title'] if row['title'] else ''))

    def apply(self, event=None):
        try:
            self.session.guard()
            if self.session.busy or self.current_job is not None:
                return
            index, selected = self.source_list.GetSelection(), self.stream.GetSelection()
            if not 0 <= index < len(self.setup.inspections):
                raise ValueError('Select an inspected input.')
            streams = self.setup.inspections[index].streams
            if not 0 <= selected < len(streams):
                raise ValueError('Explicitly choose one audio track.')
            self.setup.choose(index, streams[selected].index, preset_from_controls(self.fields))
            self._input_labels()
        except Exception as error:
            self.report(self._t(_error_text(error, self._t)))

    def apply_all_single(self, event=None):
        try:
            self.session.guard()
            if self.session.busy or self.current_job is not None:
                return
            count = self.setup.single_streams(preset_from_controls(self.fields))
            self._input_labels()
            self.report(self._t('Applied the reviewed preset to {count} single-track inputs. '
                                'Multi-track inputs still require explicit selection.', count=count))
        except Exception as error:
            self.report(self._t(_error_text(error, self._t)))

    def load_preset(self, event=None):
        if self.session.busy or self.current_job is not None:
            return
        index = self.preset_list.GetSelection()
        if not 0 <= index < len(self.preset_names):
            return
        name = self.preset_names[index]
        def loaded(values):
            if name not in values:
                raise ValueError('The selected preset changed; refresh it.')
            apply_preset(self.fields, ConversionPreset.from_dict(values[name]))
            self.report(self._t('Loaded {name}. Apply it explicitly to the selected inputs.', name=name))
        self.session.submit(self._t('Reading saved media preset'), self.service.presets, loaded, kind='preset')

    def save_preset(self, event=None):
        if (self.session.busy or self.current_job is not None
                or getattr(self, '_input_modal', False) or getattr(self, '_export_modal', False)
                or not self.session.current() or self.session.close_requested
                or getattr(self.frame, 'working', False)):
            return
        try:
            self.session.guard()
            preset = preset_from_controls(self.fields)
        except Exception as error:
            self.report(self._t(_error_text(error, self._t)))
            return

        def same_preset():
            try:
                return preset_from_controls(self.fields) == preset
            except (ValueError, TypeError):
                return False

        def apply(name):
            text(name, 'Preset name', 80)
            def saved(values):
                self._presets(values)
                self.report(self._t('Saved {name}. Existing presets were not replaced.', name=name))
            def work():
                self.service.save_preset(name, preset)
                return self.service.presets()
            self.session.submit(self._t('Saving typed media preset'), work, saved, kind='preset')

        # Bind the name to the exact settings reviewed before opening the
        # modal, and dispatch only once the native picker has retired.
        self._choose_local_input(lambda: self.wx.TextEntryDialog(self.dialog,
            self._t('Choose a new unique preset name'), self._t('Save media preset')),
            lambda picker: picker.GetValue(), apply, editing=True, still_current=same_preset)

    def _presets(self, values):
        selected = self.preset_list.GetStringSelection()
        self.preset_names = tuple(sorted(values, key=str.casefold))
        self.preset_list.SetItems(list(self.preset_names))
        self.preset_list.SetSelection(self.preset_names.index(selected) if selected in self.preset_names else -1)
        self.controls()

    def _selected(self, identity, definition):
        self.session.guard()
        self.current_job, self.definition, self.summary = identity, definition, None
        self.title.ChangeValue(definition['title'])
        self.identity.ChangeValue('FFmpeg ' + definition['processor']['ffmpeg_sha256'] +
                                  '; FFprobe ' + definition['processor']['ffprobe_sha256'])
        self.frozen_allowance.ChangeValue(self._t('{bytes} bytes; {seconds} seconds per item; {threads} worker threads',
            bytes=definition['allowance']['disk_bytes'], seconds=definition['allowance']['timeout_seconds'],
            threads=definition['allowance']['threads']))
        self.disk.SetValue(max(1, definition['allowance']['disk_bytes'] // 1024**2))
        self.timeout.SetValue(definition['allowance']['timeout_seconds'])
        self.threads.SetValue(definition['allowance']['threads'])
        self.outputs.SetItems([])
        self._input_labels()
        self.source_list.SetSelection(0)
        self.show_input()
        self.report(self._t('Prepared originals and settings are frozen. Start or resume checks the selected local processor.') +
                    _duration_note((row['preset']['format'] for row in definition['inputs']), self._t))

    def new(self, event=None):
        if self.session.busy:
            return
        self.session.guard()
        self.current_job = self.definition = self.summary = None
        self.setup, self.sources = MediaSetup(), ()
        self.title.ChangeValue(self._t('Media conversion'))
        self.identity.ChangeValue('')
        self.frozen_allowance.ChangeValue('')
        self.source_list.SetItems([])
        self.stream.SetItems([])
        self.outputs.SetItems([])
        self.disk.SetValue(4096); self.timeout.SetValue(3600); self.threads.SetValue(2)
        apply_preset(self.fields, ConversionPreset())
        self.controls()
        self.report(self._t('Choose media, inspect streams, review output choices, then Prepare.'))

    def refresh(self, event=None):
        selected = self.jobs_list.GetSelection()
        previous = self.rows[selected]['id'] if 0 <= selected < len(self.rows) else None
        def loaded(result):
            rows, presets = result
            self.rows = tuple(rows)
            self.jobs_list.SetItems([row['title'] + ' — ' + self._t(row['status']) + ' — ' +
                str(row['completed']) + '/' + str(row['inputs']) + ' — ' + row['id'][:8] for row in self.rows])
            index = next((index for index, row in enumerate(self.rows) if row['id'] == previous), -1)
            self.jobs_list.SetSelection(index)
            self._presets(presets)
            self.controls()
        self.session.submit(self._t('Reading saved media jobs'),
            lambda: (self.service.jobs(cancelled=self.session.stopped), self.service.presets()),
            loaded, kind='list')

    def load(self, event=None):
        index = self.jobs_list.GetSelection()
        if not 0 <= index < len(self.rows):
            self.report(self._t('Select a saved media job first.'))
            return
        identity = self.rows[index]['id']
        service = self.service
        job, definition, summary = self.current_job, self.definition, self.summary
        setup, sources = self.setup, self.sources
        inspections, choices = setup.inspections, dict(setup.choices)
        generation = self.session.generation + 1

        def owner():
            # This predicate also runs on the worker. Do not query native controls.
            return (self.session.current() and not self.session.close_requested
                    and self.session.generation == generation and self.service is service
                    and self.current_job == job and self.definition is definition
                    and self.summary is summary and self.setup is setup and self.sources == sources
                    and setup.inspections is inspections and setup.choices == choices)

        def delivery():
            if not owner():
                return False
            selected = self.jobs_list.GetSelection()
            return (0 <= selected < len(self.rows) and self.rows[selected]['id'] == identity
                    and owner())

        self.session.submit(self._t('Reviewing prepared media inputs'),
            lambda: service.definition(identity),
            lambda value: self._selected(identity, value), kind='review',
            still_current=owner, delivery_current=delivery)

    def prepare(self, event=None):
        try:
            self.session.guard()
            if self.current_job is not None:
                raise ValueError('Choose New job before changing prepared settings.')
            service, setup, sources = self.service, self.setup, self.sources
            runtime = service.ffmpeg
            inspections, reviewed = setup.inspections, dict(setup.choices)
            choices = setup.frozen_choices()
            allowance = ConversionAllowance(disk_bytes=self.disk.GetValue() * 1024**2,
                timeout_seconds=self.timeout.GetValue(), threads=self.threads.GetValue())
            title = text(self.title.GetValue(), 'Job title', 200)
            generation = self.session.generation + 1

            def owner():
                # Worker-side admission and cancellation must not query wx controls.
                return (self.session.current() and not self.session.close_requested
                        and self.session.generation == generation and self.service is service
                        and service.ffmpeg == runtime and self.current_job is None
                        and self.definition is None and self.summary is None
                        and self.setup is setup and self.sources == sources
                        and setup.inspections is inspections and setup.choices == reviewed)

            def delivery():
                if not owner():
                    return False
                try:
                    visible_allowance = ConversionAllowance(disk_bytes=self.disk.GetValue() * 1024**2,
                        timeout_seconds=self.timeout.GetValue(), threads=self.threads.GetValue())
                    visible_title = text(self.title.GetValue(), 'Job title', 200)
                except (TypeError, ValueError):
                    return False
                return visible_allowance == allowance and visible_title == title and owner()

            def stopped():
                return not owner() or self.session.stopped()

            def work():
                identity = service.prepare(choices, allowance=allowance, title=title,
                    cancelled=stopped, content_cancelled=stopped, progress=self.progress())
                return identity, service.definition(identity)

            self.session.submit(self._t('Retaining reviewed media originals'), work,
                lambda result: self._selected(*result), kind='prepare', total=len(choices),
                still_current=owner, delivery_current=delivery)
        except Exception as error:
            self.report(self._t(_error_text(error, self._t)))

    def _verified(self, summary, *, current):
        if not current():
            return
        self.summary = summary
        self.outputs.SetItems([self._t('{path} — {bytes} bytes — {frames} decoded frames',
            path=row['path'], bytes=row['bytes'], frames=row['decoded_frames']) for row in summary['outputs']])
        if not current() or self.summary is not summary:
            return
        self.controls()
        if not current() or self.summary is not summary:
            return
        self.report(self._t('Verified {completed}/{total} outputs against retained originals, settings and actual audio bytes.',
                    completed=summary['completed'], total=summary['total']) +
                    _duration_note((row.get('codec') for row in summary['outputs']), self._t))

    def _submit_output_check(self, title, work, *, kind, total=None):
        # A refused dispatch must not erase the last verified result. An
        # admitted operation invalidates it, unless its completion already
        # published fresh evidence synchronously. Native presentation can
        # reenter the dialog, even before submit returns to its caller.
        completed = False
        identity, definition, service = self.current_job, self.definition, self.service
        generation = self.session.generation + 1

        def current():
            return (self.session.current() and not self.session.close_requested
                    and self.session.generation == generation
                    and self.current_job == identity and self.definition is definition
                    and self.service is service)

        def complete(summary):
            nonlocal completed
            self._verified(summary, current=current)
            completed = True

        if self.session.submit(title, lambda: work(current), complete, kind=kind, total=total,
                               still_current=current, delivery_current=current):
            if not completed and current():
                self.summary = None
                self.outputs.SetItems([])
                if current() and self.summary is None:
                    self.controls()

    def start(self, event=None):
        if self.current_job is None:
            return
        if self.session.busy or getattr(self.frame, 'working', False):
            self.session.report(self.session.t('Finish or stop the current operation before starting another.'))
            return
        identity = self.current_job
        service = self.service
        pause, finished = Event(), Event()
        # Install the intent before submit enables the native Pause button.
        # The worker owns these events, not a mutable dialog-wide flag.
        self._run_pause = (self.session.generation + 1, identity, pause, finished)
        def work(current):
            def stopped():
                return not current() or self.session.stopped()
            try:
                service.run(identity, cancelled=stopped,
                            content_cancelled=stopped, progress=self.progress(),
                            pause_requested=pause.is_set)
            finally:
                finished.set()
            # Completion has been published. A late stop cannot replace that
            # truthful result; final verification still requires this review.
            retired = lambda: not current()
            return service.verify(identity, cancelled=retired, content_cancelled=retired)
        self._submit_output_check(self._t('Converting reviewed local media'), work,
            kind='run', total=len(self.definition['inputs']))

    def pause(self, event=None):
        intent = getattr(self, '_run_pause', None)
        if (intent is not None and self.session.busy and self.session.kind == 'run'
                and not self.session.operation_finished and not self.session.stopped()
                and intent[0] == self.session.generation and intent[1] == self.current_job
                and not intent[3].is_set()):
            intent[2].set()
            self.report(self._t('Pause requested; completed outputs remain available for Resume.'))

    def _request_stop(self):
        # The shared session already set its own cancellation event. A job-id
        # lookup here could instead stop a different process's active run.
        self.controls()

    def verify(self, event=None):
        if self.current_job is None:
            return
        identity, service = self.current_job, self.service
        def work(current):
            def stopped():
                return not current() or self.session.stopped()
            return service.verify(identity, cancelled=stopped, content_cancelled=stopped)
        self._submit_output_check(self._t('Verifying saved media outputs'), work, kind='verify')

    def export(self, event=None):
        identity, definition, summary = self.current_job, self.definition, self.summary
        service = self.service
        generation = self.session.generation

        def owner(expected_generation):
            return (self.session.current() and not self.session.close_requested
                    and self.session.generation == expected_generation
                    and self.current_job == identity and self.definition is definition
                    and self.summary is summary and self.service is service)

        def current():
            return (owner(generation) and not self.session.busy
                    and not getattr(self.frame, 'working', False))

        if (getattr(self, '_export_modal', False) or getattr(self, '_input_modal', False)
                or identity is None or summary is None
                or summary['completed'] != summary['total'] or not current()):
            return
        # Native selection and destruction may process pending callbacks. Keep
        # both choices bound to the exact review that opened the export action.
        self._export_modal = True
        try:
            chooser = self.wx.DirDialog(self.dialog, self._t('Choose the parent of a new export folder'),
                style=self.wx.DD_DEFAULT_STYLE | self.wx.DD_DIR_MUST_EXIST)
            try:
                if not current() or chooser.ShowModal() != self.wx.ID_OK or not current():
                    return
                parent = local_path(chooser.GetPath(), exists=True)
                parent_info = regular(parent, directory=True)
                parent_identity = (parent_info.st_dev, parent_info.st_ino)
            finally:
                chooser.Destroy()
            if not current():
                return
            name_dialog = self.wx.TextEntryDialog(self.dialog, self._t('New output folder name; existing folders are refused'),
                                                  self._t('Export verified audio'), self._t('Converted audio'))
            try:
                if not current() or name_dialog.ShowModal() != self.wx.ID_OK or not current():
                    return
                from ..audio.paths import filename_component
                name = filename_component(name_dialog.GetValue())
            finally:
                name_dialog.Destroy()
            if not current():
                return
            destination = Path(parent) / name
            # Both native pickers have retired before Export becomes unavailable.
            # Keep progress readable, then return to the same owned command.
            if self.dialog.IsShown() and self.dialog.IsModal() and self.dialog.IsActive():
                self.status.SetFocus()
            # Focus changes can dispatch callbacks just like native modal exit.
            # Do not let them replace the review bound to this export action.
            if not current():
                return
            expected_generation = generation + 1

            def admitted():
                return owner(expected_generation)

            def stopped():
                return not admitted() or self.session.stopped()

            self.session.submit(self._t('Exporting independent verified audio files'),
                lambda: service.export(identity, destination, cancelled=stopped,
                                       content_cancelled=stopped, parent_identity=parent_identity),
                lambda path: self._exported(identity, expected_generation, owner=admitted),
                kind='export', total=summary['total'], still_current=admitted,
                delivery_current=admitted)
        except Exception as error:
            if current():
                self.report(self._t(_error_text(error, self._t)))
        finally:
            self._export_modal = False

    def _exported(self, identity, generation, *, owner=lambda: True):
        def current():
            return (self.session.current() and not self.session.close_requested
                    and not self.session.busy and self.session.generation == generation
                    and self.current_job == identity and owner())

        if not current():
            return
        self.report(self._t('Verified audio and provenance exported to the selected new folder.'))
        if (current() and self.dialog.IsShown() and self.dialog.IsModal() and self.dialog.IsActive()
                and self.status.HasFocus() and self.buttons['export'].IsEnabled() and current()):
            self.buttons['export'].SetFocus()

    def close(self, event=None):
        closed = self.session.request_close()
        if not closed and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self, *, on_ready=None):
        self.report(self._t('Local media only. Inspect and review explicit audio streams, then Prepare. Start is separate.'))
        self.wx.CallAfter(self.refresh)
        if on_ready is not None:
            self.wx.CallAfter(on_ready, self)
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_media_conversion(frame, *, service=None, on_ready=None):
    return MediaConversionDialog(frame, service=service).show(on_ready=on_ready)


class MediaActions:
    def __init__(self, frame):
        self.frame = frame

    def open(self, event=None):
        try:
            return show_media_conversion(self.frame)
        except Exception as error:
            tr = dialog_translator(self.frame, _MEDIA_UK)
            self.frame.report(tr('Audio and video conversion could not open: {details}',
                                 details=tr(_error_text(error, tr))))


def install_media_actions(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'media_conversion_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'tools'), None)
    if menu is None:
        raise ValueError('Install the shared Tools menu before media conversion.')
    actions = MediaActions(frame)
    item = menu.Append(wx.ID_ANY, 'Audio and video conversion...')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec('conversion.audio', 'Audio and video conversion', 'main'), item)
    frame.media_conversion_actions = actions
    return actions

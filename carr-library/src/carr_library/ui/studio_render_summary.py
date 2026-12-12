"""Readable completion text for the existing Studio production receipt.

This is presentation only: no remeasurement, cache mutation or claim of
listening/NVDA qualification. Older receipts may omit newer measurement fields.
"""
import math


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _number(value):
    try:
        return value if type(value) in (int, float) and math.isfinite(value) else None
    except OverflowError:
        return None


def render_completion_text(result, *, language='en'):
    """Keep PCM and decoded listening-copy measurements visibly separate."""
    def tr(en, uk):
        return uk if language == 'uk' else en

    unknown = tr('not measured', 'не виміряно')

    def value(number, unit):
        number = _number(number)
        return unknown if number is None else f'{number:.2f} {unit}'

    def measurements(report):
        return [
            tr('Integrated loudness: ', 'Інтегральна гучність: ') + value(report.get('integrated_lufs'), 'LUFS'),
            tr('True peak: ', 'Істинний пік: ') + value(report.get('true_peak_dbfs'), 'dBTP'),
            tr('Loudness range: ', 'Діапазон гучності: ') + value(report.get('loudness_range_lu'), 'LU'),
        ]

    result = _mapping(result)
    duration = _number(result.get('duration_seconds'))
    duration_text = unknown if duration is None else str(duration) + ' ' + tr('s', 'с')
    lines = [tr('Audio render completed.', 'Створення аудіо завершено.'),
             tr('Output file: ', 'Вихідний файл: ') + str(result.get('output', unknown)),
             tr('Duration: ', 'Тривалість: ') + duration_text,
             '', tr('PCM master (master.wav)', 'PCM-майстер (master.wav)')]
    pcm = _mapping(result.get('measurements'))
    lines.extend(measurements(pcm))
    pcm_peak = _number(pcm.get('true_peak_dbfs'))
    clipped = pcm.get('clipped') is True
    if clipped:
        lines.append(tr('Warning: PCM master contains clipped samples.',
                        'Увага: PCM-майстер містить кліповані семпли.'))
    if pcm_peak is None:
        lines.append(tr('Warning: PCM master true peak was not established; measure the PCM master again.',
                        'Увага: істинний пік PCM-майстра не встановлено; повторно виміряйте PCM-майстер.'))
    elif pcm_peak > 0:
        lines.append(tr('Warning: PCM master true peak exceeds 0 dBTP.',
                        'Увага: істинний пік PCM-майстра перевищує 0 dBTP.'))
    elif not clipped and pcm_peak > -1:
        lines.append(tr('Advisory: less than 1 dB of true-peak headroom remains.',
                        'Рекомендація: запас за істинним піком менший за 1 дБ.'))
    if clipped or (pcm_peak is not None and pcm_peak > -1):
        lines.append(tr('For more headroom, lower the mix levels or explicitly select master loudness processing; render again and check the peak.',
                        'Для більшого запасу зменште рівні міксу або явно виберіть обробку гучності майстра; повторіть рендеринг і перевірте пік.'))

    target = _mapping(_mapping(result.get('master_processing')).get('loudness_target'))
    if target:
        lines.append(tr('Requested master loudness: ', 'Цільова гучність майстра: ') + value(target.get('target_lufs'), 'LUFS'))
        lines.append(tr('Requested master peak limit: ', 'Граничний пік майстра: ') + value(target.get('peak_limit_dbtp'), 'dBTP'))
        status = target.get('status')
        if status == 'within_target':
            lines.append(tr('Master loudness and peak are within the requested limits.',
                            'Гучність і пік майстра відповідають заданим межам.'))
        elif status == 'outside_target':
            lines.append(tr('Warning: the master did not reach the requested loudness or peak limit.',
                            'Увага: майстер не досяг заданої гучності або граничного піка.'))
        else:
            lines.append(tr('Master target compliance is not established.', 'Відповідність майстра цілі не встановлено.'))

    name = result.get('output_name')
    if isinstance(name, str) and name and name != 'master.wav':
        lines.extend(('', tr('Decoded listening copy: ', 'Декодована копія для прослуховування: ') + name))
        encoded = _mapping(result.get('encoded_measurements'))
        if encoded.get('artifact') != name:
            encoded = {}
        lines.extend(measurements(encoded))
        peak = _number(encoded.get('true_peak_dbfs'))
        if peak is None:
            lines.append(tr('Warning: listening-copy true peak was not established.',
                            'Увага: істинний пік копії для прослуховування не встановлено.'))
        elif peak > 0:
            lines.append(tr('Warning: listening-copy true peak exceeds 0 dBTP.',
                            'Увага: істинний пік копії для прослуховування перевищує 0 dBTP.'))
        decision = _mapping(result.get('encoded_peak_guard')) if encoded else {}
        if decision.get('status') == 'corrected':
            gain = _number(decision.get('gain_db'))
            initial = _number(decision.get('initial_true_peak_dbfs'))
            attempts = decision.get('attempts')
            if (peak is not None and peak <= 0 and gain is not None and gain < 0
                    and initial is not None and initial > 0 and type(attempts) is int and attempts >= 2):
                lines.append(tr('Listening-copy peak correction applied; PCM master unchanged.',
                                'Пік копії для прослуховування скориговано; PCM-майстер не змінено.'))
                lines.append(tr('Initial decoded true peak: ', 'Початковий декодований істинний пік: ') + value(initial, 'dBTP'))
                lines.append(tr('Applied gain: ', 'Застосоване підсилення: ') + value(gain, 'dB'))
                lines.append(tr('Encoding attempts: ', 'Спроб кодування: ') + str(attempts))
            else:
                lines.append(tr('Peak correction details are incomplete.', 'Відомості про корекцію піка неповні.'))
        elif not decision:
            lines.append(tr('Peak correction decision is not recorded.', 'Рішення щодо корекції піка не записано.'))
        elif decision.get('status') == 'within_full_scale' and peak is not None and peak <= 0:
            lines.append(tr('No listening-copy peak correction was needed.', 'Корекція піка копії для прослуховування не знадобилася.'))
    lines.extend(('', tr('Choose Play rendered master to listen. Measurements do not replace listening assessment.',
                         'Виберіть відтворення готового майстра для прослуховування. Вимірювання не замінюють слухової оцінки.')))
    return '\n'.join(lines)


def show_render_completion(studio, result):
    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')
    studio._message(render_completion_text(result, language=language), focus=True)


def apply_render_progress(studio, token, status):
    # CallAfter may deliver a queued progress event after the final callback.
    # The completed report must remain until a subsequent user operation.
    if studio.busy and not studio.closed and getattr(studio, '_job_token', None) is token:
        studio._message(str(status))

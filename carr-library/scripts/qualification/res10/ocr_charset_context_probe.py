"""RES-10 diagnostic: contextual contrasts and retained native line evidence.

The exact previous coverage wrapper and DAWG trainer are reused as donors.
Previously failed fresh fonts are now development inputs, not holdouts.
"""
import unicodedata

import ocr_charset_coverage_probe as coverage
import ocr_charset_balanced_probe as line
import ocr_charset_page_gate as page

ADDED_FONTS = ('FreeSerif', 'Noto Sans', 'Noto Serif')
NEW_LINE_FONTS = ('Nimbus Sans', 'Nimbus Roman')
NEW_PAGE_FONTS = ('C059', 'P052')
PAIRS = {
    'ukr': [('ХҐЕ','ХРЕ'), ('ВІҐЇ','ВІРЇ'), ('ҐІ','ГІ'), ('ҐЇ','ГЇ'),
            ('ҐР','ГР'), ('РҐ','РГ'), ('ґе','ге'), ('ґі','гі'),
            ('ґґ','гґ'), ('ґо','го'), ('ҐЕ','ГЕ'), ('ҐА','ГА')],
    'slk': [('Ĺ','Í'), ('Ĺ','L'), ('ĺ','í'), ('ĺ','l'),
            ('PĹ','PÍ'), ('pĺ','pí'), ('ŔÁ','TÁ'), ('Ŕ','R'),
            ('ŕ','r'), ('vŕ','vr'), ('kŕ','kr'), ('DĹ','DÍ')],
}
TEMPLATES = {
    'ukr': ('Заголовок: {} — каталог.', 'На відбитку видно {}.', 'Фрагмент {} перевірено.'),
    'slk': ('Nadpis: {} — katalóg.', 'Na odtlačku vidno {}.', 'Úryvok {} bol overený.'),
}
NEW_LINES = {
    'ukr': ['На ґанку залишилася газета.', 'ҐЕДЗЬ ЛЕТІВ КРІЗЬ САД.',
            'Рідкісний ґлей є в архіві.', 'ГЕОЛОГ РОЗГЛЯДАЄ ГРАНІТ.',
            'Дзиґарі та ґудзі лежать у скрині.', 'Ґ, ґ, Р і Г — різні літери.',
            'ЇЇ РІД ПРИБУВ З ГІР.', 'Гуси підходять до ставка.'],
    'slk': ['Hĺbka jamy bola nezvyčajná.', 'DĹŽKY A VŔŠKY V ZÁPISE.',
            'Mŕtvy konár odložili bokom.', 'RÝCHLE RUKY TRIEDIA LISTY.',
            'Kŕmenie vtákov trvalo hodinu.', 'Ĺ, ĺ, Ŕ a ŕ sú v abecede.',
            'ÍSŤ DO LESA NIE JE ĽAHKÉ.', 'Vlak zastavil pri moste.'],
}
NEW_PAGES = {
    'ukr': [('ҐУНЯ Й ҐЕРДАН — музейні речі.', 'Рибалка стоїть біля греблі.',
             'Маленький ґудзь прикрашає рукав.', 'ІРИНА РОЗГЛЯДАЄ ГІЛЛЯ.', 'Архів: запис 91, том 4.'),
            ('ҐРУНТ І ГРАНІТ У КОЛЕКЦІЇ.', 'Дзиґа крутиться на підлозі.',
             'Її ґазда повернувся додому.', 'РІГ БУДИНКУ НА ВУЛИЦІ.', 'Опис: сторінка 84, номер 19.')],
    'slk': [('STĹP A KŔDEĽ — dva pojmy.', 'Vŕba rastie vedľa starej lipy.',
             'Dĺžka a hĺbka majú iný význam.', 'ÍRSKO A RÍM SÚ V ATLASE.', 'Archív: zápis 91, zväzok 4.'),
            ('VŔBA A MŔTVE DREVO V LESE.', 'Vĺča sa skrylo pod stromom.',
             'Znaky Ĺ a Ŕ nesú dĺžeň.', 'LISTY A RUKA NA OBRÁZKU.', 'Opis: strana 84, číslo 19.')],
}


def added_lines(lang):
    rows = []
    for template in TEMPLATES[lang]:
        for a,b in PAIRS[lang]:
            if len(a)!=len(b) or sum(x!=y for x,y in zip(a,b))!=1:
                raise ValueError('invalid single-glyph contrast')
            index=next(i for i,(x,y) in enumerate(zip(a,b)) if x!=y)
            if a[index] not in line.TARGET[lang] or b[index] in line.TARGET[lang]:
                raise ValueError('invalid target contrast')
            rows.extend((template.format(a),template.format(b)))
    if any(unicodedata.normalize('NFC',r)!=r for r in rows):
        raise ValueError('non-NFC context rows')
    # Two distinct contrasts may share a positive; do not overweight it.
    return list(dict.fromkeys(rows))


def require_target_coverage(lang, *groups):
    for group in groups:
        text = ''.join(group)
        if any(g not in text for g in line.TARGET[lang]):
            raise ValueError('holdout does not cover every target glyph')


_original_configure = coverage.configure


def configure(lang):
    meta = _original_configure(lang)
    extra, control = line.corpus(lang)
    prior = [*line.TRAIN[lang], *extra, *line.HOLDOUT[lang], *control,
             *(s for p in page.PAGES[lang] for s in p), *coverage.FRESH_LINES[lang],
             *(s for p in coverage.FRESH_PAGES[lang] for s in p)]
    groups = [prior, added_lines(lang), NEW_LINES[lang], [s for p in NEW_PAGES[lang] for s in p]]
    require_target_coverage(lang, groups[2], groups[3])
    normalized = [set(map(page.norm,g)) for g in groups]
    if any(len(g)!=len(n) for g,n in zip(groups,normalized)) or any(a&b for i,a in enumerate(normalized) for b in normalized[i+1:]):
        raise ValueError('context/development/holdout overlap')
    fonts = (*line.TRAIN_FONTS, *ADDED_FONTS)
    all_fonts = (*fonts,*line.EVAL_FONTS,*page.FONTS,*NEW_LINE_FONTS,*NEW_PAGE_FONTS)
    hashes = {f:line.sha(line.font_path(f)) for f in all_fonts}
    if len(hashes)!=len(all_fonts) or len(set(hashes.values()))!=len(all_fonts):
        raise ValueError('font holdout overlap or substitution')
    line.TRAIN_FONTS = fonts
    line.TRAIN[lang] += groups[1]
    coverage.FRESH_LINE_FONTS = NEW_LINE_FONTS
    coverage.FRESH_PAGE_FONTS = NEW_PAGE_FONTS
    coverage.FRESH_LINES[lang] = NEW_LINES[lang]
    coverage.FRESH_PAGES[lang] = NEW_PAGES[lang]
    return {**meta,'new_context_lines':len(groups[1]),'training_lines':meta['training_lines']+len(groups[1]),'fonts':hashes}


if __name__ == '__main__':
    coverage.configure = configure
    coverage.main()

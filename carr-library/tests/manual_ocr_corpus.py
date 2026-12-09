"""Independent, generated rotation fixtures; never a representative OCR corpus."""
from contextlib import ExitStack
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SHORT_TEXT = {'eng': 'Orchard railway ledger', 'ukr': 'Тиха річка надвечір'}
LONG_TEXT = ('A careful reader compares recognized words with the preserved original page.\n'
             'Every explicit reading choice remains linked to its unchanged local source.\n'
             'Generated documents exercise coordinate handling and independent review.')


def font(size=72):
    for name in ('DejaVuSans.ttf', 'arial.ttf',
                 str(Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/arial.ttf')):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    raise AssertionError('The selected native OCR gate requires a Unicode font.')


def raster(kind='eng', source_clockwise=0):
    size = (1600, 650) if kind in ('long', 'mixed') else (1500, 400)
    image = Image.new('RGB', size, 'white')
    draw = ImageDraw.Draw(image)
    if kind in SHORT_TEXT:
        draw.text((55, 130), SHORT_TEXT[kind], font=font(), fill='black')
    elif kind == 'long':
        draw.multiline_text((55, 55), LONG_TEXT, font=font(36), fill='black', spacing=30)
    elif kind == 'symmetric':
        draw.text((150, 130), '808 101 808', font=font(), fill='black')
    elif kind == 'nontext':
        draw.rectangle((100, 100, 650, 280), outline='black', width=8)
        draw.ellipse((800, 100, 1200, 280), outline='black', width=8)
    elif kind == 'mixed':
        draw.text((70, 80), 'Northern orchard', font=font(), fill='black')
        with Image.new('RGB', (1600, 300), 'white') as lower:
            ImageDraw.Draw(lower).text((70, 80), 'Southern harbour', font=font(), fill='black')
            with lower.rotate(180, expand=True) as inverted:
                image.paste(inverted, (0, 350))
    elif kind != 'blank':
        raise ValueError('Unknown independent rotation fixture.')
    if source_clockwise:
        turned = image.rotate(-source_clockwise, expand=True)
        image.close()
        return turned
    return image


def source(path, *, kind='eng', source_clockwise=0, frames=1):
    with raster(kind, source_clockwise) as image:
        if path.suffix.casefold() == '.pdf':
            image.save(path, 'PDF', resolution=150.0)
        elif frames > 1:
            with ExitStack() as copies:
                image.save(path, 'TIFF', save_all=True,
                    append_images=[copies.enter_context(image.copy()) for _ in range(frames - 1)],
                    dpi=(150, 150))
        else:
            image.save(path, 'PNG', dpi=(150, 150))
    return path.read_bytes()


def evidence(path, **values):
    path.write_text(json.dumps(values, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def normalized(text):
    return ' '.join(text.split())

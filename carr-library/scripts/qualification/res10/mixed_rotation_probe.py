"""Synthetic mixed-language rotated scan qualification; no publication or UI claim."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version
from rapidfuzz.distance.Levenshtein import distance
from carr_library.extract import ocr_orientation_bridge as bridge
from carr_library.extract.pinned_tessdata import POLICY, stage_pinned_models

TEXT = (
    'Ґрунтовні дослідження: їжак, єдність, щирість, об’єкт.',
    'A revised edition preserves its original source and evidence.',
    'Ľúbim čerstvé ovocie, žltý kvet a mäkký chlieb.',
    'Українські джерела містять імена, дати й різні видання.',
    'Every quotation refers to the correct page and revision.',
    'Dôsledná kontrola: kôň, vŕba, ľudia, päť a šťastie.',
    'Незалежні бібліотеки зберігають тексти й метадані.',
    'The archive includes letters, books, notes and reports.',
    'Príliš žltý kôň úpenlivo kričí; čitateľ skúma text.',
)
LANG = 'ukr+eng+slk'
ANGLES = (0, 90, 180, 270)


def digest(data):
    return sha256(data).hexdigest()


def cer(expected, actual):
    expected, actual = ' '.join(expected.split()), ' '.join(actual.split())
    return distance(expected, actual) / len(expected) if expected else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font', default='DejaVuSans.ttf')
    parser.add_argument('--out', required=True, type=Path)
    opts = parser.parse_args()
    exe = shutil.which('tesseract')
    if not exe:
        raise RuntimeError('Local Tesseract required')
    cases = []
    calls = []
    with tempfile.TemporaryDirectory(prefix='res10-скани-ľú-') as tmp:
        root = Path(tmp)
        deadline = time.monotonic() + 180
        def remaining():
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired(exe, 180)
            return left
        def run(args):
            result = subprocess.run(args, capture_output=True, timeout=remaining())
            calls.append({'kind': 'inventory' if '--list-langs' in args else
                'osd' if '-l' in args and args[args.index('-l')+1]=='osd' else 'lstm',
                'exit': result.returncode})
            result.check_returncode()
            return result
        report = run([exe, '--list-langs']).stdout.decode('utf-8')
        model_args, pins = stage_pinned_models(report, LANG, root/'verified мови', remaining)
        for layout, lines, font_size in [('dense', TEXT, 38), ('small_type', TEXT, 26), ('short', TEXT[:1], 38), ('blank', (), 38)]:
            with Image.new('RGB', (1600, 920), 'white') as source:
                font = ImageFont.truetype(opts.font, font_size)
                draw = ImageDraw.Draw(source)
                expected = '\n'.join(lines)
                if lines:
                    assert draw.multiline_textbbox((55, 55), expected, font=font, spacing=20)[2] < source.width
                    draw.multiline_text((55,55), expected, font=font, fill='black', spacing=20)
                for angle in ANGLES:
                    with source.rotate(angle, expand=True) as image:
                        case = root / f'{layout}-{angle}'; case.mkdir()
                        source_path = case/'оригінал-ľ.png'
                        image.save(source_path, dpi=(240,240))
                        original = digest(source_path.read_bytes())
                        rgb = digest(image.tobytes())
                        def recognize(raster, name):
                            inp, out = case/(name+'.png'), case/name
                            raster.save(inp, dpi=(240,240))
                            run([exe,str(inp),str(out),'-l',LANG,'--dpi','240','--psm','3',*model_args,
                                 '-c','tessedit_create_txt=1','-c','tessedit_create_tsv=1'])
                            return out.with_suffix('.txt').read_text(encoding='utf-8'), out.with_suffix('.tsv').read_text(encoding='utf-8')
                        baseline = recognize(image, 'baseline')
                        result = bridge.orientation_candidate(image, SimpleNamespace(model_policy=POLICY,
                            dpi=240,max_pixels=20_000_000,languages=LANG), exe, remaining, run, recognize)
                        status = result['status']
                        assert digest(source_path.read_bytes()) == original
                        assert digest(image.tobytes()) == rgb == result['source_rgb_sha256']
                        assert (case/'baseline.txt').read_text(encoding='utf-8') == baseline[0]
                        assert (case/'baseline.tsv').read_text(encoding='utf-8') == baseline[1]
                        if status == 'ocr_candidate':
                            assert result['coordinate_frame'] == 'orientation_candidate_pixels_top_left'
                            assert result['osd_model']['verification'] == 'staged_bytes_sha256'
                            assert result['raw_tsv']
                            assert result['raw_text'] == (case/'oriented.txt').read_text(encoding='utf-8')
                        else:
                            assert 'raw_text' not in result and not (case/'oriented.txt').exists()
                        cases.append(dict(layout=layout,angle=angle,status=status,confidence=result.get('confidence'),
                            correction=result.get('clockwise'),correct_pixels=result.get('transformed_rgb_sha256')==digest(source.tobytes()) if status=='ocr_candidate' else None,
                            baseline_cer=cer(expected,baseline[0]),candidate_cer=cer(expected,result['raw_text']) if status=='ocr_candidate' else None,
                            baseline_text=baseline[0],candidate_text=result.get('raw_text'),osd_raw=result.get('raw_osd'),
                            source_sha256=original,source_preserved=True,baseline_preserved=True))
    result = dict(engine=subprocess.check_output([exe,'--version'],text=True).splitlines()[0],pillow=pillow_version,
                  font=opts.font,languages=LANG,pins=pins,calls=calls,cases=cases)
    opts.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('cases',len(cases),'calls',len(calls),'status counts', {s:sum(c['status']==s for c in cases) for s in sorted({c['status'] for c in cases})})
    for c in cases:
        print(c['layout'],c['angle'],c['status'],c['confidence'],c['correction'],c['correct_pixels'],c['baseline_cer'],c['candidate_cer'])


if __name__ == '__main__':
    main()

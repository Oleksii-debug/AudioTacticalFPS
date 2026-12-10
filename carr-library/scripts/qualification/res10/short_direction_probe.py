"""Independent short-page orientation holdout; no automatic candidate promotion."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from PIL import Image, ImageDraw, ImageFont
from rapidfuzz.distance.Levenshtein import distance
from carr_library.extract.pinned_tessdata import stage_pinned_models
from carr_library.extract.orientation import parse_osd

LINES = [
    ('uk', 'Ґудзики, їжачок, єдність, щастя та об’єктивні дані.'),
    ('en', 'Independent sources remain bound to the exact edition.'),
    ('sk', 'Žltý kôň, mäkký chlieb, ľúbim čerstvé ovocie.'),
    ('mixed', 'Ґанок і їжак. A new edition. Ľúbim mäkký chlieb.'),
    ('very_short', 'Číslo 27. Рік 2026.'),
]
LANGS = 'ukr+eng+slk'
ANGLES = (0, 90, 180, 270)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True, type=Path)
    opts = ap.parse_args()
    exe = shutil.which('tesseract')
    if not exe:
        raise RuntimeError('Tesseract required')
    deadline = time.monotonic() + 180
    calls = []
    cases = []
    def remaining():
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('probe deadline')
        return left
    def run(args):
        start = time.monotonic()
        p = subprocess.run([exe, *args], capture_output=True, timeout=remaining())
        calls.append({'exit': p.returncode, 'seconds': round(time.monotonic() - start, 6),
                      'kind': 'osd' if '--psm' in args and args[args.index('--psm')+1]=='0' else 'ocr' if '--psm' in args else 'inventory'})
        return p
    def cer(text, observed):
        return distance(' '.join(text.split()), ' '.join(observed.split())) / len(' '.join(text.split()))
    with tempfile.TemporaryDirectory(prefix='res10-скани-ľ-') as name:
        root = Path(name)
        report = run(['--list-langs'])
        report.check_returncode()
        t = time.monotonic()
        args, pins = stage_pinned_models(report.stdout.decode(), LANGS, root / 'verified models', remaining)
        osd_args, osd_pins = stage_pinned_models(report.stdout.decode(), 'osd', root / 'verified osd', remaining, osd=True)
        stage_seconds = time.monotonic() - t
        for label, text in LINES:
            font = ImageFont.truetype('DejaVuSans.ttf', 34)
            with Image.new('RGB', (1250, 330), 'white') as upright:
                draw = ImageDraw.Draw(upright)
                assert draw.textbbox((35, 40), text, font=font)[2] < upright.width
                draw.text((35, 40), text, font=font, fill='black')
                for angle in ANGLES:
                    with upright.rotate(angle, expand=True) as image:
                        path = root / 'оригінал-ľ.png'
                        image.save(path, dpi=(240,240))
                        original = sha256(path.read_bytes()).hexdigest()
                        o = run([str(path), 'stdout', '-l', 'osd', '--psm', '0', '--dpi', '240', *osd_args])
                        evidence = parse_osd(o.stdout.decode()) if o.returncode == 0 else None
                        diagnostic = parse_osd(o.stdout.decode(), min_confidence=0) if o.returncode == 0 else None
                        baseline = run([str(path), 'stdout', '-l', LANGS, '--psm','3','--dpi','240', *args])
                        baseline.check_returncode()
                        base_text = baseline.stdout.decode('utf-8')
                        base_cer = cer(text, base_text)
                        # Candidate generation is explicitly diagnostic only. Never write into source.
                        candidate = None
                        if diagnostic and diagnostic.status == 'candidate' and diagnostic.clockwise:
                            with image.rotate(-diagnostic.clockwise, expand=True) as rotated:
                                alternate = root / 'candidate.png'
                                rotated.save(alternate, dpi=(240,240))
                                result = run([str(alternate), 'stdout', '-l', LANGS, '--psm','3','--dpi','240', *args])
                                result.check_returncode()
                                observed = result.stdout.decode('utf-8')
                                candidate = {'correction': diagnostic.clockwise, 'correct_rotation': diagnostic.clockwise == angle,
                                             'text': observed, 'cer': cer(text, observed)}
                        assert sha256(path.read_bytes()).hexdigest() == original
                        cases.append({'label':label,'angle':angle,'expected':text,'source_sha256':original,
                                      'osd_status':evidence.status if evidence else 'process_failed',
                                      'confidence':diagnostic.confidence if diagnostic else None,
                                      'suggested_clockwise':diagnostic.clockwise if diagnostic else None,
                                      'suggestion_correct':diagnostic.clockwise == angle if diagnostic and diagnostic.status == 'candidate' else None,
                                      'baseline_text':base_text,'baseline_cer':base_cer,'candidate':candidate})
    version = subprocess.check_output([exe,'--version'],text=True).splitlines()[0]
    result = {'engine':version,'pins':pins,'osd_pins':osd_pins,'stage_seconds':stage_seconds,'calls':calls,'cases':cases}
    opts.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('cases',len(cases),'calls',len(calls),'stage seconds',round(stage_seconds,3))
    for c in cases:
        print(c['label'],c['angle'],c['osd_status'],c['confidence'],c['suggested_clockwise'],c['suggestion_correct'],round(c['baseline_cer'],4),None if c['candidate'] is None else round(c['candidate']['cer'],4))


if __name__ == '__main__':
    main()

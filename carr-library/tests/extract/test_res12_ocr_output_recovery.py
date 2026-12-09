"""Actual Tesseract recognition at the multi-output staged publication boundary."""
import errno
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw, ImageFont
from carr_library.extract import ocr_process
from carr_library.extract.ocr_runtime import OcrRuntime, OcrRuntimeError


@pytest.fixture(params=[('eng', 'Railway source evidence'), ('ukr', 'Український текст')], ids=['eng', 'ukr'])
def real_ocr(request):
    language, expected = request.param
    executable = shutil.which('tesseract')
    if executable is None:
        pytest.skip('Requires an actual local Tesseract executable.')
    report = subprocess.run([executable, '--list-langs'], check=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8', timeout=20).stdout
    match = re.search(r'^List of available languages in "([^"\r\n]+)"', report, re.MULTILINE)
    assert match, report
    directory = Path(match.group(1)).absolute()
    model = directory / (language + '.traineddata')
    if not model.is_file():
        pytest.skip('Requires the selected local recognition model: ' + language)
    font_paths = [Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'arial.ttf']
    font = next((p for p in font_paths if p.is_file()), None)
    if font is None:
        pytest.skip('Requires a local Unicode font for the synthetic source.')
    return OcrRuntime(str(Path(executable).absolute()), tessdata=directory), model, language, expected, font


@pytest.mark.parametrize('fault', ['normal', 'final-stop', 'final-timeout', 'competing-second',
                                  'replaced-then-enospc', 'replaced-then-stop', 'replaced-before-admit'])
def test_real_ocr_output_recovery(tmp_path, monkeypatch, real_ocr, fault):
    runtime, model, language, expected, font = real_ocr
    source = tmp_path / 'Скан джерела.png'
    destination = tmp_path / 'Результат'
    picture = Image.new('RGB', (1600, 320), 'white')
    ImageDraw.Draw(picture).text((40, 80), expected, fill='black',
                                font=ImageFont.truetype(str(font), 64))
    picture.save(source, dpi=(300, 300))
    source_hash = sha256(source.read_bytes()).digest()
    model_hash = sha256(model.read_bytes()).digest()
    other = tmp_path / 'unrelated.txt'
    other.write_bytes(b'other writer')
    products = [Path(str(destination) + suffix) for suffix in ('.txt', '.tsv')]
    seen, encoder_calls = [], []
    foreign = b'foreign destination must survive'
    stage_dirs = []
    replaced = None
    stop = (TimeoutError if fault == 'final-timeout' else InterruptedError)('late OCR control signal')
    # Exercise the Windows argument-staging branch on either host without
    # changing the actual OS or substituting the recognition process.
    monkeypatch.setattr(ocr_process, 'sys', SimpleNamespace(platform='win32'))
    original_copy, original_execute = ocr_process._copy, ocr_process._execute
    def execute(command, cwd, remaining):
        result = original_execute(command, cwd, remaining)
        encoder_calls.append(result.returncode)
        return result
    def copy(origin, target, *args, **kwargs):
        nonlocal replaced
        if target not in products:
            if target.name == 'input.png':
                stage_dirs.append(target.parent)
            return original_copy(origin, target, *args, **kwargs)
        if fault == 'competing-second' and len(seen) == 1:
            target.write_bytes(foreign)
            replaced = target
        if fault == 'replaced-then-enospc' and len(seen) == 1:
            raise OSError(errno.ENOSPC, 'controlled OCR output publication failure')
        result = original_copy(origin, target, *args, **kwargs)
        seen.append(target)
        if fault in ('replaced-then-enospc', 'replaced-then-stop', 'replaced-before-admit') and len(seen) == 1:
            # Keep the original inode alive until the replacement exists.
            substitute = tmp_path / 'foreign-stage'
            substitute.write_bytes(foreign)
            os.replace(substitute, target)
            replaced = target
        return result
    def remaining():
        if fault in ('final-stop', 'final-timeout', 'replaced-then-stop') and len(seen) == 2:
            raise stop
        return 20
    def invoke(remaining):
        return ocr_process.run_ocr(runtime, [runtime.executable, str(source), str(destination),
            '-l', language, '--psm', '6', '-c', 'tessedit_create_txt=1',
            '-c', 'tessedit_create_tsv=1'], remaining=remaining)
    with monkeypatch.context() as patch:
        patch.setattr(ocr_process, '_copy', copy)
        patch.setattr(ocr_process, '_execute', execute)
        if fault == 'normal':
            assert invoke(remaining).returncode == 0
        else:
            expected_error = (FileExistsError if fault == 'competing-second' else
                              OSError if fault == 'replaced-then-enospc' else
                              OcrRuntimeError if fault == 'replaced-before-admit' else type(stop))
            with pytest.raises(expected_error) as caught:
                invoke(remaining)
            if fault == 'replaced-then-enospc':
                assert caught.value.errno == errno.ENOSPC
            if fault in ('final-stop', 'final-timeout', 'replaced-then-stop'):
                assert caught.value is stop
            for product in products:
                if product == replaced:
                    assert product.read_bytes() == foreign
                else:
                    assert not product.exists()
            assert all(not directory.exists() for directory in stage_dirs)
            # A user must explicitly clear the competing name before retry.
            if replaced is not None:
                replaced.unlink()
            assert encoder_calls == [0]
    if fault != 'normal':
        assert invoke(lambda: 20).returncode == 0
    assert encoder_calls == [0]  # One real inference in the injected attempt.
    assert stage_dirs and all(not directory.exists() for directory in stage_dirs)
    assert products[0].read_text(encoding='utf-8').strip() == expected
    assert products[1].read_text(encoding='utf-8').startswith('level\tpage_num\t')
    assert source_hash == sha256(source.read_bytes()).digest()
    assert model_hash == sha256(model.read_bytes()).digest()
    assert other.read_bytes() == b'other writer'

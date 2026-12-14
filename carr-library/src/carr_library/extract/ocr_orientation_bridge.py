"""Optional PR32 OSD integration; baseline evidence remains authoritative as a candidate."""
from contextlib import contextmanager
from dataclasses import asdict, replace
from hashlib import sha256
import csv
from pathlib import Path
import importlib.metadata as metadata
import re
import shutil
import subprocess
import tempfile

from .orientation import candidate_image, detect_orientation, parse_osd
from .pinned_tessdata import POLICY, stage_pinned_models


def _model_observations(exe, languages, remaining, run):
    """Record observed local traineddata hashes, not a model attestation."""
    observed = {}
    try:
        report = run([exe, '--list-langs']).stdout.decode('utf-8', 'replace')
        match = re.search(r'List of available languages in "([^"\r\n]+)"', report)
        if not match:
            return observed
        for lang in sorted(set(languages.split('+')) | {'osd'}):
            remaining()
            path = Path(match[1]) / (lang + '.traineddata')
            if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
                continue
            digest = sha256()
            with path.open('rb') as stream:
                total = 0
                while chunk := stream.read(1024 * 1024):
                    remaining()
                    total += len(chunk)
                    if total > 64 * 1024 * 1024:
                        raise ValueError('traineddata observation limit')
                    digest.update(chunk)
            observed[lang] = digest.hexdigest()
    except InterruptedError:
        raise
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return observed


@contextmanager
def _owned_raster(image):
    """Release the derived image without replacing a primary failure."""
    try:
        yield image
    except BaseException as error:
        try:
            image.close()
        except BaseException:
            error.add_note('Additional orientation raster cleanup failure.')
        raise
    else:
        image.close()


def orientation_candidate(image, config, exe, remaining, run, recognize, *, native_cli=False,
                          source_coordinate_frame='source_render_pixels_top_left'):
    """Never overwrite baseline OCR/boxes; use only remaining subprocess budget."""
    result = dict(status='not_run', algorithm='pr32-osd-v1-dpi', dpi=config.dpi,
                  min_confidence=15.0, source_size=image.size,
                  source_rgb_sha256=sha256(image.tobytes()).hexdigest(),
                  coordinate_frame='orientation_candidate_pixels_top_left',
                  traineddata_sha256_observed={})
    if source_coordinate_frame != 'source_render_pixels_top_left':
        result['source_coordinate_frame'] = source_coordinate_frame
    pinned = config.model_policy == POLICY
    try:
        if pinned or native_cli:
            result['algorithm'] = 'pinned-native-osd-v1' if pinned else 'portable-native-osd-v1'
            if not 0 < image.width * image.height <= config.max_pixels:
                result['status'] = 'render_limit'
                return result
            with tempfile.TemporaryDirectory() as tmp:
                args = ['--oem', '0']
                if pinned:
                    try:
                        report = run([exe, '--list-langs']).stdout.decode('utf-8')
                        args, model = stage_pinned_models(report, 'osd', Path(tmp) / 'verified osd', remaining, osd=True)
                    except InterruptedError:
                        raise
                    except (OSError, ValueError, subprocess.SubprocessError):
                        result['status'] = 'pinned_osd_unavailable_or_invalid'
                        return result
                    result['osd_model'] = model
                inp = Path(tmp) / 'orientation.png'
                image.save(inp, dpi=(config.dpi, config.dpi))
                raw_osd = run([exe, str(inp), 'stdout', '-l', 'osd', '--psm', '0',
                               '--dpi', str(config.dpi), *args]).stdout.decode('utf-8')
                evidence = replace(parse_osd(raw_osd), engine='Tesseract OSD via native CLI')
        else:
            import pytesseract
            result['wrapper_version'] = metadata.version('pytesseract')
            wrapper_exe = shutil.which(pytesseract.pytesseract.tesseract_cmd)
            if not wrapper_exe or Path(wrapper_exe).resolve() != Path(exe).resolve():
                result['status'] = 'engine_mismatch_or_missing'
                return result
            evidence = detect_orientation(image, timeout=min(15, remaining()),
                                          max_pixels=config.max_pixels, dpi=config.dpi)
        result.update(asdict(evidence))
        if evidence.status != 'candidate':
            return result
        if not evidence.clockwise:
            result['status'] = 'no_rotation_candidate'
            return result
        # Own only the derived raster; release its pixel buffer before model
        # observations and on every recognition/layout failure or cancellation.
        with _owned_raster(candidate_image(image, evidence)) as rotated:
            result.update(transformed_size=rotated.size,
                          transformed_rgb_sha256=sha256(rotated.tobytes()).hexdigest())
            raw, tsv = recognize(rotated, 'oriented')
            # Preserve native evidence, but only label a nonempty, matching TXT/TSV
            # pair as an orientation OCR candidate. Reuse the baseline geometry gate.
            from .page_ocr import _matching_ocr_blocks
            result.update(raw_text=raw, raw_tsv=tsv)
            try:
                blocks = _matching_ocr_blocks(tsv, rotated.size, raw)
            except (csv.Error, ValueError, OverflowError):
                result['status'] = 'orientation_candidate_layout_invalid'
            else:
                result['status'] = 'ocr_candidate' if blocks else 'orientation_candidate_empty'
        # Optional observational provenance must not discard successful OCR.
        if not pinned:
            result['traineddata_sha256_observed'] = _model_observations(exe, config.languages, remaining, run)
    except InterruptedError:
        raise
    except ImportError:
        result['status'] = 'wrapper_missing'
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, UnicodeError) as exc:
        result['status'] = 'orientation_failed_or_timed_out'
        # Classify failure without retaining exception text, paths or input text.
        result['failure_type'] = type(exc).__name__
    return result

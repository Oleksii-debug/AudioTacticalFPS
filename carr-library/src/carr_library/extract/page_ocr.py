"""Page-preserving adapter over pypdf, PDFium and Tesseract; trusted inputs only."""
from dataclasses import asdict, dataclass
from contextlib import ExitStack, closing
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import csv
import importlib.metadata as metadata
import math
import re
import subprocess
import tempfile
import time

from .pinned_tessdata import MODELS, POLICY, stage_pinned_models
from .ocr_runtime import (OcrRuntimeError, bind_model_pack, discover_ocr_runtime,
                          parse_engine_version)
from .ocr_languages import model_ids, split_languages
from .ocr_process import run_ocr


_MAX_OCR_OUTPUT_BYTES = 16 * 1024 * 1024
_TSV_FIELDS = ('level', 'page_num', 'block_num', 'par_num', 'line_num',
               'word_num', 'left', 'top', 'width', 'height', 'conf', 'text')


class _OcrOutputLimit(ValueError):
    pass


def _read_ocr_output(path, maximum=_MAX_OCR_OUTPUT_BYTES):
    # Match the ingestion checkpoint ceiling before reading an unbounded file.
    # The journal still checks the size of the complete serialized checkpoint.
    if type(maximum) is not int or not 1 <= maximum <= _MAX_OCR_OUTPUT_BYTES:
        raise ValueError('Invalid OCR output budget.')
    with path.open('rb') as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise _OcrOutputLimit('OCR output exceeds checkpoint limit')
    return data.decode('utf-8')


def _ocr_blocks(tsv, render_size):
    """Decode Tesseract's unquoted TSV without changing recognized punctuation."""
    rows = csv.DictReader(StringIO(tsv, newline=''), delimiter='\t',
                          quoting=csv.QUOTE_NONE)
    if tuple(rows.fieldnames or ()) != _TSV_FIELDS:
        raise ValueError('unexpected OCR layout header')
    width, height = render_size
    blocks = []
    # TSV row order is authoritative across lines, including interleaved
    # columns/paragraphs. Only ordinal order within one logical line is fixed.
    last_ordinal_by_line = {}
    for row in rows:
        if None in row or any(value is None for value in row.values()):
            raise ValueError('incomplete OCR layout row')
        level = int(row['level'])
        if not 1 <= level <= 5 or int(row['page_num']) != 1:
            raise ValueError('invalid OCR layout page')
        if level != 5:
            if row['text']:
                raise ValueError('unexpected text in OCR layout structural row')
            continue
        confidence = float(row['conf'])
        left, top, box_width, box_height = (int(row[k]) for k in ('left', 'top', 'width', 'height'))
        line = tuple(int(row[k]) for k in ('block_num', 'par_num', 'line_num'))
        ordinal = int(row['word_num'])
        if (ordinal <= last_ordinal_by_line.get(line, 0) or not row['text'].strip()
                or not math.isfinite(confidence) or not -1 <= confidence <= 100
                or not (0 <= left < width and 0 <= top < height)
                or not (0 < box_width <= width - left and 0 < box_height <= height - top)
                or any(part < 1 for part in line) or ordinal < 1
                or '\x00' in row['text']):
            raise ValueError('invalid OCR layout word')
        last_ordinal_by_line[line] = ordinal
        blocks.append(dict(text=row['text'], confidence=confidence,
                           bbox=(left, top, box_width, box_height), line=line))
    return blocks


def _matching_ocr_blocks(tsv, render_size, raw):
    """Admit word coordinates only if recognized text agrees across both outputs."""
    blocks = _ocr_blocks(tsv, render_size)
    raw_text = raw.split()
    layout_text = [part for block in blocks for part in block['text'].split()]
    if raw_text != layout_text:
        raise ValueError('OCR layout and raw text disagree')
    return blocks


@dataclass(frozen=True)
class Config:
    languages: str = 'eng'
    dpi: int = 300
    timeout: int = 30
    max_pixels: int = 20_000_000
    orientation: bool = False
    model_policy: str = 'default'
    model_pack_path: str | None = None
    model_pack_sha256: str | None = None
    model_profile: str = 'installed'
    automatic_languages: bool = False
    rotation_clockwise: int = 0

    def __post_init__(self):
        from .language_manager import validate_pack_selection
        validate_pack_selection(self.model_pack_path, self.model_pack_sha256)
        if self.model_pack_path is not None and self.model_policy != 'default':
            raise ValueError('A verified offline pack already fixes the model profile; choose the installed-model profile.')
        if self.model_profile not in ('installed', 'fast', 'best'):
            raise ValueError('unsupported OCR model profile')
        if self.model_pack_path is not None and self.model_profile != 'installed':
            raise ValueError('Choose one verified external pack or managed OCR profile; they cannot be combined.')
        if self.model_policy == POLICY and self.model_profile == 'best':
            raise ValueError('the pinned Fast policy cannot use the Best model profile')
        if type(self.orientation) is not bool:
            raise ValueError('orientation must be boolean')
        if type(self.automatic_languages) is not bool:
            raise ValueError('automatic language selection must be boolean')
        if type(self.rotation_clockwise) is not int or self.rotation_clockwise not in (0, 90, 180, 270):
            raise ValueError('Choose an OCR rotation of 0, 90, 180 or 270 clockwise degrees.')
        selected = model_ids(self.languages)
        if self.automatic_languages and len(selected) > 8:
            raise ValueError('Automatic OCR supports at most eight reviewed bootstrap models.')
        if self.model_policy not in ('default', POLICY):
            raise ValueError('unknown OCR model policy')
        if self.model_policy == POLICY:
            if len(set(selected)) != len(selected) or any(lang not in MODELS for lang in selected):
                raise ValueError('unsupported pinned OCR language')
        split_languages(self.languages)
        if (any(type(value) is not int for value in (self.dpi, self.timeout, self.max_pixels))
                or not 72 <= self.dpi <= 400 or not 1 <= self.timeout <= 120
                or not 1 <= self.max_pixels <= 20_000_000):
            raise ValueError('invalid resource limit')


def config_dict(config):
    """Serialize the language selection while preserving old manual requests."""
    if not isinstance(config, Config):
        raise TypeError('Choose a validated OCR configuration.')
    value = asdict(config)
    if not config.automatic_languages:
        value.pop('automatic_languages')
    if not config.rotation_clockwise:
        value.pop('rotation_clockwise')
    return value


def _manual_ocr_raster(image, clockwise, remaining):
    """Apply one explicit right-angle choice to a disposable, bounded raster.

    This is user intent, not OSD evidence. Keep the original frame and digest
    alongside the derived frame; no PDF bytes or existing checkpoint changes.
    """
    if type(clockwise) is not int or clockwise not in (0, 90, 180, 270):
        raise ValueError('Choose an OCR rotation of 0, 90, 180 or 270 clockwise degrees.')
    if clockwise == 0:
        return image, None
    from PIL import Image

    def fingerprint(raster):
        # The caller already enforces max_pixels. Hash bounded row strips/raw
        # byte chunks and observe the job budget between them.
        digest = sha256()
        width, height = raster.size
        pixels = 1024 * 1024 // 3
        if width <= pixels:
            rows = max(1, pixels // width)
            for top in range(0, height, rows):
                remaining()
                with closing(raster.crop((0, top, width, min(height, top + rows)))) as part:
                    digest.update(part.tobytes())
        else:
            for top in range(height):
                for left in range(0, width, pixels):
                    remaining()
                    with closing(raster.crop((left, top, min(width, left + pixels), top + 1))) as part:
                        digest.update(part.tobytes())
        remaining()
        return digest.hexdigest()

    remaining()
    original_digest = fingerprint(image)
    transform = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                 270: Image.Transpose.ROTATE_90}[clockwise]
    rotated = image.transpose(transform)
    try:
        remaining()
        evidence = dict(authority='explicit_user_selection', clockwise_degrees=clockwise,
                        source_size=image.size, source_rgb_sha256=original_digest,
                        transformed_size=rotated.size,
                        transformed_rgb_sha256=fingerprint(rotated),
                        coordinate_frame='manual_rotation_pixels_top_left')
        remaining()
        return rotated, evidence
    except BaseException:
        rotated.close()
        raise


def extract_page(asset, physical_index, config=Config()):
    """Keep the original bounded byte API and its exact extraction semantics."""
    if type(physical_index) is not int or physical_index < 1:
        raise ValueError('invalid physical index')
    deadline = time.monotonic() + config.timeout
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    with Path(asset).open('rb') as f:
        data = f.read(64 * 1024 * 1024 + 1)
    if len(data) > 64 * 1024 * 1024:
        raise ValueError('source too large')
    reader = PdfReader(BytesIO(data))
    # Reject known unsupported inputs before opening a second native parser.
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 1000:
        raise ValueError('encrypted or oversized PDF')
    if physical_index > len(reader.pages):
        raise ValueError('invalid physical index')
    with pdfium.PdfDocument(data) as doc:
        return _extract_page_document(reader, doc, physical_index, config, sha256(data).hexdigest(), deadline=deadline)


def _extract_page_document(reader, doc, physical_index, config, asset_digest, *, deadline=None):
    """One current PDF/OCR implementation, reused by a held file-backed source."""
    deadline = time.monotonic() + config.timeout if deadline is None else deadline
    import pypdfium2 as pdfium
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 1000:
        raise ValueError('encrypted or oversized PDF')
    if type(physical_index) is not int or not 1 <= physical_index <= len(reader.pages):
        raise ValueError('invalid physical index')
    source = reader.pages[physical_index - 1]
    native = source.extract_text() or ''
    result = dict(physical_index=physical_index, printed_label=None,
                  printed_label_verified=False, raw_text=native, blocks=[], warnings=[],
                  provenance=dict(asset_sha256=asset_digest, native_text=native,
                                  native_engine='pypdf', native_version=metadata.version('pypdf'),
                                  rotation=source.rotation, config=config_dict(config)))
    provenance = result['provenance']
    if len(doc) != len(reader.pages):
        raise ValueError('parser page count disagreement')
    with closing(doc[physical_index - 1]) as page:
        has_images = any(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]))
        visible = [c for c in native if not c.isspace()]
        suspect = bool(visible) and (any(c == '\ufffd' or ord(c) < 32 for c in visible)
                                     or sum(c.isalnum() for c in visible) / len(visible) < .4)
        if native.strip() and not suspect and not has_images:
            # Native extraction can include text never painted on this page.
            # Reuse PDFium visibility and bounds APIs, retaining raw evidence.
            reason = _native_visibility_warning(page, pdfium, config.max_pixels)
            if reason:
                provenance['method'] = 'native_visibility_review'
                result['status'] = 'review_required'
                result['warnings'].append(reason)
                return result
            provenance['method'] = 'native'
            result['status'] = 'candidate'
            return result
        result['warnings'].append('ocr_required')
        if has_images and native.strip():
            result['warnings'].append('mixed_native_and_image')
        provenance['renderer'] = 'pypdfium2 ' + metadata.version('pypdfium2')
        width, height = page.get_size()
        scale = config.dpi / 72
        if not all(math.isfinite(v) and v > 0 for v in (width, height)) or math.ceil(width * scale) * math.ceil(height * scale) > config.max_pixels:
            result['status'] = 'review_required'
            result['warnings'].append('render_limit')
            return result
        with (closing(page.render(scale=scale)) as bitmap,
              ExitStack() as original_scope, ExitStack() as rotated_scope):
            # Close the owned PIL copy even when an exception traceback retains it.
            with closing(bitmap.to_pil()) as view:
                image = original_scope.enter_context(closing(view.convert('RGB')))
            provenance['render_size'] = image.size
            # Near-white marks can still contain source text. Only an
            # entirely white raster is eligible for automatic blank status.
            if all(lo == 255 for lo, hi in image.getextrema()) and not native.strip():
                result['status'] = 'blank'
                provenance['method'] = 'render_blank'
                return result
            try:
                def remaining():
                    seconds = deadline - time.monotonic()
                    if seconds <= 0:
                        raise subprocess.TimeoutExpired('tesseract', config.timeout)
                    return seconds

                if config.rotation_clockwise:
                    image, rotation = _manual_ocr_raster(image, config.rotation_clockwise, remaining)
                    rotated_scope.enter_context(closing(image))
                    # Release the original before recognition, without losing
                    # ownership of the rotated image if later work fails.
                    original_scope.close()
                    provenance['manual_rotation'] = rotation
                    provenance['render_size'] = image.size

                profile_options = ({'model_profile': config.model_profile}
                                   if config.model_profile != 'installed' else {})
                runtime = discover_ocr_runtime('eng' if config.model_pack_path else config.languages,
                                               orientation=False if config.model_pack_path else config.orientation,
                                               remaining=remaining, **profile_options)
                runtime = bind_model_pack(runtime, config.model_pack_path, config.model_pack_sha256,
                                          languages=config.languages, orientation=config.orientation,
                                          remaining=remaining)
                if runtime is None:
                    result['status'] = 'review_required'
                    result['warnings'].append('ocr_engine_missing')
                    return result
                exe = runtime.executable
                if runtime.portable or config.model_pack_path or getattr(runtime, 'managed', False):
                    provenance['ocr_runtime'] = runtime.fingerprint()

                with tempfile.TemporaryDirectory() as tmp:
                    def run(args, *, budget=remaining):
                        return run_ocr(runtime, args, remaining=budget)

                    model_args = []
                    if config.model_policy == POLICY:
                        try:
                            report = run([exe, '--list-langs']).stdout.decode('utf-8')
                            model_args, model_provenance = stage_pinned_models(
                                report, config.languages, Path(tmp) / 'verified-models', remaining)
                        except InterruptedError:
                            raise
                        except (ValueError, OSError, subprocess.SubprocessError):
                            result['status'] = 'review_required'
                            result['warnings'].append('pinned_ocr_model_unavailable_or_invalid')
                            return result
                        provenance['ocr_model'] = model_provenance

                    def recognize(raster, name, *, languages=None, psm=3,
                                  maximum=_MAX_OCR_OUTPUT_BYTES, budget=remaining):
                        languages = config.languages if languages is None else languages
                        if not set(model_ids(languages)) <= set(model_ids(config.languages)) or psm not in (3, 6):
                            raise ValueError('A regional OCR pass must use the reviewed model pool.')
                        budget()
                        inp, out = Path(tmp) / (name + '.png'), Path(tmp) / name
                        raster.save(inp, dpi=(config.dpi, config.dpi))
                        run([exe, str(inp), str(out), '-l', languages,
                             '--dpi', str(config.dpi), '--psm', str(psm), *model_args,
                             '-c', 'tessedit_create_txt=1', '-c', 'tessedit_create_tsv=1'], budget=budget)
                        values = (_read_ocr_output(out.with_suffix('.txt'), maximum),
                                  _read_ocr_output(out.with_suffix('.tsv'), maximum))
                        budget()
                        return values

                    provenance['ocr_engine'] = parse_engine_version(
                        run([exe, '--version']).stdout.decode('utf-8'))
                    raw, tsv = recognize(image, 'baseline')
                    coordinate_frame = ('manual_rotation_pixels_top_left'
                        if config.rotation_clockwise else 'source_render_pixels_top_left')
                    if config.automatic_languages:
                        from .ocr_regions import language_candidates
                        observations, candidate = language_candidates(
                            image, raw, tsv, config, remaining, recognize, coordinate_frame=coordinate_frame)
                        provenance['language_detection'] = observations
                        result['warnings'].append('automatic_language_candidates_require_review')
                        if candidate is not None:
                            raw, tsv = candidate
                        else:
                            result['warnings'].append('automatic_language_baseline_retained:' + observations['status'])
                    provenance['ocr_coordinate_frame'] = coordinate_frame
                    if config.orientation:
                        from .ocr_orientation_bridge import orientation_candidate
                        provenance['orientation'] = orientation_candidate(
                            image, config, exe, remaining, run, recognize,
                            native_cli=runtime.portable or bool(config.model_pack_path) or getattr(runtime, 'managed', False),
                            source_coordinate_frame=coordinate_frame)
                    runtime.assert_unchanged(remaining)
            except _OcrOutputLimit:
                result['status'] = 'review_required'
                result['warnings'].append('ocr_output_limit')
                return result
            except OcrRuntimeError:
                result['status'] = 'review_required'
                result['warnings'].append('portable_ocr_runtime_unavailable_or_invalid')
                return result
            except InterruptedError:
                raise
            except (OSError, subprocess.SubprocessError, UnicodeError):
                result['status'] = 'review_required'
                result['warnings'].append('ocr_failed_or_timed_out')
                return result
    provenance.update(method='ocr_candidate', ocr_text=raw, ocr_tsv=tsv, psm=3)
    try:
        result['blocks'] = _matching_ocr_blocks(tsv, provenance['render_size'], raw)
    except (csv.Error, ValueError, OverflowError):
        # Preserve both raw outputs for review, but never expose a partial or
        # malformed layout as usable word-coordinate evidence.
        result['warnings'].append('ocr_layout_invalid')
    # Mixed pages retain both candidates; no automatic concatenation or publication.
    if not native.strip() or suspect:
        result['raw_text'] = raw
    result['status'] = 'review_required'
    result['warnings'].append('ocr_not_verified' if raw.strip() else 'ocr_empty_nonblank')
    return result


def _native_visibility_warning(page, pdfium, max_pixels):
    """Conservative contradiction checks, not a full rendered-glyph verifier."""
    raw = pdfium.raw
    try:
        left, bottom, right, top = page.get_bbox()
        objects = []
        text_bounds = []
        # PDFium enumerates top-level page objects in painting order. Treat
        # overlapping later non-text objects as review signals, not proof of
        # occlusion: an outline or transparent fill can also overlap text.
        for index, obj in enumerate(page.get_objects(max_depth=1)):
            if index >= 256:
                return 'native_visibility_work_limit'
            if obj.type == raw.FPDF_PAGEOBJ_FORM:
                return 'native_form_coordinates_unverified'
            if obj.type != raw.FPDF_PAGEOBJ_TEXT:
                if text_bounds:
                    a, b, c, d = obj.get_bounds()
                    if not all(math.isfinite(v) for v in (a, b, c, d)):
                        return 'native_bounds_unverified'
                    if any(a < x1 and c > x0 and b < y1 and d > y0
                           for x0, y0, x1, y1 in text_bounds):
                        return 'native_later_object_overlap'
                continue
            if len(objects) >= 128:
                return 'native_visibility_work_limit'
            objects.append(obj)
            mode = raw.FPDFTextObj_GetTextRenderMode(obj.raw)
            if mode not in (raw.FPDF_TEXTRENDERMODE_FILL, raw.FPDF_TEXTRENDERMODE_STROKE,
                            raw.FPDF_TEXTRENDERMODE_FILL_STROKE,
                            raw.FPDF_TEXTRENDERMODE_FILL_CLIP, raw.FPDF_TEXTRENDERMODE_STROKE_CLIP,
                            raw.FPDF_TEXTRENDERMODE_FILL_STROKE_CLIP):
                return 'native_text_nonpainting_or_unknown'
            # An internal clipping path can hide only part of a text object
            # while leaving its bounds inside the page and its prefix visible.
            clip = raw.FPDFPageObj_GetClipPath(obj.raw)
            if clip and raw.FPDFClipPath_CountPaths(clip) != -1:
                return 'native_clip_path_unverified'
            # Form object transforms need separate coordinate verification.
            if obj.level:
                return 'native_form_coordinates_unverified'
            x0, y0, x1, y1 = obj.get_bounds()
            if not all(math.isfinite(v) for v in (x0, y0, x1, y1, left, bottom, right, top)):
                return 'native_bounds_unverified'
            if x1 <= left or x0 >= right or y1 <= bottom or y0 >= top:
                return 'native_text_outside_page'
            if x0 < left or y0 < bottom or x1 > right or y1 > top:
                return 'native_text_partially_outside_page'
            text_bounds.append((x0, y0, x1, y1))
        if not objects:
            return 'native_text_objects_missing'
        width, height = page.get_size()
        if not all(math.isfinite(v) and v > 0 for v in (width, height)) or math.ceil(width) * math.ceil(height) > max_pixels:
            return 'native_visibility_render_limit'
        # Bound aggregate raster work, not just the size of an individual render.
        if math.ceil(width) * math.ceil(height) * (1 + len(objects)) > 64_000_000:
            return 'native_visibility_work_limit'
        with (closing(page.render(scale=1)) as bitmap,
              closing(bitmap.to_pil()) as view,
              closing(view.convert('RGB')) as image):
            if all(lo == 255 for lo, hi in image.getextrema()):
                return 'native_text_on_blank_render'
            baseline = sha256(image.tobytes()).digest()
        # Use PDFium's existing object activation API in this disposable document.
        # A fully occluded or white-on-white object may pass mode/bounds checks.
        # No pixel change is a contradiction signal, not proof of glyph accuracy.
        for obj in objects:
            if not raw.FPDFPageObj_SetIsActive(obj.raw, False):
                return 'native_visibility_check_failed'
            try:
                with (closing(page.render(scale=1)) as bitmap,
                      closing(bitmap.to_pil()) as view,
                      closing(view.convert('RGB')) as image):
                    without = sha256(image.tobytes()).digest()
            finally:
                if not raw.FPDFPageObj_SetIsActive(obj.raw, True):
                    raise RuntimeError('PDFium object restoration failed')
            if without == baseline:
                return 'native_text_object_not_painted'
    except (pdfium.PdfiumError, ValueError, OSError, RuntimeError, AttributeError):
        return 'native_visibility_check_failed'
    return None

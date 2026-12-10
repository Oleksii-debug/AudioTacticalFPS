"""Installed-model choices for the application's reviewed scanned-page import."""
from pathlib import Path

from ..extract.page_ocr import Config
from ..extract.ocr_languages import model_label, split_languages
from ..extract.pinned_tessdata import POLICY


def config_summary(config, *, tr=None):
    if tr is None:
        tr = lambda message, **values: message.format(**values) if values else message
    profile = tr('pinned fast models' if config.model_policy == POLICY else 'installed model profile')
    if config.model_profile != 'installed':
        profile = tr('managed {profile} models', profile=config.model_profile.title())
        if config.model_policy == POLICY:
            profile += tr('; pinned Fast verification')
    if config.model_pack_path:
        profile = tr('verified offline pack; manifest SHA256 {digest}', digest=config.model_pack_sha256)
    labels = [model_label(code).partition(' [') for code in split_languages(config.languages)]
    names = ', '.join(tr(name) + separator + code for name, separator, code in labels)
    return (names + '; ' + profile + (tr('; orientation check on') if config.orientation else '')
            + (tr('; automatic language review within selected models') if config.automatic_languages else '')
            + (tr('; manual OCR rotation: {degrees} degrees clockwise', degrees=config.rotation_clockwise)
               if config.rotation_clockwise else ''))


def choose_model_config(parent, initial=None, *, preset_root=None):
    from .ocr_selection import choose_model_config as choose
    options = {}
    if initial is not None:
        options['initial'] = initial
    if preset_root is not None:
        options['preset_root'] = preset_root
    return choose(parent, **options)


def choose_ocr_config(parent, paths):
    """Preserve direct-import API; native text-only imports need no model dialog."""
    if not any(Path(path).suffix.casefold() == '.pdf' for path in paths):
        return Config()
    library = getattr(parent, 'library', None)
    return choose_model_config(parent, preset_root=getattr(library, 'root', None))

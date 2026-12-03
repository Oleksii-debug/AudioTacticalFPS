"""Localization cannot change signed authority, canonical IDs or owner text."""
import ast
from hashlib import sha256
from pathlib import Path
from string import Formatter
from types import SimpleNamespace

import pytest

from carr_library.security.controller import TrustController, release_text
from carr_library.security.entitlements import EntitlementStore
from carr_library.ui.trust_labels import _UK, trust_translator
from .conftest import MemoryAnchor, envelope, grant


def translator(language):
    return trust_translator(SimpleNamespace(ui_language=language))


def test_uk_review_changes_only_presentation_and_imports_the_same_signed_bytes(
        tmp_path, signer, policy, clock, integration_context):
    terms = 'Terms supplied by the owner:\nProduct: Close\nNo expiry {value} & Україна'
    digest = sha256(terms.encode()).hexdigest()
    raw = envelope(signer, grant(clock, terms_sha256=digest))
    path = tmp_path / 'permission.json'
    path.write_bytes(raw)
    store = EntitlementStore(tmp_path / 'client', policy, MemoryAnchor(), clock=clock)
    controller = TrustController(entitlement=store, terms={digest: terms}, context=integration_context)
    english = controller.preview_file(path)
    ukrainian = controller.preview_file(path, translate=translator('uk'))
    assert english.raw == ukrainian.raw == raw
    assert english.digest == ukrainian.digest == sha256(raw).hexdigest()
    assert english.terms_digest == ukrainian.terms_digest == digest
    assert terms in english.description and terms in ukrainian.description
    assert 'Profile: renewable' in english.description
    assert 'Профіль: renewable' in ukrainian.description
    assert 'Можливості: render' in ukrainian.description
    assert digest in ukrainian.description
    assert not store.current_path.exists(), 'Presentation must not accept a grant.'
    controller.import_review(ukrainian, accepted=True)
    assert store.current_path.read_bytes() == raw
    assert 'Підписаний дозвіл чинний.' in controller.status_text(translate=translator('uk'))
    assert 'The signed entitlement is valid.' in controller.status_text()


def test_release_labels_do_not_translate_signed_notes_paths_or_identifiers():
    release = SimpleNamespace(product='Close', channel='No expiry', version='1.0', build=9,
        source_commit='a' * 40, data_schema=3, target='packages/Cancel {value}.zip',
        length=512, sha256='b' * 64, notes='Review signed update\nClose {path} & Україна')
    english = release_text(release)
    ukrainian = release_text(release, translate=translator('uk'))
    assert 'Product: Close' in english and 'Продукт: Close' in ukrainian
    assert 'Канал: No expiry' in ukrainian
    assert release.target in ukrainian and release.notes in ukrainian
    assert release.source_commit in ukrainian and release.sha256 in ukrainian
    assert 'Версія: 1.0; збірка 9' in ukrainian


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_private_status_needs_no_store_or_authority(language):
    controller = TrustController()
    text = controller.status_text(translate=translator(language))
    assert ('Private perpetual installation.' if language == 'en'
            else 'Приватне безстрокове встановлення.') in text
    assert controller.entitlement is controller.refresh is controller.updates is None


def test_templates_preserve_substitution_fields_and_english_fallback():
    def fields(text):
        return sorted((name, spec, conversion) for _, name, spec, conversion in Formatter().parse(text)
                      if name is not None)
    for english, ukrainian in _UK.items():
        assert fields(english) == fields(ukrainian)
        assert translator('en')(english) == english
    assert translator('uk')('Unknown owner text {value}') == 'Unknown owner text {value}'
    picker = 'JSON documents (*.json)|*.json'
    assert translator('uk')(picker).split('|')[1:] == picker.split('|')[1:]


def test_builtin_status_and_renewal_messages_have_ukrainian_presentations():
    root = Path(__file__).resolve().parents[2] / 'src/carr_library'
    required = set()
    for name in ('security/controller.py', 'security/entitlements.py', 'security/refresh.py'):
        tree = ast.parse((root / name).read_text())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == 'Status' and len(node.args) > 1
                    and isinstance(node.args[1], ast.Constant)):
                required.add(node.args[1].value)
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                targets = [target.id if isinstance(target, ast.Name) else target.attr
                           for target in node.targets if isinstance(target, (ast.Name, ast.Attribute))]
                if {'message', '_last', '_notice'} & set(targets) and isinstance(node.value.value, str):
                    required.add(node.value.value)
    assert required and not required.difference(_UK)

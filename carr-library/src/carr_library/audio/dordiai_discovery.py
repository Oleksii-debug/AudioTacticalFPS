"""Original client for an explicitly selected dordiai-voices installation.

The installed engine owns its voice policy, package validation and resource
inventory. This bridge invokes those APIs in that engine's Python process;
it does not vendor its implementation, voice names, models or recordings.
Resource presence means structural compatibility, not listening acceptance.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import re
import sys


DISCOVERY_PROTOCOL = 'carr.dordiai-installed-voices.v1'
MAX_VOICES = 4096
MAX_LANGUAGES = 512
MAX_RESPONSE_BYTES = 1024 * 1024
REQUIRED_HELPERS = ('voice_policy.py', 'language_catalog.py', 'voice_assets.py')


def _text(value, label, *, maximum=256):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise ValueError(f'Invalid installed {label}.')
    return value


def _profile(value):
    value = _text(value, 'voice identifier')
    if not re.fullmatch('[A-Za-z0-9_-]{1,255}', value):
        raise ValueError('Unsupported installed voice identifier.')
    return value


def _language(value):
    value = _text(value, 'language identifier', maximum=32)
    if not re.fullmatch('[a-z]{2,3}(?:-[a-z0-9]{2,8})*', value):
        raise ValueError('Unsupported installed language identifier.')
    return value


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate installed inventory field.')
        result[key] = value
    return result


def _decode(raw):
    def reject_nonfinite(value):
        raise ValueError('Invalid installed inventory number.')
    return json.loads(raw, object_pairs_hook=_unique_object, parse_constant=reject_nonfinite)


def parse_discovery(raw):
    """Validate only the bounded public output of the trusted helper process."""
    if not isinstance(raw, bytes) or len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError('Installed voice discovery exceeded its response budget.')
    document = _decode(raw.decode('utf-8'))
    if (not isinstance(document, dict) or set(document) != {'protocol', 'voices'}
            or document['protocol'] != DISCOVERY_PROTOCOL
            or not isinstance(document['voices'], list)
            or len(document['voices']) > MAX_VOICES):
        raise ValueError('Unsupported installed voice discovery response.')
    result, seen = [], set()
    for row in document['voices']:
        if not isinstance(row, dict) or set(row) != {'id', 'name', 'languages'}:
            raise ValueError('Invalid installed voice record.')
        identity = _profile(row['id'])
        name = _text(row['name'], 'voice label')
        languages = row['languages']
        if (not isinstance(languages, list) or not 1 <= len(languages) <= MAX_LANGUAGES
                or identity in seen):
            raise ValueError('Invalid installed voice languages or duplicate identity.')
        languages = tuple(_language(code) for code in languages)
        if len(set(languages)) != len(languages):
            raise ValueError('Duplicate installed voice language.')
        seen.add(identity)
        result.append((identity, name, languages))
    return tuple(result)


def _offline_audit(event, args):
    # Complement the parent process's offline environment. Installed Python,
    # helpers and native dependencies are trusted; this is not a hostile-code
    # sandbox and does not claim to constrain arbitrary native library syscalls.
    if event in {'socket.__new__', 'socket.connect', 'socket.connect_ex', 'socket.bind',
                 'socket.getaddrinfo', 'socket.sendto', 'urllib.Request',
                 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Installed voice discovery is local and read-only.')


def installed_inventory(runtime, models, references):
    """Called only in the selected, manifest-verified interpreter subprocess."""
    runtime, models, references = (Path(value).resolve(strict=True)
                                   for value in (runtime, models, references))
    if (not runtime.is_dir() or models != runtime / 'models'
            or references != models / 'voices' or not references.is_dir()):
        raise ValueError('Unsupported installed runtime model layout.')
    sys.path.insert(0, str(runtime))
    modules = {}
    for filename in REQUIRED_HELPERS:
        name = filename[:-3]
        module = importlib.import_module(name)
        if Path(module.__file__).resolve(strict=True) != runtime / filename:
            raise ValueError('Installed discovery helper resolved outside the reviewed runtime.')
        modules[name] = module
    policy = modules['voice_policy']
    language_api = modules['language_catalog']
    package_api = modules['voice_assets']
    path = references / 'catalog.json'
    if not path.is_file() or path.stat().st_size > MAX_RESPONSE_BYTES:
        raise ValueError('Installed voice catalogue exceeds its byte budget.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError('Installed voice catalogue exceeds its byte budget.')
    catalog = _decode(raw.decode('utf-8-sig'))
    if not isinstance(catalog, dict) or len(catalog) > MAX_VOICES:
        raise ValueError('Expected the installed flat voice catalogue.')
    for identity, label in catalog.items():
        _profile(identity)
        _text(label, 'voice label')
    catalog = policy.filter_voice_catalog(catalog)
    if not isinstance(catalog, dict):
        raise ValueError('Unsupported installed voice-policy API.')
    managed = package_api.discover_voices(references, engine_id='holos')
    if not isinstance(managed, dict) or len(managed) > MAX_VOICES:
        raise ValueError('Unsupported installed voice-package API.')
    for identity, document in managed.items():
        _profile(identity)
        if (not isinstance(document, dict) or document.get('id') != identity
                or not isinstance(document.get('engine'), dict)
                or document['engine'].get('id') != 'holos'
                or type(document['engine'].get('compatibility_version')) is not int
                or document['engine']['compatibility_version'] != 1):
            raise ValueError('Unsupported installed voice package.')
        catalog[identity] = _text(document.get('name'), 'voice label')
    catalog = policy.filter_voice_catalog(catalog)
    if not isinstance(catalog, dict) or len(catalog) > MAX_VOICES:
        raise ValueError('Installed voice catalogue exceeds its record budget.')
    available = language_api.installed_languages(models)
    if not isinstance(available, dict) or len(available) > MAX_LANGUAGES:
        raise ValueError('Unsupported installed language inventory.')
    languages = tuple(dict.fromkeys(_language(language_api.canonical_code(code))
                                    for code in available))
    allowed = {identity: [] for identity in catalog}
    for code in languages:
        builtin = language_api.compatible_voice_ids(models, code, tuple(catalog))
        if (not isinstance(builtin, (tuple, list, set, frozenset))
                or len(builtin) > MAX_VOICES or any(identity not in catalog for identity in builtin)):
            raise ValueError('Unsupported installed voice compatibility response.')
        required_role = {'uk': 'holos_profile', 'en': 'pocket_english_state',
                         'ru': 'pocket_russian_prompt'}.get(code, 'target_embedding')
        for identity in catalog:
            if identity not in managed:
                if identity in builtin:
                    allowed[identity].append(code)
                continue
            document = managed[identity]
            package_languages, files = document.get('languages'), document.get('files')
            if (not isinstance(package_languages, list) or len(package_languages) > MAX_LANGUAGES
                    or not isinstance(files, dict) or len(files) > 64
                    or any(not isinstance(entry, dict) for entry in files.values())):
                raise ValueError('Invalid installed voice-package resources.')
            package_languages = {_language(language_api.canonical_code(item))
                                 for item in package_languages}
            roles = {entry.get('role') for entry in files.values()}
            if code in package_languages and required_role in roles:
                allowed[identity].append(code)
    return {'protocol': DISCOVERY_PROTOCOL, 'voices': [
        {'id': identity, 'name': catalog[identity], 'languages': codes}
        for identity, codes in allowed.items() if codes]}



def managed_inventory(runtime, models, references, engine, declared_languages, reference_model):
    """Discover one admitted external data depot with the installed pure API.

    Structural asset presence does not establish acoustic quality. Holos keeps
    the installed language API; OpenVoice exposes only its observed uk/en
    branches; OmniVoice requires explicit manifest-reviewed language metadata.
    """
    if engine not in {'holos', 'openvoice', 'omnivoice'}:
        raise ValueError('Unsupported reference engine.')
    paths = tuple(Path(value).absolute() for value in (runtime, models, references, reference_model))
    if any(path.resolve(strict=True) != path for path in paths):
        raise ValueError('Managed discovery requires canonical reviewed directories.')
    runtime, models, references, reference_model = paths
    if (models != runtime / 'models' or not all(path.is_dir() for path in paths)
            or not reference_model.is_relative_to(runtime)):
        raise ValueError('Unsupported reviewed reference-model layout.')
    if (type(declared_languages) is not list or not 1 <= len(declared_languages) <= 135
            or len(set(declared_languages)) != len(declared_languages)):
        raise ValueError('Invalid reviewed managed language selection.')
    declared = tuple(_language(code) for code in declared_languages)
    sys.path.insert(0, str(runtime))
    modules = {}
    for filename in REQUIRED_HELPERS:
        name = filename[:-3]
        module = importlib.import_module(name)
        if Path(module.__file__).resolve(strict=True) != runtime / filename:
            raise ValueError('Managed discovery imported another runtime.')
        modules[name] = module
    policy, language_api, package_api = (modules[name] for name in
        ('voice_policy', 'language_catalog', 'voice_assets'))
    managed = package_api.discover_voices(references, engine_id=engine)
    if type(managed) is not dict or len(managed) > MAX_VOICES:
        raise ValueError('Invalid installed managed-voice inventory.')
    catalog = policy.filter_voice_catalog({identity: _text(document.get('name'), 'voice label')
        for identity, document in managed.items() if type(document) is dict})
    if not isinstance(catalog, dict) or len(catalog) != len(managed):
        raise ValueError('The managed voice is refused by installed policy.')
    if engine == 'holos':
        available = language_api.installed_languages(models)
        if not isinstance(available, dict) or len(available) > MAX_LANGUAGES:
            raise ValueError('Invalid installed Holos language resources.')
        available = {_language(language_api.canonical_code(code)) for code in available}
    elif engine == 'openvoice':
        converter = models / 'OpenVoiceV2'
        conversion = any((converter / name).is_file() for name in
            ('tone_converter.deterministic.onnx', 'tone_converter.fp32.onnx', 'tone_converter_q8.onnx'))
        encoder = any((converter / name).is_file() for name in
            ('tone_ref_encoder.onnx', 'tone_ref_encoder_q8.onnx'))
        available = {code for code, name in
            (('uk', 'uk_UA-tetiana-high.onnx'), ('en', 'en_US-amy-low.onnx'))
            if conversion and encoder and (models / 'Piper' / name).is_file()
            and (models / 'Piper' / (name + '.json')).is_file()}
    else:
        if not (reference_model / 'use_onnx.py').is_file():
            raise ValueError('The selected OmniVoice backend loader is unavailable.')
        available = set(declared)
    voices = []
    for identity, document in managed.items():
        _profile(identity)
        if (type(document) is not dict or document.get('id') != identity
                or document.get('engine') != {'id': engine, 'compatibility_version': 1}
                or type(document.get('languages')) is not list
                or len(document['languages']) > MAX_LANGUAGES
                or type(document.get('files')) is not dict or len(document['files']) > 4096):
            raise ValueError('Invalid installed managed package binding.')
        languages = {_language(language_api.canonical_code(code)) for code in document['languages']}
        roles = {entry.get('role') for entry in document['files'].values() if type(entry) is dict}
        selected = []
        for code in declared:
            base = code.split('-')[0]
            if base not in available or base not in {item.split('-')[0] for item in languages}:
                continue
            required = ({'uk': 'holos_profile', 'en': 'pocket_english_state',
                         'ru': 'pocket_russian_prompt'}.get(base, 'target_embedding')
                        if engine == 'holos' else
                        'target_embedding' if engine == 'openvoice' else 'reference_audio')
            if required in roles and (engine != 'omnivoice' or 'reference_text' in roles):
                selected.append(base)
        selected = list(dict.fromkeys(selected))
        if selected:
            voices.append({'id': identity, 'name': catalog[identity], 'languages': selected})
    return {'protocol': DISCOVERY_PROTOCOL, 'voices': voices}


def main():
    sys.addaudithook(_offline_audit)
    if len(sys.argv) == 4:
        document = installed_inventory(*sys.argv[1:])
    elif len(sys.argv) == 8 and sys.argv[4] == '--managed':
        document = managed_inventory(*sys.argv[1:4], sys.argv[5],
                                     _decode(sys.argv[6]), sys.argv[7])
    else:
        raise ValueError('Installed discovery requires one reviewed runtime and its model directories.')
    encoded = json.dumps(document, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if len(encoded) > MAX_RESPONSE_BYTES:
        raise ValueError('Installed voice discovery exceeded its response budget.')
    parse_discovery(encoded)
    sys.stdout.buffer.write(encoded)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Never expose private catalogue contents, paths or helper diagnostics.
        print('Installed voice discovery failed; review runtime resources and compatibility.', file=sys.stderr)
        raise SystemExit(1)

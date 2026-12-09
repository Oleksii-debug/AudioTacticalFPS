"""Diagnostic-only admission and native PCM probe for the public English Piper carrier.

No private KX-47 code or voice is used, no product installation, no hosted inference.
The two small files are bound to an immutable Git tree and their physical SHA256
values are recorded for subsequent independent pin review.
"""
import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import wave
from array import array
import sys

from prepare_piper_studio_runtime import acquire, extract, sha

REVISION = '0c9c5d340496a47205a799eb046aab69334a88e9'
SUBDIR = 'en/en_US/ljspeech/medium'
MODEL = 'en_US-ljspeech-medium.onnx'
CONFIG = MODEL + '.json'
FILES = {MODEL: 63531379, CONFIG: 4969, 'MODEL_CARD': 517}
MODEL_SHA = '6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22'
HOST = 'https://huggingface.co'
ROOT = HOST + '/rhasspy/piper-voices'
TEXT = 'This is a synthetic qualification sentence. The library stores the original recording and its exact identity.'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def download(url, limit):
    request = urllib.request.Request(url, headers={'User-Agent': 'Resonance-public-carrier-qualification/1'})
    with urllib.request.urlopen(request, timeout=120) as stream:
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, 'Public asset exceeds its reviewed bound.')
    return raw


def git_blob(data):
    return sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()


def acquire_english(directory):
    tree = json.loads(download(HOST + '/api/models/rhasspy/piper-voices/tree/' +
                               REVISION + '/' + SUBDIR, 256 * 1024))
    records = {row['path']: row for row in tree if row['type'] == 'file'}
    pins = {}
    for name, size in FILES.items():
        relative = SUBDIR + '/' + name
        row = records[relative]
        observed_size = row['size']
        if name == MODEL:
            require(observed_size == size, 'Immutable ONNX size mismatch.')
        else:
            # The historical voices.json catalog can report a different byte
            # count from the immutable Git object. The object ID and bounded
            # physical bytes, not the catalog length, are authoritative here.
            require(type(observed_size) is int and 0 < observed_size <= 64 * 1024,
                    'Invalid immutable small-file size: ' + name)
        data = download(ROOT + '/resolve/' + REVISION + '/' + relative, observed_size)
        require(len(data) == observed_size, 'Incomplete public asset: ' + name)
        digest = sha256(data).hexdigest()
        if name == MODEL:
            require(digest == MODEL_SHA and row['lfs']['oid'] == MODEL_SHA,
                    'Pinned ONNX identity mismatch.')
        else:
            require(git_blob(data) == row['oid'], 'Immutable Git blob mismatch: ' + name)
        with (directory / name).open('xb') as stream:
            stream.write(data)
        pins[name] = {'bytes': observed_size, 'catalog_bytes': size, 'sha256': digest, 'git_oid': row['oid'],
                      'source': ROOT + '/blob/' + REVISION + '/' + relative}
    card = (directory / 'MODEL_CARD').read_text(encoding='utf-8')
    config = json.loads((directory / CONFIG).read_text(encoding='utf-8'))
    require('* License: public domain' in card and '* Speakers: 1' in card
            and '* Language: en_US' in card, 'Unexpected model card.')
    require(config['language']['code'] == 'en_US' and config['num_speakers'] == 1
            and config['audio']['sample_rate'] == 22050, 'Unexpected English model configuration.')
    return pins


def prepare(output):
    output.mkdir(exist_ok=False)
    pack = output / 'pack'
    pack.mkdir()
    with tempfile.TemporaryDirectory(prefix='piper-en-') as name:
        tmp = Path(name)
        archive = acquire('piper_windows_amd64.zip', tmp, None)
        runtime = extract(archive, pack)
        license_file = acquire('PIPER_LICENSE', tmp, None)
        (pack / 'PIPER_LICENSE').write_bytes(license_file.read_bytes())
    pins = acquire_english(pack)
    files = {p.relative_to(pack).as_posix(): sha(p) for p in sorted(pack.rglob('*')) if p.is_file()}
    manifest = dict(schema_version=1, engine='piper',
        model_id='rhasspy/en_US-ljspeech-medium', revision=REVISION, license='MIT',
        license_accepted=True, trusted_weights=True, files=files,
        settings=dict(executable='piper.exe', model=MODEL, config=CONFIG,
                      language='en-US', name='Public English diagnostic carrier',
                      speaker_ids=[0], cli='standalone'))
    manifest_path = pack / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    from carr_library.audio.model_manifest import LocalModelManifest
    LocalModelManifest.load(manifest_path, engine='piper').verify(require_complete=True, require_unlinked=True)
    (output / 'admission.json').write_text(json.dumps(dict(status='PREFLIGHT_PASS',
        revision=REVISION, model_assets=pins, runtime=runtime,
        manifest_sha256=sha(manifest_path), dataset_license='public domain',
        repository_license='MIT', distribution_clearance='NOT_RUN', inference='NOT_RUN'),
        indent=2) + '\n', encoding='utf-8')


def qualify(output, product, commit):
    from carr_library.audio import engines
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from res01_openvoice_bilingual import choose_carrier
    root = product.resolve(strict=True)
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root,
                text=True, timeout=10).strip() == commit, 'Wrong product revision.')
    require(Path(engines.__file__).resolve().is_relative_to(root / 'src'), 'Wrong adapter import.')
    admission = json.loads((output / 'admission.json').read_text(encoding='utf-8'))
    manifest_path = output / 'pack/manifest.json'
    manifest = LocalModelManifest.load(manifest_path, engine='piper',
                expected_sha256=admission['manifest_sha256'])
    before = manifest.verify(require_complete=True, require_unlinked=True)
    library = output / 'library'
    library.mkdir()
    profile = EngineProfileStore(library).register(manifest_path,
                  expected_sha256=manifest.manifest_sha256)
    registry = configured_voice_registry(library)
    voice = choose_carrier(registry.voices(), profile.id, 'en', speaker_id=0,
                           manifest_sha256=manifest.manifest_sha256)
    identity = registry.cache_identity(voice)
    require(identity['speaker_id'] == 0 and identity['manifest_sha256'] == manifest.manifest_sha256
            and identity['local_profile_id'] == profile.id, 'Wrong carrier binding.')
    wav = output / 'reference.wav'
    registry.synthesize(TEXT, wav, voice=voice, language='en')
    with wave.open(str(wav), 'rb') as audio:
        require((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype())
                == (1, 2, 22050, 'NONE'), 'Unexpected PCM format.')
        frames = audio.getnframes()
        require(3 * 22050 <= frames <= 30 * 22050, 'Reference duration outside enrollment bounds.')
        samples = array('h', audio.readframes(frames))
        if sys.byteorder != 'little':
            samples.byteswap()
        require(len(samples) == frames and any(samples), 'Missing or silent PCM.')
    reopened = configured_voice_registry(library)
    require(reopened.cache_identity(voice) == identity and
            manifest.verify(require_complete=True, require_unlinked=True) == before,
            'Registry or asset identity changed.')
    result = dict(status='PASS', source_commit=commit, source_tree=subprocess.check_output(
        ['git', 'rev-parse', 'HEAD:carr-library'], cwd=root, text=True, timeout=10).strip(),
        manifest_sha256=manifest.manifest_sha256, voice=voice, speaker_id=0,
        reference_sha256=sha(wav), reference_frames=frames, sample_rate=22050,
        duration_seconds=frames/22050, peak_pcm=max(map(abs, samples)),
        clipped_samples=sum(x in (-32768, 32767) for x in samples),
        reference_language='en', inference='Piper only', OpenVoice='NOT_RUN',
        listening_quality='NOT_RUN', distribution_clearance='NOT_RUN')
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=['prepare', 'qualify'], required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    args = parser.parse_args()
    require(os.name == 'nt', 'This diagnostic uses the pinned Windows runtime.')
    if args.phase == 'prepare':
        prepare(args.output)
    else:
        qualify(args.output, args.product, args.commit)

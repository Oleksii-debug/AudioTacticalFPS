"""Read-only preflight for a VoiceWorkshop corpus before local export and training."""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata
import wave

from . import jobs
from .model_manifest import digest_file, local_path, offline_environment
from ..reader.narration_text import decode_json


_MAX_CLIPS = 24_000
_MAX_AUDIO_BYTES = 8 * 1024**3
_MAX_REVIEW_BYTES = 16 * 1024**2
_MAX_APPROVAL_WAV_BYTES = 64 * 1024**2
_PILOT_TRAIN_SECONDS = 30 * 60
_PILOT_CONTROL_SECONDS = 15 * 60
_LANGUAGE_TAG = re.compile(r'[a-z]{2,8}(?:-[a-z0-9]{1,8}){0,4}\Z')
_REVIEW_FLAGS = ('speaker_verified', 'text_verified', 'clean_verified')
_EXPORT_FIELDS = {'id', 'audio_path', 'text', 'language_id'}
_WORKSHOP_FILES = {
    '__init__.py': '521e2d63519926d8001a902733d666631dc42d0508800ac746b894bfaa45aef0',
    'audio.py': 'ab5e9ace89d1cb84ab370a1a078fe7ac114256c316d0f1ca6bb2bbd9c9bccc4a',
    'corpus.py': '57264a6da3a233b0302f587160b609ec3b1eeccbbb538a9f0d6b3e87a413eb48',
}
_WORKSHOP_MEASUREMENT_FILES = {
    '__init__.py': _WORKSHOP_FILES['__init__.py'],
    'audio.py': _WORKSHOP_FILES['audio.py'],
    'evaluate.py': 'f12a313482120b871631696ec744249eebf74ec0ddec4a11239692cb973f8c2e',
    'profile.py': 'c61d5239e7bb8f13d9c8172e8006235552094271fd0b49c885ea347e97b63f16',
    'transcript.py': '33b1bdabf2a03ebec9d2b4c1f86e9fe9ed245abe1eaaea2d5e458564a8252856',
}
_WORKER_SETUP = r'''
import json
import os
from pathlib import Path
import subprocess
import sys

source, request, export, ffmpeg = map(Path, sys.argv[1:])
data = json.loads(request.read_bytes())
allowed = {row['audio_path'] for row in data}
os.environ['IMAGEIO_FFMPEG_EXE'] = str(ffmpeg)
permitted_child = None
run = subprocess.run

def offline(event, args):
    if event in ('socket.connect', 'socket.connect_ex', 'socket.getaddrinfo', 'socket.bind',
                 'socket.sendto', 'urllib.Request', 'os.system'):
        raise PermissionError('VoiceWorkshop corpus export uses local PCM only.')
    if event == 'subprocess.Popen' and permitted_child is None:
        raise PermissionError('Only the selected local PCM decoder can run.')
    if event == 'os.posix_spawn' and (permitted_child is None
            or os.fsdecode(args[0]) != str(ffmpeg) or tuple(args[1]) != permitted_child):
        raise PermissionError('Only the selected local PCM decoder can run.')

def local_decode(argv, **options):
    global permitted_child
    command = [str(arg) for arg in argv]
    if (len(command) != 14 or command[:5] != [str(ffmpeg), '-nostdin', '-v', 'error', '-i']
            or command[5] not in allowed
            or command[6:] != ['-vn', '-ar', '24000', '-ac', '1', '-f', 'f32le', 'pipe:1']):
        raise PermissionError('The approved VoiceWorkshop decoder invocation changed.')
    command[4:4] = ['-protocol_whitelist', 'file,pipe', '-threads', '1', '-f', 'wav']
    permitted_child = tuple(command)
    try:
        return run(command, **options)
    finally:
        permitted_child = None

sys.addaudithook(offline)
sys.path.insert(0, str(source))
from voiceworkshop import audio
audio.subprocess.run = local_decode
'''
_EXPORT_WORKER = _WORKER_SETUP + r'''
from voiceworkshop import corpus
corpus.export_training(request, export)
'''
_MEASUREMENT_WORKER = _WORKER_SETUP + r'''
import unicodedata

from voiceworkshop import evaluate, profile
from voiceworkshop.transcript import tokens

def transcript_words(measurement):
    timing = measurement['timing']
    rows = timing.get('words') or timing.get('segments') or []
    text = ' '.join(row.get('text', row.get('word', '')) for row in rows)
    text = unicodedata.normalize('NFC', text).casefold().replace('’', "'").replace('ʼ', "'")
    return tokens(text)

def edit_count(reference, candidate):
    previous = list(range(len(candidate) + 1))
    for index, expected in enumerate(reference, 1):
        current = [index]
        for position, observed in enumerate(candidate, 1):
            current.append(min(current[-1] + 1, previous[position] + 1,
                               previous[position - 1] + (expected != observed)))
        previous = current
    return previous[-1]

def compare_transcripts(reference, candidate):
    expected, observed = transcript_words(reference), transcript_words(candidate)
    expected_chars, observed_chars = ''.join(expected), ''.join(observed)
    if not expected or max(len(expected), len(observed)) > 1024:
        return None
    if max(len(expected_chars), len(observed_chars)) > 4096:
        return None
    return dict(reference_words=len(expected), candidate_words=len(observed),
                word_edits=edit_count(expected, observed), reference_characters=len(expected_chars),
                candidate_characters=len(observed_chars), character_edits=edit_count(expected_chars, observed_chars))

measurements = {}
for item in data:
    measurements[item['label']] = profile.analyze(
        item['audio_path'], item['transcript'], export / item['label'], item['label'])
os.chdir(export)
result = evaluate.compare('reference/profile.json', 'candidate/profile.json', 'comparison.json')
result['transcript_comparison'] = (compare_transcripts(measurements['reference'], measurements['candidate'])
                                   if all(item['transcript'] for item in data) else None)
audio.dump('comparison.json', result)
'''


@dataclass(frozen=True)
class _ReviewedClip:
    path: Path
    audio_sha: str
    session: str
    text: str
    language: str
    seconds: float


def _identifier(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256 or '\x00' in value:
        raise ValueError('A reviewed clip needs a valid ID, speaker and recording session.')
    return unicodedata.normalize('NFC', value.strip())


def _rows(path):
    raw = jobs.read_json_bytes(path, limit=_MAX_REVIEW_BYTES)
    data, digest = decode_json(raw), sha256(raw).hexdigest()
    if not isinstance(data, list) or not 1 <= len(data) <= _MAX_CLIPS:
        raise ValueError('Choose a nonempty VoiceWorkshop review with at most 24,000 rows.')
    return data, digest


def _clip_path(root, value):
    if (not isinstance(value, str) or not value or '\x00' in value
            or value.startswith(('//', '\\\\'))):
        raise ValueError('Choose a local WAV clip from the selected corpus folder.')
    path = local_path(root / Path(value))
    if not path.is_relative_to(root):
        raise ValueError('The selected WAV is outside the selected directory.')
    return path


def _audio_fingerprint(path, before, *, cancelled=lambda: False):
    def check():
        if cancelled():
            raise InterruptedError('Voice corpus verification cancelled.')
        return False

    return jobs.sha256_file(path, cancelled=check, expected_identity=jobs.file_identity(before))


def _verify_pcm_view(path, stream, header):
    """Bind VoiceWorkshop's wave view to the same complete RIFF as its decoder."""
    from .ffmpeg import wav_info
    info = wav_info(path, expected_identity=jobs.file_identity(os.fstat(stream.fileno())),
                    allowed_sample_widths=(1, 2, 3, 4))
    if (info.rate, info.channels, info.frames, info.data_size) != (
            header.getframerate(), header.getnchannels(), header.getnframes(),
            header.getnframes() * header.getnchannels() * header.getsampwidth()):
        raise ValueError('The selected voice sample has inconsistent PCM geometry.')


def _review_pcm(path, before, label):
    """Check the declared geometry and the actual final PCM frame of a corpus clip."""
    try:
        with jobs.verified_reader(path, expected_identity=jobs.file_identity(before)) as stream, wave.open(stream) as clip:
            rate, frames = clip.getframerate(), clip.getnframes()
            frame_bytes = clip.getnchannels() * clip.getsampwidth()
            if (clip.getnchannels() not in (1, 2) or clip.getsampwidth() not in (1, 2, 3, 4)
                    or not 8000 <= rate <= 192000 or not rate <= frames <= rate * 30
                    or frames * frame_bytes > before.st_size):
                raise ValueError(f'{label} must be a 1–30 second supported PCM WAV.')
            clip.setpos(frames - 1)
            if len(clip.readframes(1)) != frame_bytes:
                raise ValueError(f'{label} contains incomplete PCM.')
            _verify_pcm_view(path, stream, clip)
            return rate, frames
    except (wave.Error, EOFError) as exc:
        raise ValueError(f'{label} could not be read as PCM WAV.') from exc


class VoiceWorkshopReview:
    """Edit a private copy of VoiceWorkshop's existing reviewed-candidate data."""
    def __init__(self, review, audio_root, *, continue_copy=False):
        self.source = local_path(review)
        self.audio_root = jobs.checked_directory(audio_root)
        self._rows, self.source_sha256 = _rows(self.source)
        ids = set()
        for row in self._rows:
            if not isinstance(row, dict):
                raise ValueError('Each candidate row must be an object.')
            identity = _identifier(row.get('id'))
            if identity in ids:
                raise ValueError('A candidate clip ID appears more than once.')
            ids.add(identity)
        self.output = self.source if continue_copy else None
        self._saved_hash = self.source_sha256 if continue_copy else None
        self.dirty = False

    def __len__(self):
        return len(self._rows)

    def _row(self, index):
        if type(index) is not int or not 0 <= index < len(self):
            raise ValueError('Choose an existing candidate clip.')
        return self._rows[index]

    def row(self, index):
        return deepcopy(self._row(index))

    def audio_path(self, index):
        return _clip_path(self.audio_root, self._row(index).get('audio_path'))

    def next_pending(self, after=-1):
        return next((index for index in range(after + 1, len(self))
            if self._rows[index].get('review_status') != 'excluded'
            and not all(self._rows[index].get(flag) is True for flag in _REVIEW_FLAGS)), None)

    def update(self, index, *, speaker, transcript, speaker_verified, text_verified,
               clean_verified, excluded=False, language_id=None):
        row = self._row(index)
        values = (speaker_verified, text_verified, clean_verified)
        if any(type(value) is not bool for value in (*values, excluded)):
            raise ValueError('Choose explicit review decisions.')
        if not isinstance(speaker, str) or len(speaker) > 256 or '\x00' in speaker:
            raise ValueError('Use a speaker label of at most 256 characters.')
        if not isinstance(transcript, str) or len(transcript) > 100_000 or '\x00' in transcript:
            raise ValueError('Use a bounded verbatim transcript.')
        if excluded:
            values = (False, False, False)
        if values[0]:
            _identifier(speaker)
        if values[1] and not transcript.strip():
            raise ValueError('Enter the verbatim words before approving the transcript.')
        state = 'excluded' if excluded else 'approved' if all(values) else 'pending'
        updated = dict(row, speaker=speaker.strip(), text=transcript, review_status=state,
                       **dict(zip(_REVIEW_FLAGS, values)))
        if language_id is not None:
            language = _language_tag(language_id)
            if language == 'und' and (values[1] or not isinstance(language_id, str)
                                     or language_id.strip().casefold() not in ('', 'und')):
                raise ValueError('Enter the transcript language as a code such as uk, en or sk.')
            updated['language_id'] = language
        if values[1] and _language_tag(updated.get('language_id', 'uk')) == 'und':
            raise ValueError('Enter the transcript language as a code such as uk, en or sk.')
        if state == 'approved':
            path = self.audio_path(index)
            before = jobs.regular_file(path)
            if before.st_size > _MAX_APPROVAL_WAV_BYTES:
                raise ValueError('A candidate WAV for approval must be at most 64 MiB.')
            _review_pcm(path, before, 'Candidate WAV')
            checksum = _audio_fingerprint(path, before)
            if row.get('approved_audio_sha256') not in (None, checksum):
                raise ValueError('The approved WAV changed. Clear an approval, then review the current recording.')
            updated['approved_audio_sha256'] = checksum
        else:
            updated.pop('approved_audio_sha256', None)
        if updated != row:
            self._rows[index] = updated
            self.dirty = True

    def save(self, output=None):
        if output is None and self.output is None:
            raise ValueError('Choose a separate reviewed copy.')
        target = local_path(self.output if output is None else output, must_exist=False)
        if target == self.source and target != self.output:
            raise ValueError('Keep the candidate manifest unchanged. Choose a different file.')
        parent = jobs.checked_directory(target.parent)
        raw = jobs._json_bytes(self._rows)
        if len(raw) > _MAX_REVIEW_BYTES:
            raise ValueError('The reviewed corpus exceeds the JSON budget.')
        lock_name = 'corpus-review-' + sha256(target.name.casefold().encode()).hexdigest()[:24]
        with jobs.project_lock(parent, lock_name='.' + lock_name + '.lock'):
            updating = target == self.output
            if updating:
                try:
                    _, existing_hash = _rows(target)
                except FileNotFoundError as exc:
                    raise FileNotFoundError('The reviewed copy is missing. Save to a new file.') from exc
                if existing_hash != self._saved_hash:
                    raise ValueError('The reviewed copy changed on disk. Save to a new file.')
            if updating:
                jobs.atomic_json(target, self._rows)
            else:
                descriptor, name = tempfile.mkstemp(prefix='.voice-review-', dir=parent)
                stage = Path(name)
                try:
                    with os.fdopen(descriptor, 'wb') as stream:
                        stream.write(raw)
                    try:
                        jobs.publish_noreplace(stage, target)
                    except FileExistsError as exc:
                        raise FileExistsError('A reviewed copy already exists at the selected path. Choose a new file.') from exc
                finally:
                    stage.unlink(missing_ok=True)
        self.output = target
        self._saved_hash = sha256(raw).hexdigest()
        self.dirty = False
        return target


def _verify_split_receipt(row, count, sessions, seconds):
    message = 'VoiceWorkshop corpus export receipt differs from the verified split.'
    if (type(row) is not dict or set(row) != {'clips', 'hours', 'sessions'}
            or type(row['clips']) is not int or row['clips'] != count
            or type(row['hours']) not in (int, float) or not 0 <= row['hours'] <= 200
            or type(row['sessions']) is not list or len(row['sessions']) != len(sessions)):
        raise ValueError(message)
    try:
        actual_sessions = {_identifier(value) for value in row['sessions']}
    except ValueError as exc:
        raise ValueError(message) from exc
    # The worker measures decoded 24 kHz samples, not original WAV frames.
    # Allow one millisecond per clip for local resampling length rounding.
    if actual_sessions != sessions or not math.isclose(
            row['hours'] * 3600, seconds, rel_tol=0, abs_tol=count * .001):
        raise ValueError(message)


def _audit_split(directory, root, clips, cancelled, *, require_receipt=False):
    directory = jobs.checked_directory(directory)
    used_ids, used_audio, train_sessions = set(), set(), set()
    report, prompts = {}, {}
    receipt = None
    if require_receipt:
        if cancelled():
            raise InterruptedError('Voice corpus split verification cancelled.')
        receipt_raw = jobs.read_json_bytes(directory / 'audit.json', limit=_MAX_REVIEW_BYTES)
        receipt = decode_json(receipt_raw)
        if type(receipt) is not dict or set(receipt) != {'train', 'dev'}:
            raise ValueError('Invalid VoiceWorkshop corpus export receipt.')
    for name in ('train', 'dev'):
        raw = jobs.read_json_bytes(directory / f'{name}.jsonl', limit=_MAX_REVIEW_BYTES)
        lines = raw.removesuffix(b'\n').split(b'\n') if raw else ()
        if len(lines) > _MAX_CLIPS:
            raise ValueError(f'The exported {name} split exceeds its row budget.')
        checksum = sha256(raw).hexdigest()
        if not lines:
            raise ValueError(f'The exported {name} split is empty.')
        sessions, seconds = set(), 0.0
        languages, prompt_keys = {}, set()
        for index, line in enumerate(lines, 1):
            if cancelled():
                raise InterruptedError('Voice corpus split verification cancelled.')
            try:
                row = decode_json(line)
            except ValueError as exc:
                raise ValueError(f'JSON Lines row {index} is invalid.') from exc
            if not isinstance(row, dict) or row.keys() != _EXPORT_FIELDS:
                raise ValueError(f'The exported {name} row {index} has unexpected fields.')
            identity = _identifier(row['id'])
            clip = clips.get(identity)
            if clip is None:
                raise ValueError(f'The exported {name} row {index} is not an approved clip.')
            if (row['text'] != clip.text or row['language_id'] != clip.language
                    or _clip_path(root, row['audio_path']) != clip.path):
                raise ValueError(f'The exported {name} row {index} differs from the approved review.')
            if identity in used_ids or clip.audio_sha in used_audio:
                raise ValueError(f'The exported {name} row {index} repeats a clip or WAV.')
            if clip.session in train_sessions:
                raise ValueError('A recording session appears in both the training and held-out split.')
            used_ids.add(identity)
            used_audio.add(clip.audio_sha)
            sessions.add(clip.session)
            seconds += clip.seconds
            language = _language_tag(clip.language)
            _count_language(languages, language, clip.session, clip.seconds)
            normalized = unicodedata.normalize('NFC', clip.text).casefold().replace('\u0301', '')
            words = re.findall(r"[^\W_]+(?:'[^\W_]+)*", normalized.replace('’', "'").replace('ʼ', "'"))
            if words:
                prompt_keys.add((language, sha256(' '.join(words).encode('utf-8')).digest()))
        if receipt is not None:
            _verify_split_receipt(receipt[name], len(lines), sessions, seconds)
        if name == 'train':
            train_sessions = sessions
        report[name] = {'clips': len(lines), 'sessions': len(sessions), 'seconds': round(seconds, 3),
                        'languages': _language_summary(languages), 'manifest_sha256': checksum}
        prompts[name] = prompt_keys
    if receipt is not None:
        report['worker_receipt_sha256'] = sha256(receipt_raw).hexdigest()
    report['reviewed_unique_wavs_omitted'] = len({clip.audio_sha for clip in clips.values()} - used_audio)
    train_languages, held_out_languages = (report[name]['languages'].keys() for name in ('train', 'dev'))
    report['pilot'] = {
        'train_target_seconds': _PILOT_TRAIN_SECONDS,
        'held_out_target_seconds': _PILOT_CONTROL_SECONDS,
        'train_shortfall_seconds': round(max(0, _PILOT_TRAIN_SECONDS - report['train']['seconds']), 3),
        'held_out_shortfall_seconds': round(max(0, _PILOT_CONTROL_SECONDS - report['dev']['seconds']), 3),
        'languages_without_held_out_audio': sorted(train_languages - held_out_languages),
        'held_out_languages_without_training_audio': sorted(held_out_languages - train_languages),
        'shared_normalized_prompts': len(prompts['train'] & prompts['dev']),
    }
    return report


def _language_tag(value):
    normalized = value.strip().lower().replace('_', '-') if isinstance(value, str) else ''
    return normalized if _LANGUAGE_TAG.fullmatch(normalized) else 'und'


def _count_language(target, language, session, seconds):
    row = target.setdefault(language, {'sessions': set(), 'clips': 0, 'seconds': 0.0})
    row['sessions'].add(session)
    row['clips'] += 1
    row['seconds'] += seconds


def _language_summary(values):
    return {tag: {'clips': row['clips'], 'sessions': len(row['sessions']), 'seconds': round(row['seconds'], 3)}
            for tag, row in sorted(values.items())}


def audit_voiceworkshop_review(review, audio_root, speaker, *, training_dir=None, cancelled=lambda: False,
                               require_export_receipt=False):
    """Check one speaker, session/source separation and actual WAV lengths.

    VoiceWorkshop still prepares clips, exports training rows and runs adaptation.
    If selected, audit its exported train/dev JSONL files against the approved clips.
    The report contains no paths, transcripts, speaker name or per-clip audio hashes.
    """
    if cancelled():
        raise InterruptedError('Voice corpus review cancelled.')
    speaker_key = _identifier(speaker).casefold()
    root = jobs.checked_directory(audio_root)
    rows, manifest_sha = _rows(review)

    identifiers, sources, seen_audio, clips = set(), {}, {}, {}
    sessions, languages = {}, {}
    ignored = duplicates = audio_bytes = bound_approvals = unbound_approvals = 0
    for index, row in enumerate(rows, 1):
        if cancelled():
            raise InterruptedError('Voice corpus review cancelled.')
        if not isinstance(row, dict):
            raise ValueError(f'Review row {index} must be an object.')
        if not all(row.get(key) is True for key in _REVIEW_FLAGS):
            ignored += 1
            continue
        if row.get('review_status') == 'excluded':
            raise ValueError(f'Review row {index} is excluded but still has all approval flags.')
        candidate = _identifier(row.get('speaker')).casefold()
        if candidate != speaker_key:
            raise ValueError(f'Review row {index} contains a different verified speaker.')
        identifier, session = _identifier(row.get('id')), _identifier(row.get('session'))
        if identifier in identifiers:
            raise ValueError(f'Review row {index} repeats a clip ID.')
        identifiers.add(identifier)
        source_hash = row.get('source_sha256')
        if not isinstance(source_hash, str) or re.fullmatch(r'[0-9a-f]{64}', source_hash) is None:
            raise ValueError(f'Review row {index} must retain the VoiceWorkshop recording digest.')
        if sources.setdefault(source_hash, session) != session:
            raise ValueError(f'Review row {index} assigns one recording to multiple sessions.')
        transcript = row.get('text')
        if not isinstance(transcript, str) or not transcript.strip() or '\x00' in transcript:
            raise ValueError(f'Review row {index} has no usable verbatim transcript.')

        path = _clip_path(root, row.get('audio_path'))
        before = jobs.regular_file(path)
        audio_bytes += before.st_size
        if audio_bytes > _MAX_AUDIO_BYTES:
            raise ValueError('The reviewed WAV files exceed the 8 GiB preflight read budget.')
        rate, frames = _review_pcm(path, before, f'Review row {index}')
        checksum = _audio_fingerprint(path, before, cancelled=cancelled)
        approved = row.get('approved_audio_sha256')
        if approved is None:
            unbound_approvals += 1
        elif approved != checksum:
            raise ValueError(f'The WAV for review row {index} differs from the approved bytes. Review it again.')
        else:
            bound_approvals += 1
        language = row.get('language_id', 'uk')
        if _language_tag(language) == 'und':
            raise ValueError(f'Review row {index} has no usable language identifier.')
        if training_dir is not None:
            clips[identifier] = _ReviewedClip(path, checksum, session, transcript, language, frames / rate)
        if checksum in seen_audio:
            prior_session, prior_transcript, prior_language = seen_audio[checksum]
            if prior_session != session:
                raise ValueError(f'Review row {index} duplicates a WAV file in a different session.')
            # VoiceWorkshop retains the first exact WAV digest. Conflicting
            # approved labels would otherwise make training depend on row order.
            if prior_transcript != transcript or prior_language != language:
                raise ValueError(f'Review row {index} duplicates a WAV with conflicting approved labels. Review both rows.')
            duplicates += 1
            continue
        seen_audio[checksum] = (session, transcript, language)
        counts = sessions.setdefault(session, [0, 0.0])
        counts[0] += 1
        counts[1] += frames / rate
        _count_language(languages, _language_tag(language), session, frames / rate)

    if cancelled():
        raise InterruptedError('Voice corpus review cancelled.')
    if len(sessions) < 2:
        raise ValueError('At least two independent recording sessions with reviewed clips are required.')
    result = {
        'schema': 1,
        'review_sha256': manifest_sha,
        'reviewed_unique_clips': len(seen_audio),
        'unapproved_rows': ignored,
        'duplicates_within_sessions': duplicates,
        'approvals_with_audio_fingerprint': bound_approvals,
        'older_approvals_without_audio_fingerprint': unbound_approvals,
        'sessions': [{'clips': clips, 'seconds': round(seconds, 3)} for clips, seconds in sessions.values()],
        'languages': _language_summary(languages),
        'total_seconds': round(sum(seconds for _, seconds in sessions.values()), 3),
        'training_or_listening_quality_verified': False,
    }
    if training_dir is not None:
        result['exported_split'] = _audit_split(
            training_dir, root, clips, cancelled, require_receipt=require_export_receipt)
    return result


def _run_workshop(worker, assets, request, destination, *, cancelled, timeout):
    from .engines import _run
    source, binary, decoder = assets
    stage = request.parent
    environment = offline_environment()
    environment.update(TEMP=str(stage), TMP=str(stage), TMPDIR=str(stage), OMP_NUM_THREADS='1',
                       OMP_THREAD_LIMIT='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    try:
        _run([binary, '-I', '-B', '-c', worker, source, request, destination, decoder],
             cwd=stage, env=environment, timeout=timeout, cancelled=cancelled)
    except jobs.RenderCancelled as exc:
        raise InterruptedError('VoiceWorkshop operation cancelled.') from exc


def _workshop_assets(installation, ffmpeg):
    from .runtime import resolve_ffmpeg
    root = jobs.checked_directory(installation)
    source = jobs.checked_directory(root / 'src')
    binary = local_path(root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python'))
    decoder = resolve_ffmpeg(ffmpeg)
    if decoder is None:
        raise ValueError('Choose an installed local FFmpeg decoder for VoiceWorkshop.')
    return source, binary, decoder


def _workshop_fingerprint(assets, expected_sources, cancelled):
    source, binary, decoder = assets
    entries = {name: digest_file(source / 'voiceworkshop' / name, cancelled=cancelled, max_bytes=1024**2)
               for name in expected_sources}
    if entries != expected_sources:
        raise ValueError('Choose the VoiceWorkshop installation with the reviewed source code.')
    return digest_file(binary, cancelled=cancelled), digest_file(decoder, cancelled=cancelled)


def _new_output(destination):
    destination = local_path(destination, must_exist=False)
    jobs.checked_directory(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError('Choose a new destination for the VoiceWorkshop output.')
    return destination


def _publish_workshop_output(stage, destination, cancelled):
    try:
        jobs.publish_noreplace(stage, destination, cancelled=cancelled)
    except jobs.RenderCancelled as exc:
        raise InterruptedError('VoiceWorkshop operation cancelled.') from exc


def export_voiceworkshop_corpus(review, audio_root, speaker, installation, destination, *, ffmpeg,
                               cancelled=lambda: False):
    """Delegate the clean-clip selection and session split to VoiceWorkshop."""
    from ..progress import report_progress

    baseline = audit_voiceworkshop_review(review, audio_root, speaker, cancelled=cancelled)
    if baseline['older_approvals_without_audio_fingerprint']:
        raise ValueError('Confirm the current audio for older approvals before exporting for training.')
    rows, checksum = _rows(local_path(review))
    if checksum != baseline['review_sha256']:
        raise ValueError('The approved review changed before corpus export.')
    audio_root = jobs.checked_directory(audio_root)
    eligible = []
    for row in rows:
        if all(row.get(flag) is True for flag in _REVIEW_FLAGS) and row.get('review_status') != 'excluded':
            # The audit compares NFC-normalized, trimmed session identities.
            # The owner worker partitions raw strings, so pass the same identity
            # on this private copy to keep all clips of a session together.
            eligible.append({**row, 'session': _identifier(row['session']),
                             'audio_path': str(_clip_path(audio_root, row['audio_path']))})
    assets = _workshop_assets(installation, ffmpeg)
    destination = _new_output(destination)
    inputs = _workshop_fingerprint(assets, _WORKSHOP_FILES, cancelled)
    with tempfile.TemporaryDirectory(prefix='.voiceworkshop-export-', dir=destination.parent) as folder:
        stage = Path(folder)
        vetted_review, exported = stage / 'review.json', stage / 'export'
        payload = jobs._json_bytes(eligible)
        if len(payload) > _MAX_REVIEW_BYTES:
            raise ValueError('The approved corpus export input exceeds its byte allowance.')
        vetted_review.write_bytes(payload)
        report_progress(phase='Exporting a training and held-out split with local VoiceWorkshop')
        _run_workshop(_EXPORT_WORKER, assets, vetted_review, exported, cancelled=cancelled, timeout=3600)
        if (set(item.name for item in jobs.checked_directory(exported).iterdir())
                != {'train.jsonl', 'dev.jsonl', 'audit.json'}):
            raise ValueError('VoiceWorkshop did not produce its complete corpus export.')
        audit = audit_voiceworkshop_review(review, audio_root, speaker, training_dir=exported,
                                           cancelled=cancelled, require_export_receipt=True)
        if (audit['review_sha256'] != checksum
                or _workshop_fingerprint(assets, _WORKSHOP_FILES, cancelled) != inputs):
            raise ValueError('The approved review or export tools changed. Review before trying again.')
        split = audit['exported_split']
        expected = {name + '.jsonl': split[name]['manifest_sha256'] for name in ('train', 'dev')}
        expected['audit.json'] = split['worker_receipt_sha256']
        if set(item.name for item in jobs.checked_directory(exported).iterdir()) != set(expected):
            raise ValueError('The verified VoiceWorkshop export changed before publication.')
        for name, checksum in expected.items():
            if cancelled():
                raise InterruptedError('Voice corpus export cancelled.')
            raw = jobs.read_json_bytes(exported / name, limit=_MAX_REVIEW_BYTES)
            if sha256(raw).hexdigest() != checksum:
                raise ValueError('The verified VoiceWorkshop export changed before publication.')
        _publish_workshop_output(exported, destination, cancelled)
    return audit


def _comparison_inputs(audio, transcript, cancelled):
    if cancelled():
        raise InterruptedError('VoiceWorkshop measurement cancelled.')
    audio = local_path(audio)
    if audio.suffix.casefold() != '.wav':
        raise ValueError('Choose a local PCM WAV for each voice sample.')
    with jobs.verified_reader(audio) as stream:
        if os.fstat(stream.fileno()).st_size > 128 * 1024**2:
            raise ValueError('Voice samples exceed the selected verification budget.')
        try:
            with wave.open(stream) as header:
                rate, frames = header.getframerate(), header.getnframes()
                if (header.getnchannels() not in (1, 2) or header.getsampwidth() not in (1, 2, 3, 4)
                        or not 8000 <= rate <= 192000):
                    raise ValueError('The selected voice samples must be supported PCM WAV files.')
                seconds = frames / rate
                if not 1 <= seconds <= 120:
                    raise ValueError('Choose speech samples between one and 120 seconds.')
                header.setpos(header.getnframes() - 1)
                if len(header.readframes(1)) != header.getnchannels() * header.getsampwidth():
                    raise ValueError('The selected voice sample contains truncated PCM.')
                _verify_pcm_view(audio, stream, header)
        except (wave.Error, EOFError) as exc:
            raise ValueError('The selected voice samples must be supported PCM WAV files.') from exc
        # Keep the header reader's identity fence active through digest admission.
        audio_sha = digest_file(audio, max_bytes=128 * 1024**2, cancelled=cancelled)
    if cancelled():
        raise InterruptedError('VoiceWorkshop measurement cancelled.')
    if transcript is None:
        return audio, seconds, audio_sha, None, None
    transcript = local_path(transcript)
    if transcript.suffix.casefold() != '.json':
        raise ValueError('Choose an optional VoiceWorkshop timed transcript in JSON format.')
    text_sha = digest_file(transcript, max_bytes=2 * 1024**2, cancelled=cancelled)
    if cancelled():
        raise InterruptedError('VoiceWorkshop measurement cancelled.')
    return audio, seconds, audio_sha, transcript, text_sha


def _valid_transcript_comparison(value):
    if value is None:
        return True
    if type(value) is not dict or set(value) != {
            'reference_words', 'candidate_words', 'word_edits',
            'reference_characters', 'candidate_characters', 'character_edits'}:
        return False
    if any(type(item) is not int for item in value.values()):
        return False
    for unit, edits, limit in (('words', 'word_edits', 1024), ('characters', 'character_edits', 4096)):
        reference, candidate = value['reference_' + unit], value['candidate_' + unit]
        if (not 0 < reference <= limit or not 0 <= candidate <= limit
                or not abs(reference - candidate) <= value[edits] <= max(reference, candidate)):
            return False
    # The worker counts nonempty tokens and joins exactly those tokens for CER.
    # Independent bounds cannot establish that both counts describe one pair.
    if (value['reference_characters'] < value['reference_words']
            or value['candidate_characters'] < value['candidate_words']
            or (value['candidate_words'] == 0) != (value['candidate_characters'] == 0)
            or (value['word_edits'] == 0 and value['character_edits'] != 0)):
        return False
    # A single word edit changes exactly one nonempty token. With unequal
    # word counts it is an insertion/deletion, so CER edits equal the signed
    # character length change; with equal counts it is a substitution.
    if value['word_edits'] == 1:
        rw, cw = value['reference_words'], value['candidate_words']
        rc, cc = value['reference_characters'], value['candidate_characters']
        ce = value['character_edits']
        if rw != cw:
            change = (cc - rc) if cw > rw else (rc - cc)
            if change <= 0 or ce != change:
                return False
        elif not 1 <= ce <= max(rc, cc) - (rw - 1):
            return False
    return True


def _valid_measurement_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def compare_voiceworkshop_delivery(reference, candidate, installation, destination, *, ffmpeg,
                                   reference_transcript=None, candidate_transcript=None, cancelled=lambda: False):
    """Measure observed delivery and compare optional transcripts with local VoiceWorkshop."""
    from ..progress import report_progress

    assets = _workshop_assets(installation, ffmpeg)
    destination = _new_output(destination)
    fingerprints = _workshop_fingerprint(assets, _WORKSHOP_MEASUREMENT_FILES, cancelled)
    requests = (('reference', reference, reference_transcript), ('candidate', candidate, candidate_transcript))
    try:
        inputs = {label: _comparison_inputs(audio, transcript, cancelled) for label, audio, transcript in requests}
    except (wave.Error, EOFError) as exc:
        raise ValueError('The selected voice samples must be supported PCM WAV files.') from exc
    if inputs['reference'][2] == inputs['candidate'][2]:
        raise ValueError('Choose two different voice recordings for comparison.')

    with tempfile.TemporaryDirectory(prefix='.voiceworkshop-measurement-', dir=destination.parent) as folder, ExitStack() as guard:
        # Keep the existing immutable-payload readers active throughout the
        # worker. Re-admit after acquiring them to close the initial hash gap.
        for audio, seconds, checksum, transcript, text_sha in inputs.values():
            if cancelled():
                raise InterruptedError('VoiceWorkshop measurement cancelled.')
            guard.enter_context(jobs.verified_reader(audio))
            if transcript is not None:
                guard.enter_context(jobs.verified_reader(transcript))
            if _comparison_inputs(audio, transcript, cancelled) != (audio, seconds, checksum, transcript, text_sha):
                raise ValueError('A VoiceWorkshop measurement differs from the selected source bytes.')
        root = Path(folder)
        request, exported = root / 'comparison-input.json', root / 'report'
        request.write_bytes(jobs._json_bytes([dict(label=label, audio_path=str(audio),
            transcript=None if transcript is None else str(transcript))
            for label, (audio, _seconds, _sha, transcript, _text_sha) in inputs.items()]))
        report_progress(phase='Measuring speech pitch, pauses and tempo with local VoiceWorkshop')
        _run_workshop(_MEASUREMENT_WORKER, assets, request, exported, cancelled=cancelled, timeout=180)

        receipts = {}

        def receipt(relative, limit):
            raw = jobs.read_json_bytes(exported / relative, limit=limit)
            receipts[relative] = (len(raw), sha256(raw).digest(), limit)
            return jobs.decode_json_bytes(raw)

        for label, (audio, seconds, checksum, transcript, text_sha) in inputs.items():
            profile = receipt(label + '/profile.json', 16 * 1024**2)
            quality = profile.get('quality') if type(profile) is dict else None
            observed = quality.get('duration_s') if type(quality) is dict else None
            if (not _valid_measurement_number(observed) or not math.isclose(seconds, observed, abs_tol=.01)
                    or profile.get('sha256') != checksum
                    or _comparison_inputs(audio, transcript, cancelled) != (audio, seconds, checksum, transcript, text_sha)):
                raise ValueError('A VoiceWorkshop measurement differs from the selected source bytes.')
        result = receipt('comparison.json', 65536)
        if (type(result) is not dict or type(result.get('schema_version')) is not int
                or result['schema_version'] != 1
                or result.get('reference') != 'reference/profile.json'
                or result.get('candidate') != 'candidate/profile.json'
                or 'transcript_comparison' not in result
                or not _valid_transcript_comparison(result['transcript_comparison'])
                or (result['transcript_comparison'] is not None
                    and (reference_transcript is None or candidate_transcript is None))
                or any(key not in result or result[key] is not None
                       and not _valid_measurement_number(result[key])
                       for key in ('observed_speed_ratio', 'median_pitch_ratio',
                                   'reference_pause_median_s', 'candidate_pause_median_s'))
                or _workshop_fingerprint(assets, _WORKSHOP_MEASUREMENT_FILES, cancelled) != fingerprints):
            raise ValueError('The local VoiceWorkshop measurement receipt is invalid.')
        for label in ('reference', 'candidate'):
            pause = result[label + '_pause_median_s']
            # No observed pause can exceed the selected recording duration.
            # Match the existing 10 ms tolerance for decoded duration.
            if pause is not None and pause > inputs[label][1] + .01:
                raise ValueError('The local VoiceWorkshop measurement receipt is invalid.')
        # Exit the reader fences before the irreversible publication.
        guard.close()

        def publication_guard():
            if cancelled():
                return True
            # The publisher observes Stop both before and after its flush.
            # Recheck the accepted receipt bytes after each external observer,
            # without another observer between this check and publication.
            for relative, (length, checksum, limit) in receipts.items():
                raw = jobs.read_json_bytes(exported / relative, limit=limit)
                if len(raw) != length or sha256(raw).digest() != checksum:
                    raise ValueError('The verified VoiceWorkshop comparison changed before publication.')
            return False

        _publish_workshop_output(exported, destination, publication_guard)
    return result

"""Installed local speech engines behind a bounded PCM-file interface.

There is deliberately no cloud fallback, downloader, executable command from a
document, SSML interpretation, or fixed dordiai-voices catalogue. Optional
engines are selected explicitly by the user during local installation.
"""
from __future__ import annotations

from array import array
import base64
from dataclasses import dataclass
import hashlib
from importlib.util import find_spec
import inspect
import json
import locale
import math
import os
from pathlib import Path
import queue
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

from .model_manifest import (LocalModelManifest, ModelManifestError, digest_file,
                             local_path, offline_environment, read_json, _read_json_snapshot, _complete_inventory)
from .dordiai_discovery import DISCOVERY_PROTOCOL, REQUIRED_HELPERS, parse_discovery
from .dordiai_worker import admission as native_child_admission
from .capture_process import start_owned_process, stop_owned_process
from .models import speech_language


def synthesize_with_resources(engine, text, output, *, resource_lease, **settings):
    """Forward one existing lease only to adapters that explicitly accept it."""
    admitted = getattr(engine, 'synthesize_admitted', None)
    if callable(admitted):
        return admitted(text, output, resource_lease=resource_lease, **settings)
    return engine.synthesize(text, output, **settings)


ADAPTER_VERSION = 'local-speech-2'
DORDIAI_ADAPTER_VERSION = 'dordiai-speech-3'
MAX_TEXT = 8000  # per worker request; long books are scheduled as many requests
MAX_LOG_BYTES = 1024 * 1024
MAX_PCM_BYTES = 256 * 1024 * 1024  # per request, not total project duration


class EngineUnavailable(RuntimeError):
    """A local engine or one of its advertised controls is unavailable."""


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    languages: tuple[str, ...]
    engine: str
    available: bool = True
    reason: str = ''
    controls: tuple[str, ...] = ('rate', 'volume')
    license: str = 'Installed separately; voice-specific terms apply'
    revision: str = ''


def _number(value, minimum, maximum, label):
    if type(value) not in (int, float) or not minimum <= value <= maximum or not math.isfinite(value):
        raise ValueError(f'{label} must be between {minimum} and {maximum}.')
    return float(value)


def _cancelled(cancelled):
    if not callable(cancelled):
        raise ValueError('A speech cancellation callback is required.')
    if cancelled():
        raise InterruptedError('Speech operation cancelled.')


def _timeout(value):
    try:
        valid = type(value) in (int, float) and value > 0 and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError('The local engine timeout must be a positive finite number.')
    return float(value)


def _invoke(method, *args, cancelled):
    """Forward cooperative cancellation while retaining old custom adapters."""
    _cancelled(cancelled)
    try:
        inspect.signature(method).bind(*args, cancelled=cancelled)
    except (TypeError, ValueError):
        result = method(*args)
    else:
        result = method(*args, cancelled=cancelled)
    _cancelled(cancelled)
    return result


def speech_segment_limit(provider, voice, *, cancelled):
    """Resolve the current bound voice's optional per-request text limit."""
    _cancelled(cancelled)
    resolve = getattr(provider, 'segment_limit', None)
    limit = _invoke(resolve, voice, cancelled=cancelled) if callable(resolve) else None
    if limit is not None and (type(limit) is not int or not 1 <= limit <= MAX_TEXT):
        raise ValueError('The selected voice reported an invalid speech segment limit.')
    return limit


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate speech response field.')
        result[key] = value
    return result


def _sapi_json(data):
    try:
        return json.loads(data.decode('utf-8-sig'), object_pairs_hook=_unique_object)
    except (UnicodeError, ValueError) as exc:
        raise EngineUnavailable('SAPI 5 returned an invalid response.') from exc


def _request(text, language, rate, pitch, volume):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT or '\x00' in text:
        raise ValueError(f'Provide between 1 and {MAX_TEXT} characters per speech segment.')
    speech_language(language)
    _number(rate, -10, 10, 'Speech rate')
    _number(pitch, -12, 12, 'Speech pitch')
    _number(volume, 0, 1, 'Speech volume')
    try:
        text.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError('Speech text must contain valid Unicode.') from exc
    return text


def _binary(path):
    path = local_path(path)
    if not path.is_file():
        raise EngineUnavailable('The selected local executable is unavailable.')
    return path


def _output(path):
    path = local_path(path, must_exist=False)
    if path.suffix.lower() != '.wav' or not path.parent.is_dir():
        raise ValueError('Choose a WAV file in an existing local directory.')
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    return path


def _wave_info(path, *, cancelled=lambda: False):
    # Use the same complete-container admission as the downstream Studio mixer.
    # Keep one verified payload reader alive through both header and PCM reads.
    from .ffmpeg import wav_info
    from .jobs import verified_reader

    _cancelled(cancelled)
    path = local_path(path)
    with verified_reader(path) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('A speech engine did not return a regular WAV file.')
        if info.st_size > MAX_PCM_BYTES + 4096:
            raise ValueError('A speech segment exceeds the configured PCM budget.')
        container = wav_info(path)
        _cancelled(cancelled)
        with wave.open(stream, 'rb') as audio:
            if (audio.getnchannels() not in (1, 2) or audio.getsampwidth() != 2 or
                    not 8000 <= audio.getframerate() <= 192000 or audio.getcomptype() != 'NONE' or
                    audio.getnframes() < 1):
                raise ValueError('A speech engine did not return valid PCM16 audio.')
            frames = audio.getnframes()
            if (frames, audio.getframerate(), audio.getnchannels()) != (
                    container.frames, container.rate, container.channels):
                raise ValueError('Speech WAV geometry differs from the verified PCM container.')
            remaining = frames * audio.getnchannels() * 2
            if remaining > MAX_PCM_BYTES:
                raise ValueError('A speech segment exceeds the configured PCM budget.')
            while remaining:
                _cancelled(cancelled)
                block = audio.readframes(min(65536, math.ceil(remaining / (2 * audio.getnchannels()))))
                if not block or len(block) > remaining or len(block) % (2 * audio.getnchannels()):
                    raise ValueError('A speech engine returned a truncated WAV file.')
                remaining -= len(block)
            _cancelled(cancelled)
            return {'frames': frames, 'sample_rate': audio.getframerate(),
                    'channels': audio.getnchannels(), 'sample_width': 2}


def _apply_pcm16_gain(source, target, volume, cancelled):
    from .jobs import verified_reader
    with (verified_reader(source) as stream, wave.open(stream, 'rb') as reader,
          target.open('xb') as output, wave.open(output, 'wb') as writer):
        if reader.getsampwidth() != 2 or reader.getcomptype() != 'NONE':
            raise ValueError('Speech gain requires an uncompressed PCM16 WAV.')
        writer.setparams(reader.getparams())
        for remaining in range(reader.getnframes(), 0, -32768):
            _cancelled(cancelled)
            count = min(remaining, 32768)
            data = reader.readframes(count)
            if len(data) != count * reader.getnchannels() * 2:
                raise ValueError('A speech WAV changed during gain adjustment.')
            samples = array('h', data)
            if sys.byteorder != 'little':
                samples.byteswap()
            scaled = array('h', (round(value * volume) for value in samples))
            if sys.byteorder != 'little':
                scaled.byteswap()
            writer.writeframesraw(scaled.tobytes())


def _publish(source, target, *, cancelled=lambda: False):
    """Same-filesystem atomic publication that cannot replace another file."""
    from .jobs import publish_noreplace
    target = _output(target)
    _cancelled(cancelled)
    # The voice worker owns this private stage; moving it also avoids a
    # hardlink alias if the application exits before temporary cleanup.
    publish_noreplace(source, target, cancelled=lambda: _cancelled(cancelled))


def _stop(process):
    """Shared synchronous owner; an exited leader can still own descendants."""
    return stop_owned_process(process)


def _run(command, *, data=b'', cancelled=lambda: False, timeout=300, env=None, cwd=None,
         return_stderr=False, output=None, pcm_rate=None):
    """Bound logs/lifetime; optionally wrap binary mono PCM16 stdout as WAV."""
    timeout = _timeout(timeout)
    _cancelled(cancelled)
    pcm_output = None
    if pcm_rate is not None:
        if (type(pcm_rate) is not int or not 8000 <= pcm_rate <= 192000
                or output is None or return_stderr):
            raise ValueError('Raw speech requires an explicit PCM16 WAV rate and output.')
        pcm_output = _output(output)
    started = time.monotonic()

    def check():
        _cancelled(cancelled)
        if time.monotonic() - started >= timeout:
            raise TimeoutError('The local engine exceeded its selected per-segment time budget.')

    # The native job accepts an explicitly read-only stdin handle. Keep its
    # private source file and both output streams until family cleanup settles.
    with tempfile.TemporaryDirectory(prefix='carr-engine-input-') as temporary:
        input_path = Path(temporary) / 'stdin.bin'
        with input_path.open('xb') as captured:
            captured.write(data)
        with input_path.open('rb') as incoming, tempfile.TemporaryFile() as outgoing, tempfile.TemporaryFile() as errors:
            def sizes():
                stdout_size = os.fstat(outgoing.fileno()).st_size
                if (os.fstat(errors.fileno()).st_size > MAX_LOG_BYTES
                        or (pcm_rate is None and stdout_size > MAX_LOG_BYTES)):
                    raise RuntimeError('The local engine exceeded its diagnostic byte budget.')
                if pcm_rate is not None and stdout_size > MAX_PCM_BYTES:
                    raise ValueError('A speech segment exceeds the configured PCM budget.')
                return stdout_size

            process = start_owned_process([str(item) for item in command], stdin_file=incoming,
                                          stdout=outgoing, stderr=errors, env=env, cwd=cwd)
            try:
                while True:
                    check()
                    status = process.poll()
                    sizes()
                    if output is not None:
                        try:
                            info = Path(output).lstat()
                        except FileNotFoundError:
                            info = None
                        if info is not None and (not stat.S_ISREG(info.st_mode)
                                or info.st_size > MAX_PCM_BYTES + 4096):
                            raise ValueError('A speech segment exceeds the configured PCM budget or is not a regular file.')
                    if status is not None:
                        break
                    time.sleep(.03)
                if process.returncode:
                    # Engine diagnostics can contain book text, local paths or keys.
                    # The normal application error carries only a bounded exit status.
                    raise EngineUnavailable(f'Local engine failed with exit code {process.returncode}.')
                if pcm_rate is None:
                    stream = errors if return_stderr else outgoing
                    stream.seek(0)
                    result = stream.read(MAX_LOG_BYTES + 1)
                    check()
                    return result
            finally:
                _stop(process)

            # A completed leader can still own writers. Only inspect/copy PCM
            # after the entire owned family has stopped, then recheck its bounds.
            check()
            remaining = sizes()
            if remaining < 2 or remaining % 2:
                raise EngineUnavailable('The local engine did not return complete PCM16 frames.')
            outgoing.seek(0)
            with pcm_output.open('xb') as destination, wave.open(destination, 'wb') as writer:
                writer.setnchannels(1)
                writer.setsampwidth(2)
                writer.setframerate(pcm_rate)
                writer.setnframes(remaining // 2)
                while remaining:
                    check()
                    block = outgoing.read(min(65536, remaining))
                    if not block or len(block) % 2:
                        raise EngineUnavailable('The captured speech PCM changed before wrapping.')
                    writer.writeframesraw(block)
                    remaining -= len(block)
                if outgoing.read(1):
                    raise EngineUnavailable('The captured speech PCM changed before wrapping.')
            check()
            return b''


_SAPI_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  if ($request.operation -eq 'voices') {
    $rows = @($synth.GetInstalledVoices() | Where-Object {$_.Enabled} | ForEach-Object {
      $info = $_.VoiceInfo
      [PSCustomObject]@{id=$info.Id;name=$info.Name;language=$info.Culture.Name;
        description=$info.Description;default=($info.Id -eq $synth.Voice.Id);
        version=[System.Speech.Synthesis.SpeechSynthesizer].Assembly.GetName().Version.ToString()}
    })
    [Console]::Write((ConvertTo-Json -InputObject $rows -Compress -Depth 4))
  } elseif ($request.operation -eq 'speak') {
    $selectedVoices = @($synth.GetInstalledVoices() | Where-Object {
      $_.Enabled -and $_.VoiceInfo.Id -ceq $request.voice_id -and
      $_.VoiceInfo.Name -ceq $request.voice
    })
    if ($selectedVoices.Count -ne 1) { throw 'Requested installed voice is unavailable' }
    $synth.SelectVoice($selectedVoices[0].VoiceInfo.Name)
    if ($synth.Voice.Id -cne $request.voice_id) { throw 'Selected installed voice changed' }
    $synth.Rate = [int]$request.rate
    $synth.Volume = [int]$request.volume
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
      24000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
      [System.Speech.AudioFormat.AudioChannel]::Mono)
    $synth.SetOutputToWaveFile([string]$request.output,$format)
    $synth.Speak([string]$request.text)
    $synth.SetOutputToNull()
    [Console]::Write((ConvertTo-Json -InputObject ([ordered]@{
      complete=$true; voice_id=$synth.Voice.Id
    }) -Compress))
  } else { throw 'Unsupported speech operation' }
} finally { $synth.Dispose() }
'''


class SAPI5Engine:
    """Keep short inventory requests independent of long speech renders.

    Ten seconds per inventory request bounds stalled local registration reads.
    A native fallback has its own allowance after the primary family is closed;
    this is not a deadline for the complete multi-engine registry discovery.
    """
    def __init__(self, powershell=None, *, engine_id='sapi5', timeout=300,
                 inventory_timeout=10, native_fallback=None):
        if native_fallback is None:
            native_fallback = (powershell is None and os.name == 'nt' and engine_id == 'sapi5'
                               and struct.calcsize('P') == 8)
        if powershell is None:
            if os.name != 'nt':
                raise EngineUnavailable('SAPI 5 requires Windows and installed local voices.')
            powershell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        self.binary = _binary(powershell)
        self.id = engine_id
        self.timeout = _timeout(timeout)
        self.inventory_timeout = _timeout(inventory_timeout)
        self._native_fallback = native_fallback
        self._use_native = False
        self._records = {}
        self._default = None

    def _call(self, request, *, cancelled=lambda: False):
        command = [self.binary, '-NoLogo', '-NoProfile', '-NonInteractive', '-Sta', '-EncodedCommand',
                   base64.b64encode(_SAPI_SCRIPT.encode('utf-16-le')).decode('ascii')]
        return _run(command, data=json.dumps(request, ensure_ascii=True).encode('utf-8'),
                    cancelled=cancelled,
                    timeout=self.inventory_timeout if request.get('operation') == 'voices' else self.timeout,
                    env=offline_environment(),
                    output=request.get('output'))

    def _native_request(self, request, *, output=None, cancelled=lambda: False):
        worker = Path(__file__).with_name('sapi_native_worker.py')
        executable = _binary(sys.executable)
        with tempfile.TemporaryDirectory(prefix='carr-sapi-native-', dir=Path(output).parent if output else None) as name:
            stage = Path(name)
            incoming, reply, rendered = stage / 'request.json', stage / 'reply.json', stage / 'speech.wav'
            request = {'version': 1, **request}
            if output is not None:
                request['output'] = str(rendered)
            incoming.write_bytes(json.dumps(request, ensure_ascii=False).encode('utf-8'))
            _run([executable, '-I', '-B', '-X', 'utf8', worker, incoming, reply], cancelled=cancelled,
                 timeout=self.inventory_timeout if request.get('operation') == 'voices' else self.timeout,
                 env=offline_environment(), output=rendered if output else reply)
            with reply.open('rb') as stream:
                raw = stream.read(MAX_LOG_BYTES + 1)
            if len(raw) > MAX_LOG_BYTES:
                raise EngineUnavailable('Native SAPI returned an oversized reply.')
            value = _sapi_json(raw)
            if (not isinstance(value, dict) or value.get('version') != 1
                    or value.get('adapter') != 'native-comtypes'
                    or value.get('architecture') != str(struct.calcsize('P') * 8)):
                raise EngineUnavailable('Native SAPI returned an invalid reply.')
            if output is not None:
                if value.get('status') != 'rendered':
                    raise EngineUnavailable('Native SAPI did not confirm a completed render.')
                _wave_info(rendered, cancelled=cancelled)
                _publish(rendered, output, cancelled=cancelled)
            return value

    def _native_voices(self, *, cancelled):
        result = self._native_request({'operation': 'voices'}, cancelled=cancelled)
        inventory = result.get('voices')
        if not isinstance(inventory, list) or len(inventory) > 1000:
            raise EngineUnavailable('Native SAPI returned an invalid voice inventory.')
        voices = []
        for item in inventory:
            _cancelled(cancelled)
            if not isinstance(item, dict) or any(not isinstance(item.get(field), str)
                                                for field in ('token', 'name', 'language')):
                raise EngineUnavailable('Native SAPI returned an invalid voice record.')
            if re.search(r'\bonline\b', item['name'], re.IGNORECASE):
                continue
            token = item['token']
            try:
                language = locale.windows_locale[int(item['language'].split(';')[0], 16)].replace('_', '-')
            except (KeyError, ValueError):
                continue
            voices.append({'id': token.rsplit('\\', 1)[-1], 'native_token': token, 'name': item['name'],
                           'language': language, 'version': 'native-comtypes/1',
                           'default': token.casefold() == str(result.get('default_token', '')).casefold()})
        if len(voices) == 1 and not result.get('default_token'):
            voices[0]['default'] = True
        return voices

    def voices(self, *, cancelled=lambda: False):
        _cancelled(cancelled)
        use_native = self._use_native
        if use_native:
            result = self._native_voices(cancelled=cancelled)
        else:
            try:
                result = _sapi_json(self._call({'operation': 'voices'}, cancelled=cancelled))
            except InterruptedError:
                raise
            except (EngineUnavailable, TimeoutError, OSError):
                if not self._native_fallback or find_spec('comtypes') is None:
                    raise
                result = self._native_voices(cancelled=cancelled)
                use_native = True
            else:
                if result == [] and self._native_fallback and find_spec('comtypes') is not None:
                    result = self._native_voices(cancelled=cancelled)
                    use_native = True
        if not isinstance(result, list) or len(result) > 4096:
            raise EngineUnavailable('SAPI 5 returned an invalid voice catalogue.')
        voices = []
        records = {}
        default = None
        for row in result:
            _cancelled(cancelled)
            if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip()
                                               or len(row[k]) > 2048
                                               for k in ('id', 'name', 'language', 'version')):
                raise EngineUnavailable('SAPI 5 returned an invalid voice record.')
            if (type(row.get('default', False)) is not bool
                    or not re.fullmatch('[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*', row['language'])
                    or any(ord(c) < 32 or 127 <= ord(c) < 160
                           for field in ('id', 'name', 'version') for c in row[field])):
                raise EngineUnavailable('SAPI 5 returned an invalid voice record.')
            try:
                for field in ('id', 'name', 'version'):
                    row[field].encode('utf-8')
            except UnicodeEncodeError as exc:
                raise EngineUnavailable('SAPI 5 returned an invalid voice record.') from exc
            key = self.id + ':' + hashlib.sha256(row['id'].encode('utf-8')).hexdigest()[:24]
            if key in records:
                raise EngineUnavailable('SAPI 5 returned duplicate voice identities.')
            records[key] = row
            if row.get('default') is True:
                if default is not None:
                    raise EngineUnavailable('SAPI 5 returned ambiguous default voices.')
                default = key
            voices.append(Voice(key, row['name'], (row['language'],), self.id,
                                revision=row['version']))
        _cancelled(cancelled)
        self._records, self._default, self._use_native = records, default, use_native
        return tuple(voices)

    def _record(self, voice, *, cancelled=lambda: False):
        _cancelled(cancelled)
        if not self._records:
            self.voices(cancelled=cancelled)
        if voice == self.id + ':default':
            voice = self._default
        if voice not in self._records:
            raise EngineUnavailable('Choose an installed SAPI 5 voice from the voice list.')
        return self._records[voice]

    def cache_identity(self, voice, *, cancelled=lambda: False):
        row = self._record(voice, cancelled=cancelled)
        native = 'native_token' in row
        result = {'adapter': ADAPTER_VERSION, 'engine': self.id,
                'voice': hashlib.sha256(row['id'].encode('utf-8')).hexdigest(),
                'version': row['version'], 'binary_sha256': digest_file(sys.executable if native else self.binary,
                                                                         cancelled=cancelled)}
        if native:
            # Keep persisted public voice IDs stable, but bind cached audio to
            # the full COM token, not just its potentially reused leaf name.
            result['native_token_sha256'] = hashlib.sha256(row['native_token'].encode('utf-8')).hexdigest()
            result['worker_sha256'] = digest_file(Path(__file__).with_name('sapi_native_worker.py'), cancelled=cancelled)
        return result

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        if pitch != 0:
            raise EngineUnavailable('This SAPI 5 adapter has no native pitch control; use an audio effect.')
        if rate != int(rate):
            raise ValueError('SAPI 5 speech rate is an integer from -10 to 10.')
        row, target = self._record(voice, cancelled=cancelled), _output(output)
        if language.lower().replace('_', '-').split('-')[0] != row['language'].lower().split('-')[0]:
            raise EngineUnavailable('The selected SAPI 5 voice does not advertise this language; select a matching voice.')
        with tempfile.TemporaryDirectory(prefix='.speech-', dir=target.parent) as staging:
            temporary = Path(staging) / 'speech.wav'
            if 'native_token' in row:
                self._native_request({'operation': 'render', 'token': row['native_token'], 'text': text,
                                      'rate': int(rate), 'volume': round(volume * 100), 'punctuation': False},
                                     output=temporary, cancelled=cancelled)
            else:
                result = self._call({'operation': 'speak', 'voice': row['name'], 'voice_id': row['id'], 'text': text,
                                     'output': str(temporary), 'rate': int(rate),
                                     'volume': round(volume * 100)}, cancelled=cancelled)
                response = _sapi_json(result)
                if (not isinstance(response, dict) or set(response) != {'complete', 'voice_id'}
                        or response.get('complete') is not True or response.get('voice_id') != row['id']):
                    raise EngineUnavailable('SAPI 5 did not confirm a completed render.')
            _wave_info(temporary, cancelled=cancelled)
            if cancelled():
                raise InterruptedError('Speech operation cancelled.')
            _publish(temporary, target, cancelled=cancelled)
        return target


class ESpeakEngine:
    """Optional installed eSpeak NG CLI; text is UTF-8 stdin, without SSML."""
    id = 'espeak-ng'

    def __init__(self, executable, *, timeout=300):
        self.binary, self.timeout = _binary(executable), _timeout(timeout)
        self._voices = {}

    def voices(self, *, cancelled=lambda: False):
        result = _run([self.binary, '--voices'], timeout=30, cancelled=cancelled).decode('utf-8', errors='strict')
        voices = {}
        for line in result.splitlines()[1:]:
            fields = line.split()
            if len(fields) < 5:
                continue
            language, name, token = fields[1], fields[3], fields[4]
            if not re.fullmatch('[A-Za-z0-9_+./-]+', token) or token.startswith('-'):
                continue
            key = self.id + ':' + token
            if key in voices:
                continue
            record = Voice(key, name.replace('_', ' '), (language,), self.id,
                           controls=('rate', 'pitch', 'volume'), license='Installed eSpeak NG; GPL-3.0-or-later')
            voices[key] = record
        _cancelled(cancelled)
        self._voices = voices
        if not voices:
            raise EngineUnavailable('eSpeak NG has no installed voices.')
        return tuple(self._voices.values())

    def cache_identity(self, voice, *, cancelled=lambda: False):
        _cancelled(cancelled)
        if voice not in self._voices:
            self.voices(cancelled=cancelled)
        if voice not in self._voices:
            raise EngineUnavailable('Choose an installed eSpeak NG voice.')
        return {'adapter': ADAPTER_VERSION, 'engine': self.id, 'voice': voice,
                'binary_sha256': digest_file(self.binary, cancelled=cancelled)}

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        self.cache_identity(voice, cancelled=cancelled)
        if language.lower().replace('_', '-').split('-')[0] not in {
                value.lower().replace('_', '-').split('-')[0] for value in self._voices[voice].languages}:
            raise EngineUnavailable('The selected eSpeak NG voice does not advertise this language.')
        target = _output(output)
        with tempfile.TemporaryDirectory(prefix='.speech-', dir=target.parent) as staging:
            temporary = Path(staging) / 'speech.wav'
            command = [self.binary, '-v', voice.split(':', 1)[1], '-s', str(round(175 * 2 ** (rate / 10))),
                       '-p', str(round(50 + pitch * 3)), '-a', str(round(100 * volume)),
                       '-b', '1', '-w', str(temporary), '--stdin']
            _run(command, data=text.encode('utf-8'), timeout=self.timeout,
                 cancelled=cancelled, env=offline_environment(), output=temporary)
            _wave_info(temporary, cancelled=cancelled)
            if cancelled():
                raise InterruptedError('Speech operation cancelled.')
            _publish(temporary, target, cancelled=cancelled)
        return target


class FliteEngine:
    """Basic English voices supplied by an explicitly selected FFmpeg build.

    It is a working local CPU option, not a neural or multilingual substitute.
    The generated filter contains only validated voice names and fixed paths.
    """
    id = 'flite'

    def __init__(self, ffmpeg, *, timeout=300):
        self.binary, self.timeout = _binary(ffmpeg), _timeout(timeout)
        self._voices = {}

    def voices(self, *, cancelled=lambda: False):
        message = _run([self.binary, '-hide_banner', '-nostdin', '-f', 'lavfi',
                        '-i', 'flite=list_voices=1', '-f', 'null', '-'], timeout=15,
                       env=offline_environment(), return_stderr=True,
                       cancelled=cancelled).decode('utf-8', errors='replace')
        names = re.findall(r'^\[Parsed_flite_\d+ @ [^\]]+\]\s+([A-Za-z0-9_-]{1,80})\s*$',
                           message, re.MULTILINE)
        self._voices = {self.id + ':' + name: Voice(self.id + ':' + name, 'Flite ' + name, ('en',),
                        self.id, controls=('volume',), license='Installed Flite voice/FFmpeg build terms')
                        for name in names}
        if not self._voices:
            raise EngineUnavailable('This FFmpeg build has no usable libflite voices.')
        return tuple(self._voices.values())

    def cache_identity(self, voice, *, cancelled=lambda: False):
        _cancelled(cancelled)
        if not self._voices:
            self.voices(cancelled=cancelled)
        if voice not in self._voices:
            raise EngineUnavailable('Choose an installed Flite voice.')
        return {'adapter': ADAPTER_VERSION, 'engine': self.id, 'voice': voice,
                'binary_sha256': digest_file(self.binary, cancelled=cancelled),
                'build_sha256': hashlib.sha256(_run([self.binary, '-version'], timeout=15,
                                                    cancelled=cancelled)).hexdigest()}

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        if language.lower().replace('_', '-').split('-')[0] != 'en':
            raise EngineUnavailable('These Flite voices support English only; select another local engine for this language.')
        if rate or pitch:
            raise EngineUnavailable('This Flite adapter has no native rate or pitch control; use an audio effect.')
        self.cache_identity(voice, cancelled=cancelled)
        target = _output(output)
        with tempfile.TemporaryDirectory(prefix='.speech-', dir=target.parent) as staging:
            temporary = Path(staging) / 'speech.wav'
            (Path(staging) / 'input.txt').write_text(text, encoding='utf-8')
            command = [self.binary, '-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'lavfi',
                       '-i', 'flite=textfile=input.txt:voice=' + voice.split(':', 1)[1],
                       '-af', 'volume=' + format(volume, '.8g'), '-ar', '24000', '-ac', '1',
                       '-c:a', 'pcm_s16le', '-f', 'wav', '-n', str(temporary)]
            _run(command, timeout=self.timeout, cancelled=cancelled, env=offline_environment(),
                 cwd=staging, output=temporary)
            _wave_info(temporary, cancelled=cancelled)
            if cancelled():
                raise InterruptedError('Speech operation cancelled.')
            _publish(temporary, target, cancelled=cancelled)
        return target


class PiperEngine:
    """Explicit local Piper CLI/model profile, with a reviewed asset manifest."""
    id = 'piper'

    def __init__(self, executable, manifest, *, timeout=300, verify_assets=None):
        self.binary = _binary(executable)
        self.manifest = LocalModelManifest.load(manifest, engine='piper')
        self._verify_assets = self.manifest.verify if verify_assets is None else verify_assets
        self.timeout = _timeout(timeout)
        self.model = self.manifest.settings.get('model')
        self.config = self.manifest.settings.get('config')
        try:
            self.language = speech_language(self.manifest.settings.get('language', 'en'))
        except ValueError as exc:
            raise ModelManifestError('The Piper manifest must declare a valid speech language.') from exc
        self.name = self.manifest.settings.get('name', self.manifest.model_id)
        self.cli = self.manifest.settings.get('cli', 'standalone')
        self.module_worker = Path(__file__).with_name('piper_module_worker.py') if self.cli == 'python-module' else None
        if self.cli not in ('standalone', 'python-module'):
            raise ModelManifestError('Choose the supported standalone or Python-module Piper interface.')
        self._windows_raw = self.cli == 'standalone' and sys.platform == 'win32'
        if self.cli == 'python-module':
            interpreter = self.manifest.settings.get('executable')
            if not isinstance(interpreter, str) or self.manifest.asset(interpreter) != self.binary:
                raise ModelManifestError('Python-module Piper needs the reviewed local interpreter in its manifest.')
        if not isinstance(self.model, str) or not self.model.endswith('.onnx'):
            raise ModelManifestError('Choose the manifest-listed Piper ONNX model.')
        if not isinstance(self.config, str) or not self.config.endswith('.json'):
            raise ModelManifestError('Choose the manifest-listed Piper model configuration.')
        self.manifest.asset(self.model)
        self.manifest.asset(self.config)
        base_voice_id = 'piper:' + self.manifest.manifest_sha256[:24]
        # Existing single-voice manifests keep their exact voice and cache IDs.
        if 'speaker_ids' not in self.manifest.settings:
            self._speaker_by_voice = {base_voice_id: None}
        else:
            ids = self.manifest.settings['speaker_ids']
            if (not isinstance(ids, list) or not 1 <= len(ids) <= 256
                    or any(type(i) is not int or not 0 <= i < 4096 for i in ids)
                    or len(set(ids)) != len(ids)):
                raise ModelManifestError('Piper speaker_ids must contain distinct nonnegative integer IDs.')
            self._speaker_by_voice = {f'{base_voice_id}:speaker:{i}': i for i in ids}
        self.voice_id = next(iter(self._speaker_by_voice))

    def _bundled_espeak_data(self, *, cancelled):
        """Select only a complete, reviewed sibling inventory of the runtime."""
        if not self._windows_raw or not self.binary.is_relative_to(self.manifest.root):
            return None
        relative = (self.binary.parent / 'espeak-ng-data').relative_to(self.manifest.root).as_posix()
        prefix = relative + '/'
        inventory = dict(self.manifest.files)
        listed = {name[len(prefix):] for name in inventory if name.startswith(prefix)}
        if not listed:
            if os.path.lexists(self.binary.parent / 'espeak-ng-data'):
                raise ModelManifestError('The bundled Piper data is missing from its reviewed inventory.')
            return None  # A model-only legacy profile has no bundled data to select.
        binary = self.binary.relative_to(self.manifest.root).as_posix()
        if binary not in inventory or not relative.isascii():
            raise ModelManifestError('Bundled Piper data requires its reviewed executable and an ASCII relative directory.')
        directory = self.manifest.directory(relative)
        actual = _complete_inventory(directory, self.manifest.path, cancelled=cancelled)
        if actual != listed:
            raise ModelManifestError('The bundled Piper data differs from its complete reviewed inventory.')
        return relative

    def _speaker_labels(self):
        selected = tuple(self._speaker_by_voice.values())
        if selected == (None,):
            return {}
        # Read the same bounded JSON snapshot whose bytes are bound by the
        # reviewed manifest. Do not enumerate from an unchecked replacement.
        try:
            config, digest = _read_json_snapshot(self.manifest.asset(self.config))
        except (OSError, ValueError, RecursionError) as exc:
            raise ModelManifestError('Cannot read the reviewed Piper speaker configuration.') from exc
        if digest != dict(self.manifest.files).get(self.config):
            raise ModelManifestError('The reviewed Piper speaker configuration changed.')
        count = config.get('num_speakers') if isinstance(config, dict) else None
        if type(count) is not int or not 2 <= count <= 4096 or any(i >= count for i in selected):
            raise ModelManifestError('A selected Piper speaker ID is outside the multi-speaker model.')
        mapping = config.get('speaker_id_map', {})
        if not isinstance(mapping, dict) or len(mapping) > count:
            raise ModelManifestError('Invalid Piper speaker name map.')
        labels = {}
        for name, i in mapping.items():
            if (not isinstance(name, str) or not name.strip() or len(name) > 128
                    or not name.isprintable() or type(i) is not int or not 0 <= i < count
                    or i in labels):
                raise ModelManifestError('Invalid or ambiguous Piper speaker name map.')
            labels[i] = name
        return labels

    def _description(self, voice, labels):
        speaker = self._speaker_by_voice[voice]
        name = self.name if speaker is None else f'{self.name} / {labels.get(speaker, "speaker " + str(speaker))}'
        return Voice(voice, name, (self.language,), self.id,
                     license=self.manifest.license, revision=self.manifest.revision)

    def voices(self, *, cancelled=lambda: False):
        _cancelled(cancelled)
        self._verify_assets(cancelled=cancelled)
        labels = self._speaker_labels()
        _cancelled(cancelled)
        return tuple(self._description(voice, labels) for voice in self._speaker_by_voice)

    def review_voice(self, voice, *, cancelled=lambda: False):
        identity = self.cache_identity(voice, cancelled=cancelled)
        labels = self._speaker_labels()
        _cancelled(cancelled)
        return self._description(voice, labels), identity

    def cache_identity(self, voice, *, cancelled=lambda: False):
        _cancelled(cancelled)
        if not isinstance(voice, str) or voice not in self._speaker_by_voice:
            raise EngineUnavailable('Choose the configured local Piper voice.')
        self._verify_assets(cancelled=cancelled)
        self._speaker_labels()
        _cancelled(cancelled)
        # Old standalone Ukrainian PCM may also contain reserved sequence symbols.
        adapter = ('piper-pcm-gain-6' if self.language.lower().replace('_', '-').split('-')[0] == 'uk'
                   else 'piper-pcm-gain-1')
        identity = {**self.manifest.cache_identity(), 'adapter': adapter,
                    'binary_sha256': digest_file(self.binary, cancelled=cancelled)}
        if self._windows_raw:
            identity['pcm_transport'] = 'windows-raw-wave-1'
            data_directory = self._bundled_espeak_data(cancelled=cancelled)
            if data_directory is not None:
                identity['espeak_data'] = data_directory
        speaker = self._speaker_by_voice[voice]
        if speaker is not None:
            identity['speaker_id'] = speaker
        if self.module_worker is not None:
            identity.update(adapter='piper-module-pcm-gain-2',
                            worker_sha256=digest_file(self.module_worker, cancelled=cancelled))
        _cancelled(cancelled)
        return identity

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        identity = self.cache_identity(voice, cancelled=cancelled)
        if pitch:
            raise EngineUnavailable('Piper native pitch is not exposed; use a separate audio effect.')
        if language.lower().replace('_', '-').split('-')[0] != self.language.lower().replace('_', '-').split('-')[0]:
            raise EngineUnavailable('The selected Piper model does not advertise this language.')
        target = _output(output)
        model = self.manifest.asset(self.model)
        config = self.manifest.asset(self.config)
        ukrainian = self.language.lower().replace('_', '-').split('-')[0] == 'uk'
        if ukrainian or self._windows_raw:
            # Text preparation and PCM geometry share the exact reviewed bytes.
            # Do this before creating output or starting either CLI.
            try:
                config_data, config_digest = _read_json_snapshot(config)
            except (OSError, ValueError, RecursionError) as exc:
                raise EngineUnavailable('Cannot read the reviewed Piper model configuration.') from exc
            if (not isinstance(config_data, dict)
                    or config_digest != dict(self.manifest.files).get(self.config)):
                raise EngineUnavailable('The reviewed Piper model configuration is invalid or changed.')
        if ukrainian:
            from .piper_module_worker import prepare_ukrainian_piper_request
            try:
                text = prepare_ukrainian_piper_request(text, config_data, cli=self.cli)
            except ValueError as exc:
                # The helper's messages contain no source text or local paths.
                raise EngineUnavailable(str(exc)) from exc
            _cancelled(cancelled)
        pcm_rate = None
        if self._windows_raw:
            audio = config_data.get('audio')
            pcm_rate = audio.get('sample_rate') if isinstance(audio, dict) else None
            if type(pcm_rate) is not int or not 8000 <= pcm_rate <= 192000:
                raise EngineUnavailable('The reviewed Piper configuration needs a valid PCM sample rate.')
            # OUTPUT_FILE joins input lines into one request. Preserve that
            # behavior when selecting the vendor's binary-safe raw stdout route.
            lines = text.replace('\r\n', '\n').split('\n')
            if lines[-1] == '':
                lines.pop()
            text = ' '.join(lines)
        with tempfile.TemporaryDirectory(prefix='.speech-', dir=target.parent) as staging:
            temporary = Path(staging) / 'speech.wav'
            # The original Windows CLI passes absolute model paths through a
            # narrow native API. The exact verified root is already the child cwd.
            command = [self.binary]
            environment = offline_environment()
            if self.module_worker is not None:
                command.extend(('-I', '-S', '-B', '-X', 'utf8', self.module_worker, self.language))
                environment.update(OMP_NUM_THREADS='1', OMP_THREAD_LIMIT='1', ORT_DISABLE_TELEMETRY='1',
                                   OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
            command.extend(('--model', model.relative_to(self.manifest.root).as_posix(),
                            '--config', config.relative_to(self.manifest.root).as_posix()))
            if self._windows_raw:
                command.append('--output_raw')
                if 'espeak_data' in identity:
                    command.extend(('--espeak_data', identity['espeak_data']))
            else:
                command.extend(('--output_file', temporary))
            command.extend(('--length_scale', format(2 ** (-rate / 10), '.8g')))
            speaker = self._speaker_by_voice[voice]
            if speaker is not None:
                command.extend(('--speaker', str(speaker)))
            arguments = dict(data=text.encode('utf-8'), timeout=self.timeout, cancelled=cancelled,
                             env=environment, cwd=self.manifest.root, output=temporary)
            if self._windows_raw:
                arguments['pcm_rate'] = pcm_rate
            _run(command, **arguments)
            _wave_info(temporary, cancelled=cancelled)
            if volume < 1:
                adjusted = temporary.with_name('gain.wav')
                _apply_pcm16_gain(temporary, adjusted, volume, cancelled)
                temporary = adjusted
            if self.cache_identity(voice, cancelled=cancelled) != identity:
                raise EngineUnavailable('The reviewed Piper runtime changed during synthesis.')
            _publish(temporary, target, cancelled=cancelled)
        return target


_DORDIAI_OFFLINE_BOOTSTRAP = r'''
import pathlib, runpy, sys
worker = pathlib.Path(sys.argv[1])
def offline_audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('The local dordiai-voices worker denies network and child-process execution')
sys.addaudithook(offline_audit)
sys.path.insert(0, str(worker.parent))
sys.argv = sys.argv[1:]
runpy.run_path(str(worker), run_name='__main__')
'''


class DordiaiVoicesEngine:
    """dordiai-voices JSON-lines worker protocol, observed from local source.

    A separately reviewed manifest pins the complete local installation. The
    selected interpreter and its external dependencies remain trusted software;
    the audit hook is not a hostile-code/native-library sandbox. This adapter
    never imports that code into the host or republishes voice resources.
    """
    id = 'dordiai-voices'

    def __init__(self, manifest, *, timeout=900):
        self.manifest = LocalModelManifest.load(manifest, engine=self.id)
        settings = self.manifest.settings
        if settings.get('protocol') != 'nvda-worker-jsonl-pcm24k-v1':
            raise ModelManifestError('Unsupported dordiai-voices worker protocol.')
        self.binary = _binary(self.manifest.asset(settings.get('python', 'python/python.exe')))
        self.worker = self.manifest.asset(settings.get('worker', 'nvda_worker.py'))
        self.catalog_path = self.manifest.asset(settings.get('catalog', 'models/voices/catalog.json'))
        self.runtime_root = self.worker.parent
        self.models = local_path(self.runtime_root / 'models')
        self.references = local_path(self.models / 'voices')
        if self.catalog_path != self.references / 'catalog.json':
            raise ModelManifestError('The selected catalogue does not belong to this worker model directory.')
        for filename in REQUIRED_HELPERS:
            relative = (self.runtime_root / filename).relative_to(self.manifest.root).as_posix()
            self.manifest.asset(relative)
        self.native_child = native_child_admission(self.manifest, self.models, self.references)
        self.timeout = _number(timeout, .01, 86400, 'Speech timeout')
        self._profiles = {}
        self._voice_languages = {}
        self._languages = ()

    def voices(self, *, cancelled=lambda: False):
        _cancelled(cancelled)
        self.manifest.verify(cancelled=cancelled, require_complete=True)
        bridge = Path(__file__).with_name('dordiai_discovery.py')
        command = [self.binary, '-I', '-B', '-u', bridge,
                   self.runtime_root, self.models, self.references]
        raw = _run(command, cancelled=cancelled, timeout=min(self.timeout, 30),
                   env=offline_environment(), cwd=self.runtime_root)
        try:
            discovered = parse_discovery(raw)
        except (ValueError, UnicodeError) as exc:
            raise ModelManifestError('Invalid installed dordiai-voices discovery response.') from exc
        if self.native_child is None:
            discovered = tuple((key, name, tuple(code for code in codes if code != 'ru'))
                               for key, name, codes in discovered)
            discovered = tuple(row for row in discovered if row[2])
        if not discovered:
            raise EngineUnavailable('No installed dordiai-voices profile has compatible language resources. '
                                    'Install and verify the required engine and voice packs first.')
        rows = []
        records, voice_languages = {}, {}
        for key, name, language_codes in discovered:
            identity = self.id + ':' + key
            records[identity] = key
            voice_languages[identity] = language_codes
            rows.append(Voice(identity, name, language_codes, self.id,
                              controls=('rate', 'pitch', 'volume'), license=self.manifest.license,
                              revision=self.manifest.revision))
        self.manifest.verify(cancelled=cancelled, require_complete=True)
        self._profiles, self._voice_languages = records, voice_languages
        self._languages = tuple(dict.fromkeys(code for row in rows for code in row.languages))
        return tuple(rows)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        _cancelled(cancelled)
        if not self._profiles:
            self.voices(cancelled=cancelled)
        if voice not in self._profiles:
            raise EngineUnavailable('Choose an enabled profile from the installed dordiai-voices catalogue.')
        self.manifest.verify(require_complete=True, cancelled=cancelled)
        return {**self.manifest.cache_identity(), 'adapter': DORDIAI_ADAPTER_VERSION, 'voice': voice,
                'protocol': 'nvda-worker-jsonl-pcm24k-v1', 'discovery': DISCOVERY_PROTOCOL}

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        identity = self.cache_identity(voice, cancelled=cancelled)
        code = language.lower().replace('_', '-').split('-')[0]
        if code not in self._voice_languages[voice]:
            raise EngineUnavailable('This dordiai-voices profile has no compatible installed resources '
                                    'for the selected language.')
        target = _output(output)
        # Arguments are the versioned installed worker's fixed interface, not a
        # command supplied by a script, book, scene or model response.
        command = [str(self.binary), '-I', '-B', '-u', '-c', _DORDIAI_OFFLINE_BOOTSTRAP,
                   str(self.worker), str(self.models),
                   '--reference-model', str(self.models / 'Holos'),
                   '--references', str(self.references), '--reference-engine', 'holos',
                   '--preload-language', 'mixed']
        if self.native_child is not None:
            bridge = Path(__file__).with_name('dordiai_worker.py')
            command = [str(self.binary), '-I', '-B', '-u', str(bridge), str(self.worker),
                       json.dumps(self.native_child, ensure_ascii=True, sort_keys=True),
                       *command[7:]]
        request = {'mode': 'reference', 'profile': self._profiles[voice], 'language': code,
                   'text': text, 'speed': 2 ** (rate / 10), 'stream': True,
                   'controls': {'pitch': round(50 + pitch * 3), 'timbre': 50, 'volume': round(volume * 100)},
                   'numberLanguage': 'auto', 'character': False, 'nativeProfile': code in {'en', 'ru'},
                   'nativeEnglish': False}
        if code in {'sk', 'pl', 'de', 'fr', 'da', 'it', 'es'}:
            request['nativeLocale'] = True
        elif code not in {'uk', 'en', 'ru'}:
            request.update(wideLocale=True, reportLoading=True)
        with tempfile.TemporaryDirectory(prefix='.speech-', dir=target.parent) as staging:
            temporary = Path(staging) / 'speech.wav'
            self._stream(command, request, temporary, cancelled)
            _wave_info(temporary, cancelled=cancelled)
            if cancelled():
                raise InterruptedError('Speech operation cancelled.')
            if self.cache_identity(voice, cancelled=cancelled) != identity:
                raise EngineUnavailable('The reviewed dordiai-voices runtime changed during synthesis.')
            _publish(temporary, target, cancelled=cancelled)
        return target

    def _stream(self, command, request, target, cancelled):
        _cancelled(cancelled)
        _timeout(self.timeout)
        replies = queue.Queue(maxsize=2)
        outgoing = queue.Queue(maxsize=2)
        write_errors = queue.Queue(maxsize=1)
        finished = threading.Event()
        with tempfile.TemporaryFile() as errors:
            process = start_owned_process([str(item) for item in command], stdin_pipe=True,
                stdout=subprocess.PIPE, stderr=errors,
                cwd=getattr(self, 'runtime_root', self.manifest.root), env=offline_environment())
            reader = writer = None
            primary = None
            try:
                def read_replies():
                    try:
                        while not finished.is_set():
                            line = process.stdout.readline(4 * 1024 * 1024 + 1)
                            if not line:
                                item = EngineUnavailable('dordiai-voices closed its response stream.')
                            elif len(line) > 4 * 1024 * 1024:
                                item = ValueError('dordiai-voices response exceeded its byte budget.')
                            else:
                                try:
                                    item = json.loads(line, object_pairs_hook=_unique_object)
                                except (ValueError, UnicodeError):
                                    item = ValueError('dordiai-voices returned invalid JSON.')
                            while not finished.is_set():
                                try:
                                    replies.put(item, timeout=.1)
                                    break
                                except queue.Full:
                                    continue
                            if isinstance(item, Exception):
                                break
                    except (OSError, ValueError):
                        if not finished.is_set():
                            try:
                                replies.put_nowait(EngineUnavailable('dordiai-voices response stream failed.'))
                            except queue.Full:
                                pass
                reader = None
                def write_requests():
                    while not finished.is_set():
                        try:
                            data = outgoing.get(timeout=.05)
                        except queue.Empty:
                            continue
                        try:
                            process.stdin.write(data)
                            process.stdin.flush()
                        except (OSError, ValueError):
                            try:
                                write_errors.put_nowait(EngineUnavailable('dordiai-voices request stream failed.'))
                            except queue.Full:
                                pass
                            return
                writer = None
                def send(value):
                    data = (json.dumps(value, ensure_ascii=True) + '\n').encode('ascii')
                    if len(data) > 128 * 1024:
                        raise ValueError('dordiai-voices request exceeds its byte budget.')
                    try:
                        outgoing.put_nowait(data)
                    except queue.Full as exc:
                        raise EngineUnavailable('dordiai-voices is not consuming bounded requests.') from exc
                started = time.monotonic()
                total = 0
                def checked_reply():
                    _cancelled(cancelled)
                    if time.monotonic() - started > self.timeout:
                        raise TimeoutError('dordiai-voices exceeded its per-segment time budget.')
                    if os.fstat(errors.fileno()).st_size > MAX_LOG_BYTES:
                        raise EngineUnavailable('dordiai-voices exceeded its diagnostic byte budget.')
                reader = threading.Thread(target=read_replies, daemon=True, name='dordiai-voices PCM reader')
                reader.start()
                writer = threading.Thread(target=write_requests, daemon=True, name='dordiai-voices request writer')
                writer.start()
                send(request)
                with wave.open(str(target), 'wb') as audio:
                    audio.setnchannels(1)
                    audio.setsampwidth(2)
                    audio.setframerate(24000)
                    while True:
                        try:
                            write_error = write_errors.get_nowait()
                        except queue.Empty:
                            write_error = None
                        if write_error is not None:
                            raise write_error
                        if cancelled():
                            try:
                                send({'mode': 'cancel'})
                                send({'mode': 'drop'})
                            except (OSError, EngineUnavailable):
                                pass
                            raise InterruptedError('Speech operation cancelled.')
                        if time.monotonic() - started > self.timeout:
                            raise TimeoutError('dordiai-voices exceeded its per-segment time budget.')
                        if os.fstat(errors.fileno()).st_size > MAX_LOG_BYTES:
                            raise EngineUnavailable('dordiai-voices exceeded its diagnostic byte budget.')
                        try:
                            row = replies.get(timeout=.05)
                        except queue.Empty:
                            continue
                        # The bounded queue wait can cross cancellation or the
                        # deadline before a one-shot PCM/completion response.
                        checked_reply()
                        if isinstance(row, Exception):
                            raise row
                        if not isinstance(row, dict):
                            raise ValueError('dordiai-voices response is not an object.')
                        if 'error' in row:
                            raise EngineUnavailable('dordiai-voices rejected this local speech request.')
                        if 'loadingStage' in row:
                            if 'pcm' in row or 'chunk' in row or row.get('finished'):
                                raise ValueError('Ambiguous dordiai-voices loading response.')
                            continue
                        if row.get('finished') is True:
                            if 'pcm' in row or 'chunk' in row:
                                raise ValueError('Ambiguous dordiai-voices completion response.')
                            break
                        if ('chunk' in row) == ('pcm' in row):
                            raise ValueError('Expected one dordiai-voices PCM response.')
                        if (request.get('nativeProfile') is True
                                and request.get('language') in {'en', 'ru'}
                                and (row.get('engine') != 'profile'
                                     or row.get('profile') != request.get('profile'))):
                            raise EngineUnavailable('The selected native voice route did not produce this audio; '
                                                    'fallback output was not accepted.')
                        data = row.get('chunk', row.get('pcm'))
                        if not isinstance(data, str):
                            raise ValueError('dordiai-voices PCM is not an encoded string.')
                        try:
                            pcm = base64.b64decode(data, validate=True)
                        except (ValueError, TypeError) as exc:
                            raise ValueError('Invalid dordiai-voices PCM encoding.') from exc
                        if not pcm or len(pcm) % 2:
                            raise ValueError('dordiai-voices PCM is empty or not sample-aligned.')
                        total += len(pcm)
                        if total > MAX_PCM_BYTES:
                            raise ValueError('dordiai-voices segment exceeded the PCM byte budget.')
                        audio.writeframesraw(pcm)
                        if 'pcm' in row:
                            break
                        send({'mode': 'next'})
                checked_reply()
                if not total:
                    raise ValueError('dordiai-voices produced no audio.')
            except BaseException as exc:
                primary = exc
                raise
            finally:
                finished.set()
                cleanup_failures = []
                try:
                    _stop(process)
                except BaseException as exc:
                    # The shared synchronous owner defers interrupts until its
                    # actual family is quiescent. Stream cleanup still follows.
                    cleanup_failures.append(('native family', exc))
                # Thread construction/start can fail after native admission.
                # Attempt each stopped stream even when another close fails;
                # buffered stdin can report EPIPE after native termination.
                for role, thread, name, pipe in (
                        ('writer', writer, 'stdin', process.stdin),
                        ('reader', reader, 'stdout', process.stdout)):
                    try:
                        if thread is not None and thread.ident is not None:
                            thread.join(timeout=1)
                    except BaseException as exc:
                        cleanup_failures.append((role + ' thread', exc))
                    try:
                        if thread is not None and thread.is_alive():
                            raise RuntimeError('The speech stream thread did not finish cleanup.')
                        if pipe is not None:
                            pipe.close()
                    except BaseException as exc:
                        cleanup_failures.append((name, exc))
                if cleanup_failures:
                    failure = primary if primary is not None else cleanup_failures[0][1]
                    secondary = cleanup_failures if primary is not None else cleanup_failures[1:]
                    for resource, error in secondary:
                        failure.add_note('Speech ' + resource + ' cleanup also failed: '
                                         + type(error).__name__)
                    if primary is None:
                        raise failure


class VoiceRegistry:
    def __init__(self, engines=(), *, notices=()):
        self.engines = {}
        for engine in engines:
            if engine.id in self.engines:
                raise ValueError('An engine identifier is already registered.')
            self.engines[engine.id] = engine
        self.notices = list(notices)
        self._enumeration_notices = []
        self._voices = None

    def voices(self, *, refresh=False, cancelled=lambda: False):
        _cancelled(cancelled)
        if self._voices is not None and not refresh:
            return self._voices
        result, failures = [], []
        for engine in self.engines.values():
            try:
                # Stage a complete, engine-bound inventory before publishing it.
                # A lazy adapter may fail after yielding some of its records.
                staged, seen = [], set()
                for voice in _invoke(engine.voices, cancelled=cancelled):
                    _cancelled(cancelled)
                    # Match the existing SAPI catalogue ceiling and reject the
                    # entire adapter snapshot, never truncate voice choices.
                    if len(staged) >= 4096:
                        raise ValueError('The local engine voice inventory exceeds its budget.')
                    if (not isinstance(voice, Voice) or voice.engine != engine.id
                            or not isinstance(voice.id, str)
                            or not voice.id.startswith(engine.id + ':')
                            or not voice.id.split(':', 1)[1].strip()
                            or voice.id in seen):
                        raise ValueError('The local engine returned an invalid voice identity.')
                    # Voice is frozen, but its annotations do not validate adapter data.
                    # Reject malformed or mutable fields before any UI/CLI sees the snapshot.
                    if (not isinstance(voice.name, str) or not voice.name.strip()
                            or type(voice.available) is not bool
                            or not isinstance(voice.languages, tuple)
                            or (voice.available and not voice.languages)
                            or any(not isinstance(code, str) or not code.strip() for code in voice.languages)
                            or not isinstance(voice.controls, tuple)
                            or any(not isinstance(control, str) or not control.strip() for control in voice.controls)
                            or not all(isinstance(value, str) for value in (voice.reason, voice.license, voice.revision))):
                        raise ValueError('The local engine returned invalid voice metadata.')
                    # Reject unpaired UTF-16 surrogates before publishing UI or
                    # JSON metadata. Keep valid supplementary and combining text.
                    for field in (voice.id, voice.name, voice.reason, voice.license,
                                  voice.revision, *voice.languages, *voice.controls):
                        field.encode('utf-8')
                    seen.add(voice.id)
                    staged.append(voice)
                _cancelled(cancelled)
                result.extend(staged)
            except InterruptedError:
                raise
            except (OSError, ValueError, RuntimeError, TimeoutError, TypeError):
                failures.append({'engine': engine.id, 'available': False,
                                 'reason': 'The configured local engine could not enumerate usable voices.'})
        _cancelled(cancelled)
        # Commit one complete refresh; retain configuration notices, not stale
        # enumeration failures from earlier attempts.
        previous = {id(notice) for notice in self._enumeration_notices}
        self.notices[:] = [notice for notice in self.notices if id(notice) not in previous] + failures
        self._enumeration_notices = failures
        self._voices = tuple(result)
        return self._voices

    def capabilities(self):
        voices = self.voices()
        rows = []
        for identity in self.engines:
            listed = [voice for voice in voices if voice.engine == identity]
            usable = sum(voice.available for voice in listed)
            row = {'engine': identity, 'available': bool(usable), 'voices': usable}
            if listed and not usable:
                row['reason'] = 'No usable installed voices were enumerated.'
            rows.append(row)
        return tuple(rows + self.notices)

    def _engine(self, voice):
        if not isinstance(voice, str) or ':' not in voice:
            raise ValueError('Choose a local voice identifier from the voice registry.')
        key = voice.split(':', 1)[0]
        if key not in self.engines:
            reason = next((notice['reason'].strip() for notice in self.notices
                           if isinstance(notice, dict) and notice.get('engine') == key
                           and notice.get('available') is False
                           and isinstance(notice.get('reason'), str) and notice['reason'].strip()), '')
            message = f'The local {key} engine is not installed or configured.'
            if reason:
                message += ' ' + reason
            raise EngineUnavailable(message + ' No substitute was used.')
        return self.engines[key]

    def segment_limit(self, voice, *, cancelled=lambda: False):
        _cancelled(cancelled)
        engine = self._engine(voice)
        if callable(getattr(engine, 'segment_limit', None)):
            return speech_segment_limit(engine, voice, cancelled=cancelled)
        return getattr(engine, 'max_segment_chars', None)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        return _invoke(self._engine(voice).cache_identity, voice, cancelled=cancelled)

    def synthesize_admitted(self, text, output, *, resource_lease, voice, language='en',
                            rate=0, pitch=0, volume=1, cancelled=lambda: False):
        _cancelled(cancelled)
        _request(text, language, rate, pitch, volume)
        return synthesize_with_resources(self._engine(voice), text, output,
            resource_lease=resource_lease, voice=voice, language=language, rate=rate,
            pitch=pitch, volume=volume, cancelled=cancelled)

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _cancelled(cancelled)
        _request(text, language, rate, pitch, volume)
        return self._engine(voice).synthesize(text, output, voice=voice, language=language, rate=rate,
                                             pitch=pitch, volume=volume, cancelled=cancelled)


def default_registry(*, dordiai_manifest=None, piper_executable=None, piper_manifest=None, ffmpeg=None):
    engines, notices = [], []
    if os.name == 'nt':
        root = Path(os.environ.get('SystemRoot', r'C:\Windows'))
        for identity, directory in (('sapi5', 'System32'), ('sapi5-32', 'SysWOW64')):
            binary = root / directory / 'WindowsPowerShell/v1.0/powershell.exe'
            try:
                if not binary.is_file():
                    notices.append({'engine': identity, 'available': False,
                                    'reason': 'The local SAPI 5 Windows PowerShell route is missing.'})
                    continue
                engines.append(SAPI5Engine(binary, engine_id=identity,
                                           native_fallback=identity == 'sapi5' and struct.calcsize('P') == 8))
            except (OSError, ValueError, EngineUnavailable):
                notices.append({'engine': identity, 'available': False,
                                'reason': 'The local SAPI 5 Windows PowerShell route could not be admitted.'})
    else:
        for identity in ('sapi5', 'sapi5-32'):
            notices.append({'engine': identity, 'available': False, 'reason': 'SAPI 5 requires Windows.'})
    espeak = shutil.which('espeak-ng')
    if espeak:
        engines.append(ESpeakEngine(Path(espeak).resolve()))
    else:
        notices.append({'engine': 'espeak-ng', 'available': False, 'reason': 'eSpeak NG is not installed.'})
    selected_ffmpeg = ffmpeg or shutil.which('ffmpeg')
    if selected_ffmpeg:
        engines.append(FliteEngine(Path(selected_ffmpeg).resolve()))
    if dordiai_manifest is not None:
        engines.append(DordiaiVoicesEngine(dordiai_manifest))
    else:
        notices.append({'engine': 'dordiai-voices', 'available': False,
                        'reason': 'Select a verified installed dordiai-voices manifest; voices are never bundled automatically.'})
    if piper_manifest is not None or piper_executable is not None:
        if piper_manifest is None or piper_executable is None:
            raise ValueError('Piper needs both a selected local executable and a verified model manifest.')
        engines.append(PiperEngine(piper_executable, piper_manifest))
    else:
        notices.append({'engine': 'piper', 'available': False, 'reason': 'No verified local Piper voice is configured.'})
    notices.append({'engine': 'sapi4', 'available': False,
                    'reason': 'SAPI 4 needs an explicitly verified installed 32-bit voice. Open Local engine profiles, then Review installed SAPI 4. No voice is selected automatically.'})
    return VoiceRegistry(engines, notices=notices)

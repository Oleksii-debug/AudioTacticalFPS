"""Manual handoff from reviewed media-conversion batches to local ASR.

No new decoder or runtime is introduced. The converter owns stream selection
and conversion; the transcription job owns an independent, byte-bound WAV.
Conversion provenance is inert after preparation, so reopening/restoring never
needs to open the old media job or start an engine.
"""
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath

from .audio import media_types as mt
from .audio.capture_types import integer
from .audio.ffmpeg import wav_info
from .audio.jobs import project_lock, read_json
from .audio.models import canonical
from .audio.media_conversion import MediaConversionService, read_definition, verified_results
from .transcription_state import MAX_JOB_BYTES, check_cancelled


def validate_media_provenance(receipt, row):
    """Check the typed receipt retained as provenance, not as a live path."""
    if (type(receipt) is not dict or set(receipt) != {
            'schema', 'job', 'definition_sha256', 'index', 'source',
            'stream_index', 'preset', 'processor', 'output'}
            or receipt['schema'] != 'carr-media-output/1'):
        raise ValueError('Invalid converted-audio provenance.')
    mt.identity(receipt['job'])
    mt.checksum(receipt['definition_sha256'])
    integer(receipt['index'], 'Converted item index', 1, mt.MAX_ITEMS)
    integer(receipt['stream_index'], 'Selected audio stream', 0, 65535)
    source = receipt['source']
    if type(source) is not dict or set(source) != {'name', 'bytes', 'sha256'}:
        raise ValueError('Invalid converted-audio source provenance.')
    mt.text(source['name'], 'Original media filename', 255)
    integer(source['bytes'], 'Original media bytes', 1, mt.MAX_SNAPSHOT_BYTES)
    mt.checksum(source['sha256'])
    processor = receipt['processor']
    if type(processor) is not dict or set(processor) != {'ffmpeg_sha256', 'ffprobe_sha256'}:
        raise ValueError('Invalid converted-audio processor provenance.')
    for checksum in processor.values():
        mt.checksum(checksum)
    preset = mt.ConversionPreset.from_dict(receipt['preset'])
    output = receipt['output']
    if (preset.format != 'wav' or type(output) is not dict or set(output) != {
            'path', 'bytes', 'sha256', 'codec', 'sample_rate', 'channels',
            'pcm_bits', 'decoded_frames'}):
        raise ValueError('Choose a verified converted WAV batch for transcription.')
    expected = dict(index=receipt['index'], name=source['name'], preset=receipt['preset'])
    if (output['path'] not in mt.output_names(expected)
            or output['path'] != PurePosixPath(row['relative']).name
            or output['bytes'] != row['bytes'] or output['sha256'] != row['sha256']):
        raise ValueError('Converted-audio provenance differs from the retained input.')
    integer(output['bytes'], 'Converted WAV bytes', 1, MAX_JOB_BYTES)
    mt.checksum(output['sha256'])
    for name in ('sample_rate', 'channels', 'pcm_bits'):
        if type(output[name]) is not int or output[name] != getattr(preset, name):
            raise ValueError('Converted WAV profile differs from its reviewed preset.')
    if output['codec'] != 'pcm_s%dle' % preset.pcm_bits:
        raise ValueError('Converted WAV codec differs from its reviewed preset.')
    integer(output['decoded_frames'], 'Converted PCM frames', 1, 2**63 - 1)
    # Even the smallest supported PCM RIFF container needs 44 header bytes.
    # Extra metadata/RF64 overhead is permitted; exact PCM is verified on read.
    pcm_bytes = output['decoded_frames'] * output['channels'] * (output['pcm_bits'] // 8)
    if pcm_bytes > output['bytes'] - 44:
        raise ValueError('Converted PCM frames cannot fit in the retained WAV byte count.')
    if len(canonical(receipt).encode('utf-8')) > mt.MAX_RECEIPT_BYTES:
        raise ValueError('Converted-audio provenance exceeds its receipt allowance.')
    return receipt


def verify_retained_pcm(path, receipt, *, expected_identity=None):
    output = receipt['output']
    info = wav_info(path, expected_identity=expected_identity,
                    allowed_sample_widths=(output['pcm_bits'] // 8,))
    if (info.rate, info.channels, info.frames, info.data_size) != (
            output['sample_rate'], output['channels'], output['decoded_frames'],
            output['decoded_frames'] * output['channels'] * (output['pcm_bits'] // 8)):
        raise ValueError('Converted WAV differs from its verified PCM profile.')


@dataclass(frozen=True)
class MediaTrack:
    path: Path
    receipt_json: str

    def receipt(self):
        return json.loads(self.receipt_json)


@dataclass(frozen=True)
class MediaBatch:
    job: str
    tracks: tuple[MediaTrack, ...]


def list_media_batches(library_root, *, cancelled):
    media = MediaConversionService(library_root)
    return tuple(row for row in media.jobs(cancelled=cancelled)
                 if row['status'] == 'complete' and row['completed'] == row['inputs'])


def review_media_batch(library_root, job_id, *, cancelled):
    """Use the converter's existing read-only lock and full receipt verifier."""
    check_cancelled(cancelled)
    media = MediaConversionService(library_root)
    check_cancelled(cancelled)
    job = media._job(job_id)
    check_cancelled(cancelled)
    with project_lock(job):
        check_cancelled(cancelled)
        media._current()
        check_cancelled(cancelled)
        definition = read_definition(job)
        check_cancelled(cancelled)
        raw_state = read_json(job / 'job.json', limit=mt.MAX_METADATA_BYTES)
        check_cancelled(cancelled)
        state = mt.validate_job(raw_state, definition)
        check_cancelled(cancelled)
        if state['status'] != 'complete':
            raise ValueError('Finish the selected media conversion batch before transcription.')
        receipts = verified_results(job, definition, cancelled=cancelled)
        check_cancelled(cancelled)
        if len(receipts) != state['total']:
            raise ValueError('The selected media conversion batch is incomplete.')
        tracks = []
        for receipt in receipts:
            check_cancelled(cancelled)
            output = receipt['output']
            validate_media_provenance(receipt, dict(relative=output['path'],
                bytes=output['bytes'], sha256=output['sha256']))
            check_cancelled(cancelled)
            path = job / 'results' / f"{receipt['index']:06d}" / output['path']
            verify_retained_pcm(path, receipt)
            check_cancelled(cancelled)
            tracks.append(MediaTrack(path, canonical(receipt)))
        check_cancelled(cancelled)
        current_definition = read_definition(job)
        check_cancelled(cancelled)
        if current_definition != definition:
            raise ValueError('The reviewed media conversion batch changed.')
        raw_state = read_json(job / 'job.json', limit=mt.MAX_METADATA_BYTES)
        check_cancelled(cancelled)
        current_state = mt.validate_job(raw_state, definition)
        check_cancelled(cancelled)
        if current_state != state:
            raise ValueError('The reviewed media conversion batch changed.')
        media._current()
    check_cancelled(cancelled)
    return MediaBatch(job_id, tuple(tracks))

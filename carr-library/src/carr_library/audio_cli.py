"""Headless access to the same offline studio used by the native desktop."""
from dataclasses import asdict
import json
from pathlib import Path
import signal
import sys
from threading import Event


def add_audio_arguments(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--audio-voices', action='store_true', help='List available local speech voices and compatibility notices')
    group.add_argument('--audio-script', type=Path, help='Read a local UTF-8 production script')
    group.add_argument('--audio-plan', type=Path, help='Read a validated versioned production-plan JSON file')
    group.add_argument('--audio-kx47-enroll', type=Path, nargs='+', metavar='WAV',
                       help='Create a local OpenVoice timbre profile from same-speaker WAV references')
    group.add_argument('--audio-kx47-transfer', type=Path, metavar='WAV',
                       help='Transfer a reviewed OpenVoice profile to a local carrier recording')
    group.add_argument('--audio-voice-corpus', type=Path, metavar='REVIEW',
                       help='Audit or export a reviewed local VoiceWorkshop corpus')
    parser.add_argument('--audio-preview', action='store_true', help='Print the validated production plan without generating audio')
    parser.add_argument('--audio-output', type=Path, help='Local project output/cache folder; interrupted renders can resume here')
    parser.add_argument('--voice', help='Default local voice ID from --audio-voices; role directives may override it')
    parser.add_argument('--ffmpeg', type=Path, help='Explicit installed FFmpeg executable; no download is performed')
    parser.add_argument('--dordiai-manifest', type=Path, help='Reviewed offline dordiai-voices runtime manifest')
    parser.add_argument('--piper-executable', type=Path, help='User-installed local Piper executable')
    parser.add_argument('--piper-manifest', type=Path, help='Reviewed offline Piper voice model manifest')
    parser.add_argument('--audio-kx47-root', type=Path, help='Existing local KX-47 toolkit folder')
    parser.add_argument('--audio-kx47-profile', type=Path, help='Existing OpenVoice NPZ for timbre transfer')
    parser.add_argument('--audio-corpus-root', type=Path, help='Local folder containing authorized corpus WAVs')
    parser.add_argument('--audio-corpus-speaker', help='Exact reviewed single-speaker label')
    parser.add_argument('--audio-corpus-split', type=Path, help='Existing VoiceWorkshop train/dev output folder')
    parser.add_argument('--audio-corpus-export', type=Path, help='New folder for verified VoiceWorkshop train/dev output')
    parser.add_argument('--audio-corpus-installation', type=Path, help='Existing local VoiceWorkshop toolkit')


def audio_requested(args):
    return bool(args.audio_voices or args.audio_script or args.audio_plan
                or args.audio_kx47_enroll or args.audio_kx47_transfer or args.audio_voice_corpus)


def validate_audio_arguments(args, parser):
    requested = audio_requested(args)
    if requested and (args.self_test or args.backup or args.restore or args.list_libraries or args.search is not None):
        parser.error('Choose one library or audio operation per command.')
    if args.audio_preview and not (args.audio_script or args.audio_plan):
        parser.error('--audio-preview requires --audio-script or --audio-plan.')
    if (args.audio_script or args.audio_plan) and not args.audio_preview and not args.audio_output:
        parser.error('Rendering requires --audio-output; use --audio-preview to inspect a plan first.')
    kx47 = args.audio_kx47_enroll or args.audio_kx47_transfer
    if kx47 and (not args.audio_kx47_root or not args.audio_output):
        parser.error('KX-47 requires --audio-kx47-root and a new --audio-output file.')
    if bool(args.audio_kx47_transfer) != bool(args.audio_kx47_profile):
        parser.error('Supply --audio-kx47-profile only for --audio-kx47-transfer.')
    if args.audio_kx47_root and not kx47:
        parser.error('--audio-kx47-root requires a KX-47 voice operation.')
    if args.audio_voice_corpus and (not args.audio_corpus_root or not args.audio_corpus_speaker):
        parser.error('--audio-voice-corpus requires --audio-corpus-root and --audio-corpus-speaker.')
    if bool(args.audio_corpus_export) != bool(args.audio_corpus_installation):
        parser.error('Supply both --audio-corpus-export and --audio-corpus-installation.')
    if args.audio_corpus_export and args.audio_corpus_split:
        parser.error('Choose either an existing corpus split to audit or a new folder to export.')
    if not args.audio_voice_corpus and any((args.audio_corpus_root, args.audio_corpus_speaker,
            args.audio_corpus_split, args.audio_corpus_export, args.audio_corpus_installation)):
        parser.error('VoiceWorkshop corpus options require --audio-voice-corpus.')
    if not requested and any((args.audio_output, args.voice, args.ffmpeg, args.dordiai_manifest,
                              args.piper_executable, args.piper_manifest)):
        parser.error('Audio options require --audio-voices, --audio-script or --audio-plan.')
    if bool(args.piper_executable) != bool(args.piper_manifest):
        parser.error('Supply both --piper-executable and --piper-manifest.')


def run_audio(args):
    if args.audio_voice_corpus:
        from .audio.voiceworkshop_review import audit_voiceworkshop_review, export_voiceworkshop_corpus
        stopped = Event()
        previous = signal.signal(signal.SIGINT, lambda *_: stopped.set())
        try:
            if args.audio_corpus_export:
                report = export_voiceworkshop_corpus(args.audio_voice_corpus, args.audio_corpus_root,
                    args.audio_corpus_speaker, args.audio_corpus_installation, args.audio_corpus_export,
                    ffmpeg=args.ffmpeg, cancelled=stopped.is_set)
            else:
                report = audit_voiceworkshop_review(args.audio_voice_corpus, args.audio_corpus_root,
                    args.audio_corpus_speaker, training_dir=args.audio_corpus_split, cancelled=stopped.is_set)
        except InterruptedError:
            return 130
        finally:
            signal.signal(signal.SIGINT, previous)
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0
    if args.audio_kx47_enroll or args.audio_kx47_transfer:
        return run_kx47(args)
    from .audio.engines import default_registry
    from .audio.runtime import resolve_ffmpeg
    from .audio.models import ProductionPlan
    from .audio.production import parse_script, render_project
    from .reader.narration_text import decode_json, read_document
    ffmpeg = resolve_ffmpeg(args.ffmpeg)
    registry = default_registry(ffmpeg=ffmpeg, dordiai_manifest=args.dordiai_manifest,
        piper_executable=args.piper_executable, piper_manifest=args.piper_manifest)
    if args.audio_voices:
        print(json.dumps({'voices': [asdict(v) for v in registry.voices()],
            'capabilities': registry.capabilities()}, ensure_ascii=False, indent=2))
        return 0
    if args.audio_plan:
        plan = ProductionPlan.from_dict(decode_json(read_document(args.audio_plan)))
    else:
        voice = args.voice
        if not voice and not args.audio_preview:
            available = registry.voices()
            if not available:
                raise RuntimeError('No local speech voice is available. Run --audio-voices for compatibility details.')
            voice = available[0].id
        plan = parse_script(read_document(args.audio_script).decode('utf-8-sig'), title=args.audio_script.stem,
                            voice=voice or 'sapi5:default', language=args.language or 'en')
    if args.audio_preview:
        print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2))
        return 0
    if not ffmpeg:
        raise RuntimeError('Select an installed local FFmpeg executable with --ffmpeg.')
    from .audio.jobs import RenderCancelled
    stopped = Event()
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    try:
        result = render_project(plan, args.audio_output, engine=registry, ffmpeg=Path(ffmpeg),
            cancelled=stopped.is_set,
            on_status=lambda text: print(text, file=sys.stderr, flush=True))
    except (RenderCancelled, InterruptedError) as exc:
        print(json.dumps({'status': 'cancelled', 'message': str(exc),
            'resume': 'Run the same command; verified completed chunks will be reused.'},
            ensure_ascii=False, indent=2))
        return 130
    finally:
        signal.signal(signal.SIGINT, previous)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def run_kx47(args):
    from .audio.kx47_voice_profile import create_voice_profile, transfer_voice_profile

    stopped = Event()
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    options = {'cancelled': stopped.is_set, 'progress': lambda text: print(text, file=sys.stderr, flush=True)}
    try:
        if args.audio_kx47_enroll:
            result = create_voice_profile(args.audio_kx47_root, args.audio_kx47_enroll, args.audio_output, **options)
        else:
            result = transfer_voice_profile(args.audio_kx47_root, args.audio_kx47_transfer,
                                            args.audio_kx47_profile, args.audio_output, **options)
    except InterruptedError as exc:
        print(json.dumps({'status': 'cancelled', 'message': str(exc)}, ensure_ascii=False))
        return 130
    finally:
        signal.signal(signal.SIGINT, previous)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

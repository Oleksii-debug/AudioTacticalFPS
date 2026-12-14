"""Independently identify and decode one explicitly selected local MOV/MP4 audio stream."""
import argparse
import json
from pathlib import Path

from score_video_observation import verify_selected_audio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('--media-sha256', required=True)
    parser.add_argument('--audio-stream-index', type=int, required=True,
                        help='Absolute FFprobe stream index, not audio ordinal.')
    parser.add_argument('--ffprobe', required=True, type=Path)
    parser.add_argument('--ffmpeg', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify_selected_audio(args.media, args.media_sha256, args.audio_stream_index,
                                          ffprobe=args.ffprobe, ffmpeg=args.ffmpeg),
                     ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()

"""Independent bounded-memory PCM geometry check for long MP3 fixtures."""
import subprocess
import tempfile
import wave
from pathlib import Path


def decoded_geometry(ffmpeg, path, *, rate, channels, frames, timeout=180):
    if (type(rate) is not int or rate < 1 or type(channels) is not int
            or channels not in (1, 2) or type(frames) is not int or frames < 1):
        raise ValueError('Invalid expected PCM geometry')
    # Use seekable input and output paths; MP3 stdin can retain terminal padding.
    # The temporary WAV bounds memory, preserves the actual rate/channels, and
    # lets the independent stdlib reader verify the complete decoded payload.
    with tempfile.TemporaryDirectory(prefix='res03-decode-') as directory:
        pcm = Path(directory) / 'decoded.wav'
        command = [str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-i', str(Path(path)),
                   '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 'wav', str(pcm)]
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       check=True, timeout=timeout)
        with wave.open(str(pcm), 'rb') as audio:
            actual = (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
            if actual != (rate, channels, 2, frames):
                raise ValueError(f'Decoded PCM geometry {actual} differs from expected {(rate, channels, 2, frames)}')
            size = 0
            while block := audio.readframes(65536):
                size += len(block)
            if size != frames * channels * 2:
                raise ValueError('Decoded PCM payload is incomplete')
    return {'rate': rate, 'channels': channels, 'frames': frames, 'pcm_bytes': size}

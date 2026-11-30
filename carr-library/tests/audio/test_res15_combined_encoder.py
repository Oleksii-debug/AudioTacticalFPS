"""Combined MP3/Opus admission: legacy records are readable, not executable."""
import json
from pathlib import Path
import subprocess
import wave
import pytest
from carr_library.audio.media_types import ConversionPreset
from carr_library.audio.media_worker import encoding_options
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('format,rate,channels,bitrate,match', [
    ('mp3',96000,2,192,'96000'), ('mp3',8000,1,96,'MP3 bitrate'),
    ('mp3',24000,2,192,'MP3 bitrate'), ('mp3',48000,2,33,'MP3 bitrate'),
    ('opus',48000,1,257,'256 kbit/s'), ('opus',48000,1,320,'256 kbit/s'),
])
def test_invalid_encoder_presets_stay_readable_but_are_rejected(format,rate,channels,bitrate,match):
    preset=ConversionPreset(format=format,sample_rate=rate,channels=channels,bitrate_kbps=bitrate)
    reopened=ConversionPreset.from_dict(preset.to_dict())
    assert reopened == preset
    with pytest.raises(ValueError,match=match):
        reopened.validate_encoder()
    with pytest.raises(ValueError,match=match):
        encoding_options(reopened)


@pytest.mark.parametrize('format,rate,channels,bitrate', [
    ('mp3',8000,1,64), ('mp3',24000,2,160), ('mp3',48000,2,320),
    ('opus',48000,1,256), ('opus',48000,2,320),
    ('aac',48000,2,192), ('wav',48000,2,192), ('flac',44100,1,192),
])
def test_real_encode_reopen_and_preserve_original(tmp_path,format,rate,channels,bitrate):
    runtime=resolve_ffmpeg()
    assert runtime is not None, 'Prepare the reviewed FFmpeg runtime.'
    ffmpeg=Path(runtime)
    ffprobe=ffmpeg.with_name('ffprobe.exe' if ffmpeg.suffix.lower()=='.exe' else 'ffprobe')
    source=tmp_path/'Джерело.wav'
    target=tmp_path/f'Результат.{format}'
    with wave.open(str(source),'wb') as stream:
        stream.setparams((1,2,48000,0,'NONE','not compressed'))
        stream.writeframes(b'\x11\x01'*48000)
    original=source.read_bytes()
    preset=ConversionPreset(format=format,sample_rate=rate,channels=channels,bitrate_kbps=bitrate,
                            title='Українська назва',artist='Автор',album='Альбом')
    options=encoding_options(preset)
    assert ('-write_id3v2' in options)==(format=='aac')
    subprocess.run([str(ffmpeg),'-hide_banner','-nostdin','-v','error','-n','-threads','1',
                    '-i',str(source),'-map','0:a:0','-map_metadata','-1','-map_chapters','-1',
                    *options,str(target)],check=True,capture_output=True,timeout=30)
    result=subprocess.run([str(ffprobe),'-v','error','-show_format','-show_streams','-of','json',str(target)],
                          check=True,capture_output=True,timeout=30)
    info=json.loads(result.stdout)
    assert int(info['streams'][0]['sample_rate'])==rate
    assert info['streams'][0]['channels']==channels
    if format=='aac':
        for name in ('title','artist','album'):
            assert info['format']['tags'][name]==getattr(preset,name)
    subprocess.run([str(ffmpeg),'-hide_banner','-nostdin','-v','error','-xerror','-i',str(target),
                    '-map','0:a:0','-f','null','-'],check=True,capture_output=True,timeout=30)
    assert source.read_bytes()==original

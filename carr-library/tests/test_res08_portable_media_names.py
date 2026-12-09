"""Component tests for portable names and receipt path binding."""
import json
from hashlib import sha256
from pathlib import Path
import pytest
from carr_library.audio.media_types import output_name, validate_receipt, digest, ConversionPreset
from carr_library.audio.media_conversion import verified_results

FORMATS = ('wav','flac','mp3','opus','m4a','m4b','aiff','ogg','aac','wma')
CODECS = {'wav':'pcm_s16le','flac':'flac','mp3':'mp3','opus':'opus','m4a':'aac','m4b':'aac','aiff':'pcm_s16be','ogg':'vorbis','aac':'aac','wma':'wmav2'}

def row_for(fmt='wav', name='🎵'*62+'.wav', index=1):
    return {'index':index,'name':name,'preset':ConversionPreset(format=fmt).to_dict(),
            'bytes':1,'sha256':sha256(b'x').hexdigest(),'stream_index':0,'retained':f'inputs/{index:06d}.media'}

def definition_for(row):
    return {'id':'1'*32,'processor':{'ffmpeg_sha256':'2'*64,'ffprobe_sha256':'3'*64},
            'allowance':{'disk_bytes':4*1024**2},'inputs':[row]}

def receipt_for(row, definition, name, payload=b'y'):
    fmt=row['preset']['format']
    return {'schema':'carr-media-output/1','job':definition['id'],'definition_sha256':digest(definition),
            'index':row['index'],'source':{k:row[k] for k in ('name','bytes','sha256')},'stream_index':row['stream_index'],
            'preset':row['preset'],'processor':definition['processor'],'output':{'path':name,'bytes':len(payload),'sha256':sha256(payload).hexdigest(),
            'codec':CODECS[fmt],'sample_rate':48000,'channels':2,'pcm_bits':16 if fmt in ('wav','flac','aiff') else 0,'decoded_frames':48000}}

@pytest.mark.parametrize('fmt', FORMATS)
def test_long_name_component_fits(fmt,tmp_path):
    row=row_for(fmt)
    name=output_name(row)
    assert len(name.encode('utf-8'))<=255
    assert name.startswith('000001-') and name.endswith('.'+fmt)
    assert name == f"000001-{'🎵'*((255-8-len(fmt))//4)}.{fmt}"
    (tmp_path/name).write_bytes(b'y')
    assert (tmp_path/name).read_bytes()==b'y'

@pytest.mark.parametrize('name', ['Золотий нуль 🎵.wav', 'é'*70+'.wav','a'*100+'.wav','...wav','a?b.wav'])
def test_unchanged_short_names(name):
    import re
    stem=re.sub(r'[\\/:<>"|?*\x00-\x1f\x7f]', '_', name.rsplit('.',1)[0]).strip(' .')[:70] or 'audio'
    assert output_name(row_for(name=name))==f'000001-{stem}.wav'

def test_index_preserves_uniqueness():
    assert output_name(row_for(index=1)) != output_name(row_for(index=2))

@pytest.mark.parametrize('fmt', ('wav','flac','mp3','opus','m4a'))
def test_legacy_and_new_receipt(fmt):
    row=row_for(fmt); definition=definition_for(row)
    legacy=f"000001-{'🎵'*62}.{fmt}"
    for name in (legacy, output_name(row)):
        receipt=receipt_for(row,definition,name)
        assert validate_receipt(receipt,definition,row)==receipt

@pytest.mark.parametrize('bad', ['../wrong.wav','000002-other.wav','000001-wrong.wav','/absolute.wav','000001-🎵.wav'])
def test_unregistered_receipt_rejected(bad):
    row=row_for(); definition=definition_for(row)
    with pytest.raises(ValueError):
        validate_receipt(receipt_for(row,definition,bad),definition,row)

@pytest.mark.parametrize('mode', ['valid','mismatched','extra','bad_hash'])
def test_result_binding(tmp_path,mode):
    row=row_for(); definition=definition_for(row); name=output_name(row)
    item=tmp_path/'results'/'000001'; item.mkdir(parents=True)
    original=tmp_path/'inputs'/'000001.media'; original.parent.mkdir(); original.write_bytes(b'x')
    (item/name).write_bytes(b'y' if mode!='bad_hash' else b'z')
    receipt=receipt_for(row,definition,name if mode!='mismatched' else f"000001-{'🎵'*62}.wav")
    (item/'receipt.json').write_text(json.dumps(receipt),encoding='utf-8')
    if mode=='extra': (item/'extra.wav').write_bytes(b'z')
    if mode=='valid': assert verified_results(tmp_path,definition)==(receipt,)
    else:
        with pytest.raises(ValueError): verified_results(tmp_path,definition)

@pytest.mark.parametrize('bad',[None, [], {}, 1, True])
def test_nontext_receipt_path_rejected(bad):
    row=row_for(); definition=definition_for(row)
    with pytest.raises(ValueError):
        validate_receipt(receipt_for(row,definition,bad),definition,row)

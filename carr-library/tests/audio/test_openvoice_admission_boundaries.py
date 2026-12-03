"""Synthetic language and NPZ admission boundaries; no model inference."""
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED, ZIP_BZIP2, ZIP_LZMA
import struct
import pytest
from carr_library.audio import kx47_named_voice as named
from carr_library.audio import kx47_voice_profile as profile

@pytest.mark.parametrize('value,expected', [('UK','uk'),('en_US','en-us'),('zh-Hant-TW','zh-hant-tw'),('pl','pl')])
def test_valid_ascii_locale(value, expected):
    assert named._locale(value) == expected

@pytest.mark.parametrize('value', ['uK','ſk','en-KK','en-ſs','en-ß','en-ﬃ',None,1,'', 'en-'+'x'*40])
def test_locale_does_not_normalize_non_ascii_into_language(value):
    with pytest.raises(ValueError):
        named._locale(value)

@pytest.mark.parametrize('declared', ['uK','ſk','en-KK',None,12])
def test_invalid_carrier_declaration_never_authorizes_language(declared):
    target = {'uK':'uk','ſk':'sk','en-KK':'en-kk'}.get(declared,'en')
    voice = SimpleNamespace(id='carrier:one',available=True,languages=(declared,))
    engine = SimpleNamespace(voices=lambda **_: (voice,))
    registry = SimpleNamespace(_engine=lambda _:engine, cache_identity=lambda *a,**k: {})
    with pytest.raises(named.EngineUnavailable):
        named._carrier(registry,voice.id,target,lambda:False)

@pytest.mark.parametrize('compression',[ZIP_STORED,ZIP_DEFLATED])
@pytest.mark.parametrize('generated',[False,True])
def test_valid_npz_container(tmp_path, compression, generated):
    file = tmp_path/'Голос.npz'
    with ZipFile(file,'w',compression=compression) as archive:
        archive.writestr('version.npy',b'v1')
        archive.writestr('speaker.npy',b'fixture')
    profile._check_profile(file,generated=generated)

@pytest.mark.parametrize('member',['version.npy','speaker.npy'])
@pytest.mark.parametrize('generated',[False,True])
def test_corrupt_npz_required_member(tmp_path,member,generated):
    file = tmp_path/'Голос.npz'
    with ZipFile(file,'w',compression=ZIP_STORED) as archive:
        archive.writestr('version.npy',b'v1')
        archive.writestr('speaker.npy',b'fixture')
        offset=archive.getinfo(member).header_offset
    data=bytearray(file.read_bytes())
    name_len,extra_len=struct.unpack_from('<HH',data,offset+26)
    data[offset+30+name_len+extra_len]^=1
    file.write_bytes(data)
    with pytest.raises(ValueError,match='bounded (KX-47 )?OpenVoice'):
        profile._check_profile(file,generated=generated)

@pytest.mark.parametrize('generated',[False,True])
def test_oversized_npz_before_zip_parse(tmp_path,monkeypatch,generated):
    file=tmp_path/'huge.npz'
    with file.open('wb') as stream:
        stream.truncate((8192 if generated else profile.MAX_PROFILE_BYTES)+1)
    def forbidden(*args,**kwargs):
        pytest.fail('oversized archive must not be opened')
    monkeypatch.setattr(profile,'ZipFile',forbidden)
    with pytest.raises(ValueError,match='bounded (KX-47 )?OpenVoice'):
        profile._check_profile(file,generated=generated)

@pytest.mark.parametrize('method',[99, 123])
def test_unsupported_compression_refused_at_admission(tmp_path,method):
    file=tmp_path/'unsupported.npz'
    with ZipFile(file,'w') as archive:
        archive.writestr('version.npy',b'v1')
        archive.writestr('speaker.npy',b'fixture')
    data=bytearray(file.read_bytes())
    # Local and central-directory method fields of the first required member.
    struct.pack_into('<H',data,8,method)
    central=data.index(b'PK\x01\x02')
    struct.pack_into('<H',data,central+10,method)
    file.write_bytes(data)
    with pytest.raises(ValueError,match='bounded (KX-47 )?OpenVoice'):
        profile._check_profile(file)


@pytest.mark.parametrize('compression',[ZIP_BZIP2,ZIP_LZMA])
def test_nonstandard_npz_compression_refused_before_decompression(tmp_path,compression):
    file=tmp_path/'nonstandard.npz'
    with ZipFile(file,'w',compression=compression) as archive:
        archive.writestr('version.npy',b'v1')
        archive.writestr('speaker.npy',b'fixture')
    with pytest.raises(ValueError,match='bounded (KX-47 )?OpenVoice'):
        profile._check_profile(file)


@pytest.mark.parametrize('compressed',[False,True])
@pytest.mark.parametrize('generated',[False,True])
def test_numpy_npz_roundtrip(tmp_path, compressed, generated):
    np = pytest.importorskip('numpy')
    file = tmp_path/'Голос-NumPy.npz'
    expected = np.linspace(-1,1,256,dtype=np.float32)
    save = np.savez_compressed if compressed else np.savez
    save(file,version=np.array(1,dtype=np.int32),speaker=expected)
    profile._check_profile(file,generated=generated)
    with np.load(file,allow_pickle=False) as archive:
        np.testing.assert_array_equal(archive['speaker'],expected)
        assert archive['version'].item() == 1


@pytest.mark.parametrize('generated',[False,True])
def test_legacy_extra_entries_policy_unchanged(tmp_path,generated):
    file=tmp_path/'legacy.npz'
    with ZipFile(file,'w') as archive:
        archive.writestr('version.npy',b'v1')
        archive.writestr('speaker.npy',b'fixture')
        archive.writestr('legacy-metadata.txt',b'metadata')
    if generated:
        with pytest.raises(ValueError,match='bounded KX-47'):
            profile._check_profile(file,generated=True)
    else:
        profile._check_profile(file)

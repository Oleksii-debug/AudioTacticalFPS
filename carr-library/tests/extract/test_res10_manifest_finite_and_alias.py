"""Finite portable manifest metadata and root inventory identity; no native execution."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import pytest
from carr_library.extract.ocr_runtime import OcrRuntimeError, verify_ocr_bundle


def bundle(root, models, extra=None):
    contents = {'bin/tesseract.exe': b'fixture only', 'licenses/notice.txt': b'notice'}
    contents.update({f'tessdata/{m}.traineddata': m.encode() for m in models})
    contents.update(extra or {})
    for name, value in contents.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    return dict(schema=1, target='win_amd64', executable='bin/tesseract.exe', tessdata='tessdata',
                files={name:dict(size=len(value),sha256=sha256(value).hexdigest()) for name,value in contents.items()})


def write(root, data, fragment='{}'):
    raw = (json.dumps(data, ensure_ascii=False)[:-1] + ', "provenance": ' + fragment + '}').encode()
    (root/'ocr-manifest.json').write_bytes(raw)
    return raw


def snapshot(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('library',['Бібліотека А','Knižnica B'])
@pytest.mark.parametrize('models',[('eng',),('eng','ukr','slk','osd')])
@pytest.mark.parametrize('number',['1e309','-1e309','1.7976931348623159e308','-1.7976931348623159e308','1e999999999','-1e999999999'])
@pytest.mark.parametrize('shape',['{"n":%s}','{"nested":[{"n":%s}]}'])
def test_nonfinite_exponent_rejected(tmp_path,library,models,number,shape):
    root=tmp_path/library; other=tmp_path/'Контроль'; manifest=bundle(root,models)
    write(other,bundle(other,('eng',))); control=verify_ocr_bundle(other); control_before=snapshot(other)
    good=write(root,manifest); original=verify_ocr_bundle(root)
    write(root,manifest,shape % number); bad=snapshot(root)
    with pytest.raises(OcrRuntimeError): verify_ocr_bundle(root)
    assert snapshot(root)==bad and snapshot(other)==control_before and verify_ocr_bundle(other)==control
    (root/'ocr-manifest.json').write_bytes(good)
    assert verify_ocr_bundle(root)==original


@pytest.mark.parametrize('library',['Бібліотека А','Knižnica B'])
@pytest.mark.parametrize('number',['0','-0.0','1.7976931348623157e308','-1.7976931348623157e308','5e-324','1e-9999','2.5e10'])
def test_finite_values_keep_original_identity(tmp_path,library,number):
    root=tmp_path/library; raw=write(root,bundle(root,('eng','ukr')), '{"n":%s}'%number)
    before=snapshot(root); runtime=verify_ocr_bundle(root)
    assert runtime.manifest_sha256==sha256(raw).hexdigest(); runtime.assert_unchanged()
    assert snapshot(root)==before


@pytest.mark.skipif(sys.platform!='linux',reason='case-sensitive Linux fixture for Windows portability; not native Windows')
@pytest.mark.parametrize('library',['Бібліотека А','Knižnica B'])
@pytest.mark.parametrize('alias',['OCR-MANIFEST.JSON','Ocr-Manifest.json','ocr-MANIFEST.json'])
@pytest.mark.parametrize('mode',['payload','directory','empty-directory'])
def test_manifest_root_alias_rejected(tmp_path,library,alias,mode):
    root=tmp_path/library; other=tmp_path/'Контроль'; write(other,bundle(other,('eng',))); control=snapshot(other)
    extra={alias:b'alias'} if mode=='payload' else {alias+'/notice.txt':b'alias'} if mode=='directory' else {}
    manifest=bundle(root,('eng','ukr'),extra); write(root,manifest)
    if mode=='empty-directory': (root/alias).mkdir()
    assert (root/alias).exists() and (root/'ocr-manifest.json').exists()
    before=snapshot(root)
    with pytest.raises(OcrRuntimeError): verify_ocr_bundle(root)
    assert snapshot(root)==before and snapshot(other)==control
    if mode=='payload': (root/alias).unlink()
    else:
        if mode=='directory': (root/alias/'notice.txt').unlink()
        (root/alias).rmdir()
    for name in extra: manifest['files'].pop(name)
    write(root,manifest); assert verify_ocr_bundle(root).languages==('eng','ukr')


def test_nested_manifest_basename_remains_ordinary_payload(tmp_path):
    root=tmp_path/'Бібліотека'; raw=write(root,bundle(root,('eng',),{'licenses/OCR-MANIFEST.JSON':b'notice'}))
    assert verify_ocr_bundle(root).manifest_sha256==sha256(raw).hexdigest()

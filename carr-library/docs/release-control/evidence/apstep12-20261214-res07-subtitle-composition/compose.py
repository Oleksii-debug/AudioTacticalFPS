from pathlib import Path
from hashlib import sha1,sha256
import shutil, json
root=Path('/tmp/res-apstep12'); base=root/'wheel/carr_library/transcription_subtitles.py'
raw=base.read_bytes(); original=raw.decode('utf-8')
def blob(data):
    return sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
assert blob(raw)=='43603dd0c0f15dcd360a8af68bd28ca3a4bf0a11'
def edit(s, old, new):
    assert s.count(old)==1, repr(old)
    return s.replace(old,new,1)
def readfix(s):
    s=edit(s,"    if regular(path).st_size > MAX_BYTES:\n", "    size = regular(path).st_size\n    check_cancelled(cancelled)\n    if size > MAX_BYTES:\n")
    return edit(s,"            block = stream.read(min(65536, MAX_BYTES + 1 - len(raw)))\n            if not block:\n", "            block = stream.read(min(65536, MAX_BYTES + 1 - len(raw)))\n            check_cancelled(cancelled)\n            if not block:\n")
def exportfix(s):
    s=edit(s,"    committed = False\n    try:\n        records = []\n", "    committed = False\n    primary = None\n    try:\n        records = []\n")
    return edit(s,"""    finally:
        if not committed and stage.exists():
            if jobs.file_identity(jobs.checked_directory(stage).stat())[:2] == stage_identity:
                shutil.rmtree(stage)
""", """    except BaseException as error:
        primary = error
        raise
    finally:
        if not committed:
            try:
                if os.path.lexists(stage):
                    if jobs.file_identity(jobs.checked_directory(stage).stat())[:2] != stage_identity:
                        raise ValueError('The owned subtitle export stage was replaced; preserve it for inspection.')
                    shutil.rmtree(stage)
            except Exception as cleanup_error:
                if primary is None:
                    raise
                primary.add_note('The subtitle export stage cleanup also failed; '
                                 'preserve it for inspection (' + type(cleanup_error).__name__ + ').')
""")
variants={'baseline':original,'read':readfix(original),'export':exportfix(original),'combined':exportfix(readfix(original))}
assert variants['combined']==readfix(exportfix(original))
assert blob(variants['read'].encode())=='6d510a0495c4c6231517750546b48026f0881617'
assert blob(variants['export'].encode())=='476105d6a88c7acfe8e736f89ddc361ec3092fa7'
for name,source in variants.items():
    out=root/name
    shutil.copytree(root/'wheel',out,dirs_exist_ok=True)
    target=out/'carr_library/transcription_subtitles.py'; target.write_bytes(source.encode())
    print(name,blob(target.read_bytes()),sha256(target.read_bytes()).hexdigest())

import errno
from hashlib import sha256
import shutil
import subprocess
import pytest
from carr_library.audio import media_worker as worker

@pytest.mark.parametrize('kind,read_size',[('aac',10),('wma',30),('wma',24),('wma',80),('wma',50)])
@pytest.mark.parametrize('short',[False,True])
@pytest.mark.parametrize('restore_fails',[False,True])
def test_stop_during_header_then_cursor_failure(tmp_path,kind,read_size,short,restore_fails):
    path=tmp_path/('Джерело Ω.'+kind)
    codec='aac' if kind=='aac' else 'wmav2'
    subprocess.run([shutil.which('ffmpeg'),'-hide_banner','-nostdin','-v','error','-f','lavfi','-i','sine=frequency=444:sample_rate=44100:duration=1.3','-ac','1','-c:a',codec,'-b:a','64k',str(path)],check=True,timeout=30)
    before=sha256(path.read_bytes()).digest()
    stopped=False
    target_reads=0
    later_reads=0
    restore_attempts=0
    position=7
    with path.open('rb') as raw:
        raw.seek(position)
        class Reader:
            def tell(self): return raw.tell()
            def fileno(self): return raw.fileno()
            def seek(self,offset,whence=0):
                nonlocal restore_attempts
                if offset==position and whence==0:
                    restore_attempts+=1
                    if restore_fails:
                        raise OSError(errno.EIO,'controlled restore error')
                return raw.seek(offset,whence)
            def read(self,size):
                nonlocal stopped,target_reads,later_reads
                if stopped: later_reads+=1
                data=raw.read(size)
                if size==read_size and not stopped:
                    target_reads+=1
                    stopped=True
                    if short: return data[:1]
                return data
        parser=worker.check_adts_extent if kind=='aac' else worker.check_asf_extent
        with pytest.raises(InterruptedError) as err:
            parser(Reader(),cancelled=lambda:stopped)
        if restore_fails:
            assert 'Media reader position restoration also failed: OSError' in err.value.__notes__
        else:
            assert raw.tell()==position
        assert target_reads==1 and later_reads==0 and restore_attempts==1
        raw.seek(position)
        parser(raw,cancelled=lambda:False)
        assert raw.tell()==position
    assert sha256(path.read_bytes()).digest()==before

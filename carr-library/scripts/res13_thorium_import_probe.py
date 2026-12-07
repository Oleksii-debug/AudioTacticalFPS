"""Independent Thorium 3.5.1 import qualification; not GUI playback/NVDA acceptance."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def run_owned(argv, env, timeout):
    with subprocess.Popen(argv, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as process:
        try:
            output, _ = process.communicate(timeout=timeout)
            return process.returncode, output.decode('utf-8', 'replace'), False
        except subprocess.TimeoutExpired:
            returncode = 124
            os.killpg(process.pid, signal.SIGTERM)
            try:
                output, _ = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                output, _ = process.communicate(timeout=10)
            return returncode, output.decode('utf-8', 'replace'), True

def main():
    executable = Path(sys.argv[1]).resolve(strict=True)
    root = Path(sys.argv[2]).resolve(strict=True)
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['status'] == 'PASS'
    assert manifest['source_commit'] == os.environ['GITHUB_SHA']
    rows = manifest['publications']
    assert len(rows) == 6 and len({(r['format'], r['case']) for r in rows}) == 6
    report = dict(source_commit=manifest['source_commit'], reader='Thorium',
                  pinned_version='3.5.1', binary_sha256=digest(executable),
                  physical_keyboard='NOT_RUN', actual_nvda='NOT_RUN',
                  playback='NOT_RUN', text_audio_synchronization='NOT_RUN',
                  import_results=[], status='FAIL')
    try:
        for index, row in enumerate(rows):
            assert Path(row['file']).name == row['file']
            book = (root / row['file']).resolve(strict=True)
            assert book.parent == root and book.stat().st_size == row['bytes']
            assert digest(book) == row['sha256']
            with tempfile.TemporaryDirectory(prefix='res13-thorium-') as tmp:
                home = Path(tmp)
                env = {k:v for k,v in os.environ.items()
                       if not k.startswith('ELECTRON_') and k not in ('NODE_OPTIONS','NODE_EXTRA_CA_CERTS')}
                env.update(HOME=str(home), XDG_CONFIG_HOME=str(home/'config'),
                           XDG_DATA_HOME=str(home/'data'), XDG_CACHE_HOME=str(home/'cache'),
                           LANG='C.UTF-8', LC_ALL='C.UTF-8')
                for k in ('XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_CACHE_HOME'):
                    Path(env[k]).mkdir(mode=0o700)
                argv = [str(executable), 'import', str(book)]
                code, output, timeout = run_owned(argv, env, 100)
                log_name = f'thorium-import-{index+1}.log'
                (root / log_name).write_text(output, encoding='utf-8')
                exact_success = any(line.strip() == f'import success: {book}'
                                    for line in output.splitlines())
                preserved = digest(book) == row['sha256']
                owned_files = sum(1 for f in home.rglob('*') if f.is_file() and not f.is_symlink())
                ok = code == 0 and not timeout and exact_success and preserved and owned_files > 0
                result = dict(case=row['case'], format=row['format'], file=row['file'],
                              sha256=row['sha256'], exit_code=code, timeout=timeout,
                              exact_import_receipt=exact_success, source_unchanged=preserved,
                              owned_profile_file_count=owned_files, log=log_name,
                              status='PASS' if ok else 'FAIL')
                report['import_results'].append(result)
                print(json.dumps(result), flush=True)
        if len(report['import_results']) == 6 and all(x['status']=='PASS' for x in report['import_results']):
            report['status']='PASS'
    finally:
        (root/'thorium-import-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if report['status']=='PASS' else 1

if __name__ == '__main__':
    raise SystemExit(main())

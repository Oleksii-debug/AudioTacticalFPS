"""Actual competing local publishers; no replacement, no lost stage."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys
import time

import pytest

# Standalone source qualification needs no optional runtime dependencies.
CHECKOUT_SOURCE = Path(__file__).resolve().parents[2] / 'src/carr_library/file_publication.py'
CHILD = '''
import importlib.util
from pathlib import Path
import sys
spec = importlib.util.spec_from_file_location('publication', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Path(sys.argv[5]).touch(exist_ok=False)
assert sys.stdin.readline() == 'go\\n'
try:
    getattr(module, sys.argv[2])(Path(sys.argv[3]), Path(sys.argv[4]))
except FileExistsError:
    print('collision', flush=True)
else:
    print('published', flush=True)
'''


def _publication_path():
    # ci_check --installed has already imported and verified the isolated
    # carr_library package. Both subprocesses and the retry must execute its
    # publication primitive, never the source checkout in that mode.
    package = sys.modules.get('carr_library')
    if package is not None:
        return Path(package.__file__).resolve(strict=True).with_name(
            'file_publication.py').resolve(strict=True)
    return CHECKOUT_SOURCE.resolve(strict=True)


def _run_pair(source, operation, stages, destination):
    children = []
    ready = [destination.with_name(destination.name + ".ready-" + str(i))
             for i in range(len(stages))]
    try:
        for stage, marker in zip(stages, ready):
            child = subprocess.Popen([sys.executable, '-I', '-S', '-c', CHILD,
                                      str(source), operation, str(stage), str(destination),
                                      str(marker)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding='utf-8')
            children.append(child)
        # Release only once both processes have loaded the exact primitive.
        deadline = time.monotonic() + 10
        while not all(marker.is_file() for marker in ready):
            assert time.monotonic() < deadline, 'Publisher readiness timed out'
            assert all(child.poll() is None for child in children), 'Publisher exited before readiness'
            time.sleep(0.01)
        for child in children:
            child.stdin.write('go\n')
            child.stdin.flush()
        results = []
        for child in children:
            stdout, stderr = child.communicate(timeout=10)
            assert child.returncode == 0, stderr
            results.append(stdout.strip())
        return results
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=10)
        for marker in ready:
            marker.unlink(missing_ok=True)


@pytest.mark.parametrize('kind', ['file', 'directory'])
def test_two_actual_publishers_preserve_winner_and_recover_loser(tmp_path, kind):
    source = _publication_path()
    operation = 'publish_' + kind + '_no_replace'
    stages = [tmp_path / 'підготовка α', tmp_path / 'підготовка β']
    destination = tmp_path / 'результат'
    payloads = [b'publisher A\x00' * 8192, b'publisher B\xff' * 8192]

    def payload(path):
        return path / 'дані.bin' if kind == 'directory' else path

    for stage, data in zip(stages, payloads):
        if kind == 'directory':
            stage.mkdir()
        payload(stage).write_bytes(data)
    results = _run_pair(source, operation, stages, destination)
    assert sorted(results) == ['collision', 'published']
    winner = results.index('published')
    loser = 1 - winner
    assert not stages[winner].exists()
    assert payload(destination).read_bytes() == payloads[winner]
    assert payload(stages[loser]).read_bytes() == payloads[loser]
    before = hashlib.sha256(payload(destination).read_bytes()).digest()
    # Retry uses a separate destination; the accepted output is immutable.
    retry = tmp_path / 'повтор'
    spec = importlib.util.spec_from_file_location('publication', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(FileExistsError):
        getattr(module, operation)(stages[loser], destination)
    assert payload(stages[loser]).read_bytes() == payloads[loser]
    getattr(module, operation)(stages[loser], retry)
    assert not stages[loser].exists()
    assert payload(retry).read_bytes() == payloads[loser]
    assert hashlib.sha256(payload(destination).read_bytes()).digest() == before

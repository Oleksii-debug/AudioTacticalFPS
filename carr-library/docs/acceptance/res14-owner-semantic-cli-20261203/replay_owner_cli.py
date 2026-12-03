"""Replay the owner probe's synthetic MiniLM CLI contract on Linux.

This is source qualification only. It does not execute or claim Windows CMD,
installed-wheel admission, Start Menu integration, or native NVDA acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import time
import traceback


EXPECTED_COMMIT = '46def4097562f8004662f04001fec26e809b79bf'
EXPECTED_TREE = '31c40b9d9fada7a54fb3c7f6c7fba4753dc28092'
QUERY = 'How did trains link manufacturing towns?'
ORIGINAL = 'Залізниця з’єднувала промислові міста.'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--model', required=True, type=Path)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    evidence = args.evidence.resolve(strict=True)
    work = args.work.absolute()
    report = dict(schema=1, status='FAIL', qualification='actual Linux source CLI',
                  installed_windows='NOT_RUN', actual_outer_cmd='NOT_RUN',
                  nvda='NOT_RUN', model_generation='NONE')
    started = time.monotonic()
    try:
        commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
        tree = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD^{tree}'], text=True).strip()
        assert commit == EXPECTED_COMMIT and tree == EXPECTED_TREE
        assert not subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip()
        report.update(source_commit=commit, source_tree=tree)
        work.mkdir(parents=True, exist_ok=False)
        model = work / 'model'
        shutil.copytree(args.model.resolve(strict=True), model)
        manifest = work / 'model-manifest.json'
        shutil.copyfile(args.manifest.resolve(strict=True), manifest)
        report['model_manifest_sha256'] = digest(manifest)
        sys.path[:0] = [str(source / 'src'), str(source), str(source / 'scripts')]
        runpy.run_path(str(source / 'scripts/verify_offline.py'))['deny_network']()
        report['native_kernel_network_denial'] = True

        import carr_library
        from carr_library.application import LibraryApp
        from carr_library.audio.capture_process import run_process
        from carr_library.audio.capture_types import AudioBudget
        from carr_library.semantic import APPROVED_MANIFEST, verify_model_bundle
        assert Path(carr_library.__file__).resolve() == source / 'src/carr_library/__init__.py'
        verify_model_bundle(model, manifest)
        report['model_revision'] = APPROVED_MANIFEST['revision']
        report['runtime_versions'] = {name: importlib.metadata.version(name) for name in
                                      ('fastembed', 'onnxruntime', 'numpy', 'huggingface_hub')}
        data = work / 'Бібліотека зі змістовим пошуком'
        app = LibraryApp(data)
        selected = app.create_workspace('Research')
        foreign = app.create_workspace('Foreign')
        imported = app.add_text(selected, 'Railway', ORIGINAL, edition='1924')
        app.add_text(selected, 'Botany', 'Botanists studied flowers in a garden.')
        app.add_text(foreign, 'Excluded', 'Trains linked manufacturing towns in another library.')

        # Invoke the real CLI entrypoint in a fresh isolated interpreter. The
        # Windows owner probe uses the same arguments through its actual CMD.
        child = ('import pathlib,runpy,sys; '
                 'root=pathlib.Path(sys.argv[1]).resolve(strict=True); '
                 'sys.path[:0]=[str(root/"src"),str(root)]; '
                 'sys.argv=["carr_library",*sys.argv[2:]]; '
                 'runpy.run_module("carr_library",run_name="__main__")')
        arguments = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', child, str(source),
                     '--model-dir', str(model), '--model-manifest', str(manifest),
                     '--data-dir', str(data), '--search', QUERY, '--workspace', selected,
                     '--search-mode', 'semantic', '--edition-id', imported['edition']]
        environment = {key: value for key, value in os.environ.items()
                       if not key.upper().startswith(('PYTHON', 'CARR_', 'HF_'))}
        environment.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                           ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
                           HF_HUB_DISABLE_IMPLICIT_TOKEN='1', HF_HOME=str(work / 'model-cache'),
                           XDG_CACHE_HOME=str(work / 'cache'),
                           OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
        result = run_process(arguments, cwd=work, env=environment,
                             budget=AudioBudget(timeout=180, max_log_bytes=1024 * 1024),
                             owned_tree=True)
        (evidence / 'cli.stdout.txt').write_bytes(result.stdout)
        (evidence / 'cli.stderr.txt').write_bytes(result.stderr)
        report.update(cli_returncode=result.returncode, elapsed_cli_seconds=result.elapsed,
                      stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),
                      stderr_sha256=hashlib.sha256(result.stderr).hexdigest())
        assert result.returncode == 0
        payload = json.loads(result.stdout.decode('utf-8-sig'))
        assert payload.get('query') == QUERY and payload.get('mode') == 'semantic'
        assert payload.get('notices') == []
        libraries = payload.get('libraries')
        assert isinstance(libraries, list) and len(libraries) == 1 and libraries[0]['id'] == selected
        hits = libraries[0]['results']
        assert len(hits) == 1
        hit = hits[0]
        assert hit['quote'] == ORIGINAL and hit['verified'] is True
        assert hit['edition_id'] == imported['edition'] and 'MiniLM' in hit['reason']
        verify_model_bundle(model, manifest)
        assert digest(manifest) == report['model_manifest_sha256']
        origins = {}
        for name, module in tuple(sys.modules.items()):
            if name == 'carr_library' or name.startswith('carr_library.'):
                path = getattr(module, '__file__', None)
                if path:
                    path = Path(path).resolve(strict=True)
                    assert path.is_relative_to(source / 'src/carr_library')
                    origins[name] = dict(path=str(path.relative_to(source)), sha256=digest(path))
        report.update(status='PASS', model_files_verified=9, model_unchanged=True,
                      source_modules=origins, exact_original_quote=hit['quote'],
                      actual_model_reason=hit['reason'], selected_edition_only=True,
                      selected_workspace_only=True, fallback_notices=payload['notices'])
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error), traceback=traceback.format_exc())
    report['elapsed_seconds'] = time.monotonic() - started
    report['harness_sha256'] = digest(__file__)
    with (evidence / 'acceptance.json').open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write('\n')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())

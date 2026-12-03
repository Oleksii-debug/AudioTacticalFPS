"""Prove direct owned CPython PID before any HPLT model acquisition.

The redirector counterexample uses only the current pinned standard library.
Both children use the unchanged application's owned process family implementation.
"""
from __future__ import annotations
import argparse
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import sys

HERE = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location(
    'hplt_owned_python_gate', HERE.with_name('qualify_res09_hplt_contracts.py'))
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
CHILD = ("import json,os,sys;print(json.dumps(dict(pid=os.getpid(),"
         "executable=sys.executable,prefix=sys.prefix,base_prefix=sys.base_prefix,"
         "version=list(sys.version_info[:3]))),flush=True)")


def run(args):
    gate.require(sys.platform == 'win32' and struct.calcsize('P') == 8
                 and sys.version_info[:3] == (3, 11, 18)
                 and sys.flags.isolated and sys.flags.utf8_mode and sys.dont_write_bytecode,
                 'Use exact isolated Windows x64 CPython3.11.18.')
    python = Path(sys.executable).resolve(strict=True)
    gate.require(sys.prefix == sys.base_prefix
                 and Path(sys.prefix).resolve(strict=True) == python.parent,
                 'The controller must use its complete physical interpreter.')
    product = args.product.resolve(strict=True)
    before = dict(product=gate.identity(product, gate.PRODUCT, product=True),
                  control=gate.identity(gate.CONTROL, args.control_commit))
    gate.checked_file(gate.CONTROL, 'carr-library/scripts/' + HERE.name)
    gate.absent_application()
    work, output = args.work.absolute(), args.output.absolute()
    for folder in (work, output):
        gate.require(not os.path.lexists(folder) and folder.parent.is_dir()
                     and '..' not in folder.parts
                     and not any(folder.is_relative_to(root) or root.is_relative_to(folder)
                                 for root in (product, gate.CONTROL)),
                     'Use new owned work and evidence directories outside both checkouts.')
    gate.require(not work.is_relative_to(output) and not output.is_relative_to(work),
                 'Runtime files must remain outside textual evidence.')
    output.mkdir(mode=0o700)
    work.mkdir(mode=0o700)
    first, tooling = None, None
    report = dict(schema='res09-hplt-owned-python-pid/1', status='FAIL',
                  source_before=before, model_download='NOT_RUN',
                  conversion='NOT_RUN', inference='NOT_RUN', observations=[])
    try:
        sys.path.insert(0, str(product / 'carr-library/scripts'))
        tooling = importlib.import_module('qualify_res09_hplt_source')
        gate.require(Path(tooling.__file__).resolve() ==
                     product / 'carr-library/scripts/qualify_res09_hplt_source.py',
                     'The owned process controller must come from the exact product.')
        tooling.admitted_source(product, gate.PRODUCT)
        tooling.load_setup(product)
        env = tooling.environment(work)
        report['venv_creation'] = tooling.run_command(
            [str(python), '-I', '-B', '-X', 'utf8', '-m', 'venv', '--without-pip',
             str(work / 'redirector')], output, 'create-redirector', 30, env=env)
        for label, executable, direct in (
                ('redirector', work / 'redirector/Scripts/python.exe', False),
                ('physical', python, True)):
            process = tooling.run_command(
                [str(executable), '-I', '-B', '-X', 'utf8', '-c', CHILD],
                output, label, 20, env=env)
            observed = json.loads((output / (label + '.stdout.log')).read_bytes())
            gate.require(type(observed.get('pid')) is int and observed['pid'] > 0
                         and observed.get('version') == [3, 11, 18]
                         and Path(observed['executable']).resolve(strict=True) == executable
                         and (observed['pid'] == process['pid']) is direct
                         and (observed['prefix'] == observed['base_prefix']) is direct
                         and process['owned_family_settled'] is True,
                         'The real owned launcher/interpreter PID relation differs.')
            report['observations'].append(dict(
                mode=label, process=process, interpreter=observed,
                pid_equal=observed['pid'] == process['pid']))
        report['status'] = 'PASS'
    except BaseException as error:
        first = error
        report['error'] = dict(type=type(error).__name__, message=str(error))
    finally:
        for label, operation in (
                ('owned work cleanup', lambda: shutil.rmtree(work)),
                ('source readback', lambda: (
                    gate.identity(product, gate.PRODUCT, product=True),
                    gate.identity(gate.CONTROL, args.control_commit)))):
            try:
                operation()
            except BaseException as error:
                report['status'] = 'FAIL'
                if first is None:
                    first = error
                elif first is not error:
                    first.add_note(label + ': ' + repr(error))
        try:
            if tooling is not None:
                report['loaded_product_origins'] = tooling.loaded_origins(product)
            gate.save(output / 'owned-python-pid.json', report)
        except BaseException as error:
            if first is None:
                first = error
            elif first is not error:
                first.add_note('PID evidence: ' + repr(error))
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    print(json.dumps(report, ensure_ascii=True, allow_nan=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())

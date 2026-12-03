#!/usr/bin/env python3
"""Build a separate capability-gated AVX2/FMA qualification family.

The 681 baseline, existing profiles, model settings and application stay unchanged.
Native output hashes are observations until two independent builds and real
CPU/OS, PE, ABI and affinity checks complete. This script never downloads models.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import prepare_res02_omnivoice_cpu as baseline
import res02_omnivoice_cpu_affinity as affinity
import res02_omnivoice_avx2 as avx2
from prepare_res02_omnivoice_cpu import (
    Commands, PRODUCT_COMMIT, PRODUCT_TREE, PRODUCT_SOURCE, SOURCE_PATHS,
    MIN_FREE, LOCK_PATH, digest, plain, new_directory, write_json, read_json,
    verify_repository, source_admission, load_process_helpers, download,
    extract_zip, verify_extracted, build_environment, clone_source, copy_file,
    toolchain_text, platform_rules_text, inspect_file, require_observed_runtime,
    layout_source, verify_layout, verify_zig_worker)
GIT = None


def require(value, message):
    if not value:
        raise ValueError(message)


def compile_observation(path, source, build):
    """Observe actual compiler commands, not only requested CMake options."""
    rows = read_json(path, 8 * 1024**2)
    require(type(rows) is list and 1 <= len(rows) <= 5000, 'Malformed compile command inventory.')
    selected, observed = {}, []
    for row in rows:
        require(type(row) is dict and type(row.get('command')) is str
                and type(row.get('file')) is str and type(row.get('directory')) is str,
                'Actual compile command fields are missing.')
        command = row['command']
        require(len(command.encode('utf-8')) <= 65536 and '\0' not in command,
                'Actual compile command exceeds its bound.')
        tokens = [token.strip('"') for token in command.split()]
        flags = [token for token in tokens if token.startswith('-m')]
        require(flags.count('-march=x86_64') == 1 and flags.count('-mtune=x86_64') == 1,
                'Actual compile command did not preserve the explicit baseline target.')
        for flag in flags:
            require(not (flag.startswith(('-march=', '-mtune=', '-mcpu='))
                         and flag not in ('-march=x86_64', '-mtune=x86_64')),
                    'Actual compile command selected an undeclared host CPU.')
            require(not flag.startswith(('-mavx512', '-mavxvnni', '-mavx-vnni', '-mamx'))
                    and flag not in ('-mf16c', '-mbmi2', '-mavx10.1-256', '-mavx10.1-512'),
                    'Actual compile command enabled an unadmitted vector extension.')
        file = Path(row['file']).resolve(strict=True)
        require(file.is_relative_to(source) or file.is_relative_to(build),
                'Actual compiler source escaped the two owned source/build roots.')
        relative = file.relative_to(source).as_posix() if file.is_relative_to(source) else 'build/' + file.relative_to(build).as_posix()
        if relative in ('ggml/src/ggml-cpu/arch/x86/quants.c', 'ggml/src/ggml-cpu/arch/x86/repack.cpp'):
            require(relative not in selected and all(flags.count(x) == 1 for x in ('-mavx', '-mavx2', '-mfma')),
                    'The actual vector kernels were not compiled once with exactly AVX/AVX2/FMA.')
            selected[relative] = dict(command=command, flags=flags)
        observed.append(dict(file=relative, flags=flags))
    require(len(selected) == 2, 'Both actual x86 quantization and repacking kernels are required.')
    return dict(kind='actual-avx2-compiler-observation', selected=selected,
                command_count=len(rows), commands_sha256=digest(path), flags=observed)


def compile_capability(label, *, directory, package, tools, commands, env):
    definition = avx2.definition()
    source, executable = directory / 'capability.c', package / 'capability.exe'
    copy_file(avx2.DATA / 'capability.c', source)
    argv = [str(tools['zig']), 'cc', '-target', 'x86_64-windows-gnu', '-std=c11',
            '-O2', '-Werror', '-Wall', '-Wextra', '-pedantic',
            *avx2.BASELINE_FLAGS, avx2.LINK_FLAGS, str(source), '-o', str(executable)]
    commands.run(label + '-compile-capability', argv, cwd=directory, env=env, timeout=300)
    image = inspect_file(executable)
    require(not image['dll'] and image['subsystem'] == 3,
            'The actual baseline capability observer is not a console executable.')
    binary = avx2.file_receipt(executable)
    original = commands.run(label + '-capability-before-build', [str(executable)],
                            cwd=package, env=env, timeout=15)
    observed = avx2.validate_capabilities(read_json(original, avx2.MAX_CAPABILITY_BYTES))
    require(avx2.file_receipt(executable) == binary, 'Capability observer bytes changed after execution.')
    copy_file(source, package / 'capability.c')
    receipt = dict(source=definition['capability_source'], binary=binary,
                   image=image, argv=argv, observation=observed)
    write_json(package / 'capability-before-build.json', receipt)
    return receipt


def native_command(label, mode, *, target, package, capability, layout_path,
                   control_commit, product, commands, env):
    output = commands.run(label + '-guarded-' + mode,
        [sys.executable, '-I', '-B', '-X', 'utf8', str(HERE / 'res02_omnivoice_avx2.py'),
         '--product', str(product), '--control-commit', control_commit,
         '--capability-exe', str(package / 'capability.exe'),
         '--capability-sha256', capability['binary']['sha256'],
         '--capability-bytes', str(capability['binary']['bytes']),
         '--dll', str(target), '--layout', str(layout_path), '--mode', mode,
         '--output', str(package / ('guard-' + mode))],
        cwd=package, env=env, timeout=120 if mode == 'abi' else 30)
    value = read_json(output, 4 * 1024**2)
    require(type(value) is dict and value.get('schema') == 1
            and value.get('kind') == 'omnivoice-avx2-guarded-native-observation'
            and value.get('variant') == avx2.CONTRACT['variant']
            and value.get('status') == 'GUARDED_NATIVE_PASS' and value.get('mode') == mode
            and value.get('capability_binary') == capability['binary']
            and value.get('capability_source') == avx2.CONTRACT['capability_source']
            and value.get('runtime') == avx2.file_receipt(target)
            and value.get('runtime_after') == value['runtime']
            and value.get('model_inference') == 'NOT_RUN'
            and value.get('product_profile_admission') == 'NOT_GRANTED',
            'The actual guarded native receipt differs from this explicit family.')
    avx2.validate_capabilities(value['capability'])
    write_json(package / ('guarded-' + mode + '.json'), value)
    return value['native']


def build_one(label, *, upstream, product, work, evidence, tools, lock, commands, environment, control_commit):
    directory = work / label
    directory.mkdir()
    source, build = directory / 'source', directory / 'build'
    clone_source(commands, upstream, source, lock['upstream']['commit'], environment=environment)
    clone_source(commands, upstream / 'ggml', source / 'ggml', lock['ggml']['commit'], environment=environment)
    admitted = verify_repository(source, lock['upstream']['commit'], lock['upstream']['tree'],
                                 gitlinks={'ggml': lock['ggml']['commit']})
    ggml = verify_repository(source / 'ggml', lock['ggml']['commit'], lock['ggml']['tree'])
    derivative = avx2.prepare_source(source, admitted, ggml, git=baseline.git)
    env = build_environment(list(tools.values()), GIT, directory, lock['upstream']['source_date_epoch'])
    package = evidence / label
    package.mkdir()
    capability = compile_capability(label, directory=directory, package=package,
                                    tools=tools, commands=commands, env=env)
    toolchain, rules = directory / 'toolchain.cmake', directory / 'zig-rules.cmake'
    rules.write_text(platform_rules_text(), encoding='utf-8', newline='\n')
    toolchain.write_text(toolchain_text(tools['zig'], source), encoding='utf-8', newline='\n')
    configure = [str(tools['cmake']), '-S', str(source), '-B', str(build), '-G', 'Ninja',
                 '-DCMAKE_MAKE_PROGRAM=' + str(tools['ninja']),
                 '-DCMAKE_TOOLCHAIN_FILE=' + str(toolchain), '-DGGML_SOURCE_DIR=' + str(source / 'ggml'),
                 *avx2.cmake_options()]
    commands.run(label + '-configure', configure, cwd=directory, env=env, timeout=300)
    commands.run(label + '-compile', [str(tools['cmake']), '--build', str(build),
                 '--target', 'omnivoice', '--parallel', '2'], cwd=directory, env=env, timeout=1800)
    candidates = [path for path in build.rglob('*.dll') if path.name.lower() in ('omnivoice.dll', 'libomnivoice.dll')]
    if len(candidates) != 1:
        raise ValueError('The shared build did not produce exactly one OmniVoice DLL.')
    other_dlls = [path for path in build.rglob('*.dll') if path != candidates[0]]
    if other_dlls:
        raise ValueError('The static CPU recipe produced unexpected additional DLLs.')
    compiled = compile_observation(build / 'compile_commands.json', source, build)
    write_json(package / 'compiler-observation.json', compiled)
    target = package / 'libomnivoice.dll'
    copied = copy_file(candidates[0], target)
    write_json(package / 'artifact-created.json', dict(status='CREATED_NOT_VALIDATED', **copied))
    image = inspect_file(target, exports=True)
    write_json(package / 'pe-observation.json', image)
    require_observed_runtime(image, package / 'pe-observation.json')
    layout_c, layout_exe = directory / 'abi-layout.c', package / 'abi-layout.exe'
    layout_c.write_text(layout_source(), encoding='ascii', newline='\n')
    commands.run(label + '-compile-layout', [str(tools['zig']), 'cc', '-target', 'x86_64-windows-gnu',
        '-std=c11', '-O2', '-Werror', '-Wall', '-Wextra', '-pedantic', '-I', str(source / 'src'),
        '-Wl,-Brepro,--dynamicbase,--high-entropy-va,--nxcompat,--subsystem,console,--strip-debug',
        str(layout_c), '-o', str(layout_exe)], cwd=directory, env=env, timeout=300)
    layout_image = inspect_file(layout_exe)
    if layout_image['dll'] or layout_image['subsystem'] != 3:
        raise ValueError('The layout observer is not an x64 console executable.')
    output = commands.run(label + '-layout', [str(layout_exe)], cwd=package, env=env, timeout=30)
    layout = verify_layout(read_json(output, 65536))
    write_json(package / 'abi-layout.json', layout)
    observed = native_command(label, 'abi', target=target, package=package,
        capability=capability, layout_path=package / 'abi-layout.json',
        control_commit=control_commit, product=product, commands=commands, env=env)
    if (observed.get('result') != 'NATIVE_ABI_PASS' or observed.get('runtime') != image
            or observed.get('layout') != layout or observed.get('version') != lock['upstream']['version']):
        raise ValueError('Actual native ABI receipt does not match this artifact.')
    write_json(package / 'native-abi.json', observed)
    count = native_command(label, 'affinity', target=target, package=package,
        capability=capability, layout_path=package / 'abi-layout.json',
        control_commit=control_commit, product=product, commands=commands, env=env)
    if (count.get('kind') != 'omnivoice-native-configured-cpu-count'
            or count.get('status') != 'AFFINITY_CONTRACT_PASS'
            or count.get('runtime') != copied or count.get('runtime_after') != copied
            or type(count.get('native_abi', {}).get('pid')) is not int
            or count['native_abi']['pid'] <= 0
            or {key: value for key, value in count['native_abi'].items() if key != 'pid'}
                != {key: value for key, value in observed.items() if key != 'pid'}
            or count.get('model_input') != 'ABSENT'
            or count.get('model_inference') != 'NOT_RUN'):
        raise ValueError('The actual native thread-count witness differs from this artifact.')
    write_json(package / 'native-affinity.json', count)
    write_json(package / 'source-derivative.json', derivative)
    for filename in ('backend-original.h', 'backend-affinity.h', 'backend-affinity.patch'):
        copy_file(affinity.DATA / filename, package / filename)
    copy_file(upstream / 'ggml' / avx2.CONTRACT['ggml']['path'], package / 'repack-original.cpp')
    copy_file(source / 'ggml' / avx2.CONTRACT['ggml']['path'], package / 'repack-derived.cpp')
    copy_file(avx2.DATA / 'ggml-const.patch', package / 'ggml-const.patch')
    copy_file(avx2.DATA / 'variant.json', package / 'variant.json')
    for file in ('CMakeCache.txt', 'compile_commands.json', 'build.ninja'):
        copy_file(build / file, package / file)
    copy_file(toolchain, package / 'toolchain.cmake')
    copy_file(rules, package / 'zig-rules.cmake')
    copy_file(layout_c, package / 'abi-layout.c')
    copy_file(source / 'LICENSE', package / 'LICENSE-OmniVoice.txt')
    copy_file(source / 'ggml/LICENSE', package / 'LICENSE-ggml.txt')
    if avx2.verify_source(source, admitted, ggml, git=baseline.git) != derivative:
        raise ValueError('The exact two-file derivative changed during compilation.')
    return dict(name=label, source=admitted, derivative=derivative, ggml=ggml,
                artifact=copied, image=image, native=observed, native_affinity=count,
                command_configuration=configure, capability=capability, compiler_observation=compiled,
                variant=avx2.CONTRACT['variant'])

def build(args):
    global GIT
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('The actual producer requires Windows x64.')
    if sys.version_info[:3] != (3, 11, 18):
        raise ValueError('Use the exact CPython 3.11.18 source controller.')
    if not args.allow_public_build:
        raise PermissionError('Explicitly select public third-party acquisition and build.')
    control, product, identities = source_admission(args.product, args.control_commit)
    upstream = plain(args.upstream, directory=True)
    lock = read_json(LOCK_PATH)
    derivative = avx2.definition()
    affinity_definition = affinity.definition()
    if lock.get('derivative') != {key: value for key, value in affinity_definition.items()
                                  if key != 'derived_git_blob'}:
        raise ValueError('The source lock does not select the exact affinity derivative.')
    upstream_identity = verify_repository(upstream, lock['upstream']['commit'], lock['upstream']['tree'],
                                         gitlinks={'ggml': lock['ggml']['commit']})
    ggml_identity = verify_repository(upstream / 'ggml', lock['ggml']['commit'], lock['ggml']['tree'])
    GIT = str(plain(Path(shutil.which('git') or '').absolute()))
    baseline.GIT = GIT
    if shutil.disk_usage(args.work.parent).free < MIN_FREE:
        raise OSError('The third-party build requires at least 8 GiB free runner disk.')
    work = new_directory(args.work, (control, product, upstream))
    evidence = new_directory(args.output, (control, product, upstream, work))
    command_dir = evidence / 'commands'
    command_dir.mkdir()
    deadline = time.monotonic() + args.timeout
    report = dict(schema=1, kind='res02-omnivoice-explicit-avx2-fma-producer',
                  status='IN_PROGRESS', source=identities, upstream=upstream_identity, ggml=ggml_identity,
                  source_lock=lock, source_lock_sha256=digest(LOCK_PATH), derivative=derivative,
                  variant=avx2.CONTRACT['variant'], variant_sha256=digest(avx2.DATA / 'variant.json'),
                  controller=dict(executable=sys.executable, executable_sha256=digest(sys.executable),
                                  version=sys.version, platform=platform.platform()),
                  git=dict(path=GIT, sha256=digest(GIT)), application_build_install='NOT_RUN',
                  model_inference='NOT_RUN', product_profile_admission='NOT_RUN',
                  listening='NOT_RUN', binary_reproducibility='NOT_RUN')
    write_json(evidence / 'started.json', report)
    first, tools, extracted, results, commands = None, {}, {}, [], None
    report['builds'] = results
    try:
        commands = Commands(command_dir, load_process_helpers(product), deadline)
        for name, row in lock['tools'].items():
            archive, destination = work / (name + '.zip'), work / (name + '-tool')
            downloaded = download(row, archive, deadline=min(deadline, time.monotonic() + 600))
            extracted[name] = (destination, extract_zip(archive, destination, row))
            write_json(evidence / (name + '-archive.json'), dict(source=row, observed=downloaded,
                                                               expanded=extracted[name][1]))
            tools[name] = plain(destination / row['prefix'] / row['executable'])
        environment = build_environment(list(tools.values()), GIT, work, lock['upstream']['source_date_epoch'])
        verified = commands.run('verify-zig', [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
            'verify-zig', '--product', str(product), '--control-commit', args.control_commit,
            '--archive', str(work / 'zig.zip'), '--executable', str(tools['zig'])],
            cwd=work, env=environment, timeout=120)
        compiler = read_json(verified)
        if (compiler.get('archive_sha256') != lock['tools']['zig']['sha256']
                or compiler.get('binary_sha256') != digest(tools['zig'])):
            raise ValueError('The existing verified-compiler helper rejected the selected identity.')
        report['compiler'] = compiler
        for name in ('cmake', 'ninja'):
            output = commands.run('verify-' + name, [str(tools[name]), '--version'],
                                  cwd=work, env=environment, timeout=30)
            first_line = output.read_text(encoding='utf-8').splitlines()[0].strip()
            expected = ('cmake version ' if name == 'cmake' else '') + lock['tools'][name]['version']
            if first_line != expected:
                raise ValueError('Unexpected actual ' + name + ' version.')
            report[name] = dict(path=str(tools[name]), sha256=digest(tools[name]), version=first_line)
        for label in ('build-a', 'build-b'):
            results.append(build_one(label, upstream=upstream, product=product, work=work,
                evidence=evidence, tools=tools, lock=lock, commands=commands, environment=environment,
                control_commit=args.control_commit))
            write_json(evidence / (label + '-receipt.json'), results[-1])
        report['builds'] = results
        matched = (results[0]['artifact'] == results[1]['artifact']
                   and results[0]['capability']['binary'] == results[1]['capability']['binary'])
        report['binary_reproducibility'] = 'MATCH' if matched else 'MISMATCH'
        if not matched:
            raise ValueError('The two independently located runtime or baseline capability binaries differ; both are retained.')
        for destination, inventory in extracted.values():
            verify_extracted(destination, inventory)
        if (verify_repository(product, PRODUCT_COMMIT, PRODUCT_TREE, paths=SOURCE_PATHS) != identities['product']
                or verify_repository(control, args.control_commit, paths=SOURCE_PATHS) != identities['control']
                or verify_repository(upstream, lock['upstream']['commit'], lock['upstream']['tree'],
                    gitlinks={'ggml': lock['ggml']['commit']}) != upstream_identity
                or verify_repository(upstream / 'ggml', lock['ggml']['commit'], lock['ggml']['tree']) != ggml_identity):
            raise ValueError('An original source checkout changed during qualification.')
        report['status'] = 'EXPLICIT_AVX2_FMA_BUILD_AND_GUARDED_NATIVE_ABI_PASS'
    except BaseException as error:
        first = error
        report.update(status='FAIL', error=type(error).__name__ + ': ' + str(error),
                      error_notes=list(getattr(error, '__notes__', [])))
    finally:
        report['commands'] = commands.rows if commands is not None else []
        report['completed_utc'] = datetime.now(timezone.utc).isoformat()
        try:
            write_json(evidence / 'qualification.json', report)
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Secondary final receipt failure: ' + repr(error))
    if first is not None:
        raise first
    return report

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('plan')
    worker = sub.add_parser('verify-zig')
    for command in (worker,):
        command.add_argument('--product', type=Path, required=True)
        command.add_argument('--control-commit', required=True)
        command.add_argument('--archive', type=Path, required=True)
        command.add_argument('--executable', type=Path, required=True)
    actual = sub.add_parser('build')
    actual.add_argument('--product', type=Path, required=True)
    actual.add_argument('--control-commit', required=True)
    actual.add_argument('--upstream', type=Path, required=True)
    actual.add_argument('--work', type=Path, required=True)
    actual.add_argument('--output', type=Path, required=True)
    actual.add_argument('--allow-public-build', action='store_true')
    actual.add_argument('--timeout', type=int, default=4800)
    args = parser.parse_args(argv)
    if args.action == 'plan':
        value = dict(source_lock=read_json(LOCK_PATH), variant=avx2.definition(), build='NOT_RUN', model_inference='NOT_RUN',
                     existing_profiles='UNCHANGED', application_build_install='NOT_RUN')
    elif args.action == 'verify-zig':
        value = verify_zig_worker(args.product, args.archive, args.executable, args.control_commit)
    else:
        if not 120 <= args.timeout <= 5400:
            parser.error('Choose a bounded 120–5400 second producer deadline.')
        report = build(args)
        value = dict(status=report['status'], variant=avx2.CONTRACT['variant'],
                     binary_reproducibility=report['binary_reproducibility'],
                     artifacts=[dict(name=row['name'], **row['artifact']) for row in report['builds']],
                     evidence=str(args.output), application_build_install='NOT_RUN',
                     model_inference='NOT_RUN', product_profile_admission='NOT_RUN')
    print(json.dumps(value, ensure_ascii=True, sort_keys=True))


if __name__ == '__main__':
    main()

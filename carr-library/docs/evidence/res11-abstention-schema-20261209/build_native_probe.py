"""Build only the pinned b6000 schema/grammar test utility; no model/network."""
import argparse
from pathlib import Path
import subprocess

UPSTREAM_COMMIT = '4762ad7316dcdec20016ab5985fb46a27902204d'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', type=Path, required=True,
                        help='Clean llama.cpp b6000 checkout (including common, src, vendor and ggml).')
    parser.add_argument('--output-directory', type=Path, required=True,
                        help='Separate build directory outside the upstream checkout.')
    parser.add_argument('--cc', default='gcc')
    parser.add_argument('--cxx', default='g++')
    args = parser.parse_args()
    upstream = args.upstream.resolve(strict=True)
    output = args.output_directory.resolve()
    if output.is_relative_to(upstream):
        raise SystemExit('Keep build outputs outside the clean pinned upstream checkout.')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=upstream, text=True).strip()
    dirty = subprocess.check_output(['git', 'status', '--short'], cwd=upstream, text=True)
    if head != UPSTREAM_COMMIT or dirty:
        raise SystemExit('Require clean exact llama.cpp b6000 source ' + UPSTREAM_COMMIT)
    output.mkdir(parents=True, exist_ok=True)
    build_count = subprocess.check_output(['git', 'rev-list', '--count', 'HEAD'],
                                          cwd=upstream, text=True).strip()
    ggml_object = output / 'ggml-proof.o'
    common = ['-O1', '-ffunction-sections', '-fdata-sections']
    subprocess.run([args.cc, *common, '-D_GNU_SOURCE',
        f'-DGGML_VERSION="0.0.{build_count}"', f'-DGGML_COMMIT="{UPSTREAM_COMMIT}"',
        '-Iggml/include', '-Iggml/src', '-c', 'ggml/src/ggml.c', '-o', str(ggml_object)],
        cwd=upstream, check=True)
    subprocess.run([args.cxx, '-std=c++17', *common,
        '-Icommon', '-Iinclude', '-Isrc', '-Iggml/include', '-Iggml/src', '-Ivendor',
        str(Path(__file__).with_name('native_grammar_probe.cpp').resolve()),
        'common/json-schema-to-grammar.cpp', 'common/common.cpp', 'src/llama-grammar.cpp',
        'src/llama-impl.cpp', 'src/unicode.cpp', 'src/unicode-data.cpp', str(ggml_object),
        '-Wl,--gc-sections', '-pthread', '-o', str(output / 'native-grammar-probe')],
        cwd=upstream, check=True)
    print('Built pinned native grammar test utility; no application or model was built/loaded.')


if __name__ == '__main__':
    main()

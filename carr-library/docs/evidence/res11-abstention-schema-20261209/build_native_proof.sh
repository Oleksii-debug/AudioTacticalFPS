#!/usr/bin/env bash
# Compile a character-level grammar validator. Never loads a model.
set -eu
proof_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
llama_source=$(realpath "$1")
runtime_bin=$(realpath "$2")
build_dir=$(realpath -m "$3")
test "$(git -C "$llama_source" rev-parse HEAD)" = 4762ad7316dcdec20016ab5985fb46a27902204d
mkdir -p "$build_dir"
python3 - "$llama_source" "$build_dir" <<'PY'
from pathlib import Path
import sys
source = (Path(sys.argv[1]) / 'common/common.cpp').read_text()
blocks = []
for signature in ('std::string string_join(', 'std::vector<std::string> string_split(',
                  'std::string string_repeat('):
    start = source.index(signature)
    end = source.index('\n}', start) + 2
    blocks.append(source[start:end])
(Path(sys.argv[2]) / 'common-string-helpers.cpp').write_text(
    '#include <sstream>\n#include <string>\n#include <vector>\n' + '\n\n'.join(blocks) + '\n')
PY
g++ -std=c++17 -O0 -g0 \
  -I "$llama_source/include" -I "$llama_source/src" -I "$llama_source/common" \
  -I "$llama_source/vendor" -I "$llama_source/ggml/include" \
  "$proof_dir/validate_schema.cpp" "$build_dir/common-string-helpers.cpp" \
  "$llama_source/common/json-schema-to-grammar.cpp" \
  -L "$runtime_bin" -Wl,-rpath,"$runtime_bin" -lllama \
  -o "$build_dir/validate_schema"

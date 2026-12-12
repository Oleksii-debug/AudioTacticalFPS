#!/usr/bin/env bash
# Executed only after asset acquisition, inside a fresh Linux network namespace.
set -euo pipefail

python_binary="$1"
runtime_root="$2"
evidence_root="$3"
outside_net_namespace="$4"
test "$(readlink /proc/self/ns/net)" != "$outside_net_namespace"
export RES12_OUTSIDE_NET_NAMESPACE="$outside_net_namespace"

network_receipt() {
  "$python_binary" -B - "$evidence_root/$1" <<'PY'
import json, os, pathlib, subprocess, sys
assert os.getuid() == os.geteuid() != 0, 'Actual engines must run as the ordinary runner'
status = dict(line.split(':', 1) for line in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in line)
capabilities = {key: int(status[key].strip(), 16) for key in ('CapInh','CapPrm','CapEff','CapBnd','CapAmb')}
assert not any(capabilities.values()), 'Actual inference must have no Linux capabilities'
assert status['NoNewPrivs'].strip() == '1'
interfaces = json.loads(subprocess.check_output(['ip', '-j', 'address', 'show']))
assert len(interfaces) == 1 and interfaces[0]['ifname'] == 'lo'
addresses = interfaces[0]['addr_info']
assert {row['local'] for row in addresses} <= {'127.0.0.1', '::1'}
assert any(row['local'] == '127.0.0.1' for row in addresses)
assert 'UP' in interfaces[0]['flags']
routes4 = json.loads(subprocess.check_output(['ip', '-j', '-4', 'route', 'show', 'table', 'all']))
routes6 = json.loads(subprocess.check_output(['ip', '-j', '-6', 'route', 'show', 'table', 'all']))
assert all(row.get('dev') == 'lo' and row.get('dst') != 'default' for row in routes4 + routes6)
namespace = os.readlink('/proc/self/ns/net')
assert namespace != os.environ['RES12_OUTSIDE_NET_NAMESPACE']
report = dict(status='PASS', namespace=namespace, interfaces=interfaces,
              routes4=routes4, routes6=routes6, policy='KERNEL_LOOPBACK_ONLY_NAMESPACE',
              uid=os.getuid(), gid=os.getgid(), capabilities=capabilities, no_new_privileges=True,
              attempt_measurement='NOT_MEASURED', covers='all descendants of this namespace')
pathlib.Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
PY
}

network_receipt network-before.json
mapfile -t servers < <(find "$runtime_root/runtime" -type f -name llama-server -print)
test "${#servers[@]}" = 1
server="${servers[0]}"
chmod +x "$server"
LD_LIBRARY_PATH="$(dirname "$server")" "$server" --version > "$evidence_root/llama-version.txt" 2>&1
LD_LIBRARY_PATH="$(dirname "$server")" "$server" --host 127.0.0.1 --port 18089 \
  --model "$runtime_root/model-00001-of-00002.gguf" \
  --alias qwen2.5-7b-instruct-q4_k_m --ctx-size 4096 --threads 2 \
  --n-gpu-layers 0 --temp 0 --seed 42 --n-predict 1536 \
  > "$evidence_root/server.log" 2>&1 &
server_pid=$!
cleanup() {
  exit_status=$?
  trap - EXIT
  set +e
  kill "$server_pid" 2>/dev/null
  wait "$server_pid" 2>/dev/null
  exit "$exit_status"
}
trap cleanup EXIT
for _ in $(seq 1 120); do
  kill -0 "$server_pid"
  if curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:18089/health >/dev/null; then
    break
  fi
  sleep 1
done
curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:18089/health > "$evidence_root/health.json"
export CARR_RES12_PUBLIC_PIPER_MANIFEST="$runtime_root/piper/manifest.json"
export CARR_RES12_QWEN_EVIDENCE="$evidence_root"
timeout --signal=TERM --kill-after=45s 1800s "$python_binary" -B -m pytest -q -s \
  --import-mode=importlib --junitxml="$evidence_root/qwen-graph.xml" \
  scripts/qualification/res12/qualify_qwen_piper_graph.py \
  2>&1 | tee "$evidence_root/qwen-graph.txt"
network_receipt network-after.json
kill -0 "$server_pid"
kill "$server_pid"
server_status=0
wait "$server_pid" || server_status=$?
test "$server_status" = 0 || test "$server_status" = 143
trap - EXIT
test ! -e "/proc/$server_pid"
"$python_binary" -B - "$evidence_root/owned-server-stopped.json" "$server_status" <<'PY'
import json, pathlib, sys
pathlib.Path(sys.argv[1]).write_text(json.dumps({'status':'PASS', 'owned_server_stopped':True,
                                              'exitcode':int(sys.argv[2])}) + '\n')
PY

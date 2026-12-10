#!/usr/bin/env bash
# After dependency admission: no model/runtime acquisition or inference here.
set -euo pipefail
python_binary="$1"
evidence_root="$2"
outside_net_namespace="$3"
test "$(readlink /proc/self/ns/net)" != "$outside_net_namespace"
export RES12_OUTSIDE_NET_NAMESPACE="$outside_net_namespace"

network_receipt() {
  "$python_binary" -B - "$evidence_root/$1" <<'PY'
import json, os, pathlib, subprocess, sys
assert os.getuid() == os.geteuid() != 0
status = dict(line.split(':', 1) for line in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in line)
capabilities = {key: int(status[key].strip(), 16) for key in ('CapInh','CapPrm','CapEff','CapBnd','CapAmb')}
assert not any(capabilities.values()) and status['NoNewPrivs'].strip() == '1'
interfaces = json.loads(subprocess.check_output(['ip', '-j', 'address', 'show']))
assert len(interfaces) == 1 and interfaces[0]['ifname'] == 'lo'
assert {row['local'] for row in interfaces[0]['addr_info']} <= {'127.0.0.1', '::1'}
routes4 = json.loads(subprocess.check_output(['ip', '-j', '-4', 'route', 'show', 'table', 'all']))
routes6 = json.loads(subprocess.check_output(['ip', '-j', '-6', 'route', 'show', 'table', 'all']))
assert all(row.get('dev') == 'lo' and row.get('dst') != 'default' for row in routes4 + routes6)
assert os.readlink('/proc/self/ns/net') != os.environ['RES12_OUTSIDE_NET_NAMESPACE']
report = dict(status='PASS', namespace=os.readlink('/proc/self/ns/net'), interfaces=interfaces,
              routes4=routes4, routes6=routes6, policy='KERNEL_LOOPBACK_ONLY_NAMESPACE',
              uid=os.getuid(), gid=os.getgid(), capabilities=capabilities, no_new_privileges=True,
              covers='all descendants of this namespace', model_inference='NOT_RUN')
pathlib.Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
PY
}

network_receipt network-before.json
timeout --signal=TERM --kill-after=45s 900s "$python_binary" -B scripts/ci_check.py \
  scripts/qualification/res12/qualify_retained_actual_payload.py \
  2>&1 | tee "$evidence_root/replay.txt"
network_receipt network-after.json

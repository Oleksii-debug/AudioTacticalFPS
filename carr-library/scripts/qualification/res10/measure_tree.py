"""Linux sampled process-tree RSS for a source-only qualification command.

RSS includes shared pages in each process; samples may miss short-lived peaks.
No private paths or process command lines are recorded.
"""
import json
from pathlib import Path
import subprocess
import sys
import time


def snapshot(proc=Path('/proc')):
    rows = {}
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            fields = {}
            for line in (entry / 'status').read_text(encoding='ascii', errors='replace').splitlines():
                key, _, value = line.partition(':')
                if key in ('PPid', 'VmRSS'):
                    fields[key] = value.strip().split()
            if 'PPid' in fields:
                rss = fields.get('VmRSS', ['0', 'kB'])
                if len(rss) != 2 or rss[1] != 'kB':
                    continue
                rows[int(entry.name)] = (int(fields['PPid'][0]), int(rss[0]) * 1024)
        except (OSError, ValueError, IndexError):
            # A process can exit between enumeration and reading status.
            continue
    return rows


def tree_usage(rows, root):
    if root not in rows:
        return 0, 0
    children = {}
    for pid, (parent, _) in rows.items():
        children.setdefault(parent, []).append(pid)
    seen = set()
    todo = [root]
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        todo.extend(children.get(pid, ()))
    return sum(rows[pid][1] for pid in seen), len(seen)


def measure(output, command):
    if not sys.platform.startswith('linux') or not command:
        raise ValueError('Linux and an explicit command are required')
    started = time.monotonic()
    report = {'samples': 0, 'peak_sampled_tree_rss_bytes': 0, 'peak_process_count': 0,
              'interval_seconds': 0.5,
              'memory_scope': 'sampled sum of RSS of live descendants and root; shared pages may be counted repeatedly; short-lived or reparented processes may be missed'}
    with Path(output).open('x', encoding='utf-8') as stream:
        process = subprocess.Popen(command)
        try:
            while True:
                rss, count = tree_usage(snapshot(), process.pid)
                if count:
                    report['samples'] += 1
                    report['peak_sampled_tree_rss_bytes'] = max(report['peak_sampled_tree_rss_bytes'], rss)
                    report['peak_process_count'] = max(report['peak_process_count'], count)
                rc = process.poll()
                if rc is not None:
                    break
                time.sleep(report['interval_seconds'])
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait()
            report.update(exit_code=process.returncode, elapsed_seconds=round(time.monotonic()-started, 3))
            stream.write(json.dumps(report, indent=2) + '\n')
    if not report['samples'] or not report['peak_sampled_tree_rss_bytes']:
        raise RuntimeError('No usable RSS samples')
    return rc


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit('usage: measure_tree.py OUTPUT.json COMMAND [ARG ...]')
    raise SystemExit(measure(sys.argv[1], sys.argv[2:]))

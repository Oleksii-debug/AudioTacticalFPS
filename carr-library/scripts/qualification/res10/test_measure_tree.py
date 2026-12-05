"""Unit and actual process checks for the opt-in RSS sampler."""
import json
import sys

import pytest

from scripts.qualification.res10.measure_tree import measure, snapshot, tree_usage


def test_snapshot_handles_missing_and_malformed_processes(tmp_path):
    for pid, status in {
        '10': 'PPid:\t1\nVmRSS:\t100 kB\n',
        '11': 'PPid:\t10\nVmRSS:\t200 kB\n',
        '12': 'PPid:\t11\nVmRSS:\t300 kB\n',
        '20': 'PPid:\t1\nVmRSS:\t900 kB\n',
        '30': 'PPid:\tbroken\nVmRSS:\t9 kB\n',
        '40': 'PPid:\t1\nVmRSS:\t8 MB\n',
        '50': None,
        'self': 'PPid:\t1\nVmRSS:\t999 kB\n',
    }.items():
        folder = tmp_path / pid
        folder.mkdir()
        if status is not None:
            (folder / 'status').write_text(status, encoding='ascii')
    rows = snapshot(tmp_path)
    assert rows == {10: (1, 100*1024), 11: (10, 200*1024),
                    12: (11, 300*1024), 20: (1, 900*1024)}
    assert tree_usage(rows, 10) == (600*1024, 3)
    assert tree_usage(rows, 11) == (500*1024, 2)
    assert tree_usage(rows, 999) == (0, 0)


def test_tree_cycle_does_not_double_count():
    assert tree_usage({1: (2, 100), 2: (1, 200)}, 1) == (300, 2)


@pytest.mark.skipif(not sys.platform.startswith('linux'), reason='Linux procfs profile')
def test_real_child_exit_and_sampled_descendant(tmp_path):
    result = tmp_path / 'rss.json'
    program = ("import subprocess,sys,time;"
               "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(2)']);"
               "p.wait();sys.exit(7)")
    assert measure(result, [sys.executable, '-c', program]) == 7
    evidence = json.loads(result.read_text(encoding='utf-8'))
    assert evidence['exit_code'] == 7
    assert evidence['peak_process_count'] >= 2
    assert evidence['peak_sampled_tree_rss_bytes'] > 0
    assert evidence['samples'] >= 2
    with pytest.raises(FileExistsError):
        measure(result, [sys.executable, '-c', 'raise AssertionError'])

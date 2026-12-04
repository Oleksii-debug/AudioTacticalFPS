"""Keep the shipped Windows command file usable by native CMD."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "packaging" / "ResearchLibrary.cmd"


def test_shipped_command_launcher_preserves_windows_line_endings():
    raw = LAUNCHER.read_bytes()
    assert raw.startswith(b"@echo off\r\n")
    assert raw.endswith(b"\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert b"\r" not in raw.replace(b"\r\n", b"")
    assert b"\\r\\n" not in raw

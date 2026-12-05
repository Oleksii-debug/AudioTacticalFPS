"""Command-line entry for the installed local OmniVoice toolkit service."""
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / 'src'
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))

from carr_library.audio.omnivoice_avx2_setup import main, prepare, required_disk_bytes


if __name__ == '__main__':
    main()

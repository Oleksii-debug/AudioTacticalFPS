"""Select existing source-ownership cases for native Windows qualification."""
import os

import pytest

from tests.audio.test_res08_playback_source import (
    test_unchanged_source_keeps_bounded_playback,
)

if os.name == 'nt':
    # The original ownership suite defines this native counterpart only on Windows.
    from tests.audio.test_res08_playback_source import (
        test_windows_payload_handle_excludes_writers_until_stop,
    )


pytestmark = pytest.mark.skipif(
    os.name != 'nt',
    reason='Windows-only PCM source gate; POSIX ownership is covered by the original suite.',
)

# Explicit local FFmpeg FULL preparation

The setup helper reuses the application's pinned FFmpeg 9.1 FULL archive and its existing verifier/preparer. The current dependency locks remain separate: 18 core packages and 54 semantic packages. Preparing audio files does not add speech/music models or silently change library engine registrations.

## Review the plan first

`SetupLocalAudio.cmd` and the supplied `tools/audio-setup/setup_local_audio.py` expose the same selected archive and output choices. Without an action flag the Python helper only prints its plan. Interactive preparation requires the exact confirmation `YES`.

The pinned archive is 264,268,459 bytes with SHA-256:

```text
f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48
```

Its source lock must match the current `carr_library.audio.runtime` constants. Retain the complete verified runtime, ffprobe, licenses and documentation.

## Two explicit preparation modes

**Native verification** keeps the existing `--destination` / `--prepare` route. It prepares the exact archive and executes the fixed version/filter checks through the current native process owner. For example, from a supplied application directory:

```powershell
.venv\Scripts\python.exe -I -B -X utf8 tools\audio-setup\setup_local_audio.py --archive C:\Inputs\ffmpeg-9.1-full_build.zip --destination C:\LocalRuntimes\VerifiedAudio --library-root C:\Research --prepare
```

**File-only preparation** uses `--output` or `--files-only`. It authenticates and prepares the pinned files without executing FFmpeg. A plan-only example is:

```powershell
.venv\Scripts\python.exe -I -B -X utf8 tools\audio-setup\setup_local_audio.py --output C:\LocalRuntimes\PreparedAudio
```

Add `--interactive --archive C:\Inputs\ffmpeg-9.1-full_build.zip` for explicit preparation from that existing archive, or `--download` for explicit acquisition of the one pinned archive. `--download` cannot be combined with `--archive`; `--prepare` cannot be combined with the file-only mode. Destination/output locations must be new and outside the installation and selected library.

The file-only result reports native execution as NOT_RUN. It is not equivalent to the native verification result. To use prepared files, explicitly select the verified `runtime/ffmpeg.exe` through Audio Studio's existing runtime chooser. Audio operations perform their ordinary runtime checks again.

## Interruption and acceptance

Only the bounded pinned publisher source is used. The desktop never starts a download merely by opening a library. An interrupted operation cannot replace an existing destination or turn incomplete preparation into an engine registration. An intact archive may be reused with a new output location.

The download loop checks its 600-second allowance after each buffered read; one in-flight socket read retains its 15-second timeout. The helper holds the current installation lease where applicable. It does not grant redistribution rights or contain private models.

The required setup, source-lock, bundle and installed-helper suites cover synthetic archives, exact inventory and both explicit modes. Prior source-specific results stay historical; the delivery record reports actual execution of the final composed source. Real local acquisition, native audio behavior and private distribution have their own evidence.

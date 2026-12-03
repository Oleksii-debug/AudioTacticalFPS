# Local audio setup

Open **Setup.cmd** after extracting the complete Windows package. Once the
application is installed, Setup offers the reviewed FFmpeg audio component.
Type **YES** or **ТАК** to download and prepare it. Press Enter to skip that
download. If you skip it or the connection fails, open **SetupLocalAudio.cmd**
in the same program folder later.

The prompt names the component, publisher host, download size and local
destination. The exact source identity is available with **--details**.
The application does not send documents, recordings, voices or credentials.
This step does not download speech or music models.

After successful verification, open **ResearchLibrary.cmd**. Studio, playback
and conversion discover the prepared FFmpeg automatically, including after
closing and reopening the application. You do not need to copy an executable
path into Studio. Explicit executable selections and **CARR_FFMPEG** remain
authoritative.

The runtime and its original licenses and documentation stay outside the
program folder, under **LOCALAPPDATA\Resonance\runtimes**. Keep the entire
runtime folder. A future application update can continue to use this verified
local runtime; it is not part of the application archive or portable library
backups. Repeating SetupLocalAudio reuses an intact verified copy without a
second download.

## Українською

Після розпакування відкрийте **Setup.cmd**. Коли встановлення програми
завершиться, інсталятор запропонує налаштувати FFmpeg для студії, програвача
та конвертера. Для завантаження введіть **ТАК** або **YES**. Enter пропускає
цей крок. Якщо його пропущено або мережа недоступна, пізніше відкрийте
**SetupLocalAudio.cmd** у тій самій теці програми.

Після перевірки файлів відкрийте **ResearchLibrary.cmd**. Програма знаходить
локальний аудіокомпонент автоматично; вручну вибирати ffmpeg.exe не потрібно.
Це працює й після повторного запуску. Усі ліцензії та документація залишаються
поруч із компонентом. Особисті бібліотеки та встановлена програма не змінюються.

## Fixed source and verification

The existing reviewed runtime is **FFmpeg 9.1 FULL** from the fixed GyanD
publisher release on github.com. Its archive is **264,268,459 bytes**
(approximately **252 MiB**) with SHA-256:

`f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48`

The shipped source lock must match the compiled runtime identity. Preparation
retains every pinned original file through the existing archive preparer.
Automatic discovery verifies the complete fixed inventory, file hashes and
local path boundaries before returning an executable. A directory name or
manifest alone cannot authorize an audio executable.

The discoverable folder name contains the complete reviewed archive digest.
Preparation uses a separate new staging folder and exposes that fixed name
only after successful verification. An interrupted download therefore remains
inactive and can be retried. Existing conflicting or damaged runtime folders
are reported for review and never overwritten. Retain their files; do not
remove a folder containing anything you need.

## Advanced explicit preparation

A plan does not download, prepare or execute anything:

    .venv\Scripts\python.exe -I -B -X utf8 tools\audio-setup\setup_local_audio.py --activate

Add **--interactive** to request confirmation, or **--download** for an
explicit unattended download. To use the exact retained archive without
network access:

    SetupLocalAudio.cmd --activate --archive C:\RetainedInputs\ffmpeg-9.1-full_build.zip

For English audio prompts:

    SetupLocalAudio.cmd --activate --language en

For a separate manual preparation, supply **--output** without **--activate**.
The destination must be new and outside the application. This advanced mode
does not enable automatic discovery; use Studio's existing **Production →
Choose FFmpeg executable** control if that is the intended local selection.

The downloader admits only the pinned public HTTPS hosts and archive size/hash,
with a bounded read deadline and disk reserve. It does not execute FFmpeg.
A managed installation retains its existing application lease while setup
runs. The transferable package includes only the source helper and source
lock; delivery and update-target verification still reject unapproved FFmpeg
payloads. Local acquisition does not grant redistribution rights.

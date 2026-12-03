# Prepare the reviewed Windows native diarization companion

This is a local build step for the existing Nemotron product adapter. It creates
a complete LocalModelManifest with engine nemo-diarization. It does not run a
Windows executable, start inference, register a profile, or download anything.
The public runtime/model qualification and product-adapter acceptance retain
their own exact receipts.

## Required reviewed inputs

Use the Windows stage already prepared from the pinned metadata in
scripts/qualification/res07/native_diarization_probe.py:

- The complete extracted runtime under runtime/, with every original notice.
- model/Nemotron-3-Diarization.q8_0.gguf.
- licenses/OpenMDW-1.1.txt and the original licenses/model-card.md.
- Optionally, the original provenance/acquisition.json.

Provide the original pinned Windows runtime ZIP separately. The preparer admits
its exact size and SHA256, reconstructs its inventory, and compares every staged
runtime file with those bytes. It retains all runtime files and notices. The
model is admitted by its exact published size and SHA256; the OpenMDW license
uses the existing immutable Git-blob pin. Supply the independently recorded
SHA256 of the original model card from the pinned model revision. A checksum
argument is not a substitute for reviewing that source.

Runtime/model revisions and hashes come from the existing public qualification
metadata. The product protocol, model identity, engine, and final admission come
from carr_library.transcription_diarization. The qualification fixture and its
audio/reference files are not accepted as production-package payload.

After reviewing the exact assets and license, from carr-library/:

    python -B packaging/prepare_nemo_diarization.py --stage <reviewed-Windows-stage> --runtime-archive <pinned-Windows-ZIP> --reviewed-model-card-sha256 <recorded-SHA256> --license-reviewed --assets-reviewed --output <new-private-runtime-directory>

Keep the output outside every public repository and outside the source stage.
Its parent must already exist. Existing destinations are never overwritten.
The review switches record an explicit prior review; the preparer does not
accept an external installer or license dialog on anyone's behalf.

## What preparation verifies

The source stage must contain exactly the admitted runtime, model, notices, and
optional acquisition receipt. Regular independent files, complete traversal,
byte limits, archive aliases, unchanged source snapshots, and no-replace
publication reuse the current common helpers. The existing product
inspect_runtime verifier admits both the staged result and its final location.
The prepared root contains the complete manifest, UTF-8 Ukrainian READ-ME.txt,
original licenses/model card, and preparation/source provenance.

PREPARED means file preparation and product-manifest admission. The returned
native_execution_by_preparer and product_adapter_execution fields remain
NOT_RUN. No inference quality or installer result is manufactured.

## Focused source verification

    python -B scripts/ci_check.py tests/packaging/test_nemo_diarization_package.py

The tests use synthetic inert files and the real product manifest verifier.
They cover source identity, notices, immutable inputs, explicit review,
relocation/determinism, hard links, unlisted content, overlap, late source
changes, and interrupted publication. They do not qualify native execution.

The final app uses its existing Setup.cmd and official prerequisite flow.
This companion preparer does not change generic application transfer guards,
native-runtime clearance, FFmpeg packaging, or system DLL installation.


## Consistent private Windows delivery

The existing Setup.cmd route supports the complete application plus separately
selected ASR and speaker companions. Keep their manifest roots distinct.

| Delivered part | Extraction and use |
| --- | --- |
| Application ZIP and matching Sources ZIP | Extract both into the same new parent. Their existing common prefix must produce one Universal-Research-Library folder containing Setup.cmd, Install.cmd, and ocr-corresponding-source.tar. Leave the TAR intact. |
| Reviewed MiniLM model | The packager includes the verified model in models/minilm inside that new Application ZIP. The old recovery ZIP has a different root name and is a build input, not an extra archive to overlay on the user's installation. |
| Private Whisper runtime ZIP and its matching Small-model ZIP | Extract both into the same separate new parent, preserving their common internal prefix. Together they reconstruct one complete runtime-manifest.json root with runtime/ and models/small/. |
| Prepared NVIDIA Nemotron companion ZIP | Extract into its own new parent. Preserve its root with runtime-manifest.json, runtime/, model/, licenses/, and provenance/. Select this manifest only in the speaker dialog. |

All parts form one owner delivery, but the three installed roots remain separate.
Do not copy a companion's runtime/ or runtime-manifest.json into the application
or the other companion. Neither companion is registered automatically by Setup.
The caller supplies only the independently verified private assets already
authorized for that owner; this layout does not change transfer guards.

The application ZIP retains the existing Ukrainian startup instructions. The
short sequence for the owner is:

1. Wait for both application archives to finish extracting. In their common
   Universal-Research-Library folder, open Setup.cmd with Enter.
2. If Microsoft prerequisites are needed, Setup displays its plan and asks for
   YES before acquiring the official installer. Review that installer's license
   and Windows permission prompt. If it requests a restart, restart Windows and
   run Setup.cmd again. The later application dependency installation uses the
   bundled local files.
3. After successful setup, open ResearchLibrary.cmd. The verified native
   ResearchLibrary.exe may also be included; use the named startup instruction
   supplied with the final app. CheckInstallation.cmd checks that installation.
4. In Локальне розпізнавання мовлення, use Вибрати маніфест середовища to
   select the Whisper companion's runtime-manifest.json. For this Small package,
   set Назва папки локальної моделі to small, Пристрій локальної обробки to CPU,
   and Тип обчислень to INT8. Select the reviewed recording language
   (Українська (uk), English (en), or Визначити мову автоматично).
   Enable Зберігати розпізнаний текст у JSON for the timed editor, then use
   Підготувати збережені джерела and Запустити підготовлене завдання as separate
   actions. After completion, use Перевірити результати before opening the editor.
5. Select a verified JSON result and open Редагувати субтитри з часовими мітками.
   Use Розрізнити мовців, Вибрати модель, then Перевірити модель to admit the
   Nemotron manifest. Select the same original recording and only then use
   Почати розрізнення. For compressed recordings or video, select the local
   FFmpeg executable described below before starting. Review labels in the
   editor and save the project or export edited formats outside all three
   installation roots.

The generated Ukrainian READ-ME.txt names these exact existing speaker controls,
including the mandatory review before Start. It uses keyboard actions and text
status rather than location, colour, or a screenshot. This instruction review
does not claim a manual NVDA or target-Windows product execution result.

## Local FFmpeg without a developer command

The Application ZIP includes SetupLocalAudio.cmd and its existing source-only
preparer. It keeps FFmpeg outside the application, ASR, and Nemotron roots.
After Setup.cmd has successfully installed the app, the owner opens
SetupLocalAudio.cmd with Enter, reviews the fixed archive plan, and types YES
to authorize that exact local acquisition and preparation. The helper prints
the admitted runtime\ffmpeg.exe and runtime\ffprobe.exe paths.

With its default output, the keyboard route is Win+R, then
%LOCALAPPDATA%\Resonance\runtimes, then Enter. Open the newly created
ffmpeg-full-<UTC timestamp>-<8 hex> directory and its runtime subdirectory.
Retain the entire directory, including FFprobe and all original notices.

In Розрізнення мовців (Detect speakers), use Вибрати FFmpeg... (Choose FFmpeg...)
and select that ffmpeg.exe. The field is Виконуваний файл FFmpeg (необов’язково)
in Ukrainian and FFmpeg executable (optional) in English. This is an explicit
per-run selection; it does not change a global setting or register the runtime.
Supported PCM WAV needs no conversion. Compressed recordings, video, and WAV
requiring conversion need an admitted local decoder. An empty field preserves
the existing resolver's discovery; it does not promise that a fresh Windows
machine already has FFmpeg.

The former Audio Studio selection belongs to that studio's controller and is
not a shared setting for the speaker dialog. Keep its original setup message;
the helper now also names the new Detect speakers picker. No PATH or environment
variable edit, developer shell command, extra runtime download mechanism, or
transfer-guard exception is introduced.

# Prepare the reviewed Windows native diarization companion

This Windows preparation step creates a complete LocalModelManifest for the
existing Nemo diarization adapter. It preserves the original public archive and
stage, then prepares a distinct executable with the UTF-8 active-code-page
manifest required by Ukrainian and other Unicode paths. It never runs NeMo,
starts model inference, registers a profile, installs the application, or
downloads inputs. A bounded owned Python helper uses the Windows resource API
and the exact native-system PowerShell Authenticode cmdlet; these native
preparation operations are recorded separately from engine execution.

## Required reviewed inputs

Use the Windows stage already prepared from the pinned metadata in
scripts/qualification/res07/native_diarization_probe.py:

- The complete extracted runtime under runtime/, with every original notice.
- model/Nemotron-3-Diarization.q8_0.gguf.
- licenses/OpenMDW-1.1.txt and the original licenses/model-card.md.
- Optionally, the original provenance/acquisition.json.

Provide the original pinned Windows runtime ZIP separately. The preparer admits
its exact size and SHA256, reconstructs its inventory, and compares every staged
runtime file with those bytes. All dependency files and notices remain exact;
only the new private pack's NeMo EXE receives the separate recorded manifest
recipe. The model is admitted by its exact published size and SHA256; the OpenMDW license
uses the existing immutable Git-blob pin. Supply the independently recorded
SHA256 of the original model card from the pinned model revision. A checksum
argument is not a substitute for reviewing that source.

Runtime/model revisions and hashes come from the existing public qualification
metadata. The product protocol, model identity, engine, and final admission come
from carr_library.transcription_diarization. The qualification fixture and its
audio/reference files are not accepted as production-package payload.

After reviewing the exact assets and license, from carr-library/:

    python -I -B -X utf8 packaging/prepare_nemo_diarization.py --stage <reviewed-Windows-stage> --runtime-archive <pinned-Windows-ZIP> --reviewed-model-card-sha256 <recorded-SHA256> --license-reviewed --assets-reviewed --output <new-private-runtime-directory>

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
original licenses/model card, and preparation/source provenance. Its executable
keeps the existing nemo-speech.exe basename and DLL directory; no product
protocol, model profile, or adapter setting changes.

PREPARED means file preparation and product-manifest admission. The returned
native_execution_by_preparer and product_adapter_execution fields remain
NOT_RUN, with native_execution_scope=NEMO_ENGINE_ONLY. Native resource updates
and three signature observations have their own explicit fields. No inference
quality or installer result is manufactured.

## Exact Unicode executable recipe

The pristine extracted executable remains separate from the new unpublished
pack. Before the worker starts, the preparer validates the complete original
runtime, model, license and reviewed model card. The wrapper retains the actual
original reader and its private staging ownership until the worker family has
settled. The worker creates two independent copies, makes exactly the reviewed
UTF-8 manifest change, and obtains independent NotSigned observations for the
original and both copies. It never executes any of these files.

The resource helper records the actual GetACP value before and after the
successful resource update. The observations must be positive and equal, and
only the selected manifest resource may use that measured writer code page.
The planned UTF-8 XML must match byte for byte. Every other resource, executable
section, import and entry-point invariant remains checked. No retry of an
uncertain EndUpdateResource owner is permitted; that worker must exit before
the parent's staging can be released.

After actual child settlement the parent independently re-reads both copies
and recomputes the PE/XML audits. Both entire files must be identical. Only
then may the first copy be published into the private prepared pack. The normal
runtime-manifest.json records its actual hash; the reviewed diagnostic runner's
hash is not a universal pin because resource metadata may vary with the
preparation machine's measured code page.

provenance/nemo-utf8-derivation.json records the exact recipe/helper hashes,
original and derived executable hashes and sizes, original/planned manifest
evidence, measured code pages, complete PE preservation observations and all
three signature results. It contains no temporary paths, PIDs or timings and
is itself included in the complete runtime manifest. preparation.json
separately retains the original upstream archive/model identities and points
to this derivative receipt. The final check also revalidates the original ZIP
and stage before publishing the pack.

The actual diagnostic on [277df095](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/277df095556bb301d578a1277a1205df15087159)
completed [run47179551152](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47179551152):
two byte-identical unsigned copies passed the resource checks, the explicit
native AMI command succeeded with Ukrainian and emoji paths, and the unchanged
product adapter completed the AMI and silence cases with save/reopen/export
checks. Its measured DER was 0.33704445334401284; no quality threshold or quality
PASS is defined by that diagnostic. Those observations qualify the exact
diagnostic source and inputs, not this new production integration before its
own source and native verification.

## Focused source verification

    python -B scripts/ci_check.py tests/packaging/test_nemo_utf8_manifest.py tests/packaging/test_nemo_utf8_pack.py tests/packaging/test_nemo_diarization_package.py

The tests use synthetic inert files and the real product manifest verifier.
The original complete package cases retain source identity, notices, immutable
inputs, explicit review, relocation/determinism, hard links, unlisted content,
overlap, late changes and interrupted publication. New package cases refuse
changed derivative receipts, unrelated payload changes, settled worker failure
and a late original-archive change. This wiring module uses an explicit inert
worker boundary; the two helper modules separately exercise real PE/resource
parsing and owned-process lifetime boundaries. Portable cases do not qualify
native execution.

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

# Резонанс / Resonance

**Поточний Windows-комплект:** [завантажити основну програму](https://github.com/Oleksii-debug/AudioTacticalFPS/releases/download/untagged-8136d622f93c4c87f1e7/Resonance-Windows-1d4cd712d808.zip) · [встановлення й локальні компоненти українською](docs/FINAL_OWNER_START_UK.md).


Resonance is an accessible Windows platform by Sceneria Innovative Technologies
for reading and scientific research, translation, speech and voice cloning,
transcription, music creation and audio production. These are the intended
platform capabilities; the implemented and qualified subset is tracked separately.

Start with the [current technical specification and architecture](docs/UNIVERSAL_SCOPE_V3_FINALIZATION.md),
[reuse decisions](docs/REUSE_DECISIONS_V2.md), [acceptance](docs/acceptance.md) and
[worker instructions](automation/COMMON.md). The internal package and existing
launch filenames are retained for compatibility. Carr is an optional collection.
The canonical product branch is carr-library; preserve main and unrelated projects.

The [Ukrainian cloud handoff](docs/CLOUD_HANDOFF_UK.md) contains the worker prompt,
architecture pointers, current status of all 18 areas and the local acceptance boundary.

The current owner package is built from source `1d4cd712d808d1e123c68e77f750ea1c2976434e`.
Its [actual Windows installation and NVDA EN/UK evidence](docs/acceptance/final-owner-1d4cd7-20261203/completion.json)
is separate from later documentation commits and from the acceptance of optional engines.
The [transcription integration review](docs/TRANSCRIPTION_INTEGRATION_REVIEW.md) and
[current completion register](docs/WORK_STATUS_UK.md) retain exact runtime and quality boundaries.

## Run the desktop

The current Windows x64 package includes its Python interpreter, declared dependencies
and verified local multilingual MiniLM model. Extract the complete ZIP, open
`Universal-Research-Library/SetupLocalNative.cmd`, review the plan and confirm with `YES`.
The first setup needs internet to prepare the remaining verified local components.
Wait for the installation-complete message, then use the new versioned Resonance shortcut
in the Windows Start menu. No separate Python, pip or compiler installation is required.
Keep the completed folder printed after `Нова папка:` for the matching OpenVoice setup.
See the [Ukrainian owner guide](docs/FINAL_OWNER_START_UK.md) for audio, local models,
transcription and the separately delivered Nemotron component.

From a Python 3.11+ development environment:

```sh
python -m pip install '.[desktop]'
python -m carr_library
```

Use `python -m carr_library --help` for explicit data-folder, backup, restore and
model options. See [the running guide](docs/RUNNING.md) for installer and keyboard
instructions.

The main-window menu language can be changed in **Options → Interface
language** for the current session. Use `--ui-language uk` for Ukrainian
menus at startup. Menu language and voice synthesis language are independent.

## Implementation and acceptance

The integrated continuation adds ordered Book batches and measured PCM publication,
structured translation, named assistant templates and foreground schedules,
managed playback queues, explicit legacy queue import, and selected large-source
and backup profiles through the existing services. The [finite V3 audit](docs/V3_FINITE_GAP_AUDIT_2026_11_27.md)
keeps implementation separate from executed native, model/language, accessibility
and distribution evidence. See [managed queue](docs/MANAGED_PLAYBACK_QUEUE.md),
[legacy queue recovery](docs/LEGACY_PLAYBACK_QUEUE_MIGRATION.md),
[large sources](docs/LARGE_SOURCE_PROFILES.md) and [complete backups](docs/COMPLETE_BACKUP.md)
for the current workflow and limits. The current source remains an integration
candidate until its own required checks pass.

## Implemented workflows

- Maintain an academic reference catalog for books, articles, theses, reports
  and web resources, including references without an attached source file.
  Keep bibliographic descriptions separate from verified source quotations.
- Plan reading with status, priority, progress, rating, tags and personal notes;
  search and filter the reference catalog within the selected library.
- Preview and import RIS or CSL JSON bibliographies, inspect possible duplicate
  references, and export RIS, BibTeX, CSL JSON, CSV or plain text. Personal notes
  are excluded from bibliography exports unless explicitly requested.
- Create, rename, describe, archive and reopen independent libraries; organize
  books into multiple collections without duplicating original bytes.
- Import UTF-8 TXT, PDF, DOCX and text-based EPUB. Retain originals, publish catalog/revision
  changes atomically, isolate native parsers and resume interrupted imports.
- Read EPUB books by their declared section order, with keyboard chapter
  selection, previous/next navigation and separate authored image descriptions.
- Navigate embedded EPUB contents and headings, find exact text within a chapter,
  and inspect extraction notes; earlier imports retain their existing identities
  and remain readable through a chapter-start contents list.
- Search exact words, phrases or all terms; filter by collection, author, title,
  language and edition. Local thematic BM25 and multilingual MiniLM rank exact
  source slices. Catalog and source lookups share one authorized snapshot.
- Open source context and copy verified quotations and citations. Original text,
  physical PDF pages and unpaginated segments remain distinct. Printed page
  labels require their own independent approval.
- Organize nested research topics, immutable saved evidence, editable notes,
  tags and saved searches. Metadata revisions preserve earlier saved citations.
- Search explicitly selected libraries together with source metadata filters,
  grouped results and freshly verified context, copy and save actions. Manage
  saved topic searches with edit, duplicate, archive and restore; use JSON search
  commands without the desktop. See [academic search](docs/ACADEMIC_SEARCH.md).
- Read complete imported source pages or segments without a search phrase;
  resume the last opened page, keep named bookmarks, navigate back/forward,
  and hear exact location information through native text controls. See
  [the reading desk guide](docs/READING_DESK.md).
- Export Markdown, text, RIS, BibTeX and CSV with notes separate from quotations.
  Back up completed libraries with original files and checksums; restore into a
  new folder without overwriting the existing library.
- Review RIS or CSL-JSON reference metadata before applying selected fields to
  an existing book. Export a whole library or collection bibliography in
  CSL-JSON, RIS or BibTeX, and export a complete research topic branch with its
  verified evidence, notes and tags. See [academic workflows](docs/ACADEMIC_WORKFLOWS.md).
- Review catalog details, export a source inventory, and build a literature-review
  matrix with exact quotations and separate notes through **Library tools**.
  Its bibliography exports use the same catalog service as the Bibliography
  menu. See [catalog tools](docs/CATALOG_TOOLS.md).
- Compare saved source versions and research themes, then export a literature
  matrix or an ordered outline with subtopics. Review selected RIS metadata for
  already imported editions, and inspect catalog quality without automatic
  merges. Open **Academic** with **Alt+A**, or compare a topic with
  **Ctrl+Alt+M**. See [academic workflows](docs/ACADEMIC_WORKFLOWS.md) for the
  supported fields, exact-source safeguards and keyboard steps.

TXT quotation text is independently checked against retained original bytes.
PDF extraction and OCR require explicit independent review before being treated
as verified quotations. DOCX and EPUB are imported as logical segments, with unknown
printed pagination and an explicit unverified status. The [EPUB reading guide](docs/EPUB_READING.md)
describes the supported static XHTML subset. A model's similarity
score never approves a quotation.

## Candidate status and verification

This is an integrated development candidate. The assembled services and installed
Python package have real end-to-end tests, including offline local model
inference, citation preservation, workspace isolation and backup recovery.
The native Windows workflow also exercises installation, desktop controls, local
model inference and scanned-source review. Manual NVDA acceptance remains a
separate check; automated native UI tests do not establish its spoken behavior.

The Windows bundle's hashes and dependency inventory are verified during
assembly. Only local synthetic or lawfully supplied fixtures may be used in
public tests. Do not commit private books, quotations, file paths or client data.

## Development

Install `.[test,semantic]` for the complete test environment. OCR tests additionally
need local Tesseract and the pinned language files documented in
`src/carr_library/extract/OCR_MODELS.md`. Local-model integration tests require the
verified model directory; the test runner fails a required gate if tests skip.

```sh
python scripts/ci_check.py tests bootstrap docs/contracts/probes
```

The adapters reuse SQLite/FTS5, pypdf, PDFium, Tesseract, python-docx, FastEmbed,
ONNX Runtime and the already imported licensed components. Exact upstream
notices and model/dependency pins are preserved with the source and distribution.
See [scope and architecture](docs/UNIVERSAL_SCOPE_V3_FINALIZATION.md), [acceptance](docs/acceptance.md),
[packaging](packaging/README.md), and
[the control issue](https://github.com/Oleksii-debug/AudioTacticalFPS/issues/1).

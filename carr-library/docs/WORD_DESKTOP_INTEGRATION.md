# Desktop Word citation working copies

The current **Citation styles and bibliography** window can connect a reviewed
bibliography to desktop Microsoft Word on Windows. Word is optional. Local
formatting, editable DOCX export and saved-document regeneration work without
Office. The Windows desktop package includes the exact pinned `comtypes==1.5.0`
dependency; Microsoft Word is installed separately.

## Start from the current library

1. Open the academic library, choose **Citation styles and bibliography**, and
   review the references. Choose a bundled style and locale, then select
   **Preview formatting**.
2. Use **Export bibliography** to create a citation DOCX from that preview. Open
   the exported file in desktop Word, save it, and leave it as the active
   document. Keep its citation metadata and citation order intact.
3. Return to the same formatter and choose **Open Word citation controls...**.
   Its native window and modal handler finish closing before the **Word citation
   working copy** window opens.
4. Choose **Connect and create working copy...** and a new local `.docx`
   filename. The destination must not exist. The action copies the exact saved
   source, opens the copy in the existing Word session, and binds its controls.
5. Keep that working copy active in Word. Changes to the reviewed references,
   library, source bindings, active document or managed citation data require
   another explicit review.

Use one Word session. If Word is unavailable, leave the saved document open,
return to the application, and retry after the previous action has finished.
The connection attaches to a running Word application; it does not launch one.
An incompatible earlier COM initialization is refused with restart guidance.

Word controls currently accept bundled styles. Custom CSL files continue to
work through the ordinary formatter and [saved-document regeneration](WORD_CITATION_REGENERATION.md).
A single preview retains the existing bounded CSL limits; a Word input is
limited to 32 MiB and is read through the current retained-file boundary.

## Insert, edit and refresh

**Insert at Word caret** inserts the selected current reference at a collapsed
caret in ordinary managed body text. For a pinpoint, enter its locator, choose
page/chapter/section/paragraph, and check **I checked this exact locator in the
selected source**. Changing the reference, locator or locator type clears that
confirmation.

**Edit selected citation** replaces an existing occurrence selected by its stable
identifier. **Refresh bibliography** regenerates the managed citations and
bibliography with the same reviewed local CSL result. Note styles use native
Word endnotes. Stable occurrence and reference identities remain in the current
embedded document data.

The controls have native names, keyboard access keys, visible focus and a
read-only status field. Insert, edit, refresh and inspect share the existing
Desktop worker. The reference and locator values are captured before work
starts, so later GUI edits cannot change a pending request.

The exported bibliography follows the existing export policy: personal research
notes are excluded; other exported bibliographic fields, including an abstract
when present, remain in the local document. A formatted locator is a review
statement, not independent proof of a quotation. The current snapshot keeps
`quotation_verified=false` and `visible_edits_verified=false`.

## Save, Undo and interrupted work

Save the working copy explicitly in Word. The production bridge does not save,
close or quit Word. A confirmed edit uses one named native Word Undo group.
After deliberately using Word's Undo, choose **Inspect working copy** before
another edit.

Closing the controls requests cancellation and retains their operation owner
until the actual Word call returns. If Word displays a dialog, resolve that
dialog in Word. A blocked external COM call cannot be reported as stopped merely
because cancellation was requested.

If the outcome is uncertain, further edits stay blocked. **Inspect working copy**
compares the actual managed document with the issued states. Do not repeat an
uncertain Insert. An unknown state requires fresh review. The original exported
file remains unchanged, and an already created working copy is retained even
when its later opening or binding was not confirmed.

A working-copy permission belongs to the dialog that created it. Restarting the
application or restoring a file does not grant permission to write to an
arbitrary Word document. Re-export the current preview and connect a new copy
when that permission has ended.

## Current data and implementation

The feature uses the existing `citations.bibliography_workbench`,
`citations.csl`, `citations.documents` and bounded export writer. It keeps
`carr-citation-document/1`; it does not introduce an older citation schema or
another formatter. Word may rename a custom XML part while saving, so reading
finds its unique supported namespace and validates its schema, checksum and
duplicate-field limits. A part name or XML datastore identifier never grants
source authority.

The optional bridge is `citations.word_com`; the native controls are
`ui.word_citations_dialog`. The original regeneration command remains
available and preserves its explicit saved-snapshot behavior.

## Qualification

Each result belongs to its exact tested commit. The reusable
`carr-component-word.yml` gate requires both ordinary source and isolated
installed contracts on Windows and Linux, complete before/after package,
resource and distribution metadata identity, and actual Windows controls.

| Check | Actual execution and boundary |
| --- | --- |
| Library, CSL, DOCX and file publication | Current real library, actual CSL processor and authored DOCX files; source and installed contracts |
| File identity and special-file races | Held current reader; real Linux FIFO and equal-byte inode replacement controls |
| Native controls and modal lifetime | Actual wx windows, keyboard events and Desktop executor; external Word host and file-picker answers are controlled |
| Actual Office | Separate optional synthetic Office probe; absence is `NOT_RUN` with zero checks |
| Production COM attachment | Explicit main-thread initialization, worker STA lifetime and refusal contracts; a controlled host does not qualify every installed Word version |
| NVDA, physical keyboard and Office add-ins | Separate manual qualification against the exact installed build |

The actual Office command is:

```text
python -I -B -X utf8 scripts/windows_word_citations_smoke.py
python -I -B -X utf8 scripts/windows_word_citations_smoke.py --require-word --seconds 240
```

Run it on an otherwise idle Windows desktop with no existing Word process. It
creates a new empty Word instance and synthetic documents only, holds that
process identity, and refuses to close a foreign document. Its twenty named
checks cover APA and Chicago note insertion, editing, refresh, one-step Undo,
saved current-schema readback, unchanged original prose and active-document
refusal. A missing or already occupied host returns `NOT_RUN`; `--require-word`
turns that into a nonzero exit. A failed check returns `FAIL`.

The probe's budget is cooperative between COM calls. It never kills Word or
claims an unconfirmed external call has stopped. Failed cleanup retains the
synthetic fixture for inspection. Its directly owned COM instance is recorded
separately from production running-instance attachment.

## Host interface references

- [Microsoft Word UndoRecord](https://learn.microsoft.com/en-us/office/vba/api/word.undorecord)
- [Microsoft Document.CustomXMLParts](https://learn.microsoft.com/en-us/office/vba/api/word.document.customxmlparts)
- [Microsoft COM initialization](https://learn.microsoft.com/en-us/windows/win32/learnwin32/initializing-the-com-library)
- [comtypes client documentation](https://comtypes.readthedocs.io/en/stable/client.html)
- [Pinned comtypes release and wheel integrity](https://pypi.org/project/comtypes/1.5.0/)

These interface references describe the host contract; they are separate from
execution evidence for any particular installed build.

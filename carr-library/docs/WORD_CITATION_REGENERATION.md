# Saved Word citation snapshots

The existing Citation styles and bibliography window can export an editable
Word document with citation occurrences, a bibliography and native Word
endnotes for a note style. The same window provides **Regenerate saved citation
document…** to create a new document from its embedded snapshot.

The original file is retained. This action reads the saved citation metadata,
paragraph text and complete occurrence order. It does not import visible edits
made in Word and does not automatically update Word fields. The confirmation
explains this before a file is opened. Choose a new output filename; regeneration
never replaces an existing document.

For a custom style, explicitly load the original CSL file using the existing
style-file action. The processor version, installed or custom style bytes,
citation IDs, note indices and document order must match the supported contract.
A modified or malformed snapshot is refused. A checksum detects accidental
corruption; it is not a signature or evidence that a quotation is correct.

The existing bibliography command also supports:

```text
research-library-bibliography regenerate --data-dir PRIVATE_LIBRARY --workspace LIBRARY_ID --input source.docx --output regenerated.docx
```

Add `--style-file original.csl` only for a document made with that custom
style. Both native and command-line actions use fresh access to the selected
library and the existing bounded export writer. They preserve the original
destination identity across queued work and stop when source bytes or access
change before publication.

Programmatic editing uses `citations.regeneration.regenerate_citation_docx`.
Supply the complete new citation sequence and matching `CitationParagraph`
objects when inserting, deleting or moving occurrences. Changed references
that retain locators require an explicit new citation request. That request
still does not certify the locator or convert bibliography metadata into
verified source evidence. Native Word endnotes require consecutive indices
starting at one; the service never silently renumbers a saved gap.

This implementation adapts the canonical PR111 regeneration algorithm to the
existing QuickJS CSL engine and `carr-citation-document/1` schema. It adds no
second formatting engine. Source tests exercise actual CSL/OOXML roundtrips,
note ordering, changed references, stale styles, source and destination races,
cancellation, revoked library access, native job wiring and the CLI. Execution
results must be read from the matching published commit's Windows evidence.


## Review fields in an already open Word document

**Academic → Review citations in open Word…** is a separate, explicit Windows
action. Choose an existing working `.docx` outside the private library, open
that exact file yourself in desktop Word, and leave it as the active document.
The application attaches only to an already running Word instance. It never
launches Word, opens another document, calls Save, closes a document, or quits
Word. Word's own AutoSave policy remains in effect.

The optional automation binding is the reviewed Windows `comtypes==1.5.0`
package. If the binding or desktop Word is unavailable, the action reports that
condition; it does not install or download anything. Preparing the binding
does not attach to Word. Native proxies are created and released on the same
existing desktop worker.

1. Choose **Inspect open Word and references**. The result names the selected
   document and reads the active library's current academic references.
2. Select insertion, editing one existing CARR field, inserting a bibliography,
   or regenerating the existing CARR fields. Choose an installed CSL style and
   locale. An explicit locator needs its own source-review checkbox; changing
   a choice invalidates the preview.
3. Choose **Preview Word changes**, read the exact proposed text and document
   name, then use **Apply reviewed Word changes** and its separate confirmation.

The adapter uses the current QuickJS/citeproc formatter and library access
checks. Its `carr-word-field/2` ADDIN metadata identifies individual CARR fields;
it does not authorize another library, certify a source quotation, or make a
historical locator review current. Changed source links or retained locators
require a new explicit review. A note style creates native endnotes only with
supported continuous Arabic numbering from one. Switching an existing inline
citation to a note requires an explicit new citation rather than a style-only
refresh.

Ordinary prose, foreign fields and unrelated endnotes are not rewritten. A
target that touches a bookmark, comment or foreign content control is refused.
Bounded before/after checks also retain annotation names and text; the original
hidden-bookmark listing setting is restored. Read-only/protected documents,
active Track Changes, a changed active document/window/cursor, a replaced
working file, stale references or revoked library access prevent a stale write.
The library's retained original files remain unchanged.

**Cancel Word operation** revokes further work. An already submitted Word write
stays owned until Word returns; cancellation does not prove that Word undid a
write. If a native call or final verification leaves an uncertain partial result,
inspect the document and make a fresh preview. The application never replays
the mutation automatically or invokes Undo. Closing the review waits
asynchronously for the same worker's native release. A completed release
failure leaves **Retry close** available; forced window destruction does not
become a successful cleanup receipt.

The native acceptance script distinguishes `--mode modeled` (actual wx controls,
the current worker/CSL engine and a synthetic Word object model) from
`--mode office`. Office mode additionally requires an absolute
`--expected-document`, `--allow-word-write`, and a 32-character lowercase
hexadecimal `--fixture-token`. Before its first mutation it requires the exact
already-active test document to contain only
`CARR Word integration TOKEN` followed by its paragraph mark, with no existing
fields or endnotes. It never creates or opens that document for the operator.
A modeled result does not qualify real Office behavior, manual keyboard use,
native file pickers or NVDA. Read results only from the exact receiving commit.

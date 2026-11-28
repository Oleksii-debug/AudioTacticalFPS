# Citations in an already-open Word document

This optional window connects the existing CSL workbench to an already-open
Microsoft Word document on Windows. It uses supported Word COM automation and
the application's existing citation processor. Word is not required for the
offline library, reading, bibliography export or DOCX regeneration.

**Implementation and static review are available; execution results must be
read for the exact current commit.** Synthetic protocol and controller tests
are separate from actual Office acceptance. A passing synthetic test does not
mean that a Microsoft Word installation, every Word version, visual publication
layout, a native keyboard workflow or NVDA has been qualified.

## Open and review

1. Open the intended document in your installed Word application and keep its
   window active. For a new citation or bibliography, place a collapsed caret
   in the main document outside an existing field or content control.
2. In the library's academic window, open **Citation styles and bibliography**.
   Select the reference scope, style, author-name convention and language,
   then choose **Preview formatting**.
3. Choose **Already-open Word…**. The window uses that same library, reference
   snapshot and existing worker. Opening it does not attach to Word, speak,
   change a document or create a second work queue.
4. **Inspect active Word document** reads the current document and lists
   Resonance-managed citation IDs and document references. Inspection does not
   grant later edit authority.
5. Choose the operation, select the reference or references, and choose
   **Preview Word change**. Read every proposed managed range.
6. Choose **Apply reviewed change** only for the intended document. Its
   confirmation defaults to **No**. Approval expires after 60 seconds; a slow
   or busy session may require a new inspection and preview.

The preview holds the exact document, window and native ranges in one bounded
helper process. The helper does not select an arbitrary file or open a Word
document. The application rechecks the source library and reviewed reference
snapshot after Word reports that it is ready, immediately before granting the
first document change.

## Supported operations

| Operation | Behavior |
| --- | --- |
| Insert citation | Adds one new, stable Resonance content control at the approved collapsed main-text caret. Current in-text CSL styles create an in-text citation; note styles create a native endnote with a managed citation range. |
| Edit citation | Uses an existing managed citation ID from Inspect, replaces its selected reference items, and rerenders the full managed citation sequence so numbering and disambiguation stay coherent. |
| Insert or regenerate bibliography | Adds one managed bibliography at the approved caret, or updates the existing managed bibliography together with all current citations. |
| Document references | Displays the managed document's inert CSL JSON and supports explicit copy to the clipboard. This data carries no library, source or future Word execution authority. |
| Keyboard workflow | Native labeled controls support Tab, button mnemonics and Space. Escape/Close requests Stop during active work and waits for the actual result before closing. No automatic Apply is bound to the default button. |

A pinpoint requires one selected reference and an explicit statement that it was
checked against its source. Publication page ranges never become citation
locators automatically. Prefix and suffix apply to one selected reference at a
time. Unknown or unavailable references are refused rather than replaced by a
similar title. A bibliography-only action uses the current selected active
references; a document with existing citations requires their references to be
within the current library selection.

### Recheck changed retained pinpoints

If a saved pinpoint's reference or source scope has changed, its old document
assertion cannot authorize regeneration. The bridge refuses before formatting
until that occurrence has a fresh review. An explicit edit replaces the selected
occurrence's items; it does not approve other retained occurrences.

To repair several affected occurrences together, first **Inspect active Word
document**, choose the intended operation, and use **Recheck retained pinpoints**.
The review shows every affected citation ID and item, its locator, the current
normalized reference and source scope. No item is prechecked. Check each item
only after reviewing its current source, then explicitly confirm the batch in
the default-**No** confirmation.

That review applies only to the next exact preview request in this open window.
Changing the operation, reference selection or citation fields, starting another
inspection, Stop, Close or completion discards it. A fresh held Word capture
must match every inspected document/process/range/metadata field (apart from the
new child-session nonce), the current source bytes and the requested operation
before CSL runs. A changed document or scope requires another inspection and
review. The review digest is never stored in Word metadata or reused after
reopening the window. The normal separate **Apply reviewed change** confirmation
is still required; checking pinpoints alone never changes Word.

The current QuickJS CSL processor supplies citation text and supported bold,
italic, underline, superscript, subscript and small-caps runs. Formatting uses
a fixed, bounded child through the current process owner; there is no second
citation engine or resource catalog. The current CSL API does not expose Word
paragraph-layout parameters, so the bridge does not invent or retain such
settings. Visual layout and custom style suitability remain publication review.

The current CSL validator refuses a repeated reference within one cluster.
Passive older metadata may still be inspected, but a new edit must satisfy that
current rule. Author names use the current workbench's selected convention,
including its existing treatment of protected organisation names. The bridge
does not apply a separate name-normalization policy.

## Boundaries that remain visible

The bridge refuses read-only or protected documents, Track Changes, a different
active document/window, another active custom Undo record, changed source
metadata, edited managed text, locked managed controls, overlapping managed
ranges, and a target containing a foreign field or another content control.
Inserting inside a field or content control is also refused.

Changing between existing in-text and endnote citation families is not an
implicit migration. Choose a separate, reviewed document workflow for that
conversion.

Changes are grouped under an application-owned, uniquely named Word Undo
record. The bridge never closes somebody else's Undo group and never performs
an automatic Undo that could remove another person's edits.

The bridge never calls `Documents.Open`, `Save`, `Close` or `Quit`, and never
changes Word macro or security settings. **Word's own AutoSave can still act
according to the user's existing settings.** The bridge does not disable it
and cannot promise that the document remains unsaved.

## Results and Stop

- **Completed:** the helper observed the exact managed text, metadata and
  preserved outside content, and returned a validated immutable completion
  receipt. A later cancellation or cleanup notice does not erase this result.
- **Stopped before a final grant:** no operation was authorized by this
  session. A new action requires a fresh preview.
- **Uncertain:** the final grant may have reached Word, or mutation began, but
  no complete verified result was observed. Some or all of the changes may be
  present. Inspect Word and its Undo history. The application never retries
  this outcome automatically.

Stop remains available while the finite helper runs. The shared resource
reservation and private transport remain owned until the native helper is
quiescent and temporary cleanup is confirmed. Closing the parent or replacing
the selected library revokes queued and late callbacks.

The helper's default total deadline is 180 seconds, with an explicit maximum
of 300 seconds. It limits preview approval to 60 seconds and the final
source-attestation grant to five seconds before the first content write.
These are finite admission limits, not a claim about Word's performance.

## Existing and foreign citation data

New native controls use `resonance:cite:<stable-id>` and
`resonance:biblio:<document-id>` tags. Inert metadata uses the separate namespace
`urn:resonance:word-citations:1`.

Legacy application DOCX metadata in `urn:carr:citations:1` is preserved. Existing
Zotero or other foreign fields and content controls remain foreign; this bridge
does not silently convert or edit them. Use the existing DOCX regeneration
workflow for that legacy interchange, or the tool that owns a foreign field.
There is no claim that native Word controls and Zotero fields are interchangeable.

Malformed or edited managed metadata requires review; it is not reset or adopted
as a fresh document automatically. A saved metadata record cannot authorize a
later mutation. Each run requires a current library selection, new held-session
capture and new explicit approval.

No new application backup namespace is introduced. The document metadata is
part of the user's Word document if Word saves it. Copying document references
or restoring library state does not restore a live Word session.

## Availability and qualification

The FULL Windows package includes `comtypes==1.5.0` in its single sealed,
offline installation. The exact wheel hash comes from
`packaging/windows-word-cp311.lock`; the complete
`packaging/windows-semantic-cp311.lock` and its CycloneDX inventory include the
same pin. The original MIT notice is copied into the sealed package. The
existing bootstrap installs this runtime together with the other FULL
dependencies before it publishes installation readiness. There is no second
installer or post-install `pip` step for an existing application environment.

The core 17-dependency package and trusted 20-dependency maintenance profile
remain separate; they do not include the Word COM client. Source development
can select the package's existing `word` extra, but release packaging uses the
complete hash-locked FULL profile described in [RUNNING.md](RUNNING.md).

Bootstrap imports the installed COM client and its entrypoint; it does not
query, start or attach to Word. The FULL acceptance gate separately checks
the imported bytes against the sealed wheel and exercises a controlled
no-active-Word refusal. That controlled boundary does not establish actual
Office behavior or the presence or absence of Word on a user's computer.

Microsoft Word must already be installed, running and holding the intended
document before the live action is used. Word and its licence are supplied
separately. The bridge does not acquire Office, download add-ins or alter
account state; it attaches only to an existing registered instance.

The current regression suites exercise the actual CSL processor, owned local
children, library/broker, strict native-metadata contract and borrowed worker.
Their Word backend and UI controls are explicitly synthetic. They establish no
actual Word, native wx keyboard, physical input, screen-reader or publication
layout qualification. Actual Office acceptance requires a separately recorded
run against the intended Word version with a disposable document and explicit
permission for its changes. Historical donor execution is not current evidence.

The existing **Regenerate saved citation document** action remains available
and retains its own default-No confirmation, selected-file checks and new-file
publication. Its [saved snapshot workflow](WORD_CITATION_REGENERATION.md) does
not attach to a running Word session.

There is no affiliation or endorsement implied by naming Microsoft Word or
Zotero.

## Primary API references

These primary API references describe supported interfaces. They do not
provide runtime evidence for this application.

- [comtypes client: GetActiveObject](https://comtypes.readthedocs.io/en/stable/client.html#getactiveobject)
- [Pinned comtypes 1.5.0 active-object implementation](https://github.com/enthought/comtypes/blob/1.5.0/comtypes/client/_activeobj.py)
- [Pinned comtypes 1.5.0 dynamic IDispatch implementation](https://github.com/enthought/comtypes/blob/1.5.0/comtypes/client/dynamic.py)
- [Pinned comtypes positional lazy binding](https://github.com/enthought/comtypes/blob/1.5.0/comtypes/client/lazybind.py)
- [Pinned comtypes VARIANT missing-argument encoding](https://github.com/enthought/comtypes/blob/1.5.0/comtypes/automation.py)
- [Word ContentControls.Add](https://learn.microsoft.com/en-us/office/vba/api/word.contentcontrols.add)
- [Word ContentControl.Tag](https://learn.microsoft.com/en-us/office/vba/api/word.contentcontrol.tag)
- [Word Endnotes.Add](https://learn.microsoft.com/en-us/office/vba/api/word.endnotes.add)
- [Word UndoRecord](https://learn.microsoft.com/en-us/office/vba/api/word.application.undorecord)
- [Word UndoRecord.CustomRecordName](https://learn.microsoft.com/en-us/office/vba/api/word.undorecord.customrecordname)
- [Word UndoRecord.CustomRecordLevel](https://learn.microsoft.com/en-us/office/vba/api/word.undorecord.customrecordlevel)
- [Word TextRetrievalMode](https://learn.microsoft.com/en-us/office/vba/api/word.textretrievalmode)
- [Word Range.Text](https://learn.microsoft.com/en-us/office/vba/api/word.range.text)
- [Word Application.Version](https://learn.microsoft.com/en-us/office/vba/api/word.application.version)
- [Office CustomXMLParts.SelectByNamespace](https://learn.microsoft.com/en-us/office/vba/api/office.customxmlparts.selectbynamespace)
- [IUnknown identity rules](https://learn.microsoft.com/en-us/windows/win32/api/unknwn/nf-unknwn-iunknown-queryinterface%28refiid_void%29)

# Reviewed pronunciation dictionary import

The current narration editor imports JSON, BXD, DIC and REX through **Import
dictionary...**. The original document and reading text do not change when
rules are imported. The editor shows the complete converted rule list, its
input SHA256 and byte count before the user chooses **Import reviewed rules**.
Cancel leaves the current rules unchanged. Save persists accepted rules inside
the existing narration project, covered by its current complete backup.

## Current execution semantics

All imported rules use the existing `reader.narration.pronunciation_preview`
and isolated pronunciation worker. At each source position, the longest match
wins; existing language/voice specificity and rule order settle ties. Replaced
text is not scanned again. Thus A→B followed by B→C changes an original A to B.
Some source programs instead produce C. Import does not reproduce that
sequential execution model. The review screen discloses this difference;
**Preview pronunciation** shows the actual result before a separate explicit
apply. Apply uses the existing narration history, including undo/redo.

The authored 49-case grammar observations are retained as synthetic research
fixtures, with the two known cascading cases asserting the current B result
and recording the author's C observation. Unsupported phoneme/regex dialects
are explicit refusals. This is a bounded text conversion, not a claim of full
foreign-engine compatibility.

## Supported input

| Format | Accepted conversion |
| --- | --- |
| Current JSON | Current `carr-pronunciation-dictionary` version 1 and the previously admitted canonical JSON spelling fields; existing arbitrary JSON filenames remain accepted. |
| DIC | One text template and replacement per line, unescaped = separator, optional case-sensitive $, edge * boundary markers, doubled literal *, $, = and #. Case-sensitive rows precede other rows and longer templates precede shorter templates for tie ordering. |
| REX | One regex and text replacement per line, optional case-sensitive @, escaped separator, numbered $N captures, literal $$, and the documented finite Unicode text subset. |
| BXD | Reviewed Version=1, ETX-delimited ten-field text rules. Physical file order is retained for ties; positive ordinal IDs are metadata. Disabled rows are omitted visibly. Literal whole/prefix/suffix/substring modes and the supported regex mode are accepted. |

BXD phoneme outputs, unknown flags, future versions, malformed lines, duplicate
rules, special regex groups, inline flags, lookarounds in foreign expressions,
pattern backreferences and replacement case operators are refused. Manually
reviewed rules can still be edited through the current rule editor according
to its own supported grammar.

Unicode means strict UTF-8 (optional BOM) or BOM-marked UTF-16. Windows-1251 and
Windows-1252 require an explicit selection. No language or encoding is guessed.
A conflicting BOM, UTF-32, NUL or invalid Unicode is refused.

The current editor's finite limits remain: 1 MiB input; 1,000 rules including
disabled BXD rows; 4,096 total lines; 16,384 characters per physical line; 1,000
characters per converted pattern; 4,000 per replacement; 64 KiB aggregate
written/spoken rule text. Regex matching stays in the existing bounded worker.

## Capture and confirmation

Only a local regular file without links is admitted. Each capture holds one
descriptor and reads at most the captured size plus one byte. After conversion
and the last caller callback, a second bounded capture confirms exact bytes;
this also detects same-size Windows writes with unchanged observable timestamps. File, descriptor, ancestor and parent
identity are rechecked, including after the final conversion callback. The
shared opener never blocks on a substituted POSIX FIFO. Before accepting the
review, the controller recaptures the same bytes and conversion and rechecks
the same reading project, pending text, library root and live scope.

Changing the file, replacing it with identical bytes at a different identity,
altering the project, or cancelling requires a fresh review. A pathname or
digest alone never supplies imported rules. No external dictionary engine,
shell command, voice pack or model is loaded.

## Evidence boundary

Source tests cover actual conversion/worker output, the synthetic author
observations, source replacement/growth/cancellation, stale/forged review,
save/reopen, undo/redo and complete backup/restore. Native Windows probes
exercise the actual import review and editor controls. Their result is valid
only for the exact recorded head; source review alone is not runtime evidence.
NVDA output, physical keyboard use and private voice quality require their
separate acceptance records.

The synthetic grammar research refers to the author's public documentation at
https://www.cross-plus-a.com/balabolka.htm and
https://www.cross-plus-a.com/bfaq.htm. No executable, borrowed dictionary or help
text is redistributed.

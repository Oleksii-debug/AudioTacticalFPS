# Fixed native Windows PowerShell admission

The original `7cb6fed6d3f493b52096dd99823b84e864013027` attempt completed all
six source modules: **156 passed, zero failures and zero skips**. Its native
worker then stopped before Authenticode inspection or PE derivation because the
generic independent-file predicate rejected the fixed Windows PowerShell image.
The old report did not include its stat operands. Its actual link count and
exact rejected operand must therefore remain **NOT_RECORDED**, not an inferred
measurement. Original run `47164074395`, job `144459186678`, and all original
streams/reports are retained in evidence commit
`5fa908359da37eef6b8904c8089445cd455b6f71`, under
`docs/evidence/nemo-utf8-20261203/actual-7cb/`.

The new boundary selects only
`GetSystemDirectoryW()/WindowsPowerShell/v1.0/powershell.exe`.
It does not select an executable from `SystemRoot`, PATH, a caller path, a
downloaded package, or an artifact manifest. The native directory lookup uses
the same bounded Windows API form already executed by the qualified OmniVoice
ABI observer `851e13bba8a8700dc4cab3e64d1949ed6291a5b2`.
The image and all parents must remain canonical ordinary paths without links
or reparse points; the exact OS image may have Windows component hardlinks.
It must be a nonempty regular file of at most 16 MiB.

The existing source-bound utility opens a real read handle with only
`FILE_SHARE_READ` on Windows. That handle stays retained through the unchanged
30-second owned PowerShell call, including any family cleanup. Actual path,
mode, link count, attributes, file identity and size are recorded before the
admission decision. Its exact bytes and identity are compared before and after
the call. Every invocation emits the bounded `NEMO_SYSTEM_EXECUTABLE` observation
and retains the same JSON. A command or verification failure remains primary
if reader close or evidence publication also fails.

The ordinary `plain()` guard is byte-identical and still requires a single-link
independent file for every source, archive, model, original image, derived copy
and evidence input. This exception grants no authority to any other hardlinked
file and changes no Authenticode, PE preservation, two-copy equality, Unicode,
model, runtime, process deadline or native-result requirement.

One additional complete controller method uses real inert files/hardlinks and
the actual utility reader, with only the OS-directory query and process command
boundary substituted. It checks fixed selection despite an environment
override, retained ownership, actual Windows write denial or POSIX change
detection, directory/size refusal and first-error preservation after a close
fault. It executes no PowerShell, model or application. All eight previous
methods remain; the controller module now has nine, and the required six-module
gate now contains 157 cases with zero skips required. This correction and its
actual OS operands/native path remain NOT_RUN until the new gate executes.

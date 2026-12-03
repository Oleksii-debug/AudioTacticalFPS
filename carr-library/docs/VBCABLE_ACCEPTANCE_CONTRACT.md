# Guarded VBCABLE alternative for owned NVDA acceptance

This is a prerequisite for disposable GitHub-hosted Windows qualification.
It does not install an application or change a person's desktop. Scream remains
the default preparer selection. VBCABLE is selected explicitly with
`-AudioDriver vbcable-pack46-x64` only after review of actual ordinary
Windows catalog and member signing results. No native result is supplied by
these source contracts.

## Exact package and ordinary admission

The full official Pack46 archive is retained at its original 1,324,680 bytes,
SHA256 `bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90`.
Extraction keeps all 31 files, including the vendor readme and unexecuted
installers. Only the pinned x64 Win10 INF is passed to installed Microsoft WDK
DevCon. Its undecorated SourceDisksFiles declares both x64 and ARM64 SYS files;
both remain in the staging directory and receive explicit catalog membership
verification. No vendor executable is run.

The producer repeats ordinary Authenticode checks on the CAT and both SYS files.
It then executes installed, locked, ordinarily trusted Microsoft SDK SignTool
with `verify /kp /v <CAT>` for the standalone catalog. Each INF/SYS member uses
`verify /kp /v /o <this Windows version> /c <CAT> <member>`.
The standalone catalog's receipt has `os_policy: null`; only the three
catalog-member rows carry the explicit current Windows version. The native
consumer checks that these three versions match its own running Windows.
Each current
actual exit, exact arguments, file hash, raw stdout and raw stderr is retained.
Every check must succeed before installation begins. A prior inspection receipt
cannot authorize installation. No trust store, test-signing, Secure Boot, Code
Integrity or default audio-route setting is changed by this alternative.

The explicit `PythonExecutable` already prepared under RUNNER_TEMP runs the
source-only command bridge with `-I -B -X utf8`. The bridge verifies its exact
Git source and the uninstalled application condition. It reuses the existing
`audio.capture_process.run_process` with an owned family, bounded AudioBudget
and diagnostic nonzero exits. It settles retained cleanup before completion.
PowerShell reads regular result files, never inherited stdout/stderr pipes.
The verifier/member locks remain held through completion. The command budget remains the operation deadline. A separate parent diagnostic
deadline records failure after a further 15 seconds, while retaining the bridge
and all caller-held file locks until a current-source settlement witness arrives.
Late settlement does not erase that failure. An exited bridge without a witness
remains an explicit retained pending owner; later driver cleanup refuses its
marker. The disposable workflow bound can end that failed scenario but is never
reported as native family settlement. Generic exception type is not a witness;
only a normal owned-runner return or its actual retained-owner quiescent event
can authorize a SETTLED receipt.

## Native ownership and capture

The initial native inventory must contain no matching device, service or package.
The producer repeats that absence check immediately before the install. The
literal INF hardware ID is VBAudioVACWDM and the kernel service is VBAudioVACMME.
Only one new healthy native adapter is admitted. Ownership records include its
actual PnP ID, hardware IDs, Media class, software driver key, OEM INF, version,
service configuration, resolved DIRID13 image and the actual installed
INF/CAT/x64/ARM64 package bytes. The service must actually be running.

The existing topology helper must then find exactly one active render endpoint
connected to that exact adapter. The runtime receipt must contain the complete
six-field render_capture row. VBCABLE never enters the historical Scream UDP
path, even if the capture factory is called directly. The existing WASAPI
adapter re-observes the full topology before and after real capture and the
fresh NVDA profile uses the literal endpoint ID without changing global routing.

Cleanup re-observes complete ownership and refuses changed or missing identity.
It removes only the captured device instance and then its exact owned OEM INF
through ordinary PnPUtil, without wildcard, /force, /uninstall or reboot.
Another device using the package prevents removal. Incomplete ownership is
retained as failure. Archive and evidence files are preserved. Source contracts
never stand in for kernel trust, driver load, endpoint enumeration, rendered
audio, NVDA speech, physical listening or manual acceptance.

## Focused source gates

From carr-library:

```text
python -I -B -X utf8 scripts/ci_check.py tests/ui/test_nvda_acceptance_evidence.py tests/ui/test_nvda_wasapi_binding.py tests/ui/test_nvda_vbcable_receipt.py tests/ui/test_windows_prerequisite_command.py
pwsh -NoProfile -NonInteractive -File tests/ui/test_vbcable_audio.ps1
```

The existing Scream and WASAPI modules remain complete compatibility gates.
New receipt tests cover the coupled pins, current-run evidence, native ownership,
mandatory capture and actual file readback. The process module uses real
synthetic subprocesses for diagnostic overflow, nonzero output, deadlines and
an exited leader whose descendant retains its pipes. The PowerShell contracts
execute shipped orchestration against explicit native boundaries, and real
archive/file/disposal helpers. These tests do not install or qualify a driver.

## Primary API references

- Official package: https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip
- Vendor product and license: https://vb-audio.com/Cable/ and https://vb-audio.com/Services/licensing.htm
- SignTool policy: https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/signtool
- DevCon exact hardware ID: https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/devcon-install
- DIRID13: https://learn.microsoft.com/en-us/windows-hardware/drivers/develop/run-from-driver-store
- Actual software key: https://learn.microsoft.com/en-us/windows-hardware/drivers/install/devpkey-device-driver
- Actual published INF: https://learn.microsoft.com/en-us/windows-hardware/drivers/install/devpkey-device-driverinfpath
- Native package inventory: https://learn.microsoft.com/en-us/powershell/module/dism/get-windowsdriver
- Exact PnPUtil removal: https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/pnputil-command-syntax

## Original diagnostic and corrected command shape

The read-only collector for original run 47059074299 independently downloaded
and hashed artifact 15705446775 (49,549 bytes; SHA256
`b924c8da2f9ad90a8cf080fbc631a7a0864e1945836abdaac8a4541b40e76f0e`).
Its original `kernel-signature-14.txt` reports that `/o` requires a catalog
selection option; the three retained member diagnostics report incompatible
`/o` and `/pa` arguments. Collector run 47083613408 did not repeat signing
verification or install a driver. Those command-parser errors do not establish
whether the package satisfies the native kernel trust policy.

The guarded producer already required `/kp` for all four checks. This correction
removes the invalid `/o` only from the standalone catalog check, while retaining
`/o` plus explicit `/c` for all three members. The receiver refuses old invalid
standalone arguments, weakened `/pa` policy, missing member OS selection and
changed current-run files. Actual ordinary verification, installation, endpoint
capture and NVDA remain required; source review supplies none of those outcomes.

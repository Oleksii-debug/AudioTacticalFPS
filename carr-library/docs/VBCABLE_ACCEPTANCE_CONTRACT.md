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
the documented `verify /kp /v /c <CAT> <member>` form. All four receipt rows have
`os_policy: null` because no explicit target-OS argument was passed. The producer
records the actual host version separately as `host_os_version`; the native
consumer compares that observation with its own running Windows before reading
the retained command and package files. The receipt requires
`kernel_verification_scope: CURRENT_HOST_KERNEL_POLICY` and
`explicit_os_target_qualification: NOT_QUALIFIED`. This preserves current-host
kernel-policy verification without claiming an explicitly selected OS version
or acceptance on other Windows versions.
Each actual exit, exact arguments, file hash, raw stdout and raw stderr is retained.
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
INF/CAT/x64 SYS bytes. The observed DriverStore directory must have the exact
`vbmmecable64_win10.inf_amd64_<16 hex>` name, and the service image must resolve
to its pinned x64 SYS file. The ARM64 image remains mandatory in the full source
archive, staging file checks and all four kernel-policy verification commands;
it is not required in this architecture-specific installed directory. The
service must actually be running.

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

The earlier guarded correction at `0c0e5ebf2a70faf0254b756aa561231cb4d89f09`
already required `/kp` for all four checks. It removed `/o` from the standalone
catalog while retaining it for all three explicit catalog-member checks.

The actual subsequent [run 47095624146](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47095624146)
then completed the standalone CAT kernel check with exit 0. Its first member,
the exact pinned INF, returned exit 1 before installation. The retained raw
stderr is 69 bytes (including CR CR LF), SHA256
`28969f1298272f62afac01f1f1d371f626eb533b82d2238b6cd01d3786fa552e`:

> SignTool Error: The /o option is incompatible with the /pa option.

The [read-only collector 47103119340](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47103119340)
verified the entire original ZIP and the exact request, completion receipt and
raw diagnostic members. The request contains `/kp`, not `/pa`. It passes
unchanged through the JSON command bridge into the owned source runner's
`subprocess.list2cmdline` / `CreateProcessW` route; no shell or policy-option
substitution is used. The observed ordinarily Microsoft-signed SDK executable
has product version `10.0.26100.9457`, SHA256
`0d0189af3356554a462c2a60d0d59f6006b68d743f5c0cc93c530b083706f075`.
No primary documentation or captured help establishes why this build names
`/pa` in that diagnostic. It is an observed argument/policy rejection, not
evidence of a bad INF signature or of an implicit option conversion.

This correction removes only `/o` and its version argument from the three
member commands. Microsoft's [driver SignTool examples](https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/signtool)
explicitly document the retained kernel-policy catalog-member form.
Microsoft's [general option documentation](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)
separately recommends explicit OS targeting and warns that results can vary
between operating systems; that qualification is therefore recorded as
`NOT_QUALIFIED`, not inferred from the observed host version.

All four actual kernel-policy checks, the fixed catalog and full package bytes,
ordinary Authenticode, source-owned process settlement, native tool identity and
pre-install ordering remain mandatory. The receiver rejects reintroduced
`/o`, substituted `/pa`, missing catalog or policy records, forged target-OS
success and changed current-run files. Actual ordinary verification,
installation, endpoint capture and NVDA remain required; source review supplies
none of those outcomes.


## Observed installed-architecture correction

Receiver `444071d4272c3de6e083a72639d9ec3cd77261c1`, run 47107626846 /
job 144257529017, actually completed all four ordinary current-host `/kp`
checks with exit zero and settled command ownership. The subsequent installation
reached native ownership observation, where the producer incorrectly required
`vbaudio_cable64arm_win10.sys` inside the actual `_amd64_` DriverStore directory.
The original absent-file failure and refusal to clean up unproved partial
ownership remain unchanged in evidence commit
`bed73790f7cb4b82bad365be9df5fe4deaab002c`.

The corrected installed producer/consumer require exactly the pinned INF, CAT
and x64 SYS observations plus the published OEM INF, already bound to the exact
amd64 directory and native service image. Full staging and four-command signing
checks, current-run initial absence, device/service/endpoint ownership and cleanup
comparison are unchanged. The complete 19 Python receipt methods remain selected;
two actual temporary-file observer cases extend the PowerShell suite from 16 to
18 contracts. The new cases admit the real three-file amd64 layout and reject
missing/changed members, foreign architecture/metadata and a changed published
INF. They qualify source behavior only; fresh driver, WASAPI and NVDA execution
is still required.

Microsoft documents source-file location separately from the CopyFiles-selected
installed set: https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-copyfiles-directive
and https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-sourcedisksfiles-section.

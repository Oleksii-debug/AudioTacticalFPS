# Actual NVDA announcement qualification

This is a scoped, automatic screen-reader test. It executes the official NVDA
binary and captures text that NVDA produces for real installed wx controls,
using NV Access's unchanged SystemTestSpy synthesizer and Robot library.
The test synthesizer emits no audio. A passing run establishes neither physical
hearing nor manual keyboard/NVDA acceptance, Braille, or complete application
accessibility.

## Frozen upstream and license

- [Official NVDA 2026.3.2 release](https://github.com/nvaccess/nvda/releases/tag/release-2026.3.2)
- Installer: nvda_2026.3.2.exe, 70,215,952 bytes.
- Published SHA-256: daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e.
- [Exact matching source](https://github.com/nvaccess/nvda/tree/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42)
- [Official system-test protocol](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/tests/system/readme.md)
- [Authoritative license](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/copying.txt):
  GPL version 2 or later, with the documented exceptions for non-GPL components
  in plugins/drivers and Microsoft distributable code. The upstream checkout
  and license are retained during qualification; NVDA is not included in the
  application or committed as a binary.
- The two Robot dependency versions and wheel hashes in requirements.lock are
  copied from that source's uv.lock.

pins.json records the exact installer and helper identities. The workflow verifies
both installer SHA-256/size and its Authenticode status before installation.
It verifies the upstream commit and selected helper Git blobs before loading
the official harness.

## What runs

The separate res13-nvda-qualification workflow is restricted to disposable
GitHub-hosted Windows 2022. It installs the exact application source into a
private Python environment and uses a separate Python 3.13 Robot environment.
NVDA's documented installed mode runs with a temporary profile, with update
checks/usage statistics disabled by the unchanged official test configuration.
An already running NVDA or an occupied port 8270 causes refusal before installation.

fixture_host.py reuses the synthetic data from the existing
tests/ui/probe_literature_matrix_providers.py. It opens the actual
make_matrix_dialog implementation from the installed application, verifies the
loaded literature/translation helper bytes against the exact checkout, and
holds its real modal window for an external observer. It does not manufacture
speech, call NVDA speakText, or replace wx controls.

Two Robot cases exercise English and Ukrainian application interfaces. NVDA's
own interface remains English, allowing a fixed English role/state oracle.
Each case records six actual observations:

1. NVDA+Tab reports the focused product checkbox's name and role.
2. Space unchecks it; native BM_GETCHECK and NVDA's state announcement agree.
3. Space checks it again with the same independent verification.
4. Tab reaches the product theme choice and NVDA reports its name and role.
5. Shift+Tab returns to the checkbox and NVDA reports the real target.
6. Escape dismisses the product modal dialog and returns focus to the synthetic
   owner's native button. This last assertion qualifies the modal fixture,
   not every main-window focus route.

Before and after each speech observation, an independent Win32 observer requires
the owned fixture PID, foreground root HWND and actual focused control HWND.
Speech is read only after a new index in the official NVDA spy. The real loopback
listener's PID, executable path/hash and product version identify the NVDA process.
Missing focus, empty/stale speech, another foreground window, timeouts and missing
observations fail the job. No such condition is converted to a skip or PASS.

The 12 tests in test_res13_nvda_receipt_admission.py are synthetic negative/receipt
checks only. They are not actual NVDA execution and are recorded separately.

## Evidence and limits

A successful run requires both Robot cases, all 12 ordered observations, settled
fixture processes, exact installed source origins, zero Robot failure/error/skip
nodes, and an independently admitted nvda-announcements.json. Artifacts retain
raw announcements, gesture/index intervals, before/after HWND observations,
fixture logs, Robot XML/log/report, NVDA logs, and the release/installer receipt.

Actual NVDA execution remains NOT_RUN until the Windows workflow executes.
Portable receipt tests exercise admission only; they do not count as NVDA
execution. Pushes to resonance/finalize-product-20261202 and explicit workflow
dispatch run this installed literature-control gate.

The complementary res02-actual-nvda workflow observes source-reader navigation,
bookmarks and exact source text in both English and Ukrainian, in source and
installed modes. It uses a read-only observation plugin with official portable
NVDA; its results are retained separately from this literature-control gate.

This gate adds actual NVDA-generated announcement text to existing wx/UIA/MSAA
evidence. It does not close manual NVDA, acoustic quality, physical keyboard,
Braille, all menus, studio, reader, file pickers, or final installed distribution
acceptance. The existing docs/ACADEMIC_SEARCH_NVDA.md remains the manual protocol.

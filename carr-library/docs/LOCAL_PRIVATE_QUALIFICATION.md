# Run the installed private qualification on Windows

`scripts/run_private_installed_qualification.py` runs the existing private
OpenVoice and supplied-ASR qualification on a Windows computer or Windows
runner that you control. It does not need a GitHub-hosted Actions job. It uses
the existing private recipe and its original finalizer; it does not create
replacement tests or manufacture an acceptance result.

This is a maintainer's qualification command. Normal recipients install the
qualified application through `ResonanceSetup.exe` and use its setup entries.
They do not need these source checkouts to read documents or use an installed
component.

## Exact input and acceptance boundary

The runner admits these existing commits by local Git identity and the actual
bytes of every file in the required source directories:

| Directory under the workspace | Repository | Required commit |
| --- | --- | --- |
| `product` | `Oleksii-debug/AudioTacticalFPS` | `3645baee3fbabafb999fa7cdd1afef1789173748` |
| `acquisition` | `Oleksii-debug/AudioTacticalFPS` | `c0bfd771de73bd113e899069323fc66914475e09` |
| `private-qualification` | `Oleksii-debug/kx-47` | `6c2fe87eb6c945ece677128442edbbd7a42cafec` |
| `private-handoff` | `Oleksii-debug/kx-47` | `00010261552b7868d61de503fd56a00a26b69d3b` |

The private workflow is
`.github/workflows/res01-res07-installed-join.yml`, SHA-256
`24cbf52dd7d234b6975648ef6a0606fb42c9156a0d5e02cd891a77e7be3b0cb2`.
Only its twelve named qualification steps and its observation-capture step
are executed. Its global Git configuration, private-release upload and Actions
artifact-upload steps are excluded. There is no arbitrary YAML execution mode.
The private source stays in the private checkout and the local output.
The literal PowerShell bodies retain the Actions runner's standard terminating
error preference and final native exit-code propagation. The local receipt
records both the source body and executed-script hashes.

The required transferred CORE manifest is
`20e7dac20991460fef5ac52c173ca0896c3bc48fee107b3551c91c588c0e21dc`.
The original recipe still requires its successful public run, all **77 source
contracts**, the exact rebuilt manifest before installation, the unchanged
sealed offline installer, actual installed consumer origins, actual OpenVoice
and original-worker inference, active outbound program blocks, cancellation
and restart, independent restore, and all **15 original observations**.
The whole qualification keeps the existing 180-minute budget.

A local result identifies its origin as `local_windows`. It is not a new
GitHub Actions result. The original finalizer continues to state its limits,
including unqualified human listening, speaker similarity and distribution.
An old PASS, a source-only test or a completed plan cannot close the installed
join.

## Prepare a fresh workspace

Use a Windows x64 qualification account with CPython 3.11, Git and PowerShell 7
already installed. The Microsoft Visual C++ prerequisite must already be
available through the application's normal setup route. Run the actual
qualification in an elevated PowerShell terminal: the existing checks create
temporary outbound rules for exact executable paths. No firewall profile is
disabled.

Create fresh dedicated checkouts. Preserve Git bytes with `core.autocrlf=false`.
The private repository must be accessible through your existing normal Git
authentication. These commands do not change global Git settings:

```powershell
$Sources = 'C:\ResonanceQualificationSources'
New-Item -ItemType Directory -Path $Sources -ErrorAction Stop | Out-Null
git -c core.autocrlf=false clone --no-checkout https://github.com/Oleksii-debug/AudioTacticalFPS.git "$Sources\product"
git -C "$Sources\product" -c core.autocrlf=false checkout --detach 3645baee3fbabafb999fa7cdd1afef1789173748
git -c core.autocrlf=false clone --no-checkout https://github.com/Oleksii-debug/AudioTacticalFPS.git "$Sources\acquisition"
git -C "$Sources\acquisition" -c core.autocrlf=false checkout --detach c0bfd771de73bd113e899069323fc66914475e09
git -c core.autocrlf=false clone --no-checkout https://github.com/Oleksii-debug/kx-47.git "$Sources\private-qualification"
git -C "$Sources\private-qualification" -c core.autocrlf=false checkout --detach 6c2fe87eb6c945ece677128442edbbd7a42cafec
git -c core.autocrlf=false clone --no-checkout https://github.com/Oleksii-debug/kx-47.git "$Sources\private-handoff"
git -C "$Sources\private-handoff" -c core.autocrlf=false checkout --detach 00010261552b7868d61de503fd56a00a26b69d3b
New-Item -ItemType Directory -Path 'C:\ResonanceQualificationRuns' -ErrorAction Stop | Out-Null
```

Stop if any Git command fails. Do not copy a newer checkout over a pinned one.
Git identity and file-byte verification happen again in the runner. Ignored
extra files in the required source directories are rejected as well, so use
fresh checkouts without prior builds or Python caches.

Keep the runner itself outside those fixed checkouts; it is supplied by the
current first-party tools revision. For example, save it as
`C:\ResonanceTools\run_private_installed_qualification.py`. No private owner
code is embedded in that file.

## Review the plan

```powershell
py -3.11 -I -B C:\ResonanceTools\run_private_installed_qualification.py `
  --workspace C:\ResonanceQualificationSources `
  --output C:\ResonanceQualificationRuns\run-001
```

The default only reads local Git identities and source files, then prints a
JSON plan. It creates no output, downloads nothing, runs no PowerShell recipe
and does not require a credential. Expected status: `PLANNED_NOT_RUN`.

`--git` and `--powershell` can select absolute paths when `git.exe` or
`pwsh.exe` is not on `PATH`. PowerShell is needed only for execution.

## Execute the unchanged qualification

The existing `GITHUB_TOKEN` environment variable must permit reading the
already-reviewed private companion assets in `Oleksii-debug/kx-47`. Use your
normal secure environment provisioning; never put the token in the command
line, source file, screenshot or report. The runner does not request, print or
write the value. Only the private input-acquisition step receives it, and that
existing reader removes it before preparing child processes. Other ambient
credentials, Python startup variables, pip-source settings and proxy variables
are not inherited by the qualification children.

```powershell
py -3.11 -I -B C:\ResonanceTools\run_private_installed_qualification.py `
  --workspace C:\ResonanceQualificationSources `
  --output C:\ResonanceQualificationRuns\run-001 `
  --execute
```

This explicit action downloads the reviewed build/model inputs and the
existing private companion, builds and installs a disposable CORE, and runs
the native qualification. It creates a separate build-host virtual
environment. Pip does not install into the invoking Python environment. The
recipe may create its normal ignored wheel-build files in the dedicated
`product` checkout; tracked sources are verified before every stage.

Progress is announced one step at a time in the terminal. Child output is
retained in local log files rather than sent to a remote service. All native
process trees use the existing product's owned Windows Job mechanism. On
failure or interruption, descendants are stopped before cleanup of the twelve
possible rules belonging to this unique local run. Other firewall rules are
preserved.

## Results and recovery

The output contains `intent.json`, `local-run.json`, the executed pinned
PowerShell bodies, per-step logs, and the original evidence under
`temp\private-installed-join-local-…-1\evidence`. The original qualified
OpenVoice bootstrap ZIP, when produced, remains under that run's
`components\openvoice\delivery` directory. Nothing is uploaded or published.

`LOCAL_INSTALLED_JOIN_PASS` is emitted only after the unchanged private
finalizer completes with the same CORE M and all fifteen observations.
`local-run.json` names the exact `joined-result.json`, installed CORE and
component paths. Owner-delivery assembly can then consume and independently
verify those original files. The wrapper does not label the full platform or
an assembled owner ZIP as qualified.

For `FAIL`, `INTERRUPTED` or `NOT_CONFIRMED` cleanup, preserve the entire output.
Read the log for the named failed stage and the firewall-cleanup log. Never
replace a failed observation with a prior successful record. The retained
`scripts\cleanup-owned-firewall.ps1` is limited to this run's twelve unique
rule names; it can be rerun from an elevated PowerShell terminal after the
owned process tree has stopped. A subsequent qualification needs a new output
directory and fresh source checkouts. This tool does not delete failed output,
alter account billing, register a hosted runner or change GitHub settings.

## Verification of this launcher

The portable tests exercise exact-recipe admission, the finite operation list,
real local Git-blob comparison, ignored import overlays, changes after
admission, read-only planning, output isolation, environment confinement,
credential redaction and exact owned-firewall cleanup names. They use authored
inert fixtures and do not claim a Windows or model execution result:

```text
python -B -m unittest discover -s tests/packaging -p test_local_private_qualification.py -v
```

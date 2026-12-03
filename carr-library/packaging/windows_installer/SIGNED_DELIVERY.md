# Explicit publisher signing for the standard Windows installer

The existing Inno builder has two modes. Without a signing profile it retains
the unsigned diagnostic candidate and every existing qualification requirement.
With an explicit public profile it signs during compilation, verifies the final
Windows Authenticode signature, and writes a distinct signed-candidate receipt.
No signing identity, key, certificate authority, timestamp service or update
publisher is selected by this repository.

This is an implementation route, not evidence that a release has been signed.
The source tests use non-executable fixtures at the process boundary. A release
still needs the owner's actual certificate/tool inputs, the exact signed bytes,
a completed native lifecycle, and the remaining acceptance evidence.

## Three independent kinds of signature

| Mechanism | What it establishes | Existing authority input |
| --- | --- | --- |
| Windows Authenticode | Windows validates the embedded publisher signature and timestamp on the installer and uninstaller | An explicitly selected existing publisher certificate accessible to Windows SignTool |
| TUF repository metadata | The independently trusted update publisher authorizes an exact package digest, build and channel | Independently supplied bootstrap root bytes/digest and the publisher's signed repository |
| Ed25519 permission envelopes | The configured issuer authorizes the exact entitlement subject, device, policy and features | Explicit issuer public key and signed envelope |

An Authenticode signature does not configure TUF, grant an entitlement, or
qualify a native update. The standard setup's embedded sealed manifest binds
the included payload inventory. This route does not add an individual embedded
signature to every bundled third-party executable.

## Explicit public profile

Use a reviewed Windows SDK installation and an already authorized signing
certificate in its CurrentUser or LocalMachine **My** store. The certificate
must already be usable by the Windows signing host, including any owner-managed
hardware/key-provider authorization. This code neither exports nor imports a
private key and has no password, PFX, arbitrary-command or automatic-certificate
selection option.

Create a local UTF-8 JSON file outside the repository with exactly these fields.
Replace each angle-bracket placeholder with the owner's reviewed public value:

~~~json
{
  "schema": 1,
  "signtool": "C:\\<reviewed-sdk-directory>\\signtool.exe",
  "signtool_sha256": "<64-lowercase-hex-reviewed-tool-sha256>",
  "certificate_sha1": "<40-lowercase-hex-existing-certificate-thumbprint>",
  "certificate_store": "CurrentUser",
  "timestamp_url": "https://<approved-rfc3161-service>/<public-path>"
}
~~~

The SHA1 field is Windows' certificate **selector**; file and timestamp digest
algorithms are SHA256. The receipt additionally records the selected certificate's
SHA256 fingerprint. The SDK tool path must be absolute, local, regular and
unlinked. No PATH lookup or UNC tool execution is used. Both the public profile
and SDK executable are read through the existing retained-file guards.

The timestamp URL accepts HTTP or HTTPS, the ordinary port or explicit 80/443,
and no credentials, query, fragment, whitespace or command substitution. It is
an explicit operator input; the repository does not choose or discover a TSA.
RFC3161 timestamping and Windows certificate/revocation verification may use the
network during this signing step. They do not change runtime egress behavior.

## Sign the user-facing launch entry before sealing

Use the same profile when assembling the complete transfer core:

~~~powershell
python -I -B -X utf8 packaging/assemble_owner_delivery.py `
  --work C:\Release\NewSignedCoreWork `
  --source-commit <exact-source-commit> `
  --signing-profile C:\Release\publisher-profile.json
~~~

The existing assembler forwards this explicit profile to the native launcher
builder and then to bundle admission **before** the core manifest is sealed.
The launcher builder preserves its inspected unsigned PE and exact C/toolchain
source provenance, signs only that fresh compiler output, verifies its final
native signature, and records the final signed digest in a schema-2 receipt.
Bundle admission requires the same profile and repeats native verification.
The original unsigned launcher route remains available for diagnostic builds.

Direct builder users supply --signing-profile to build_launcher.py and
--launcher-signing-profile to build_windows_bundle.py. Do not sign
ResearchLibrary.exe after it has entered a sealed core: its manifest, PE receipt
and source-bound inventory would become inconsistent. Signed setup preparation
requires this signed launch entry with the same selected publisher and reuses
the full launcher source/PE/native admission before allocating setup output.

## Build the signed candidate

Build the reviewed sealed core and pinned Inno 6.7.4 toolchain first. Use a new
private output directory outside all Git worktrees:

~~~powershell
python -I -B -X utf8 packaging/windows_installer/build_setup.py `
  --bundle C:\Release\NewSignedCoreWork\transfer-base `
  --bundle-manifest-sha256 <exact-manifest-sha256> `
  --output C:\Release\NewSignedBuild `
  --iscc C:\ReviewedInno\ISCC.exe `
  --toolchain-receipt C:\ReviewedInno\toolchain-receipt.json `
  --signing-profile C:\Release\publisher-profile.json
~~~

Omitting the compiler arguments prepares source only, even with a profile:
the status stays SOURCE_PREPARED/authenticode-pending. A missing or changed
tool, incomplete profile, signature warning, wrong certificate, missing
timestamp, untrusted signature or changed output cannot promote it.

Inno receives two explicitly named command-line SignTools. The first signs
with the selected certificate, /fd SHA256 and RFC3161 /tr plus /td SHA256.
The second runs verify /pa /all /tw. A nonzero result, including SignTool
warning code 2, fails compilation. SignedUninstaller=yes covers Inno's
uninstaller during compilation; an old cached signature is never reused.
Use a new build directory after a failed signing attempt.

After compilation, the builder independently runs native verification of
the final setup and checks the embedded signature type, exact certificate
selector, certificate SHA256 and timestamp certificate. It uses Windows'
own PowerShell modules and removes an inherited PowerShell 7 module path.
The executable and selected SDK tool remain held against mutation while
the exact final digest/size and signature evidence are recorded. Signed-mode
compiler and verifier children reuse the existing native JobProcess owner;
timeout, constructor failure and interruption retain ownership until confirmed
cleanup. Regular-file output is checked against a byte budget while waiting;
only bounded UTF-8 signature JSON or a bounded diagnostic tail is read.

No /as option is used and a prior compiled executable/cache is refused.
The build does not intentionally create multiple signatures. The /all check
also rejects an invalid additional signature, while the embedded signer
observed by Windows must still match the explicitly selected certificate.

A successful signed build has schema 2, BUILT_NOT_INSTALLED,
authenticode-verified-candidate and authenticode_verified=true. It still has
windows_installation_verified=false and nvda_verified=false. An unsigned
build keeps schema 1 and unsigned-private-candidate. Editing a receipt or
signing an already receipt-bound EXE afterwards is not this route: its exact
digest and source/manifest/helper checks would no longer agree.

## Qualify the actual signed setup and uninstaller

Use the existing isolated native Windows acceptance account with no prior
Resonance installation or unowned Resonance shortcuts. Supply the public
profile explicitly; certificate private-key access is not needed merely to
verify. The same pinned SDK bytes and public profile values are required
(the tool may reside at another absolute local path with identical bytes).

~~~powershell
python -I -B -X utf8 scripts/windows_standard_installer_smoke.py `
  --setup C:\Release\NewSignedBuild\compiled\ResonanceSetup.exe `
  --build-evidence C:\Release\NewSignedBuild\setup-build.json `
  --work C:\Release\NewSignedNativeWork `
  --report C:\Release\NewSignedNativeEvidence `
  --signing-profile C:\Release\publisher-profile.json
~~~

The original setup stays retained for the whole lifecycle. All existing
installation, shortcut, lease, recovery, repair, uninstall and user-library
preservation gates still run. For a signed candidate the probe additionally
verifies the exact installed repair setup, the actual uninstaller and
ResearchLibrary.exe before and after repair. Both executable roles must have
the same publisher certificate as the admitted setup. The launcher must also
match its sealed signed build receipt and retain identical bytes after repair.
A failed signature check cannot produce PASS.

The result preserves separate NVDA, unprivileged-account and native network
trace statuses. Actual signing alone does not fill those gates.

For the complete transferable core, retain the existing owner qualification:

~~~powershell
python -I -B -X utf8 packaging/assemble_owner_delivery.py `
  --prepared-setup C:\Release\NewSignedBuild `
  --setup-result C:\Release\NewSignedNativeEvidence\result.json `
  --core C:\Release\NewSignedCoreWork\transfer-base `
  --source-commit <exact-source-commit> `
  --output C:\Release\NewQualifiedSignedSetup
~~~

This still requires all existing native lifecycle booleans and the exact core,
source and setup identities. It now additionally requires the installed and
repaired setup, launch-entry and uninstaller signature evidence for the signed mode. The private-runtime/FFmpeg
transfer refusal and guarded archive publication are unchanged.

## Managed update package and final authority

create_update_target.py accepts the same signed prepared directory. It repeats
native verification before the existing guarded two-member ZIP publication.
Only ResonanceSetup.exe and setup-build.json enter that ZIP. Public signing
configuration, certificate private keys and host credentials do not.

The target report remains unsigned-managed-update-target with
publisher_authority=NOT_PROVISIONED and native_update=NOT_RUN. Separate
setup_release_status/setup_authenticode_verified fields describe the embedded
EXE. The independent publisher must still authorize that **final ZIP digest**
in its existing TUF repository. Use the existing check-update/download-update
route with an independently pinned root; synthetic test roots are not a release
publisher. See [MANAGED_UPDATES](../../docs/MANAGED_UPDATES.md) and
[TRUSTED_CLIENT](../../docs/TRUSTED_CLIENT.md).

The current automated qualification workflows remain unsigned diagnostics.
This change does not add a secret, alter a workflow/ref, publish an artifact,
accept a certificate authority or import a trust root. The missing private
inputs are the owner's existing authorized publisher certificate/provider,
the reviewed SDK identity and approved timestamp endpoint; update distribution
also needs the independently trusted publisher repository/root.

## Focused source regression command

~~~powershell
python scripts/ci_check.py `
  tests/packaging/test_setup_authenticode.py `
  tests/packaging/test_standard_installer.py `
  tests/packaging/test_assemble_owner_delivery.py `
  tests/security/test_managed_installation.py
~~~

These tests cover source contracts and real file/receipt refusal boundaries.
The new module does not claim native signing and creates no keys/certificates.
Record native signing as NOT_RUN until actual publisher inputs are used.

## Primary implementation references

- [Microsoft SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool):
  /sha1 certificate selection, /fd and /td, RFC3161 /tr, Authenticode /pa,
  all-signature /all verification and timestamp-warning /tw.
- [Microsoft signature verification](https://learn.microsoft.com/en-us/windows/win32/seccrypto/using-signtool-to-verify-a-file-signature):
  success, failure and warning exit statuses.
- [Microsoft Get-AuthenticodeSignature](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.security/get-authenticodesignature):
  literal-path signature details and embedded versus catalog signatures.
- [Inno SignTool](https://jrsoftware.org/is6help/topic_setup_signtool.htm) and
  [SignedUninstaller](https://jrsoftware.org/is6help/topic_setup_signeduninstaller.htm).
- Exact pinned Inno 6.7.4 [ISCC command parsing](https://github.com/jrsoftware/issrc/blob/is-6_7_4/Projects/ISCC.dpr)
  and [compiler signing implementation](https://github.com/jrsoftware/issrc/blob/is-6_7_4/Projects/Src/Compiler.SetupCompiler.pas).
  The implementation uses its supported /S contract; it does not assume newer
  compiler options from the latest online documentation.

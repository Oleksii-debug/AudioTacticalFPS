# Windows PowerShell module environment after the actual 7a9 failure

The original run 47169792792, job 144479667144, is retained as FAILURE. All
157 source cases passed. Its fixed System32 PowerShell image passed the actual
retained-reader check: 450,560 bytes, two component hardlinks, and unchanged
SHA256 38f4384643b3fa0de714d2367b712c2e0fa1c89e2cfd131ae6b831ad962b1033.
The independent signature command then failed while autoloading
Microsoft.PowerShell.Security. The 601-byte original stderr has SHA256
f48d33c046830edebedd90adb9aa96e77c141d0756d66208c0ece502f51e713a.
The original inherited module path and underlying module-import exception were
not recorded. PE derivation and Unicode inference did not run.

Original evidence: commit 4cec4b60e8367790dd775af25657678ced6d2e81,
`docs/evidence/nemo-utf8-20261203/actual-7a9/`.

## Source-grounded correction

Microsoft's official [about_PSModulePath documentation](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_psmodulepath?view=powershell-7.6),
section “Starting Windows PowerShell from PowerShell 7,” describes this exact
launch topology: an intermediate Python process inherits PowerShell 7's module
path and passes it unchanged to Windows PowerShell. Its recommended Python
remedy removes the case-insensitive PSModulePath entry from the child environment.
This is the documented cause class; the unrecorded original path is not presented
as an observed operand.

The diagnostic now removes only that entry from its merged child environment.
The parent environment and every unrelated value remain unchanged. Bounded
original names, values, lengths and hashes are retained in the existing system
image observation. Windows PowerShell constructs its own normal module path.
No execution-policy, signature, source or model guard changes.

The signature command explicitly imports the same Microsoft.PowerShell.Security
module, records the actual PowerShell home/version, selected cmdlet module
path/version and process module path to stderr, and invokes that exact cmdlet.
A failed import preserves its original ErrorRecord and records the underlying
exception text without allowing diagnostic failures to replace it. The strict
five-field signature JSON remains on stdout, and NotSigned with no signer or
timestamp is still mandatory for the original and both derived copies.

## Source contract and scope

The existing real hardlink/held-reader method now also drives the shipped
powershell function with mixed-case inherited and explicit module-path entries,
checks that both are absent from the actual child environment, preserves other
values and the parent environment, and verifies the exact recorded operands.
All nine controller methods and all 157 source cases remain selected. The
workflow, model/runtime/archive pins, PE helper, command budgets and original
public-pack checks are unchanged. This correction is unexecuted until its own
source-first native gate completes; it supplies no derived-PE or Unicode PASS.

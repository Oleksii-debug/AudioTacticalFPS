# Owned-runtime original retention follow-up

Source-only unreferenced child of6cd95610; no execution or service-completion claim.

Two narrow changes precede complete service/runtime contracts:

* Final native stdout/stderr are read from the same retained x+b writer
  descriptors after positive whole-family settlement, before those descriptors
  close. Each original path is also rechecked against its captured device/inode.
  A replaced path cannot cause the original descriptor bytes to disappear.
  Later adopt() still re-reads the exact named bytes before removing only the
  owned temporary files; unread or over-cap tails are never deleted as complete.
* A failure thrown by the logical caller inside the admitted gateway scope is
  explicitly recorded. If every native cleanup, before/after loaded-role,
  held-input/source and raw-log prefix check succeeds, its runtime record is
  STOPPED or CLOSED_WITH_CALLER_FAILURE, preserving the original failure type.
  This does not make the failed logical operation complete or permit a sent
  pending request to replay. It allows prior already-durable successful chunks
  to retain their independently closed native provenance. Startup/cleanup/input
  failures remain FAILED. A complete job still requires exact wire receipts.

The fixed metadata, full model/runtime pins, sole recipe, native/time limits,
24MiB runtime record ceiling and64MiB existing job/snapshot budget are unchanged.
Source tests and atomic job-adoption wiring remain required; neither checkpoint
is a runnable product qualification or a native/model execution authority.

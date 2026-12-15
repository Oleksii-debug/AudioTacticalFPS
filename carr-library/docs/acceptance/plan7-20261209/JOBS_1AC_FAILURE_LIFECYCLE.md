# Exact 1ac jobs native failure and retirement diagnosis

**The initial scenario failed after about 17 seconds; failure retirement then consumed the remainder of the 18-minute workflow step.** The current gate remains FAIL. The new HYBRID reader and restored phase were not reached. This is a read-only diagnosis; existing owners `7559587139` / `7559589145` retain the correction.

Source is `1ac4055c87bb674524de4059a7c0649feacbb72c`, [run 48354223180](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48354223180), EN job `148482836573` and UK job `148482835728`. Both original owner-downloaded ZIPs and complete logs at `/tmp/plan7-jobs1ac-review/` were reused. The accompanying JSON records exact primary hashes, raw controls, failure stacks, runtime versions and final speech events.

## Observed first failure

Both checkpoints contain 101 completed checks, 29 recorded native keys, no consent decision and no recorded transport/network activity. The final fixture request list was not published. `scenario()` reaches the initial HYBRID decline (`approve(..., yes=False)`), then `confirmation()` immediately classifies the two native buttons. Both snapshots contain precisely one owned, enabled `&Yes` and one owned, enabled `&No`, each with TaskDialog ID 0, but **both are still `visible=False`**. The unchanged strict classifier correctly refuses that not-yet-ready snapshot.

| Observation | EN | UK |
|---|---:|---:|
| Native dialog HWND | 394026 | 263110 |
| No-button HWND | 263074 | 263062 |
| Later actual No synth sequence | 123 | 124 |
| Transcript events | 124 | 125 |
| Final result / observer stop / restored phase | absent | absent |

Later raw NVDA events focus and actually speak the same No button. This demonstrates a premature readiness sample; it does not justify removing visibility, ownership, default-No or actual-speech requirements. The existing owner's bounded readiness correction addresses this first failure.

## Why failure retirement is not bounded by the nominal scenario timeout

The exact native API harness is blob `03c4cb2160eaad7bb3e6c32b0f0afaffe2f67268`. Public **02e contains the identical blob**, so copying its complete API harness would not repair this issue.

1. `confirmation()` records the owned HWND/title at lines 472–473 **before** controls enumeration and classifier failure at 477. Missing identity registration is not the cause.
2. `fail()` writes `failure-checkpoint.json` at 233–234 before cleanup. Both ZIPs contain this checkpoint. The missing file is the final `result.json`, written only after `harness.run()` returns.
3. Product `provider_jobs_dialog.py` uses `wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION`, without Cancel. The actual runtime is wxWidgets 3.2.8. Its [native TaskDialog implementation](https://github.com/wxWidgets/wxWidgets/blob/v3.2.8/src/msw/msgdlg.cpp) supplies only Yes/No for these flags and does not enable cancellation; the [Windows message-box contract](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-messagebox) likewise makes Escape ineffective for this button configuration.
4. The failure handler stops every wx timer, sends only Escape to the owned native confirmation, schedules the outer wx loop to exit and calls `EndModal` only on `wx.Dialog` objects. The native Yes/No TaskDialog requires its own valid negative dismissal. An outer-loop exit request does not complete that native modal call.
5. The harness has no independent failure-only retirement guard. Its nominal deadline checks and timeout callback depend on the same wx loop whose timers were stopped. Final JSON publication remains outside the blocked `run()` call.

The source and primary sequence therefore support **an unresolved native Yes/No modal after an early readiness failure** as the explanation for the 18-minute stall. A blocked-thread dump is unavailable, so the exact native wait instruction is inferred from this chain; it is not presented as an observed stack. There is no primary basis for changing executor shutdown, provider transport, backup logic or the new reader.

## Existing bounded pattern to reuse

The qualified **five-second `failed_retirement_exit` pattern exists in the separate common `native_res14_connections_smoke.py`**, not in this API harness. It arms an independent `threading.Timer` before risky failure cleanup, preserves FAIL, writes a failed receipt and exits the owned probe with a nonzero code if retirement cannot finish. The guard remains armed until final receipt publication; stopping wx timers does not disable it.

The current owners can reuse that narrow existing pattern and, where freshly proven, explicitly dismiss only the exact owned No control. A blind Return or affirmative choice is unacceptable. The first checkpoint and failed/unfinished cleanup outcomes must remain truthful. This does not change successful consent, transport or product behavior, and does not extend the existing 540-second initial, 360-second restored, readiness or speech limits.

No patch, alternate host, workflow dispatch, product/native/model execution, owner-worktree edit or remote write was made by this review.

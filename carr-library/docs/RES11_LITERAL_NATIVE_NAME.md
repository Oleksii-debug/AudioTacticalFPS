# Literal native search Name — 3 December 2026

## Reproduced failures retained

Exact product 1d086c5204eb47d405c037ca39333d9cc2460060, provider run
47054062284 / job144072950663:

- EN and UK exact-edition native flows each reached34 observations, then
  rejected UIA and MSAA names whose source-title suffix was
  `Prameň  AT&T` instead of the literal `Prameň & AT&T`.
  Query value, role/focus and the independent selected-edition scope survived.
- Both academic-edition native flows passed51 observations.
- The source step completed58 search-panel,11 receiver and23 literal-label
  cases. Its180-second outer limit killed the exact-edition module before
  ci_check's existing600-second per-module verdict/log could be returned.
- Separate exact1d source run47054062287 / job144072933409 completed that
  module in205.75 seconds:12 passed,19 failed. It did not install optional
  desktop wx; the literal helper imported wx even for portable control doubles.
- Separate exact1d native/model run47054062324 / job144072931377 corroborated
  the same EN Name failure; its two actual MiniLM modules passed19 cases.
  Its UK native scenario was not reached.

These are original failure observations. They are not successful acceptance
of the prior STATIC-only fix or of this candidate. The provider artifact
15703261884 has reported size13177 and SHA-256
a2460cf1c551cc40b5cb631f48cc457c170ba7a3e7a2d95b4fa4c72f2c2b1252.
The failure counts above came from the decoded original job logs; no local
artifact extraction or new Windows execution has been claimed.

## Bounded correction

The visible caption still uses the existing literal STATIC method. The query
keeps its value, keyboard handlers, HWND and tab order. Its actual native EDIT
receives the same complete localized Name through IAccPropServices, for both
UIA Name_Property_GUID and MSAA PROPID_ACC_NAME. This is direct annotation of
the real control, not a custom observer or a changed acceptance expectation.

Every native operation admits only this process's current UI thread and its
EDIT class. Both string annotations must succeed before the Name-change
notification. A partial failure attempts to clear both names. The original
failure survives secondary cleanup failures.

A single control-owned wx destroy handler clears exactly those annotations
while its HWND is alive, then prevents reuse and releases its exact Python
control wrapper. COM interface pointers are
released within the operation on the same thread. An existing apartment is
observed and retained; only an apartment initialized here is uninitialized
here. Control doubles and other platforms retain ordinary SetName/SetLabelText
and do not import an unavailable optional wx dependency.

The provider workflow's source-step limit becomes12 minutes and job limit35
minutes, so the unchanged finite600-second ci_check module limit can produce
a real result. All original case inputs and UIA/MSAA comparisons are retained.

## Source contracts and remaining acceptance

New `tests/ui/test_accessible_edit_name.py` calls the shipped ctypes
interface and vtable against controlled native functions. It checks exact
GUIDs/widths/slots and literal payloads, ownership, partial failure, apartment
balance, updates/reset/destruction and first-error preservation. Existing
desktop handlers additionally assert use of the helper; the optional-wx
regression covers the observed source-only boundary.

All new source contracts and real Windows repeat remain **NOT_RUN** while
the executor is unavailable. The unchanged cross-process EN/UK UIA/MSAA
probes must decide native acceptance; portable tests cannot establish it.

Primary contracts:

- https://learn.microsoft.com/en-us/accessibility-tools-docs/items/win32/control_name
- https://learn.microsoft.com/en-us/windows/win32/winauto/using-direct-annotation
- https://learn.microsoft.com/en-us/windows/win32/api/oleacc/nf-oleacc-iaccpropservices-sethwndpropstr
- https://learn.microsoft.com/en-us/windows/win32/api/oleacc/nf-oleacc-iaccpropservices-clearhwndprops
- https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-cogetapartmenttype
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-notifywinevent
- https://docs.wxpython.org/wx.WindowDestroyEvent.html

Exact Microsoft header blobs used for ABI inspection: oleacc.h
179b03fa7f84399055a7e6638b9d2d67c7ac75e6; UIAutomationCoreApi.h
675367b41c8961fb92ec47c4a84246ef1356b6e8.

The pinned wxWidgets3.2.8 MSW destructor sends the destroy event before
DestroyChildren/DestroyWindow (src/msw/window.cpp blob
44530f7f990b2905e59d29276db0338eed0c31e3).

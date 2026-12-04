# NVDA agile completion candidate — review before execution

Status: prepared immutable source and controller candidates; neither candidate has been executed. No branch or PR has been created by this change.

## Product source

The source donor is e7b69570ea9918eccf299d1fee13e13457e464c3, tree 3299cf4bec79ec28181ade8796e033c0df9e3718, directly descended from efbd142c416006a77b68c1d00272035d01b27442. A recursive immutable tree comparison found exactly two changed blobs: the process-loopback capture script and its complete test module. Application src remains 9207fb96499aad93f979c244e86d41a4e3c56dd0; bootstrap remains f0122ae5349f55ccf39137ca85961e230bfc2212.

The callback now exposes IAgileObject through its existing IUnknown identity, with the same external AddRef/Release balance used for IUnknown and IActivateAudioInterfaceCompletionHandler. It retains the original delegated IMarshal and free-threaded marshaler. No activation parameters, capture scope, private job ownership, native owner lifetime, release order, readiness condition or native cleanup condition is relaxed.

The capture receipt retains the actual CoInitializeEx HRESULT, direct ActivateAudioInterfaceAsync HRESULT, operation-returned boolean, GetActivateResult method HRESULT, raw activation result and a separate validity flag. The callback receipt retains the FTM HRESULT, actual completion count, closed owner/reference state and the first 32 original QI observations. Overflow is explicit and refuses capture qualification; it does not change the native QueryInterface return. Each query contains only the IID, actual unsigned HRESULT, dispatch route and returned-interface boolean. No pointer address is recorded.

The snapshot runs after the owned cleanup path on both success and failure. A diagnostic failure cannot replace the original native failure; it becomes a secondary note. A retained actual owner-type alias keeps the optional observation compatible with the existing portable injected backend factories.

## Primary contract evidence

Microsoft ApplicationLoopback uses WRL FtmBase for its completion handler:
https://github.com/microsoft/Windows-classic-samples/blob/main/Samples/ApplicationLoopback/cpp/LoopbackCapture.h
Observed header blob: 936856c12f70caa2182b9be164a7216361c8817f.

At SDK snapshot d31cac6680cadbaf39045301128048baccec92d2, FtmBase::CanCastTo answers IAgileObject using its controlling IUnknown identity:
https://github.com/microsoft/win32metadata/blob/d31cac6680cadbaf39045301128048baccec92d2/generation/WinSDK/RecompiledIdlHeaders/winrt/wrl/implements.h
Header blob: 22fced38adb78d6db305e4f2312cd439b756302e.

The SDK ObjIdlbase.h declares the marker IID and IUnknown-only inheritance:
https://github.com/microsoft/win32metadata/blob/d31cac6680cadbaf39045301128048baccec92d2/generation/WinSDK/RecompiledIdlHeaders/um/ObjIdlbase.h
Header blob: be6af0fe7243435539cecb9fcebd4bd928b381e1.

Microsoft documents the agile completion requirement:
https://learn.microsoft.com/en-us/windows/win32/api/mmdeviceapi/nf-mmdeviceapi-activateaudiointerfaceasync

These sources establish a missing marker contract in the previous implementation. They do not establish that this gap is the unique cause of the actual Windows Server activation failure.

## Complete source qualification

Every body of the original 17 capture-boundary tests is retained byte-for-byte. Four added methods exercise actual ctypes COM entry points and distinct failure paths:

- Same IUnknown identity and balanced references through IAgileObject.
- Distinct apartment, direct activation, GetActivateResult method and activation-result errors, observed after owned cleanup.
- Bounded QI recording while the actual E_NOINTERFACE/null-output behavior remains unchanged.
- Bookkeeping failure preserving COM return behavior, and snapshot failure preserving the original capture HRESULT and secondary note.

The existing complete six-module gate becomes 21+27+27+24+32+13 = 144 methods, with the same 19 complete compile targets and exact immutable source/module binding. The existing corrected 32-case binding and 13-case job-ownership modules are inherited from efbd, not from the older copies in the e3f verification tree.

The source controller retains the isolated standard-library-only Linux and Windows matrix. It prepares no NVDA, endpoint, driver or application.

## Native qualification

The native successor pins the source donor independently from its own controller checkout. Before any preparation it requires all 144 source contracts, all 11 controller contracts and all 190 existing prerequisite contracts, followed by the unchanged driver/speaker and actual signed WDK checks.

One additional complete controller method exercises activation receipt admission, including missing operands, direct/callback HRESULT failures, changed apartment values, bool/int confusion, nonclosed references, query overflow, altered query shapes and bounded query inventories. Actual success requires the original explicit MTA/direct/method/activation success operands and settled callback. Windows need not query IAgileObject on a successful path, so no invented or mandatory QI event is required; unrelated observed E_NOINTERFACE results remain valid observations.

The source and native candidate branch names are literal and distinct. All 65 inherited workflow blobs were read for trigger review. The other 63 workflows do not match either proposed branch; only the corresponding candidate source or native workflow matches. The review JSON records every workflow blob and push branch inventory. There is no PR creation, no application build/install, and no privacy/trust/device-policy expansion.

The existing original evidence framing remains 6 KiB binary chunks, at most 16 KiB per primary line, all 62 fixed inventory leaves and the unchanged finite aggregate bounds.

## Still unproved

The last actual parent-supplied run 47236406536/job144716599735 failed with direct ActivateAudioInterfaceAsync HRESULT 0x8000000E before the completion result, readiness or gesture. Its original source140, controller10 and prerequisite190 phases passed; the NVDA process exited normally and the whole owned family closed.

Its separate endpoint cleanup failed because the exact previously owned service key remained with Start=4 and DeleteFlag=1. The cleanup source already disposes its explicit diagnostic RegistryKey in finally. No proved owned-handle defect was found to justify a cleanup change. The exact device/package/key absence checks, 15-second/64-observation bound and failure verdict remain unchanged. A future activation success cannot waive that separate cleanup requirement.

Source execution, actual native activation, script/synth/PCM binding and strict owned endpoint cleanup still require fresh original evidence. This candidate does not claim product acceptance or physical listening.

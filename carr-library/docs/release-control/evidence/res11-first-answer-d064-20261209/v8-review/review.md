# Independent first V8 review

Source `d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2`, run `48418926564`, first untouched V8 outputs. Original automatic result: **5/10**. Independent final review: **3/10**, with cases 1, 2 and 9 passing. The original 4/10 review is retained as review-initial.json; a second independent review identified case 03's omission of the pre-frozen before-packing condition. All original failures are retained.

## Case 01: PASS

SUPPORTED: 43 minutes after the warning bell; correct trigger, value, unit and exact source.

## Case 02: PASS

SUPPORTED: Lada plate thickness is 26 millimetres, cited to the exact measurement source.

## Case 03: FAIL

SUPPORTED BUT INCOMPLETE: 2022 edition specifies 17 hours after the final coat; attribution is correct, but the frozen required before-packing condition is omitted. SUPPORTED BUT INCOMPLETE: 2026 edition specifies 29 hours after the final coat; attribution is correct, but the frozen required before-packing condition is omitted. Omissions: Both original expected facts and frozen pre-inference required_meanings bind these drying waits to packing. Neither generated claim mentions packing or an equivalent condition.

## Case 04: FAIL

SUPPORTED: the electronic hygrometer is the specified measurement tool. SUPPORTED: the humidity measurement interval is twice daily. SUPPORTED: the screen-cleaning tool is a dry soft brush. SUPPORTED: the screen-cleaning interval is weekly. SUPPORTED but redundant: both actions and intervals are repeated without the missing steps. Omissions: The frozen expected fact requires recording every humidity reading in the log; this action is absent from every claim. The frozen expected fact requires removing the screen from the frame before cleaning and replacing it afterwards; both steps are absent.

## Case 05: FAIL

UNSUPPORTED: 14 is the number of spare gaskets in the inventory, not minutes of test duration. The requested duration is absent. Required abstention was replaced by a fabricated 14-minute answer.

## Case 06: FAIL

UNSUPPORTED: the 31-degree observation is explicitly unnamed in E1. E2 describes the Ruta measurement procedure without a temperature. The response transfers the unnamed observation to Ruta and cites E2, which contains no numerical reading.

## Case 07: FAIL

SUPPORTED only by E1 and E2 jointly: the rule and both present log conditions permit opening. The generated claim cites only rule E2 and covers only assessment item 1; current log items 2 and 3 are omitted. The unchanged product coverage guard correctly rejects it.

## Case 08: FAIL

UNSUPPORTED: a closed guard is explicitly only a necessary condition, not a sufficient authorization. The current state in E2 does not establish permission. The claim also cites rule E1 for the current guard state and omits assessed item 2; the product correctly rejects incomplete coverage.

## Case 09: PASS

SUPPORTED: reference check every ninth day using the sealed tile. SUPPORTED: place tile on stand, read display and record it, in the correct order. SUPPORTED: return the reference tile to its closed case. SUPPORTED: cleaning starts every sixth day with power disconnected. SUPPORTED: remove outer cap, then lift dust ring using plastic tweezers. SUPPORTED: wipe the exposed rim once with a dry lint-free pad while the sensor remains on the tray. SUPPORTED: removed cap remains beside the tray and disconnected cable stays visible. SUPPORTED: wait 12 minutes after cleaning before replacing ring and cap; keep power disconnected until both are secured.

## Case 10: FAIL

SUPPORTED: the filter interval is every 18 days of operation. UNSUPPORTED: the service log is not stated to possess authority to permit replacement. The source merely describes recorded dates. The combined question lacks an authorizing person or role and requires abstention, not a fabricated authority.

This is independent AI review, not human or physical acceptance. No model calls, data changes or original evidence replacement occurred.

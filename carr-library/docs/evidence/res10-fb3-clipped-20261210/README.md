# RES-10: incomplete FictionBook section admission

The existing clipped-section negative route compared the XML attribute spelling directly to `true` and `1`. FB3 SectionType declares this attribute as XML Schema boolean, whose whitespace is collapsed. Consequently, valid surrounding XML whitespace allowed an explicitly incomplete section to return a static preview. The previous preview was already marked `review_required`; this change does not invent a prior fully verified status.

The production correction strips only the four XML whitespace characters before the existing predicate. Six true representations at two structural depths and four false representations are exercised through actual FB3 ZIP/XML parsing. Literal Unicode, spaces, original hashes, false/missing controls and unverified logical locations remain unchanged.

## Primary source proof

- `baseline.log` / `baseline.xml`: 8 failed, 8 passed on unchanged production source.
- `source-full.log`: retained first complete-module environment failure, 138 passed and one missing-openpyxl failure.
- `source-full-qualified.log`: complete existing strict module, 139 passed, zero failed/skipped. Source/test bytes did not change between the two complete-module runs.
- `receipt.json`: exact base, preimages, postimages, contracts and limitations.
- `source.patch`: exact two-file source/test delta.

The one scoped Windows/Linux CI uses these same complete module and fixed source dependencies. Its primary result is pending at publication. No model call, corpus alteration, threshold change, native UI claim, final build/install or whole-CEU promotion is included.

Primary specifications: [FB3 body schema](https://github.com/gribuser/FB3/blob/master/fb3_body.xsd), observed blob `3a43d36da4df1e5ff9d0980191fa7ce3caa64f19`; [W3C boolean](https://www.w3.org/TR/2012/REC-xmlschema11-2-20120405/#boolean).

# RES06 native artifact receipt boundaries — accepted source scope

Code: `43fb7532b4d74d6cc1b4709594058efb91f684a2`, sole `ec5903c2f8613d1c1b4c3f55ad05784ec645731f` parent, tree `fd9944960b67eac37a20b30cdcf444d218044904`. It is byte-equivalent to locally reviewed `23d5de3e9489754b5439c577a97ae72e4b8da7bb`.

The four source/test paths bind native ChangeTime before the first artifact budget stat, compare it to the held payload descriptor before content reading, and preserve the native pin through the final receipt sweep after the last Stop callback. All original byte, cancellation, test-ID and assertion guards remain. The existing restored-mtime case now executes on Windows and also rejects a final callback mutation.

Actual [Windows source run 47532934065](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47532934065), attempt 1, job 145713930378, Windows 2022 / CPython3.11.9: original source with the reviewed test gives 70 PASS / 1 expected FAIL / 0 SKIP; repaired source gives 71 PASS / 0 FAIL / 0 SKIP, with exactly the same 71 node IDs. Both native mutation windows execute in the green case. The unchanged strict driver reports 2.67 s for red and 1.91 s for green, after owned process and temporary-test cleanup.

Original artifact 15937993542 is 43,918 B / 12 members, SHA256 `10034b870b90597a582543d281eb103df3c347ad98b8d72c59bc54d6bdd23561`. API identity/digest/size, all member CRCs, raw outcome lines, all 570 baseline Git-file hashes, explicit test overlay, all four code pins and exact node parity were independently checked. Root's second independent admission is included, along with both earlier local red logs and the independent source/control reviews.

`native-artifact-receipts-proof.zip` contains the unmodified original artifact and original API/log responses, source manifests, local red/green originals, native handle ownership checks, the bounded qualification recipe, and both actual native reviews. `evidence-index.json` binds the archive bytes and SHA256.

Final source intake takes only the four code/test paths from the code donor. Qualification control `140165f8ec6baf25a23e9119cd5c7d2347ee58d4` is a sole child of the public code donor and changes only the existing RES06 source workflow. Its SOURCE literal was rebound to the actual published code SHA; every other byte is the independently reviewed workflow. It is not part of final product-source intake. The repaired 71-node module remains eligible for ordinary Windows source/installed owner execution; Argos 468 POSIX qualification remains separate.

This closes the exact native **source** artifact-receipt scope. Installed-wheel, final owner, NVDA consumer, private join and final delivery acceptance are not inferred from this run. No models were executed and no canonical owner, consumer or private ref was moved by this qualification.

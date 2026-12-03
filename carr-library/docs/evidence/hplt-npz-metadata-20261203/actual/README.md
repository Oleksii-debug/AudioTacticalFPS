# Actual authenticated HPLT NPZ metadata

Run [47116681761](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47116681761), job 144289428868, executed exact source 63b315094cc91e81aecfcb0ecbd723c27f6fecfc and completed successfully. The observer used only Python's standard library. Both fixed public archives were authenticated by their full byte counts and SHA256 before reading ZIP metadata, retained through reading, and authenticated again afterward. Source identity was unchanged.

The saved original job log is 727454 bytes with SHA256 4a6325e8d5ae55ae47bced53a3b2c6d8e8e57dffad126ffb6d7d056adba8b1ba. The 510 original member JSON frames and the single original observation frame are copied verbatim from that primary log after removal of the Actions timestamp/prefix only; no JSON values were rewritten. The separate receipt indexes those saved bytes.

Each archive has 255 members: 254 little-endian float32 tensors plus one raw signed-byte config. The original config descriptor is `<i1`; the original config payload is 1298 bytes, SHA256 bc5585b2e35df4df3db6dce53dcde1bdb66c2ea468fbabc6c4d254403b336ab6, and has exactly one terminal NUL at offset 1297. Both configs and their 80-byte NPY headers are identical. The embedded version is Marian v1.11.13 fde3d3c8.

This identifies the descriptor rejected by the first Windows conversion attempt. It does not prove NumPy loading, finite weights, vocabulary compatibility, conversion, inference or linguistic quality. No such work ran in the observer. Tensor CRC validation is not inferred from header reads; whole original archive authentication and the actually fully read config's CRC are recorded separately. The one-NUL boundary is already compatible with the existing parser and is not widened by the proposed correction.

The original runtime failure remains preserved in the parent evidence. The new parser correction and its own source 28/runtime 80 results require separate immutable qualification.

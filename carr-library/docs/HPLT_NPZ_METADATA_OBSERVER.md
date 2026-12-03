# Fixed public HPLT NPZ metadata observation

The original Windows conversion process exited before CT2 conversion because the NPY dtype gate refused a header. The original stderr did not identify the member or descriptor. Its exact original diagnostics are retained in proof `c43b1a1e69f7e9d49b3192d3e6ccd260029be9cd`.

This separate source-only observer authenticates both public checkpoints against the unchanged fixed source lock. Only then does it read bounded NPY headers and the raw `special:model.yml` bytes using the same retained original file handle, followed by complete hash and identity checks. It never imports NumPy, reads pickle, executes a converter, translates text or installs the application. Tensor payload CRC is not claimed: the complete original NPZ SHA-256 authenticates those bytes; the bounded config member is read to EOF and its ZIP CRC is checked.

The observer preserves exact original headers as base64 and reports their literal dtype, shape and layout. It preserves the bounded raw config as base64 and UTF-8, with the first NUL offset, terminal zero count and whether the suffix contains only zeros. These are observations, not approval to change model-format admission. The two NPZ files stay outside the artifact directory; only bounded metadata is uploaded.

The primary Marian writer [cnpy.h](https://github.com/marian-nmt/marian-dev/blob/c9f287db75b4ed27979717ff0cf543000e2e5b2e/src/3rd_party/cnpy/cnpy.h) emits explicit endian descriptors. Its [config writer](https://github.com/marian-nmt/marian-dev/blob/c9f287db75b4ed27979717ff0cf543000e2e5b2e/src/common/io.cpp) stores signed bytes padded with NULs to 256-byte blocks. These source facts guide the investigation; they are not yet a claim about the two selected checkpoint headers.

The observer has not executed at preparation time. No new source, conversion, model-quality or installed-runtime acceptance is claimed.

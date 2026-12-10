# Reproducible P8 resource preparation

`prepare_p8_resource.py` prepares the **existing, exact P8 model resource** from
immutable publisher revisions. It uses no GitHub Actions archive, account token,
ONNX export environment, model engine or inference. Preparation does not enable
P8 in the application and does not establish retrieval quality or a cutoff.

## Explicit preparation

Run the helper with the application's source on `PYTHONPATH`, or from an
equivalent packaged helper layout. With no acquisition arguments it prints an
inert plan. No folder or network connection is created by the plan.

```text
python packaging/prepare_p8_resource.py
python packaging/prepare_p8_resource.py --download --accept-license --output <new-external-directory>
```

The caller reviews the original Apache-2.0 model declarations and license before
using `--accept-license`. The destination's parent must already exist. Existing
destinations and paths within the application are refused. Cancellation and a
failed download clean only the operation's private staging directory. A cleanup
failure after successful publication is reported as a warning on the prepared
result; it cannot relabel an already published resource as an unpublished failure.

For offline preparation, replace `--download` with
`--from-directory <original-publisher-files>`. That directory must contain
`source-model_quantized.onnx`, `tokenizer.json` and the nine original metadata
files named by `semantic_p8_registry.METADATA_FILES`, excluding the two API JSON
snapshots. Every byte must match the same compiled hashes; this is not an
arbitrary-model import. Original input files remain unchanged.

The finished directory contains `p8-runtime.json`, `LICENSE.txt`, the sealed
materialization recipe, nine original metadata files and a `resource` subdirectory
holding exactly `model_no_yes.onnx` and `tokenizer.json`. The existing P8 loader can
verify that subdirectory. Application registration and default activation remain
the separately qualified P8 integration scope.

## Permanent source and exact identity

The source is
`onnx-community/Qwen3-Reranker-0.6B-ONNX` at
`1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6`, with the original official tokenizer
from `Qwen/Qwen3-Reranker-0.6B` at
`e61197ed45024b0ed8a2d74b80b4d909f1255473`. These are fixed publisher revisions.
Only HTTPS requests to the existing reviewed publisher/CDN hosts are admitted.
Redirects, body size, cancellation, elapsed time and free space are bounded.
Each partial network read returns to the overall deadline and cancellation
checks, instead of accumulating an entire requested chunk across many receives.
Neither mutable model aliases nor runtime API metadata determine accepted bytes.

The original source graph is 1,219,344,796 bytes, SHA256
`c9428382bb48bb31e01a6034647c86d6270761781735cafbf6d5cb4a396d0450`.
The graph delivered to the existing scorer remains 1,064,033,018 bytes, SHA256
`2f17ea187d0313917a5ddc94cc06d3e567e8ff31c98240679d2c36f5019af604`.
No numerical or structural model choice is made during ordinary setup.

The sealed recipe reproduces the first accepted structural preparation through
11 ordered source-copy/literal operations, including 2,932 literal bytes. Its
generation checked all 8,258 original node hashes, 705 initializer hashes and 57
original outputs against the complete first preparation receipt. The 702
unaffected initializers remain byte-exact. The complete input and output stream
hashes matched the existing pins. The recipe is not a new quality result.

The helper hashes **all** source bytes, including ranges omitted from the final
graph. It computes the output hash separately and refuses truncated, extended or
changed bodies. Publication uses the existing atomic no-replace directory
primitive only after all resource and metadata files are complete and synced.
The original large source graph is never retained, so preparation requires only
the final resource size plus the 256 MiB reserve and small metadata allowance.
The setup transport has a separate 30-minute bound; no inference or quality
deadline is changed.

## Verification and limits

The focused tests exercise real file publication, preservation of original
inputs, replacement races, corruption in discarded source spans, wrong sizes,
linked files, cancellation before and after the commit point, disk reserves,
recipe bounds, HTTPS redirect admission and response metadata. Their tiny
synthetic bytes do not establish native model quality.

The additive `resfinish-p8-permanent-resource.yml` workflow runs the complete
test module on Windows and Linux, then performs one actual explicit publisher
preparation and reopens every completed file. It requires the existing P8
bundle verifier, exact source inventory and zero inference imports. Only compact
receipts are uploaded. An unexecuted or failed workflow is not acceptance.

This helper is an additive resource preparation component. It does not elect a
common candidate, change the frozen scorer or any quality policy, introduce a
new model run, activate P8, build an installer or claim human acceptance. The
original P7 quality failure and P8 first development results remain unchanged.

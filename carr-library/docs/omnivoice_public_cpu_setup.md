# Local OmniVoice from the public CPU inputs

This optional runtime uses the existing `kx47-omnivoice` speech engine and the
same OmniVoice GGUF model and tokenizer as the previously reviewed CPU package.
Its explicit family is `resonance-omnivoice-avx2-fma-v1`. Existing CPU and Vulkan
voice profiles keep their original runtime identities and behavior.

## Prepare the three supplied files

Obtain the original public native artifact and the two exact GGUF files below.
Preparation reads local files; it does not download or execute a model.

| Input | Exact source | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| Native artifact ZIP | [Original public build run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47221659574), artifact `res02-omnivoice-avx2-observations-f72400e646a550d70cf5d77b1170c7ea9c559337`, ID `15782596861` | 5,165,163 | `6dc44998b6558f9e56b4848313ec303ee967fdd58cc428513e9ac537315ff691` |
| Base model | [omnivoice-base-Q4_K_M.gguf](https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/361609388ae572a820d085185bbbe2a2aac4b30e/omnivoice-base-Q4_K_M.gguf) | 407,485,216 | `4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6` |
| Tokenizer | [omnivoice-tokenizer-Q4_K_M.gguf](https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/361609388ae572a820d085185bbbe2a2aac4b30e/omnivoice-tokenizer-Q4_K_M.gguf) | 252,474,112 | `988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d` |

The native artifact is bound to producer commit
`f72400e646a550d70cf5d77b1170c7ea9c559337`, run attempt 1. GitHub artifact
availability is finite; an expired or different artifact is refused. The
public producer retains the exact upstream and toolchain locks for a separately
reviewed rebuild. A newer artifact is not automatically authorized.

In Studio, open **KX-47 voices**, then **Set up local OmniVoice from supplied
files**. Select the original ZIP, base model and tokenizer, choose a new toolkit
folder outside the library, and explicitly acknowledge personal noncommercial
use. The preparation verifies the complete ZIP, both original native builds,
the model files and the published toolkit inventory. It copies six approved
files plus the toolkit manifest; it does not install another Python runtime or
register a voice.

Source users can invoke the same preparation service:

```text
python packaging/prepare_omnivoice_avx2_toolkit.py --artifact ORIGINAL.zip --model omnivoice-base-Q4_K_M.gguf --tokenizer omnivoice-tokenizer-Q4_K_M.gguf --destination NEW_TOOLKIT_FOLDER --acknowledge-personal-noncommercial
```

## Register and use an authorized reference

Use the installed application's Studio to register the prepared toolkit and
a reference whose speaker has authorized this use. The reference must be an
audible mono PCM16 WAV at 24 kHz, between 3 and 30 seconds, with its exact
transcript. Keep the private voice-profile folder outside the library. The
default consent is No.

For this explicit family, enrollment offers either the backend's declared
language inventory or an explicit subset. A declared language is an available
backend code, not an assertion that its pronunciation has been evaluated.
The ordinary voice registry, Reader and Studio then select the saved voice.

Prepare the profile in the same installed application that will use it.
The profile binds that application's interpreter bytes. A profile prepared in
a different source-host environment is refused when those bytes differ;
explicit fresh preparation creates a separate profile. The old profile is
preserved.

Native synthesis requires Windows x64, AVX2/FMA and the installed CPython
3.11.18 runtime. A capability check precedes loading the optimized DLL. The
adapter borrows the current speech resource reservation, uses two CPU slots
and the declared memory pool, and retains it until the owned worker settles.
These are cooperative resource limits, not a measurement of physical RAM.
Each segment keeps the existing 400-character/600-second bounds and the
24 kHz mono PCM16 output contract. Reader and Studio schedule longer work
through their existing segmentation and cache paths.

A preparation receipt proves the checked local files. Native voice quality,
all-language quality, personal-speaker similarity, physical playback and
installed end-to-end qualification require their own observed results.

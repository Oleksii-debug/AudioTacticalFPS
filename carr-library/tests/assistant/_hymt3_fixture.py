"""Small original-bound fixtures; no model/runtime/network execution."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_assets as assets
from carr_library.assistant import translation_hymt3_evidence as evidence
from carr_library.assistant import translation_hymt3_model as model
from carr_library.operations.models import ResourceRequest

FIXTURE = Path(__file__).resolve().parents[1] / 'fixtures/hymt3/native-gguf-observation.json'


def observation():
    raw = FIXTURE.read_bytes()
    if len(raw) != 210955 or sha256(raw).hexdigest() != 'da042a624719458a37bd1ce84a3aeef242c9de959a94785c7b2f88d150dac643':
        raise AssertionError('The actual admitted native metadata original changed.')
    return json.loads(raw)


def binding(root):
    return dict(id='a' * 32, name='Explicit local machine draft', engine=hy.ENGINE,
        manifest_path=str(Path(root) / 'fixed-model' / 'runtime.json'),
        manifest_sha256='1' * 64, enabled=True)


def declared_models():
    return hy.wire.encode(dict(object='list',
        models=[dict(name=hy.MODEL, model=hy.MODEL, type='model',
            capabilities=['completion'], details={'format': 'gguf'})],
        data=[dict(id=hy.MODEL, object='model', owned_by='llamacpp',
            meta=dict(n_vocab=128167, n_embd=4096, vocab_type=2, n_ctx_train=262144))]))


def loaded(plan):
    rows = ["llama_model_loader: tokenizer.ggml.eos_token_id = 127960"]
    rows += [f"print_info: {role.upper()} token = {row['id']} '{row['piece']}'"
             for role, row in plan['effective_roles'].items() if row is not None]
    rows += [f"print_info: EOG token = {row['id']} '{row['piece']}'"
             for row in plan['effective_eog']]
    return ('\n'.join(rows) + '\n').encode('utf-8')


def closed_record(root, *, identity='b' * 32, failure=None, source=None, final=None):
    chosen = binding(root) if source is None else deepcopy(source)
    record = evidence.initial(identity, chosen, str(Path(root) / 'runtime/hymt3' / identity))
    observed = observation()
    plan = model.effective_tokens(observed)
    before = {'stderr': evidence.original(loaded(plan), complete=True),
              'stdout': evidence.original(b'', complete=True)}
    final = final or {'stderr': evidence.original(loaded(plan) + b'ordinary binary \xff\x00\n', complete=True),
                      'stdout': evidence.original(b'finite original stdout\n', complete=True)}
    metadata = dict(model_sha256=model.MODEL_SHA256,
        runtime_revision='25726898e855ec6dffba227f2233a63c57184036',
        source_lock_sha256=assets.LOCK_SHA256, recipe_sha256=assets.RECIPE_SHA256,
        native_admitted=True, model_observation=observed, token_plan=plan,
        owned_family_settled=True, assets_rechecked=True,
        input_readers_closed=True, source_readers_closed=True,
        cleanup_errors=[], caller_failure=failure is not None,
        reservation=dict(planning_floor_bytes=assets.MIN_MEMORY_BYTES,
            request=ResourceRequest(cpu_slots=2, memory_bytes=assets.MIN_MEMORY_BYTES).to_dict()))
    metadata['loaded_before'] = model.loaded_tokens(evidence.bytes_from(before['stderr']) + b'\n'
        + evidence.bytes_from(before['stdout']), plan)
    metadata['loaded_after'] = model.loaded_tokens(evidence.bytes_from(final['stderr']) + b'\n'
        + evidence.bytes_from(final['stdout']), plan)
    return evidence.completed(record, metadata=metadata, before=before, final=final,
        readiness={'health': evidence.original(b'{"status":"ok"}', complete=True),
                   'models': evidence.original(declared_models(), complete=True)},
        failure=failure)


def completion(text, output=None, ids=None):
    ids = [127958, 90, 91, 127962] if ids is None else ids
    output = text if output is None else output
    return hy.wire.encode(dict(index=0, content=output, model=hy.MODEL,
        prompt=hy.wire.prompt(text, 'en', 'uk'), stop=True, stop_type='eos',
        stopping_word='', truncated=False, tokens_evaluated=len(ids), tokens_predicted=7,
        generation_settings=dict(hy.wire.SAMPLING, max_tokens=768,
            ignore_eos=False, stream=False, stop=[]),
        timings=dict(prompt_n=len(ids), prompt_ms=40.0, prompt_per_token_ms=10.0,
            prompt_per_second=100.0, predicted_n=7, predicted_ms=100.0,
            predicted_per_token_ms=100.0/7, predicted_per_second=70.0)))

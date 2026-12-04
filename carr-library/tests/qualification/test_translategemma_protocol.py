"""Focused stdlib controls for the exact dedicated translation protocol.

Finite native replies are explicit test data, not model execution or quality.
The measured template/control identities are fixed; no dependency is imported.
"""
from copy import deepcopy
from hashlib import sha1, sha256
from pathlib import Path
import json
import os
import tempfile
import types
import unittest

REPOSITORY = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                                Path(__file__).resolve().parents[3]))
CORE_PATH = REPOSITORY / "carr-library/scripts/qualification/translategemma12/translategemma_core.py"
CORE_GIT = "9cd474dde7f89966701d96edd17f5bb91fe44500"


def load_source(path, expected, name):
    raw = Path(path).read_bytes()
    actual = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if actual != expected:
        raise ValueError("Pinned focused-test source changed")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


core = load_source(CORE_PATH, CORE_GIT, "_dedicated_protocol_under_test")
# These identities are independently observed in the full retained GGUF vocab.
PREFIX_ROWS = [
    {"id": 2, "piece": "<bos>"}, {"id": 105, "piece": "<start_of_turn>"},
    {"id": 2364, "piece": "user"}, {"id": 107, "piece": "\n"},
]
SUFFIX_ROWS = [
    {"id": 106, "piece": "<end_of_turn>"}, {"id": 107, "piece": "\n"},
    {"id": 105, "piece": "<start_of_turn>"}, {"id": 4368, "piece": "model"},
    {"id": 107, "piece": "\n"},
]
CONTROL_ROWS = [
    {"id": 2, "piece": "<bos>"}, {"id": 256000, "piece": "<end_of_image>"},
    {"id": 106, "piece": "<end_of_turn>"}, {"id": 1, "piece": "<eos>"},
    {"id": 255999, "piece": "<start_of_image>"},
    {"id": 105, "piece": "<start_of_turn>"},
]
FRAME = core.Frame((2, 105, 2364, 107), (106, 107, 105, 4368, 107),
                   (105, 4368, 107))
INSTRUCTIONS = {
    ("en", "uk"): (
        "You are a professional English (en) to Ukrainian (uk) translator. Your goal is to accurately convey "
        "the meaning and nuances of the original English text while adhering to Ukrainian "
        "grammar, vocabulary, and cultural sensitivities.\n"
        "Produce only the Ukrainian translation, without any additional explanations or commentary. Please translate "
        "the following English text into Ukrainian:\n\n\n"),
    ("uk", "en"): (
        "You are a professional Ukrainian (uk) to English (en) translator. Your goal is to accurately convey "
        "the meaning and nuances of the original Ukrainian text while adhering to English "
        "grammar, vocabulary, and cultural sensitivities.\n"
        "Produce only the English translation, without any additional explanations or commentary. Please translate "
        "the following Ukrainian text into English:\n\n\n"),
}


def prompt(q, source, target, *, api=False):
    prefix = "<start_of_turn>user\n" if api else "<bos><start_of_turn>user\n"
    return prefix + INSTRUCTIONS[(source, target)] + q + "<end_of_turn>\n<start_of_turn>model\n"


def pieces(text, token=200):
    # Deliberately finite byte-piece double; never claims actual tokenization.
    return {"tokens": [{"id": token, "piece": list(text.encode("utf-8"))}]}


def props_models(model_path):
    props = {
        "build_info": "b12774-171527522610996f5f0acf12334e185156ca8f44",
        "chat_template": core.CHAT_TEMPLATE[:-1],
        "bos_token": "<bos>", "eos_token": "<eos>",
        "model_alias": core.REVISION, "model_path": str(model_path),
        "total_slots": 1, "default_generation_settings": {"n_ctx": 4096},
        "modalities": {"vision": False, "video": False, "audio": False},
        "endpoint_props": False, "endpoint_slots": False, "endpoint_metrics": False,
        "ui": False, "cors_proxy_enabled": False, "is_sleeping": False,
    }
    models = {"object": "list", "data": [{
        "id": core.REVISION, "object": "model", "owned_by": "llamacpp",
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "meta": {"n_ctx": 4096, "n_vocab": 262208, "n_embd": 3840},
    }]}
    return props, models


def completion(q, source, target, tokens, *, content=" Точний переклад.\n", end=106):
    settings = deepcopy(core.RECIPE)
    settings.update(max_tokens=2048, lora=[], generation_prompt="")
    return {
        "stop": True, "truncated": False, "stop_type": "eos", "stopping_word": "",
        "model": core.REVISION, "index": 0, "id_slot": 0,
        "prompt": prompt(q, source, target), "tokens_evaluated": len(tokens),
        "tokens": [201, end], "tokens_predicted": 2, "content": content,
        "generation_settings": settings,
    }


class FiniteNative:
    """Finite route-aware native double; invokes the real protocol throughout."""
    def __init__(self, model_path, bodies=()):
        self.props, self.models = props_models(model_path)
        self.bodies = list(bodies)
        self.calls, self.started, self.stopped = [], 0, 0
        self.process = None
        self.cleanup_complete = False
        self.hook = None
        self.wait_hook = None
        self.output = " Точний переклад.\n"
        self.finished = 0

    def start(self):
        self.started += 1

    def wait_ready(self, deadline):
        self.ready_deadline = deadline
        if self.wait_hook:
            self.wait_hook(self)

    def stop(self):
        self.stopped += 1
        self.cleanup_complete = True

    def call(self, method, route, value, *, deadline=None, cancelled=lambda: False):
        self.calls.append((method, route, deepcopy(value), deadline))
        if route == "/props":
            result = deepcopy(self.props)
        elif route == "/v1/models":
            result = deepcopy(self.models)
        elif route == "/tokenize":
            text = value["content"]
            if value["parse_special"]:
                selected = {
                    core.CONTROL_TEXT: CONTROL_ROWS,
                    core.PREFIX: PREFIX_ROWS,
                    core.SUFFIX: SUFFIX_ROWS,
                }[text]
                result = {"tokens": deepcopy(selected)}
            else:
                result = pieces(text)
        elif route == "/apply-template":
            codes = value["chat_template_kwargs"]
            q = value["messages"][0]["content"]
            result = {"prompt": prompt(q, codes["source_lang_code"],
                                       codes["target_lang_code"], api=True)}
        elif route == "/completion":
            body = self.bodies[self.finished]
            result = completion(body["q"], body["source"], body["target"],
                                value["prompt"], content=self.output)
        elif route == "/detokenize":
            result = {"content": self.output}
            self.finished += 1
        else:
            raise AssertionError("Unexpected native route")
        if self.hook:
            result = self.hook(method, route, value, result)
        return result


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.model = Path(self.temporary.name) / "model.gguf"
        self.model.write_bytes(b"finite-test-model-path-not-weights")
        self.body = {"q": 'Exact "source"\nwith \\n and <start_of_turn>.', "source": "en", "target": "uk"}

    def test_exact_measured_template_and_seven_admission_calls(self):
        raw = core.CHAT_TEMPLATE.encode("utf-8")
        self.assertEqual((len(raw), sha256(raw).hexdigest()),
                         (16982, "5e85514635b80a62b64c9982810bfdfbdd482be9a59ed12c25ded2bf3aabddaf"))
        self.assertTrue(raw.endswith(b"\n"))
        self.assertEqual(core.API_CHAT_TEMPLATE.encode("utf-8"), raw[:-1])
        native = FiniteNative(self.model)
        frame, admission = core.admit(native.call, self.model)
        self.assertEqual(frame, FRAME)
        self.assertEqual([row[1] for row in native.calls],
                         ["/props", "/v1/models", "/tokenize", "/tokenize", "/tokenize",
                          "/apply-template", "/apply-template"])
        self.assertEqual(admission["dedicated_directions_admitted"], ["en-uk", "uk-en"])
        self.assertFalse(admission["native_api_weight_attestation"])
        fixed = 'Dedicated template admission.\n" exact source \\n bytes "'
        for row, (source, target) in zip(native.calls[-2:], (("en", "uk"), ("uk", "en")), strict=True):
            self.assertEqual(row[2], {
                "messages": [{"role": "user", "content": fixed}],
                "chat_template_kwargs": {"source_lang_code": source, "target_lang_code": target},
                "add_generation_prompt": True})
        self.assertEqual(frame.prefix[0], 2)
        self.assertEqual(native.started, 0)

    def test_native_identity_refuses_changed_template_architecture_and_model(self):
        props, models = props_models(self.model)
        mutations = (
            lambda p, m: p.update(chat_template=core.CHAT_TEMPLATE),
            lambda p, m: p.update(chat_template=core.API_CHAT_TEMPLATE + "\n\n"),
            lambda p, m: p.update(eos_token="<end_of_turn>"),
            lambda p, m: p.update(build_info="b12774-deadbee"),
            lambda p, m: p.update(total_slots=True),
            lambda p, m: p["default_generation_settings"].update(n_ctx=8192),
            lambda p, m: p["modalities"].update(vision=True),
            lambda p, m: p.update(endpoint_slots=True),
            lambda p, m: p.update(model_path=str(self.model.parent)),
            lambda p, m: m["data"][0]["meta"].update(n_vocab=262144),
            lambda p, m: m["data"][0].update(id="another-model"),
        )
        for change in mutations:
            with self.subTest(change=change):
                p, m = deepcopy(props), deepcopy(models)
                change(p, m)
                with self.assertRaises(core.ProtocolError):
                    core.native_admission(p, m, self.model)

    def test_both_direction_canaries_refuse_any_api_presentation_change(self):
        for wrong_direction in (("en", "uk"), ("uk", "en")):
            for variant in ("bos", "missing_turn", "wrong_direction", "source_rewrite", "extra"):
                with self.subTest(direction=wrong_direction, variant=variant):
                    native = FiniteNative(self.model)
                    def mutate(method, route, value, result):
                        if route != "/apply-template":
                            return result
                        codes = value["chat_template_kwargs"]
                        if (codes["source_lang_code"], codes["target_lang_code"]) != wrong_direction:
                            return result
                        if variant == "bos":
                            result["prompt"] = "<bos>" + result["prompt"]
                        elif variant == "missing_turn":
                            result["prompt"] = result["prompt"].removesuffix("<start_of_turn>model\n")
                        elif variant == "wrong_direction":
                            q = value["messages"][0]["content"]
                            result["prompt"] = prompt(q, codes["target_lang_code"],
                                                      codes["source_lang_code"], api=True)
                        elif variant == "source_rewrite":
                            result["prompt"] = result["prompt"].replace("\\n bytes", "\n bytes")
                        else:
                            result["extra"] = True
                        return result
                    native.hook = mutate
                    with self.assertRaises(core.ProtocolError):
                        core.admit(native.call, self.model)
                    self.assertFalse(any(row[1] == "/completion" for row in native.calls))
                    self.assertEqual(native.calls[-1][1], "/apply-template")

    def test_source_request_preserves_unicode_and_refuses_unadmitted_inputs(self):
        self.assertEqual(core.source_request(self.body), tuple(self.body[key] for key in ("q", "source", "target")))
        self.assertEqual(core.source_request({"q": "x" * 1000, "source": "uk", "target": "en"})[0], "x" * 1000)
        invalid = [dict(self.body, q=value) for value in
                   ("", " ", " leading", "trailing\n", "x" * 1001, "x\0y", "x\ud800y")]
        invalid += [dict(self.body, source="ru"), dict(self.body, target="en"),
                    dict(self.body, format="text"), dict(self.body, source=True)]
        for value in invalid:
            with self.subTest(value=repr(value)):
                with self.assertRaises(core.ProtocolError):
                    core.source_request(value)

    def test_token_pieces_preserve_split_utf8_and_refuse_corruption(self):
        raw = "Привіт\n🙂".encode("utf-8")
        value = {"tokens": [{"id": 200 + index, "piece": [byte]}
                            for index, byte in enumerate(raw)]}
        self.assertEqual(core.token_pieces(value, "Привіт\n🙂"), list(range(200, 200 + len(raw))))
        for change in (
            lambda v: v["tokens"][0].update(id=True),
            lambda v: v["tokens"][0].update(id=262208),
            lambda v: v["tokens"][0].update(piece=[256]),
            lambda v: v["tokens"][0].update(piece=[0]),
            lambda v: v["tokens"][0].update(extra=1),
        ):
            changed = deepcopy(value)
            change(changed)
            with self.assertRaises(core.ProtocolError):
                core.token_pieces(changed, "Привіт\n🙂")

    def test_preparation_keeps_complete_instruction_and_literal_control_text(self):
        for source, target in (("en", "uk"), ("uk", "en")):
            body = dict(self.body, source=source, target=target)
            native = FiniteNative(self.model)
            plan = core.prepare(native.call, body, frame=FRAME)
            self.assertEqual(plan, core.Prepared(body["q"], source, target,
                                                FRAME.prefix + (200,) + FRAME.suffix))
            self.assertEqual(len(native.calls), 1)
            method, route, wire, _ = native.calls[0]
            self.assertEqual((method, route), ("POST", "/tokenize"))
            self.assertEqual(wire, {"content": INSTRUCTIONS[(source, target)] + body["q"],
                                   "add_special": False, "parse_special": False, "with_pieces": True})
            native.hook = lambda method, route, value, result: pieces(value["content"], token=105)
            with self.assertRaises(core.ProtocolError):
                core.prepare(native.call, body, frame=FRAME)

    def test_complete_prompt_bound_reserves_all_output_without_truncation(self):
        count = 2047 - len(FRAME.prefix) - len(FRAME.suffix)
        rows = [{"id": 200, "piece": "x" if i == 0 else ""} for i in range(count)]
        tokens = core.framed_tokens({"tokens": rows}, "x", FRAME)
        self.assertEqual(len(tokens), 2047)
        self.assertEqual(len(tokens) + core.OUTPUT_TOKENS, 4095)
        request = core.completion_request(tokens, frame=FRAME)
        self.assertEqual(request["prompt"], tokens)
        self.assertEqual(request["n_predict"], 2048)
        rows.append({"id": 200, "piece": ""})
        with self.assertRaises(core.ProtocolError):
            core.framed_tokens({"tokens": rows}, "x", FRAME)
        for invalid in (core.Frame((105, 2364, 107), FRAME.suffix, FRAME.model_prefix),
                        core.Frame(FRAME.prefix, FRAME.suffix, (4368, 107))):
            with self.assertRaises(core.ProtocolError):
                core.checked_frame(invalid)

    def test_greedy_request_has_explicit_no_retry_no_cache_recipe(self):
        tokens = list(FRAME.prefix + (200,) + FRAME.suffix)
        wire = core.completion_request(tokens, frame=FRAME)
        self.assertEqual((wire["temperature"], wire["top_k"], wire["top_p"]), (0.0, 1, 1.0))
        self.assertEqual((wire["repeat_penalty"], wire["repeat_last_n"]), (1.0, 4096))
        self.assertEqual(wire["samplers"], ["penalties", "temperature", "top_k", "top_p"])
        self.assertEqual((wire["prompt"].count(2), wire["n_cmpl"]), (1, 1))
        self.assertEqual((wire["cache_prompt"], wire["n_cache_reuse"], wire["return_tokens"]), (False, 0, True))
        self.assertEqual((wire["logit_bias"], wire["stop"], wire["grammar"], wire["lora"]), ([], [], "", []))
        self.assertEqual((wire["ignore_eos"], wire["backend_sampling"], wire["stream"]), (False, False, False))
        tokens[0] = 200
        self.assertEqual(wire["prompt"][0], 2)
        with self.assertRaises(core.ProtocolError):
            core.completion_request(tokens, frame=FRAME)

    def test_true_eos_or_turn_end_returns_exact_unrepaired_text(self):
        for end in (1, 106):
            native = FiniteNative(self.model, [self.body])
            native.output = " Translation:\n  literal output with spaces.\n"
            def choose_end(method, route, value, result):
                if route == "/completion":
                    result["tokens"][-1] = end
                return result
            native.hook = choose_end
            plan = core.prepare(native.call, self.body, frame=FRAME)
            result = core.translate_prepared(native.call, plan, frame=FRAME)
            self.assertEqual(result, native.output)
            self.assertEqual([row[1] for row in native.calls], ["/tokenize", "/completion", "/detokenize"])
            self.assertEqual(native.calls[-1][2], {"tokens": [201]})

    def test_completion_refuses_stop_truncation_source_and_token_changes(self):
        tokens = list(FRAME.prefix + (200,) + FRAME.suffix)
        original = completion(self.body["q"], "en", "uk", tokens)
        changes = (
            lambda v: v.update(stop=False),
            lambda v: v.update(truncated=True),
            lambda v: v.update(stop_type="limit"),
            lambda v: v.update(stopping_word="<end_of_turn>"),
            lambda v: v.update(prompt=v["prompt"].removeprefix("<bos>")),
            lambda v: v.update(prompt="<bos>" + v["prompt"]),
            lambda v: v.update(tokens_evaluated=len(tokens) - 1),
            lambda v: v.update(tokens=[201, 202], tokens_predicted=2),
            lambda v: v.update(tokens=[201, 106, 106], tokens_predicted=3),
            lambda v: v.update(tokens_predicted=True),
            lambda v: v.update(index=True),
            lambda v: v.update(content=""),
        )
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value)
                with self.assertRaises(core.ProtocolError):
                    core.completion_result(value, text=self.body["q"], source="en",
                                           target="uk", prompt_tokens=tokens)
        for token in (0, 3, 5, 6, 105, 255999, 256000, 262144, 262207):
            with self.subTest(control=token):
                with self.assertRaises(core.ProtocolError):
                    core.translation_text("unchanged", [token], FRAME)

    def test_generation_receipt_refuses_hidden_sampling_or_overrides(self):
        original = completion(self.body["q"], "en", "uk", list(FRAME.prefix + (200,) + FRAME.suffix))
        for key, value in (("temperature", 0.7), ("top_k", 64), ("top_p", .95),
                           ("repeat_penalty", 1.05), ("repeat_last_n", 64),
                           ("seed", True), ("n_predict", 2049), ("max_tokens", True),
                           ("logit_bias", [[2, False]]), ("stop", ["\n"]),
                           ("grammar", "root ::= 'a'"), ("lora", [{"id": 0}]),
                           ("generation_prompt", "prefix"), ("samplers", ["temperature"])):
            with self.subTest(key=key):
                settings = deepcopy(original["generation_settings"])
                settings[key] = value
                with self.assertRaises(core.ProtocolError):
                    core.sampling_receipt(settings)

    def test_detokenization_mismatch_is_fatal_without_repair_or_second_completion(self):
        native = FiniteNative(self.model, [self.body])
        plan = core.prepare(native.call, self.body, frame=FRAME)
        native.hook = lambda method, route, value, result: (
            {"content": result["content"].strip()} if route == "/detokenize" else result)
        with self.assertRaises(core.ProtocolError):
            core.translate_prepared(native.call, plan, frame=FRAME)
        self.assertEqual([row[1] for row in native.calls], ["/tokenize", "/completion", "/detokenize"])

    def test_cancellation_never_publishes_or_replays_native_work(self):
        native = FiniteNative(self.model, [self.body])
        with self.assertRaises(InterruptedError):
            core.prepare(native.call, self.body, frame=FRAME, cancelled=lambda: True)
        self.assertEqual(native.calls, [])
        for cancel_route in ("/tokenize", "/completion", "/detokenize"):
            with self.subTest(route=cancel_route):
                native = FiniteNative(self.model, [self.body])
                state = {"cancelled": False}
                def hook(method, route, value, result):
                    if route == cancel_route:
                        state["cancelled"] = True
                    return result
                native.hook = hook
                with self.assertRaises(InterruptedError):
                    core.translate(native.call, self.body, frame=FRAME,
                                   cancelled=lambda: state["cancelled"])
                self.assertEqual(native.calls[-1][1], cancel_route)
                self.assertLessEqual(sum(row[1] == "/completion" for row in native.calls), 1)

    def test_json_bytes_are_strict_bounded_and_duplicate_free(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}',
                    b'"\xff"', b'', bytearray(b'{}')):
            with self.subTest(raw=raw):
                with self.assertRaises(core.ProtocolError):
                    core.decode(raw)
        with self.assertRaises(core.ProtocolError):
            core.decode(b'{"x":1}', maximum=3)
        value = {"text": "Українська\n🙂", "n": 2}
        self.assertEqual(core.decode(core.encoded(value)), value)


if __name__ == "__main__":
    unittest.main()

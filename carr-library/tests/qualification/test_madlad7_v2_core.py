"""Finite MADLAD7 v2 policy controls; no weights or real native inference."""
import copy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import types
import unittest
from unittest import mock

ROOT = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                           str(Path(__file__).resolve().parents[3])))
PATH = ROOT / "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py"
SPEC = importlib.util.spec_from_file_location("_madlad_v2_core_tests", PATH)
core = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(core)


class Tokenizer:
    def piece_to_id(self, value):
        return 1 if value in ("<2en>", "<2uk>") else 0

    def unk_id(self):
        return 0

    def encode(self, text, *, out_type):
        if out_type is not str:
            raise AssertionError("wrong tokenizer contract")
        return re.findall(r"<2[A-Za-z0-9_-]+>|</s>|.", text, flags=re.S)

    def decode(self, pieces):
        return "".join(pieces)


class Native:
    def __init__(self, outputs=None):
        self.outputs = outputs
        self.hypotheses = None
        self.scores = [-0.1, -0.2, -0.3, -0.4]
        self.forward = [-0.1, -0.2, -0.3, -0.4]
        self.reverse = [-2.0, -0.1, -1.0, -1.0]
        self.calls, self.score_calls = [], []
        self.result = self.score_result = None
        self.on_generate = lambda result: result
        self.on_score = lambda result, index: result

    def translate_batch(self, sources, **kwargs):
        self.calls.append((sources, kwargs))
        if self.hypotheses is not None:
            hypotheses = copy.deepcopy(self.hypotheses)
        elif self.outputs is not None:
            hypotheses = [list(text) + [core.EOS] for text in self.outputs]
        else:
            # encode() keeps the target marker and its one following space.
            hypotheses = [list(sources[0][2:-1]) + [core.EOS] for _ in range(4)]
        result = [types.SimpleNamespace(hypotheses=hypotheses,
                                       scores=copy.deepcopy(self.scores))]
        self.result = self.on_generate(result)
        return self.result

    def score_batch(self, sources, targets, **kwargs):
        self.score_calls.append((sources, targets, kwargs))
        index = (len(self.score_calls) - 1) % 8
        probability = (self.forward if index % 2 == 0 else self.reverse)[index // 2]
        tokens = list(targets[0]) + [core.EOS]
        result = [types.SimpleNamespace(tokens=tokens,
                                       log_probs=[probability] * len(tokens))]
        self.score_result = self.on_score(result, len(self.score_calls))
        return self.score_result


class MadladV2CoreContracts(unittest.TestCase):
    def setUp(self):
        self.sp = Tokenizer()
        self.native = Native(["first", "second", "third", "fourth"])
        self.events = []

    def infer(self, q="A short source.", native=None, **kwargs):
        return core.infer(self.sp, native or self.native, q, "en", "uk",
                          observe=self.events.append, **kwargs)

    def test_short_sentences_and_every_boundary_whitespace_remain_lossless(self):
        for q, expected in (
            (" \tAlpha ends.  Beta follows!\n", ["Alpha ends.", "Beta follows!"]),
            ("Початок тут. \r\nКінець там?  ", ["Початок тут.", "Кінець там?"]),
            ("One…\u2029Two.", ["One…", "Two."]),
        ):
            with self.subTest(q=q):
                parts = core.segments(q)
                self.assertEqual("".join(value for _, value in parts), q)
                self.assertEqual([value for literal, value in parts if not literal], expected)
                self.assertTrue(all(value.isspace() for literal, value in parts if literal))

    def test_generic_abbreviations_initials_decimals_and_closing_quotes(self):
        q = 'Dr. Smith met A. B. Jones at 3.14. “Finished!” Next.'
        parts = core.segments(q)
        self.assertEqual([text for literal, text in parts if not literal],
                         ['Dr. Smith met A. B. Jones at 3.14.', '“Finished!”', 'Next.'])
        q = "проф. І. К. Петренко прийшов. Далі."
        self.assertEqual([text for literal, text in core.segments(q) if not literal],
                         ["проф. І. К. Петренко прийшов.", "Далі."])

    def test_paragraph_and_oversized_sentence_fallback_never_cut_a_word(self):
        q = "Heading\r\n\r\n" + "boundedword " * 30 + "ends."
        parts = core.segments(q)
        self.assertEqual("".join(text for _, text in parts), q)
        self.assertEqual(parts[0], (False, "Heading"))
        self.assertEqual(parts[1], (True, "\r\n\r\n"))
        self.assertTrue(all(len(text) <= 200 for literal, text in parts if not literal))
        self.assertTrue(all(not text.endswith("boundedwor") for literal, text in parts if not literal))
        with self.assertRaises(ValueError):
            core.segments("x" * 201)

    def test_original_request_and_complete_source_preflight_refuse_before_native(self):
        for raw in (
            b'{"q":"one","q":"two","source":"en","target":"uk","format":"text"}',
            b'{"q":NaN,"source":"en","target":"uk","format":"text"}',
            b'{"q":"x","source":"auto","target":"uk","format":"text"}',
            b'{"q":"x","source":"en","target":"uk","format":"text","reference":"x"}',
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    core.request(raw)
        for q in ("Allowed first. Hide <2en> later.", "x</s>", "x\0", "\ud800", "x" * 4501):
            with self.subTest(q=repr(q)):
                with self.assertRaises((ValueError, UnicodeError)):
                    self.infer(q)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.native.score_calls, [])

    def test_four_candidates_exact_both_direction_frames_and_nonbeam_selection(self):
        result, source_count, output_count = self.infer()
        self.assertEqual(result, "second")
        self.assertEqual(output_count, len("second"))
        self.assertEqual(len(self.native.calls), 1)
        sources, options = self.native.calls[0]
        self.assertEqual(options, {"beam_size": 4, "num_hypotheses": 4,
            "max_input_length": 0, "max_decoding_length": 64,
            "return_end_token": True, "return_scores": True})
        self.assertEqual(source_count, len(sources[0]))
        self.assertEqual(len(self.native.score_calls), 8)
        for index, (left, right, kwargs) in enumerate(self.native.score_calls):
            self.assertEqual(kwargs, {"max_batch_size": 1, "batch_type": "examples",
                "max_input_length": 0, "offset": 0, "asynchronous": False})
            self.assertEqual(left[0][-1], core.EOS)
            self.assertNotIn(core.EOS, right[0])
            self.assertEqual(left[0][0], "<2uk>" if index % 2 == 0 else "<2en>")
            if index % 2:
                self.assertEqual(right[0], list("A short source."))
        event = self.events[0]
        self.assertEqual(event["selected_index"], 1)
        self.assertEqual([row["text"] for row in event["candidates"]],
                         ["first", "second", "third", "fourth"])
        for row in event["candidates"]:
            self.assertEqual(row["forward"]["tokens"], row["hypothesis"])
            self.assertEqual(row["reverse"]["tokens"], list("A short source.") + [core.EOS])
            self.assertEqual(len(row["forward"]["log_probs"]), len(row["hypothesis"]))

    def test_mean_scores_and_native_order_ties_are_fixed_not_text_sorting(self):
        native = Native(["z", "a much longer candidate", "third", "fourth"])
        native.forward = [-0.4, -0.3, -2.0, -2.0]
        native.reverse = [-0.5, -0.5, -2.0, -2.0]
        result, _, _ = self.infer(native=native)
        self.assertEqual(result, "a much longer candidate")
        self.assertLess(sum(self.events[0]["candidates"][1]["forward"]["log_probs"]),
                        sum(self.events[0]["candidates"][0]["forward"]["log_probs"]))
        self.events.clear()
        native = Native(["z first", "a second", "third", "fourth"])
        native.forward = [-0.5] * 4
        native.reverse = [-0.5] * 4
        result, _, _ = self.infer(native=native)
        self.assertEqual(result, "z first")
        self.assertEqual(self.events[0]["selected_index"], 0)

    def test_all_four_finished_hypotheses_and_native_scores_are_required(self):
        mutations = [
            lambda r: setattr(r[0], "hypotheses", r[0].hypotheses[:3]),
            lambda r: setattr(r[0], "hypotheses", r[0].hypotheses + [r[0].hypotheses[0]]),
            lambda r: r[0].hypotheses.__setitem__(3, ["unfinished"]),
            lambda r: r[0].hypotheses.__setitem__(3, ["x", core.EOS, "y", core.EOS]),
            lambda r: r[0].hypotheses.__setitem__(3, ["x"] * 64 + [core.EOS]),
            lambda r: setattr(r[0], "scores", [-1.0] * 3),
            lambda r: setattr(r[0], "scores", [-1.0, -1.0, float("nan"), -1.0]),
            lambda r: setattr(r[0], "scores", [-1.0, -1.0, False, -1.0]),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutations.index(mutate)):
                native = Native(["a", "b", "c", "d"])
                def altered(result):
                    mutate(result)
                    return result
                native.on_generate = altered
                with self.assertRaises(RuntimeError):
                    self.infer(native=native)
                self.assertEqual(len(native.calls), 1)
                self.assertEqual(native.score_calls, [])

    def test_reverse_source_and_target_control_bounds_fail_before_scoring(self):
        original_encode = self.sp.encode
        def changed(text, *, out_type):
            if text.startswith("<2en>"):
                return ["<2en>"] + ["x"] * 1024
            return original_encode(text, out_type=out_type)
        with mock.patch.object(self.sp, "encode", side_effect=changed):
            with self.assertRaises(RuntimeError):
                self.infer()
        self.assertEqual(self.native.score_calls, [])
        native = Native(["plain", "<2uk> injected", "plain3", "plain4"])
        with self.assertRaises(ValueError):
            self.infer(native=native)
        self.assertEqual(native.score_calls, [])

    def test_native_scoring_must_echo_exact_target_and_one_eos(self):
        for kind in ("missing", "double", "changed", "extra_result"):
            with self.subTest(kind=kind):
                native = Native(["a", "b", "c", "d"])
                def altered(result, index):
                    if kind == "missing":
                        result[0].tokens.pop()
                    elif kind == "double":
                        result[0].tokens.append(core.EOS)
                    elif kind == "changed":
                        result[0].tokens[0] = "foreign"
                    else:
                        result.append(result[0])
                    return result
                native.on_score = altered
                with self.assertRaises(RuntimeError):
                    self.infer(native=native)
                self.assertEqual(len(native.score_calls), 1)

    def test_native_scoring_requires_finite_nonpositive_probability_per_token(self):
        for bad in ([], [0.1], [float("inf")], [float("-inf")], [float("nan")], [True]):
            with self.subTest(bad=bad):
                native = Native(["a", "b", "c", "d"])
                def altered(result, index):
                    result[0].log_probs = (bad * len(result[0].tokens)) if bad else []
                    return result
                native.on_score = altered
                with self.assertRaises(RuntimeError):
                    self.infer(native=native)
                self.assertEqual(len(native.score_calls), 1)

    def test_cancellation_before_generation_between_scores_and_before_result(self):
        for boundary in ("initial", "generated", "first_score", "last_score", "observed"):
            with self.subTest(boundary=boundary):
                native = Native(["a", "b", "c", "d"])
                events = []
                def cancelled():
                    return (boundary == "initial"
                            or boundary == "generated" and bool(native.calls)
                            or boundary == "first_score" and bool(native.score_calls)
                            or boundary == "last_score" and len(native.score_calls) == 8
                            or boundary == "observed" and bool(events))
                with self.assertRaises(InterruptedError):
                    core.infer(self.sp, native, "Source.", "en", "uk",
                               cancelled=cancelled, observe=events.append)
                expected = {"initial": 0, "generated": 0, "first_score": 1,
                            "last_score": 8, "observed": 8}[boundary]
                self.assertEqual(len(native.score_calls), expected)
                self.assertLessEqual(len(native.calls), 1)

    def test_native_errors_propagate_without_retries_or_partial_selection(self):
        for phase in ("generate", "score"):
            with self.subTest(phase=phase):
                native = Native(["a", "b", "c", "d"])
                error = RuntimeError("finite original failure")
                def fail(*args):
                    raise error
                if phase == "generate":
                    native.on_generate = fail
                else:
                    native.on_score = fail
                events = []
                with self.assertRaises(RuntimeError) as caught:
                    core.infer(self.sp, native, "Source.", "en", "uk", observe=events.append)
                self.assertIs(caught.exception, error)
                self.assertEqual(len(native.calls), 1)
                self.assertEqual(len(native.score_calls), 0 if phase == "generate" else 1)
                self.assertEqual(events, [])

    def test_selected_text_is_untouched_and_only_selected_tokens_use_total_limit(self):
        native = Native(["x", "  y  ", "longer unused", "other unused"])
        result, _, count = self.infer(" \tFirst.\r\nSecond. ", native=native)
        self.assertEqual(result, " \t  y  \r\n  y   ")
        self.assertEqual(count, 10)
        with mock.patch.object(core, "MAX_OUTPUT_TOKENS", 4):
            native = Native(["a", "bb", "ccc", "dddd"])
            self.assertEqual(self.infer("One.", native=native)[0], "bb")
            with self.assertRaises(RuntimeError):
                self.infer("One. Two. Three.", native=Native(["a", "bb", "ccc", "dddd"]))

    def test_complete_frozen93_rederives_lossless328_units_without_model(self):
        path = ROOT / "carr-library/scripts/qualification/translation_diagnostic/frozen-request-geometry.json"
        raw = path.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56")
        workload = json.loads(raw)
        rows = workload["all_expected_ordered_requests"]
        self.assertEqual(len(rows), 93)
        totals = []
        for row in rows:
            parts = core.segments(row["q"])
            self.assertEqual("".join(text for _, text in parts), row["q"])
            units = [text for literal, text in parts if not literal]
            self.assertTrue(all(len(text) <= 200 for text in units))
            totals.append(len(units))
        self.assertEqual(sum(totals), 328)
        self.assertEqual(max(totals), 18)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.native.score_calls, [])


if __name__ == "__main__":
    unittest.main()

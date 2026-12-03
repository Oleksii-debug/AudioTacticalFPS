"""Diagnostic-only Qwen output-format comparison; never a production adapter.

Only wire() and response() are temporarily overridden on the admitted stock
module. Source_text JSON framing, segmentation, model, sampler and every native
receipt/token/identifier guard remain. Raw text is never stripped or repaired.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
import hashlib
import inspect
import json
import marshal
from pathlib import Path
from types import FunctionType

ADAPTER_BLOB = "ebf4672138a88bb9d1d7c84ae875f74b7478342d"
PROBE_BLOB = "6ca3c1403d68b1f7fd70a6562dd9822ba28b6bef"
SYMBOLS = ("wire", "response")
TRANSFORMS = (
    ("    'Return exactly one JSON object with the string field \"translation\".'\n", "    'Return only the translated text.'\n"),
    ("            'response_fields': list(_RESPONSE_FIELDS),\n            'json_schema': {\n                'type': 'object', 'properties': {'translation': {'type': 'string', 'minLength': 1}},\n                'required': ['translation'], 'additionalProperties': False}}\n", "            'response_fields': list(_RESPONSE_FIELDS)}\n"),
    ("    result = _decode(value['content'].encode('utf-8'))\n    if (type(result) is not dict or set(result) != {'translation'} or type(result['translation']) is not str\n            or not result['translation'].strip() or '\\x00' in result['translation']\n            or _CONTROL.search(result['translation'])):\n        raise ValueError('The Qwen translation must be one nonempty plain-text result.')\n    output = result['translation']\n", "    if settings.get('grammar') != '':\n        raise ValueError('The plain-output diagnostic must have no grammar constraint.')\n    output = value['content']\n    if not output.strip() or '\\x00' in output or _CONTROL.search(output):\n        raise ValueError('The plain-output diagnostic requires one nonempty raw result.')\n"),
)


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def checked_source(module, expected):
    path = Path(module.__file__).resolve(strict=True)
    raw = path.read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    require(blob == expected, "The frozen diagnostic source changed.")
    return path, raw


def function_record(function, source):
    require(isinstance(function, FunctionType), "An admitted callable was replaced.")
    return {"name": function.__name__, "qualname": function.__qualname__,
            "module": function.__module__, "code_sha256": digest(marshal.dumps(function.__code__)),
            "source_sha256": digest(source.encode("utf-8"))}


def build_variant(raw):
    original = raw.decode("utf-8")
    modified = original
    for before, after in TRANSFORMS:
        require(modified.count(before) == 1, "A reviewed diagnostic transform did not match once.")
        modified = modified.replace(before, after)
    inverse = modified
    for before, after in reversed(TRANSFORMS):
        require(inverse.count(after) == 1, "A diagnostic inverse did not match once.")
        inverse = inverse.replace(after, before)
    require(inverse == original, "The diagnostic changes exceed the exact output-format delta.")
    namespace = {"__name__": "res09_qwen_plain_output_variant"}
    exec(compile(modified, "<source-bound-qwen-plain-output-variant>", "exec"), namespace)
    parsed = ast.parse(modified)
    function_sources = {node.name: ast.get_source_segment(modified, node)
                        for node in parsed.body if isinstance(node, ast.FunctionDef)}
    return namespace, modified.encode("utf-8"), function_sources


def save(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    with Path(path).open("xb") as stream:
        stream.write(raw)


@contextmanager
def plain_output(adapter, probe, output, record):
    """Own precisely two temporary adapter symbols and one delegating observer."""
    output = Path(output)
    require(output.is_dir(), "The diagnostic evidence directory must already exist.")
    adapter_path, original_raw = checked_source(adapter, ADAPTER_BLOB)
    probe_path, probe_raw = checked_source(probe, PROBE_BLOB)
    originals = {name: getattr(adapter, name) for name in SYMBOLS}
    original_post = probe.ObservedTransport.post
    require(all(isinstance(function, FunctionType) and function.__globals__ is adapter.__dict__
                for function in originals.values()), "Require original module-owned adapter functions.")
    require(isinstance(original_post, FunctionType) and original_post.__globals__ is probe.__dict__,
            "Require the original probe's owned response observer.")
    original_symbols = dict(adapter.__dict__)
    before = {name: function_record(function, inspect.getsource(function))
              for name, function in originals.items()}
    observer_before = function_record(original_post, inspect.getsource(original_post))
    variant, modified_raw, function_sources = build_variant(original_raw)
    require(variant["MODEL"] == adapter.MODEL
            and variant["MAX_PROMPT_TOKENS"] == adapter.MAX_PROMPT_TOKENS
            and variant["MAX_OUTPUT_TOKENS"] == adapter.MAX_OUTPUT_TOKENS
            and variant["CONTEXT_TOKENS"] == adapter.CONTEXT_TOKENS,
            "The model or original token budgets changed.")
    record.update({"schema": "res09-qwen-plain-output-override/1", "status": "PREPARED",
        "diagnostic_only": True, "application_path_unchanged": False,
        "application_adapter_blob": ADAPTER_BLOB, "application_probe_blob": PROBE_BLOB,
        "adapter_path": str(adapter_path), "probe_path": str(probe_path),
        "original_source_sha256": digest(original_raw), "variant_source_sha256": digest(modified_raw),
        "overridden_adapter_symbols": list(SYMBOLS),
        "observer_symbol": "ObservedTransport.post", "before": before,
        "variant": {name: function_record(variant[name], function_sources[name]) for name in SYMBOLS},
        "observer_before": observer_before, "request_files": [],
        "behavior": ["Only the final system instruction requests raw translated text.",
                     "The canonical source_text JSON user message remains unchanged.",
                     "No json_schema is sent; an empty native grammar is required.",
                     "Completion content is retained byte-for-byte without JSON extraction, stripping or repair.",
                     "Original source segmentation and all receipt/token/identifier checks remain."],
        "restoration": "NOT_RUN"})
    for name, raw in (("adapter-stock.py", original_raw), ("adapter-plain-diagnostic.py", modified_raw)):
        with (output / name).open("xb") as stream:
            stream.write(raw)
    def observed_post(self, profile, route, payload, headers, **options):
        require(type(payload) is bytes and 0 < len(payload) <= 1024 * 1024,
                "A diagnostic request is not bounded original wire bytes.")
        path = self.folder / ("request-" + str(len(self.calls) + 1) + ".json")
        require(path.parent.is_relative_to(output), "Request evidence escaped the owned output.")
        with path.open("xb") as stream:
            stream.write(payload)
        record["request_files"].append({"path": path.relative_to(output).as_posix(),
                                        "bytes": len(payload), "sha256": digest(payload)})
        return original_post(self, profile, route, payload, headers, **options)
    try:
        for name in SYMBOLS:
            setattr(adapter, name, variant[name])
        probe.ObservedTransport.post = observed_post
        record["status"] = "ACTIVE_TEMPORARY_OVERRIDE"
        yield record
    except BaseException as error:
        record["callback_error"] = {"type": type(error).__name__, "message": str(error)[:4000]}
        raise
    finally:
        for name, function in originals.items():
            setattr(adapter, name, function)
        probe.ObservedTransport.post = original_post
        unchanged = (set(adapter.__dict__) == set(original_symbols)
                     and all(adapter.__dict__[name] is value for name, value in original_symbols.items()))
        record["restored_object_identity"] = (
            all(getattr(adapter, name) is function for name, function in originals.items())
            and probe.ObservedTransport.post is original_post)
        record["all_adapter_symbols_restored"] = unchanged
        record["source_bytes_unchanged"] = (adapter_path.read_bytes() == original_raw
                                           and probe_path.read_bytes() == probe_raw)
        record["after"] = {name: function_record(function, inspect.getsource(function))
                           for name, function in originals.items()}
        record["observer_after"] = function_record(probe.ObservedTransport.post,
                                                   inspect.getsource(probe.ObservedTransport.post))
        restored = (record["restored_object_identity"] and unchanged and record["source_bytes_unchanged"]
                    and record["after"] == before and record["observer_after"] == observer_before)
        record["restoration"] = "PASS" if restored else "FAIL"
        record["status"] = "RESTORED" if restored else "RESTORATION_FAILED"
        save(output / "plain-adapter-identity.json", record)
        require(restored, "The original adapter and observer did not restore exactly.")

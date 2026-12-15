"""Portable exact P8 graph restriction from the first zero-inference preparation.

The transformation and metadata validators below retain the original function
bytes from prepare_p8_qwen3_scoring_head.py at40ad8e. No package is installed,
network accessed, inference engine imported or model operator executed here.
"""
import base64
from collections import Counter
from hashlib import sha256
import json
import math
import re
from time import monotonic

NO_TOKEN = 2152
YES_TOKEN = 9693
VOCABULARY_SIZE = 151669
HIDDEN_SIZE = 1024
MAX_NODES = 100000
MAX_INITIALIZERS = 100000


class PreparationError(ValueError):
    """Controlled reasons contain no signed redirect URL."""


def require(condition, reason):
    if not condition:
        raise PreparationError(reason)


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate JSON member.")
            result[key] = value
        return result
    def constant(_):
        raise PreparationError("Nonfinite JSON value.")
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=pairs,
                      parse_constant=constant)


def remaining(deadline):
    value = deadline - monotonic()
    require(value > 0, "Cooperative preparation deadline expired.")
    return value


def validate_config(official, derivative, logit):
    require(logit == {"true_token_id": YES_TOKEN, "false_token_id": NO_TOKEN},
            "Official yes/no token mapping differs.")
    expected = {"architectures": ["Qwen3ForCausalLM"], "model_type": "qwen3",
                "vocab_size": VOCABULARY_SIZE, "hidden_size": HIDDEN_SIZE,
                "num_hidden_layers": 28, "num_attention_heads": 16,
                "num_key_value_heads": 8, "head_dim": 128,
                "attention_bias": False, "tie_word_embeddings": True}
    for config in (official, derivative):
        require(type(config) is dict and all(config.get(k) == v for k, v in expected.items()),
                "Qwen3 architecture metadata differs from the prospective fixed model.")


def top_header(raw):
    text = raw.decode("utf-8", errors="strict")
    require(text.startswith("---\n") or text.startswith("---\r\n"), "Publisher card lacks its YAML header.")
    pieces = re.split(r"(?m)^---[ \t]*\r?$", text, maxsplit=2)
    require(len(pieces) == 3, "Publisher card YAML header is incomplete.")
    result = {}
    for line in pieces[1].splitlines():
        if not line or line[0].isspace() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        require(key not in result, "Duplicate top-level publisher card declaration.")
        result[key] = value.strip(" \t")
    return result


def verify_tokenizer(raw):
    tokenizer = decode(raw)
    require(type(tokenizer) is dict and type(tokenizer.get("model")) is dict
            and tokenizer["model"].get("type") == "BPE"
            and type(tokenizer["model"].get("vocab")) is dict,
            "Official tokenizer must retain its complete BPE vocabulary.")
    vocab = tokenizer["model"]["vocab"]
    require(vocab.get("no") == NO_TOKEN and vocab.get("yes") == YES_TOKEN,
            "Official tokenizer yes/no IDs differ from the official scoring head.")
    require(all(type(key) is str and type(value) is int and 0 <= value < VOCABULARY_SIZE
                for key, value in vocab.items()), "Invalid official tokenizer vocabulary.")
    require(tokenizer.get("truncation") is None and tokenizer.get("padding") is None,
            "Official tokenizer contains a hidden truncation or padding policy.")
    return {"model_type": "BPE", "vocabulary_entries": len(vocab),
            "no_token": NO_TOKEN, "yes_token": YES_TOKEN,
            "truncation": None, "padding": None}


def proto_bytes(value):
    return value.SerializeToString(deterministic=True)


def proto_identity(value):
    raw = proto_bytes(value)
    return {"protobuf_bytes": len(raw), "protobuf_sha256": sha256(raw).hexdigest()}


def tensor_record(onnx, tensor):
    row = {"name": tensor.name, "dtype": onnx.TensorProto.DataType.Name(tensor.data_type),
           "shape": list(tensor.dims), "data_location": int(tensor.data_location),
           "external_data": [{"key": p.key, "value": p.value} for p in tensor.external_data],
           **proto_identity(tensor)}
    return row


def value_record(onnx, value):
    require(value.type.HasField("tensor_type"), "Only dense tensor graph IO is supported.")
    tensor = value.type.tensor_type
    shape = [int(d.dim_value) if d.HasField("dim_value") else d.dim_param
             if d.HasField("dim_param") else None for d in tensor.shape.dim]
    return {"name": value.name, "dtype": onnx.TensorProto.DataType.Name(tensor.elem_type),
            "shape": shape, **proto_identity(value)}


def graph_inventory(onnx, model, deadline):
    graph = model.graph
    remaining(deadline)
    require(len(graph.node) <= MAX_NODES and len(graph.initializer) <= MAX_INITIALIZERS,
            "Graph exceeds the fixed structural bound.")
    require(not model.functions and not model.training_info and not graph.sparse_initializer,
            "Local functions, training graphs or sparse initializers are unsupported.")
    require(all(a.type not in (onnx.AttributeProto.GRAPH, onnx.AttributeProto.GRAPHS)
                for node in graph.node for a in node.attribute),
            "Nested control-flow graphs are unsupported.")
    for node in graph.node:
        for attribute in node.attribute:
            require(attribute.type not in (onnx.AttributeProto.SPARSE_TENSOR, onnx.AttributeProto.SPARSE_TENSORS),
                    "Sparse tensor attributes are unsupported.")
            attribute_tensors = ([attribute.t] if attribute.type == onnx.AttributeProto.TENSOR
                                 else list(attribute.tensors) if attribute.type == onnx.AttributeProto.TENSORS else [])
            require(all(not t.external_data and t.data_location != onnx.TensorProto.EXTERNAL
                        for t in attribute_tensors), "External tensor attributes are forbidden.")
    tensors = []
    names = set()
    for tensor in graph.initializer:
        remaining(deadline)
        require(tensor.name and tensor.name not in names, "Duplicate or unnamed initializer.")
        require(not tensor.external_data and tensor.data_location != onnx.TensorProto.EXTERNAL,
                "External tensor data is forbidden.")
        names.add(tensor.name)
        tensors.append(tensor_record(onnx, tensor))
    nodes = []
    outputs = set(names)
    for index, node in enumerate(graph.node):
        remaining(deadline)
        for name in node.output:
            if name:
                require(name not in outputs, "Duplicate graph tensor producer.")
                outputs.add(name)
        nodes.append({"index": index, "name": node.name, "domain": node.domain,
                      "op": node.op_type, "inputs": list(node.input), "outputs": list(node.output),
                      "attributes": [{"name": a.name, "type": int(a.type), **proto_identity(a)}
                                     for a in node.attribute], **proto_identity(node)})
    opsets = {}
    for entry in model.opset_import:
        require(entry.domain not in opsets, "Duplicate graph opset.")
        opsets[entry.domain] = int(entry.version)
    return {"graph_name": graph.name, "ir_version": int(model.ir_version),
            "producer_name": model.producer_name, "producer_version": model.producer_version,
            "domain": model.domain, "model_version": int(model.model_version),
            "opsets": opsets, "metadata": [{"key": p.key, "value": p.value} for p in model.metadata_props],
            "nodes": nodes, "initializers": tensors,
            "inputs": [value_record(onnx, v) for v in graph.input],
            "outputs": [value_record(onnx, v) for v in graph.output],
            "node_op_counts": dict(sorted(Counter((n.domain or "ai.onnx") + ":" + n.op_type
                                                 for n in graph.node).items())),
            "external_tensor_files_read": 0, "native_model_operator_executions": 0}


def _standard(node, operation, inputs, outputs=1):
    return (node.domain in ("", "ai.onnx") and node.op_type == operation
            and len(node.input) == inputs and all(node.input)
            and len(node.output) == outputs and all(node.output))


def _copy_node(onnx, node):
    result = onnx.NodeProto()
    result.CopyFrom(node)
    return result


def compact_head(onnx, model, deadline, *, vocabulary_size=VOCABULARY_SIZE,
                 hidden_size=HIDDEN_SIZE, token_ids=(NO_TOKEN, YES_TOKEN)):
    """One checked MatMulInteger head rewrite; no inference or new quantization.

    The entire original DynamicQuantizeLinear input and its three outputs remain
    byte-exact. Gather selects the final already-quantized activation row. Only
    the no/yes weight columns and matching existing scales/zero-points are kept.
    """
    import numpy as np
    remaining(deadline)
    graph = model.graph
    require(type(vocabulary_size) is int and type(hidden_size) is int
            and 0 < hidden_size <= HIDDEN_SIZE and 2 <= vocabulary_size <= VOCABULARY_SIZE
            and len(token_ids) == 2 and len(set(token_ids)) == 2
            and all(type(i) is int and 0 <= i < vocabulary_size for i in token_ids),
            "Invalid fixed scoring-head dimensions or token order.")
    original = graph_inventory(onnx, model, deadline)
    opset = original["opsets"].get("", original["opsets"].get("ai.onnx"))
    require(type(opset) is int and 13 <= opset <= 25, "Unsupported standard ONNX opset for the fixed rewrite.")
    outputs = {v.name: v for v in graph.output}
    require("logits" in outputs, "Publisher graph has no named logits output.")
    logits_info = value_record(onnx, outputs["logits"])
    require(logits_info["dtype"] == "FLOAT" and len(logits_info["shape"]) == 3
            and logits_info["shape"][2] == vocabulary_size,
            "Publisher logits must have the exact [batch,sequence,vocabulary] float ABI.")
    producers = {name: (i, node) for i, node in enumerate(graph.node) for name in node.output if name}
    consumers = {}
    for i, node in enumerate(graph.node):
        for name in node.input:
            consumers.setdefault(name, set()).add(i)
    tensors = {t.name: t for t in graph.initializer}

    def produced(name):
        require(name in producers, "Unsupported scoring tail: expected a node-produced tensor.")
        return producers[name]

    final_index, final = produced("logits")
    require(_standard(final, "Mul", 2) and not final.attribute,
            "Unsupported scoring tail: logits must be the original dequantizing Mul.")
    options = []
    for cast_side in (0, 1):
        if final.input[cast_side] not in producers or final.input[1 - cast_side] not in producers:
            continue
        cast_index, cast = produced(final.input[cast_side])
        scale_index, scale = produced(final.input[1 - cast_side])
        if _standard(cast, "Cast", 1) and _standard(scale, "Mul", 2):
            options.append((cast_index, cast, scale_index, scale))
    require(len(options) == 1, "Unsupported or ambiguous scoring-tail scale/cast structure.")
    cast_index, cast, scale_index, scale = options[0]
    require(len(cast.attribute) == 1 and cast.attribute[0].name == "to"
            and cast.attribute[0].type == onnx.AttributeProto.INT
            and cast.attribute[0].i == onnx.TensorProto.FLOAT and not scale.attribute,
            "Scoring-tail cast or scale attributes differ from the fixed form.")
    matmul_index, matmul = produced(cast.input[0])
    require(_standard(matmul, "MatMulInteger", 4) and not matmul.attribute,
            "Only one original MatMulInteger with explicit zero-points is supported.")
    quantizer_index, quantizer = produced(matmul.input[0])
    require(_standard(quantizer, "DynamicQuantizeLinear", 1, 3) and not quantizer.attribute
            and matmul.input[0] == quantizer.output[0]
            and matmul.input[2] == quantizer.output[2],
            "The original whole-hidden DynamicQuantizeLinear must directly supply A and its zero-point.")
    require(quantizer.output[1] in scale.input and list(scale.input).count(quantizer.output[1]) == 1,
            "The original activation scale must directly multiply the original weight scale.")
    weight_scale_name = scale.input[1 - list(scale.input).index(quantizer.output[1])]
    weight_name, weight_zero_name = matmul.input[1], matmul.input[3]
    require(all(name in tensors for name in (weight_name, weight_scale_name, weight_zero_name)),
            "Head weights, scales and zero-points must be fixed inline initializers.")
    require(consumers.get(weight_name) == {matmul_index},
            "A shared or tied quantized output weight cannot be rewritten.")
    require(consumers.get(matmul.output[0]) == {cast_index}
            and consumers.get(cast.output[0]) == {final_index}
            and consumers.get(scale.output[0]) == {final_index}
            and not consumers.get(final.output[0]),
            "Head intermediates are shared or followed by an unsupported operation.")
    tail_indexes = {matmul_index, cast_index, scale_index, final_index}
    require(len(tail_indexes) == 4 and quantizer_index not in tail_indexes
            and quantizer_index < matmul_index < cast_index < final_index
            and scale_index < final_index, "The scoring tail is not the required acyclic form.")

    weight = tensors[weight_name]
    zero = tensors[weight_zero_name]
    scale_tensor = tensors[weight_scale_name]
    require(weight.data_type in (onnx.TensorProto.INT8, onnx.TensorProto.UINT8)
            and list(weight.dims) == [hidden_size, vocabulary_size],
            "Head weight orientation must be the exact [hidden,vocabulary] integer matrix.")
    require(zero.data_type == weight.data_type and scale_tensor.data_type == onnx.TensorProto.FLOAT,
            "Original head zero-point or scale dtype differs.")
    for tensor in (zero, scale_tensor):
        require(list(tensor.dims) in ([], [1], [vocabulary_size]),
                "Only original scalar or per-output-channel quantization parameters are supported.")
    weight_array = onnx.numpy_helper.to_array(weight)
    zero_array = onnx.numpy_helper.to_array(zero)
    scale_array = onnx.numpy_helper.to_array(scale_tensor)
    require(np.all(np.isfinite(scale_array)) and np.all(scale_array > 0),
            "Original output scales must be positive finite values.")
    require(np.max(np.abs(zero_array.astype(np.int64))) <= 255,
            "Invalid integer output zero-point.")
    # A 1024-term U8 x I8/U8 dot product stays within int32 without overflow.
    require(hidden_size * 255 * 255 < 2 ** 31, "Integer accumulation bound is unsafe.")
    selected_weight = np.ascontiguousarray(weight_array[:, list(token_ids)])

    def selected_parameter(array):
        if array.size == vocabulary_size:
            return np.ascontiguousarray(array[list(token_ids)])
        return array.copy()

    selected_zero = selected_parameter(zero_array)
    selected_scale = selected_parameter(scale_array)
    prefix = "__res11_p8_no_yes__"
    original_names = set(tensors) | set(producers) | {v.name for v in graph.input}
    new_names = {prefix + name for name in ("last_index", "last_quantized", "weight",
                                           "zero", "scale", "squeeze_axis", "logits")}
    require(not original_names.intersection(new_names), "Reserved scoring-head names already exist.")
    new_weight = onnx.numpy_helper.from_array(selected_weight, prefix + "weight")
    new_zero = onnx.numpy_helper.from_array(selected_zero, prefix + "zero")
    new_scale = onnx.numpy_helper.from_array(selected_scale, prefix + "scale")
    last_index = onnx.numpy_helper.from_array(np.asarray([-1], dtype=np.int64), prefix + "last_index")
    squeeze_axis = onnx.numpy_helper.from_array(np.asarray([1], dtype=np.int64), prefix + "squeeze_axis")
    gather = onnx.helper.make_node("Gather", [quantizer.output[0], last_index.name],
                                  [prefix + "last_quantized"], axis=1, name=prefix + "gather_last_after_quantizer")
    squeeze = onnx.helper.make_node("Squeeze", ["logits", squeeze_axis.name],
                                   [prefix + "logits"], name=prefix + "squeeze_single_position")
    changed_matmul = _copy_node(onnx, matmul)
    changed_matmul.input[0] = prefix + "last_quantized"
    changed_matmul.input[1] = new_weight.name
    changed_matmul.input[3] = new_zero.name
    changed_scale = _copy_node(onnx, scale)
    changed_scale.input[list(scale.input).index(weight_scale_name)] = new_scale.name
    original_tail = [{"index": i, "protobuf_base64": base64.b64encode(proto_bytes(graph.node[i])).decode("ascii"),
                      **proto_identity(graph.node[i])}
                     for i in sorted(tail_indexes | {quantizer_index})]
    nodes = []
    for i, node in enumerate(graph.node):
        remaining(deadline)
        if i == matmul_index:
            nodes.append(gather)
            nodes.append(changed_matmul)
        elif i == scale_index:
            nodes.append(changed_scale)
        else:
            nodes.append(_copy_node(onnx, node))
    nodes.append(squeeze)
    # These tensors are replaced for the output head only. Shared scale/zero
    # initializers remain untouched if another original node still needs them.
    removed = {weight_name}
    remaining_consumers = {}
    for node in nodes:
        for name in node.input:
            remaining_consumers.setdefault(name, 0)
            remaining_consumers[name] += 1
    for name in (weight_scale_name, weight_zero_name):
        if not remaining_consumers.get(name):
            removed.add(name)
    keep_tensors = [t for t in graph.initializer if t.name not in removed]
    del graph.node[:]
    graph.node.extend(nodes)
    del graph.initializer[:]
    graph.initializer.extend(keep_tensors)
    graph.initializer.extend([new_weight, new_zero, new_scale, last_index, squeeze_axis])
    del graph.output[:]
    graph.output.extend([onnx.helper.make_tensor_value_info(prefix + "logits", onnx.TensorProto.FLOAT, [1, 2])])
    changed_values = {name for i in tail_indexes for name in original["nodes"][i]["outputs"]}
    keep_values = [v for v in graph.value_info if v.name not in changed_values]
    del graph.value_info[:]
    graph.value_info.extend(keep_values)
    remaining(deadline)
    derived = graph_inventory(onnx, model, deadline)
    original_nodes = original["nodes"]
    derived_nodes = derived["nodes"]
    original_to_derived = {}
    for i, row in enumerate(original_nodes):
        target_index = i + (1 if i >= matmul_index else 0)
        original_to_derived[str(i)] = target_index
        if i not in (matmul_index, scale_index):
            require(row["protobuf_sha256"] == derived_nodes[target_index]["protobuf_sha256"],
                    "A preceding, quantizer or unchanged tail node was modified.")
    require(original["nodes"][quantizer_index]["protobuf_sha256"]
            == derived_nodes[original_to_derived[str(quantizer_index)]]["protobuf_sha256"],
            "The complete original activation quantizer changed.")
    original_tensors = {t["name"]: t for t in original["initializers"]}
    for tensor in derived["initializers"]:
        if tensor["name"] in original_tensors:
            require(tensor["protobuf_sha256"] == original_tensors[tensor["name"]]["protobuf_sha256"],
                    "An unrelated original initializer changed.")
    require(derived["inputs"] == original["inputs"], "Original graph input ABI changed.")
    require(len(derived_nodes) == len(original_nodes) + 2, "Unexpected scoring-head node count.")
    return {"original_graph": original, "derived_graph": derived,
            "tail": {"original_nodes": original_tail, "original_to_derived_node_indices": original_to_derived,
                     "modified_original_node_indices": [matmul_index, scale_index],
                     "unchanged_quantizer_original_index": quantizer_index,
                     "quantizer_input_scope": "COMPLETE_ORIGINAL_HIDDEN_TENSOR",
                     "last_position_gather_scope": "AFTER_ORIGINAL_DYNAMIC_QUANTIZER",
                     "removed_initializer_names": sorted(removed),
                     "selected_token_ids_in_output_order": list(token_ids),
                     "original_head_weight": tensor_record(onnx, weight),
                     "original_weight_scale": tensor_record(onnx, scale_tensor),
                     "original_weight_zero_point": tensor_record(onnx, zero),
                     "new_small_initializers": [
                         {"name": t.name, "protobuf_base64": base64.b64encode(proto_bytes(t)).decode("ascii"),
                          **tensor_record(onnx, t)}
                         for t in (new_weight, new_zero, new_scale, last_index, squeeze_axis)]},
            "output_contract": {"name": prefix + "logits", "dtype": "float32", "shape": [1, 2],
                                "order": ["no", "yes"], "score": "float64(yes)-float64(no)"},
            "equivalence": "Structural integer-head restriction; original activation quantization and original scales/zero-points retained. No native equivalence result is claimed.",
            "native_model_operator_executions": 0, "model_calls": 0}


def observed_tail(model, maximum_nodes=32):
    producers = {name: (i, node) for i, node in enumerate(model.graph.node) for name in node.output if name}
    pending, seen, result = ["logits"], set(), []
    while pending and len(result) < maximum_nodes:
        name = pending.pop()
        if name not in producers:
            continue
        index, node = producers[name]
        if index in seen:
            continue
        seen.add(index)
        raw = proto_bytes(node)
        require(len(raw) <= 1024 * 1024, "Output-tail node metadata exceeds one MiB.")
        result.append({"index": index, "name": node.name, "op": node.op_type,
                       "protobuf_base64": base64.b64encode(raw).decode("ascii"),
                       **proto_identity(node)})
        if node.op_type != "DynamicQuantizeLinear":
            pending.extend(node.input)
    return {"nodes": sorted(result, key=lambda row: row["index"]),
            "remaining_unvisited_names": sorted(set(pending)),
            "stops_at": "DynamicQuantizeLinear; maximum32 observed nodes"}

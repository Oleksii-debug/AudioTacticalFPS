"""Exact prior tiny graph controls against the portable Windows preparation core.

These construct synthetic protobufs and use reference integer arithmetic. They
download no resources, create no inference session and execute no model graph.
The private pinned reader environment must supply ONNX and NumPy for this suite.
"""
import base64
from time import monotonic
import unittest

import numpy as np
import onnx

from carr_library.p8_resource_transform import (
    PreparationError, compact_head, graph_inventory, observed_tail, proto_bytes, value_record,
)


class PortableGraphControls(unittest.TestCase):
    def fixture(self, *, unsigned=False, per_channel=False):
        dtype = np.uint8 if unsigned else np.int8
        weights = (np.arange(32).reshape(4, 8) - 15 + (120 if unsigned else 0)).astype(dtype)
        zeros = (np.arange(8) + (110 if unsigned else -3)).astype(dtype) if per_channel else np.asarray(110 if unsigned else -3, dtype=dtype)
        scales = np.asarray([0.125, 0.25, 0.5, 1, 2, 4, 8, 16] if per_channel else 0.125, dtype=np.float32)
        tensors = [onnx.numpy_helper.from_array(weights, "weight"),
                   onnx.numpy_helper.from_array(zeros, "zero"),
                   onnx.numpy_helper.from_array(scales, "weight_scale"),
                   onnx.numpy_helper.from_array(np.asarray(0.5, dtype=np.float32), "prior_bias")]
        nodes = [
            onnx.helper.make_node("Add", ["input_hidden", "prior_bias"], ["whole_hidden"], name="prior"),
            onnx.helper.make_node("DynamicQuantizeLinear", ["whole_hidden"], ["qa", "as", "az"], name="original_quantizer"),
            onnx.helper.make_node("MatMulInteger", ["qa", "weight", "az", "zero"], ["integer"], name="original_head"),
            onnx.helper.make_node("Cast", ["integer"], ["cast"], to=onnx.TensorProto.FLOAT, name="original_cast"),
            onnx.helper.make_node("Mul", ["as", "weight_scale"], ["combined_scale"], name="original_scale"),
            onnx.helper.make_node("Mul", ["cast", "combined_scale"], ["logits"], name="original_dequantize"),
        ]
        graph = onnx.helper.make_graph(
            nodes, "inert_no_yes_fixture",
            [onnx.helper.make_tensor_value_info("input_hidden", onnx.TensorProto.FLOAT, [1, 3, 4])],
            [onnx.helper.make_tensor_value_info("logits", onnx.TensorProto.FLOAT, [1, 3, 8])], tensors)
        return onnx.helper.make_model(graph, opset_imports=[onnx.helper.make_opsetid("", 13)])

    def rewrite(self, model):
        return compact_head(onnx, model, monotonic() + 10,
                            vocabulary_size=8, hidden_size=4, token_ids=(2, 5))

    def reject(self, change):
        model = self.fixture()
        change(model)
        with self.assertRaises(PreparationError):
            self.rewrite(model)

    def test_scalar_signed_head_arithmetic(self):
        self.check_arithmetic(unsigned=False, per_channel=False)

    def test_scalar_unsigned_head_arithmetic(self):
        self.check_arithmetic(unsigned=True, per_channel=False)

    def test_channel_signed_head_arithmetic(self):
        self.check_arithmetic(unsigned=False, per_channel=True)

    def test_channel_unsigned_head_arithmetic(self):
        self.check_arithmetic(unsigned=True, per_channel=True)

    def check_arithmetic(self, *, unsigned, per_channel):
        model = self.fixture(unsigned=unsigned, per_channel=per_channel)
        original = {t.name: onnx.numpy_helper.to_array(t).copy() for t in model.graph.initializer}
        full_quantized = [[0, 3, 9, 255], [22, 54, 66, 177], [8, 16, 32, 64]]
        activation_zero, activation_scale = 11, np.float32(0.25)
        def parameter(value, column):
            return value.item() if value.ndim == 0 else value[column].item()
        def reference(row, weights, zero, scale, column):
            total = sum((int(row[k]) - activation_zero) *
                        (int(weights[k, column]) - int(parameter(zero, column))) for k in range(4))
            return np.float32(np.float32(total) * np.float32(activation_scale * parameter(scale, column))).item()
        expected = [reference(full_quantized[-1], original["weight"], original["zero"],
                              original["weight_scale"], i) for i in (2, 5)]
        result = self.rewrite(model)
        selected = {t.name: onnx.numpy_helper.to_array(t) for t in model.graph.initializer}
        actual = [reference(full_quantized[-1], selected["__res11_p8_no_yes__weight"],
                            selected["__res11_p8_no_yes__zero"], selected["__res11_p8_no_yes__scale"], i)
                  for i in (0, 1)]
        self.assertEqual(actual, expected)
        self.assertNotEqual(expected[0], expected[1])
        self.assertEqual(float(actual[1]) - float(actual[0]), float(expected[1]) - float(expected[0]))
        self.assertEqual(result["tail"]["selected_token_ids_in_output_order"], [2, 5])
        self.assertEqual(result["output_contract"]["order"], ["no", "yes"])
        onnx.checker.check_model(model, full_check=False)

    def test_preceding_nodes_and_quantizer_bytes_exact(self):
        model = self.fixture()
        before = [proto_bytes(node) for node in model.graph.node]
        result = self.rewrite(model)
        mapping = result["tail"]["original_to_derived_node_indices"]
        for index in (0, 1, 3, 5):
            self.assertEqual(before[index], proto_bytes(model.graph.node[mapping[str(index)]]))
        self.assertEqual(model.graph.node[1].input[0], "whole_hidden")
        self.assertEqual(result["tail"]["quantizer_input_scope"], "COMPLETE_ORIGINAL_HIDDEN_TENSOR")

    def test_gather_after_quantization_at_final_position(self):
        model = self.fixture()
        self.rewrite(model)
        gather = model.graph.node[2]
        self.assertEqual(gather.op_type, "Gather")
        self.assertEqual(list(gather.input), ["qa", "__res11_p8_no_yes__last_index"])
        self.assertEqual([(a.name, a.i) for a in gather.attribute], [("axis", 1)])
        indices = next(t for t in model.graph.initializer if t.name == gather.input[1])
        self.assertEqual(onnx.numpy_helper.to_array(indices).tolist(), [-1])
        self.assertEqual(model.graph.node[3].input[0], gather.output[0])

    def test_moving_quantizer_before_whole_sequence_would_change_scale(self):
        # A nonfinal extreme is intentionally part of the original scale.
        whole = [-20.0, 40.0, 1.0, 2.0, 3.0, 4.0]
        final = whole[-4:]
        original_scale = (max(0.0, max(whole)) - min(0.0, min(whole))) / 255.0
        wrongly_local_scale = (max(0.0, max(final)) - min(0.0, min(final))) / 255.0
        self.assertNotEqual(original_scale, wrongly_local_scale)
        model = self.fixture()
        self.rewrite(model)
        self.assertEqual(model.graph.node[1].op_type, "DynamicQuantizeLinear")
        self.assertEqual(model.graph.node[1].input[0], "whole_hidden")

    def test_no_yes_weight_order_and_orientation(self):
        model = self.fixture()
        weight = onnx.numpy_helper.to_array(model.graph.initializer[0]).copy()
        self.rewrite(model)
        reduced = next(t for t in model.graph.initializer if t.name == "__res11_p8_no_yes__weight")
        self.assertEqual(list(reduced.dims), [4, 2])
        self.assertEqual(onnx.numpy_helper.to_array(reduced).tolist(), weight[:, [2, 5]].tolist())

    def test_wrong_weight_orientation_rejected(self):
        self.reject(lambda m: m.graph.initializer[0].dims.__setitem__(slice(None), [8, 4]))

    def test_shared_or_tied_weight_rejected(self):
        def change(model):
            model.graph.node.extend([onnx.helper.make_node("Identity", ["weight"], ["other_weight_use"])])
        self.reject(change)

    def test_shared_scale_and_zero_preserved(self):
        model = self.fixture()
        model.graph.node.extend([
            onnx.helper.make_node("Identity", ["weight_scale"], ["other_scale"]),
            onnx.helper.make_node("Identity", ["zero"], ["other_zero"])])
        before = {t.name: proto_bytes(t) for t in model.graph.initializer}
        self.rewrite(model)
        retained = {t.name: proto_bytes(t) for t in model.graph.initializer}
        for name in ("weight_scale", "zero", "prior_bias"):
            self.assertEqual(retained[name], before[name])

    def test_float_or_implicit_integer_head_rejected(self):
        self.reject(lambda m: setattr(m.graph.node[2], "op_type", "MatMul"))
        self.reject(lambda m: m.graph.node[2].input.__delitem__(slice(2, None)))

    def test_head_attributes_and_custom_domain_rejected(self):
        self.reject(lambda m: m.graph.node[2].attribute.extend([onnx.helper.make_attribute("transB", 1)]))
        self.reject(lambda m: setattr(m.graph.node[2], "domain", "custom"))

    def test_changed_activation_quantizer_rejected(self):
        self.reject(lambda m: setattr(m.graph.node[1], "op_type", "QuantizeLinear"))
        self.reject(lambda m: m.graph.node[2].input.__setitem__(2, "zero"))
        self.reject(lambda m: m.graph.node[4].input.__setitem__(0, "prior_bias"))

    def test_nonfloat_cast_or_extra_tail_rejected(self):
        self.reject(lambda m: setattr(m.graph.node[3].attribute[0], "i", onnx.TensorProto.DOUBLE))
        def extra(model):
            model.graph.node[5].output[0] = "before_extra"
            model.graph.node.extend([onnx.helper.make_node("Identity", ["before_extra"], ["logits"])])
        self.reject(extra)

    def test_shared_intermediates_rejected(self):
        for name in ("integer", "cast", "combined_scale", "logits"):
            with self.subTest(name=name):
                self.reject(lambda m: m.graph.node.extend([onnx.helper.make_node("Identity", [name], ["extra"])]))

    def test_bad_parameter_shape_dtype_and_scale_rejected(self):
        self.reject(lambda m: m.graph.initializer[1].dims.extend([2, 4]))
        self.reject(lambda m: setattr(m.graph.initializer[1], "data_type", onnx.TensorProto.UINT8))
        for value in (0.0, -1.0, float("inf"), float("nan")):
            with self.subTest(value=value):
                self.reject(lambda m: m.graph.initializer[2].CopyFrom(
                    onnx.numpy_helper.from_array(np.asarray(value, dtype=np.float32), "weight_scale")))

    def test_missing_or_wrong_logits_abi_rejected(self):
        self.reject(lambda m: setattr(m.graph.output[0], "name", "other"))
        self.reject(lambda m: setattr(m.graph.output[0].type.tensor_type, "elem_type", onnx.TensorProto.DOUBLE))
        self.reject(lambda m: setattr(m.graph.output[0].type.tensor_type.shape.dim[2], "dim_value", 7))

    def test_other_outputs_removed_but_nodes_preserved(self):
        model = self.fixture()
        model.graph.output.extend([onnx.helper.make_tensor_value_info("whole_hidden", onnx.TensorProto.FLOAT, [1, 3, 4])])
        inputs = [proto_bytes(value) for value in model.graph.input]
        result = self.rewrite(model)
        self.assertEqual([proto_bytes(value) for value in model.graph.input], inputs)
        self.assertEqual(len(model.graph.output), 1)
        self.assertEqual(value_record(onnx, model.graph.output[0])["shape"], [1, 2])
        self.assertEqual(result["output_contract"]["dtype"], "float32")

    def test_external_data_and_nested_graph_rejected(self):
        def external(model):
            model.graph.initializer[0].data_location = onnx.TensorProto.EXTERNAL
            entry = model.graph.initializer[0].external_data.add()
            entry.key, entry.value = "location", "NEVER_OPEN.bin"
        self.reject(external)
        def external_constant(model):
            tensor = onnx.helper.make_tensor("outside", onnx.TensorProto.FLOAT, [1], [0.0])
            tensor.data_location = onnx.TensorProto.EXTERNAL
            entry = tensor.external_data.add()
            entry.key, entry.value = "location", "NEVER_OPEN_ATTRIBUTE.bin"
            model.graph.node.extend([onnx.helper.make_node("Constant", [], ["outside_value"], value=tensor)])
        self.reject(external_constant)
        def nested(model):
            model.graph.node[0].attribute.extend([onnx.helper.make_attribute("body", onnx.helper.make_graph([], "nested", [], []))])
        self.reject(nested)

    def test_duplicate_producer_initializer_and_reserved_names_rejected(self):
        self.reject(lambda m: m.graph.initializer.add().CopyFrom(m.graph.initializer[0]))
        self.reject(lambda m: m.graph.node[0].output.__setitem__(0, "qa"))
        def reserved(model):
            model.graph.initializer.extend([onnx.numpy_helper.from_array(np.asarray(0, dtype=np.int64),
                                                                         "__res11_p8_no_yes__last_index")])
        self.reject(reserved)

    def test_opset_and_cooperative_deadline_rejected(self):
        self.reject(lambda m: setattr(m.opset_import[0], "version", 12))
        with self.assertRaises(PreparationError):
            compact_head(onnx, self.fixture(), monotonic() - 1, vocabulary_size=8, hidden_size=4, token_ids=(2, 5))

    def test_observed_unsupported_tail_retains_original_protobuf(self):
        model = self.fixture()
        model.graph.node[5].op_type = "Add"
        observed = observed_tail(model)
        original = next(row for row in observed["nodes"] if row["index"] == 5)
        self.assertEqual(base64.b64decode(original["protobuf_base64"], validate=True), proto_bytes(model.graph.node[5]))
        with self.assertRaises(PreparationError):
            self.rewrite(model)



if __name__ == "__main__":
    unittest.main()

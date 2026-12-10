"""Explicit ordinary P8 candidate frozen from the first old384 joint scores.

The application default remains historical P3. This candidate preserves the
ordinary rank/search/source paths and replaces only same-window admission.
"""
from dataclasses import dataclass

from .semantic import OfflineSemanticRanker, SemanticAdmissionProfile, APPROVED_MANIFEST
from .semantic_cache import model_identity
from .semantic_p5_runtime import (P5_CATALOG_ADMISSION_PROFILE, P5_SELECTED_EDITION_ADMISSION_PROFILE)
from . import semantic_p8 as joint
from . import semantic_p8_registry as registry

PAIR_SCORE_CUTOFF_HEX = "-0x1.d2ecd30000000p+2"
PAIR_SCORE_CUTOFF = float.fromhex(PAIR_SCORE_CUTOFF_HEX)
DEVELOPMENT_SOURCE = "f4e0052574ac093ae83183fc533265a815c8dcd2"
DEVELOPMENT_FEATURES_SHA256 = "dd3065b0db669f2c8d8080bb870cd188c9229f0c32e7b2be97fbca06ec758b0b"
DEVELOPMENT_SELECTION_SHA256 = "937ea56b85cdf4923287693a80fe390ac94ffb7da2392ebebddce1668d04af57"
DEVELOPMENT_PROTOCOL_SHA256 = "1380744b23421c0574b5847643674128dd041145aaf5cf14397ed0a3db4b7330"
DEVELOPMENT_CUTOFF_WITNESS_ORDINALS = [70]
DEVELOPMENT_LOWER_WITNESS_ORDINALS = [367]
DEVELOPMENT_CUTOFF_INTERVAL = {"high": -7.295455455780029, "high_hex": "-0x1.d2e8be0000000p+2", "low": -7.295953750610352, "low_hex": "-0x1.d2f0e80000000p+2", "midpoint": -7.29570460319519, "midpoint_hex": "-0x1.d2ecd30000000p+2", "strict_interior": True}
DEVELOPMENT_SELECTED_COUNTS = {"en": {"admitted_negative": 9, "negative": 116, "positive": 12, "retained_positive": 12}, "overall": {"admitted_negative": 39, "negative": 348, "positive": 36, "retained_positive": 36}, "sk": {"admitted_negative": 15, "negative": 116, "positive": 12, "retained_positive": 12}, "uk": {"admitted_negative": 15, "negative": 116, "positive": 12, "retained_positive": 12}}
DEVELOPMENT_NEGATIVE_SUBGROUPS = {"original-negative": 22, "wrong-edition": 17}


def pair_graph_contract():
    """Exact causal ABI bound from the first authenticated native P8 collection."""
    return {"inputs": [{"name": "input_ids", "shape": ["batch_size", "sequence_length"], "type": "tensor(int64)"}, {"name": "attention_mask", "shape": ["batch_size", "past_sequence_length + sequence_length"], "type": "tensor(int64)"}, {"name": "position_ids", "shape": ["batch_size", "sequence_length"], "type": "tensor(int64)"}, {"name": "past_key_values.0.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.0.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.1.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.1.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.2.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.2.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.3.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.3.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.4.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.4.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.5.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.5.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.6.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.6.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.7.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.7.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.8.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.8.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.9.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.9.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.10.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.10.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.11.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.11.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.12.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.12.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.13.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.13.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.14.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.14.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.15.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.15.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.16.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.16.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.17.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.17.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.18.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.18.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.19.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.19.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.20.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.20.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.21.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.21.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.22.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.22.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.23.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.23.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.24.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.24.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.25.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.25.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.26.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.26.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.27.key", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}, {"name": "past_key_values.27.value", "shape": ["batch_size", 8, "past_sequence_length", 128], "type": "tensor(float)"}], "outputs": [{"name": "__res11_p8_no_yes__logits", "shape": [1, 2], "type": "tensor(float)"}], "providers": ["CPUExecutionProvider"]}


def joint_runtime_protocol():
    value = joint.descriptor()
    for name in ('development_only', 'production_activation', 'quality_acceptance'):
        del value[name]
    value.update(schema='carr-semantic-joint-runtime/1',
        admission='one complete query/window yes-minus-no score at or above the frozen inclusive cutoff',
        anchors='same first4 whole-query-eligible windows, preserving original order',
        atomic_and_context_coverage_used=False,
        development_protocol_sha256=DEVELOPMENT_PROTOCOL_SHA256)
    return value


@dataclass(frozen=True)
class P8SemanticAdmissionProfile(SemanticAdmissionProfile):
    minimum_pair_score: float = PAIR_SCORE_CUTOFF
    parent_profile_identity: str = ''

    def as_dict(self):
        value = super().as_dict()
        del value['minimum_concept_coverage']
        value.update(schema='carr-semantic-admission-profile/4',
            admission_generation='p8-causal-qwen3-no-yes',
            minimum_pair_score=self.minimum_pair_score,
            minimum_pair_score_hex=PAIR_SCORE_CUTOFF_HEX,
            whole_query_model_identity=model_identity(APPROVED_MANIFEST),
            pair_model_identity=registry.manifest_identity(),
            joint_pair_protocol=joint_runtime_protocol(),
            features_sha256=DEVELOPMENT_FEATURES_SHA256,
            parent_profile_identity=self.parent_profile_identity)
        return value


def _profile(parent):
    return P8SemanticAdmissionProfile(parent.scope, parent.minimum_similarity,
        parent.minimum_query_similarity, None, DEVELOPMENT_SELECTION_SHA256,
        DEVELOPMENT_PROTOCOL_SHA256, parent_profile_identity=parent.identity)


P8_CATALOG_ADMISSION_PROFILE = _profile(P5_CATALOG_ADMISSION_PROFILE)
P8_SELECTED_EDITION_ADMISSION_PROFILE = _profile(P5_SELECTED_EDITION_ADMISSION_PROFILE)


def admission_policy_catalog():
    return {profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
            for profile in (P8_CATALOG_ADMISSION_PROFILE, P8_SELECTED_EDITION_ADMISSION_PROFILE)}


class P8OfflineSemanticRanker(OfflineSemanticRanker):
    """Two authenticated local resources; no floor knobs, downloads or activation."""

    def __init__(self, directory, *, pair_model_dir):
        super().__init__(directory)
        self.minimum_concept_coverage = None
        self.pair_scorer = joint.P8PairScorer(pair_model_dir)

    def admission_profile(self, *, selected_edition_id=None):
        if selected_edition_id is not None:
            from .search.thematic import _validate_selected_edition
            _validate_selected_edition(selected_edition_id)
        if (type(self.minimum_similarity) not in (int, float)
                or type(self.minimum_query_similarity) not in (int, float)
                or (self.minimum_similarity, self.minimum_query_similarity, self.minimum_concept_coverage)
                    != (.25, .435, None)
                or self.__dict__.get('minimum_prominence') is not None
                or self.__dict__.get('diagnostic_numeric_cutoff') is not None):
            raise ValueError('P8 requires its exact frozen whole-query and joint admission configuration.')
        return (P8_CATALOG_ADMISSION_PROFILE if selected_edition_id is None
                else P8_SELECTED_EDITION_ADMISSION_PROFILE)

    def _requires_admission(self, profile):
        if profile not in (P8_CATALOG_ADMISSION_PROFILE, P8_SELECTED_EDITION_ADMISSION_PROFILE):
            raise ValueError('P8 requires its exact frozen joint admission profile.')
        return True

    def _admit_coverage(self, profile, query, scored, by_key, phrase_vectors, *, check):
        self._requires_admission(profile)
        return joint.admit_same_anchor(query, scored, by_key, self.pair_scorer,
            PAIR_SCORE_CUTOFF, selected_edition=profile.scope == 'selected_edition', check=check)

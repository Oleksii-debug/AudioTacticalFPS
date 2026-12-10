"""Explicit ordinary P7 candidate frozen from the first old384 joint scores.

The application default remains historical P3. This candidate preserves the
ordinary rank/search/source paths and replaces only same-window admission.
"""
from dataclasses import dataclass

from .semantic import OfflineSemanticRanker, SemanticAdmissionProfile, APPROVED_MANIFEST
from .semantic_cache import model_identity
from .semantic_p5_runtime import (P5_CATALOG_ADMISSION_PROFILE, P5_SELECTED_EDITION_ADMISSION_PROFILE)
from . import semantic_p7 as joint
from . import semantic_p7_registry as registry

PAIR_SCORE_CUTOFF_HEX = '-0x1.8dc1cc0000000p+1'
PAIR_SCORE_CUTOFF = float.fromhex(PAIR_SCORE_CUTOFF_HEX)
DEVELOPMENT_SOURCE = '94dc025c65dd21a171da662b5e81ba1e6c1c5335'
DEVELOPMENT_FEATURES_SHA256 = '1f2bb095a2f22df3fa7fd19a5e0b32e9dae9b90467092fb5f1128e70149d7c6b'
DEVELOPMENT_SELECTION_SHA256 = 'cd2ce791741e0ff4b188b0ef8dea6482adeb87543fab874ad9b5e739431f92de'
DEVELOPMENT_PROTOCOL_SHA256 = '73202d888946637d43ddae6685522057110b5ebdbdb64d9d1708282f1071945c'
DEVELOPMENT_CUTOFF_WITNESS_ORDINALS = [155]
DEVELOPMENT_SELECTED_COUNTS = {"en":{"admitted_negative":19,"negative":116,"positive":12,"retained_positive":12},"overall":{"admitted_negative":52,"negative":348,"positive":36,"retained_positive":36},"sk":{"admitted_negative":14,"negative":116,"positive":12,"retained_positive":12},"uk":{"admitted_negative":19,"negative":116,"positive":12,"retained_positive":12}}
DEVELOPMENT_NEGATIVE_SUBGROUPS = {"original-negative":29,"wrong-edition":23}


def pair_graph_contract():
    """Exact ABI read from the first hash-pinned publisher graph execution."""
    return {"inputs": [{"name": "input_ids", "shape": ["batch_size", "sequence_length"], "type": "tensor(int64)"}, {"name": "attention_mask", "shape": ["batch_size", "sequence_length"], "type": "tensor(int64)"}, {"name": "token_type_ids", "shape": ["batch_size", "sequence_length"], "type": "tensor(int64)"}], "outputs": [{"name": "logits", "shape": ["batch_size", 1], "type": "tensor(float)"}], "providers": ["CPUExecutionProvider"]}


def joint_runtime_protocol():
    value = joint.descriptor()
    for name in ('development_only', 'production_activation', 'quality_acceptance'):
        del value[name]
    value.update(schema='carr-semantic-joint-runtime/1',
        admission='one complete query/window logit at or above the frozen inclusive cutoff',
        anchors='same first4 whole-query-eligible windows, preserving original order',
        atomic_and_context_coverage_used=False,
        development_protocol_sha256=DEVELOPMENT_PROTOCOL_SHA256)
    return value


@dataclass(frozen=True)
class P7SemanticAdmissionProfile(SemanticAdmissionProfile):
    minimum_pair_score: float = PAIR_SCORE_CUTOFF
    parent_profile_identity: str = ''

    def as_dict(self):
        value = super().as_dict()
        del value['minimum_concept_coverage']
        value.update(schema='carr-semantic-admission-profile/4',
            admission_generation='p7-joint-gte-multilingual',
            minimum_pair_score=self.minimum_pair_score,
            minimum_pair_score_hex=PAIR_SCORE_CUTOFF_HEX,
            whole_query_model_identity=model_identity(APPROVED_MANIFEST),
            pair_model_identity=registry.manifest_identity(),
            joint_pair_protocol=joint_runtime_protocol(),
            features_sha256=DEVELOPMENT_FEATURES_SHA256,
            parent_profile_identity=self.parent_profile_identity)
        return value


def _profile(parent):
    return P7SemanticAdmissionProfile(parent.scope, parent.minimum_similarity,
        parent.minimum_query_similarity, None, DEVELOPMENT_SELECTION_SHA256,
        DEVELOPMENT_PROTOCOL_SHA256, parent_profile_identity=parent.identity)


P7_CATALOG_ADMISSION_PROFILE = _profile(P5_CATALOG_ADMISSION_PROFILE)
P7_SELECTED_EDITION_ADMISSION_PROFILE = _profile(P5_SELECTED_EDITION_ADMISSION_PROFILE)


def admission_policy_catalog():
    return {profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
            for profile in (P7_CATALOG_ADMISSION_PROFILE, P7_SELECTED_EDITION_ADMISSION_PROFILE)}


class P7OfflineSemanticRanker(OfflineSemanticRanker):
    """Two authenticated local resources; no floor knobs, downloads or activation."""

    def __init__(self, directory, *, pair_model_dir):
        super().__init__(directory)
        self.minimum_concept_coverage = None
        self.pair_scorer = joint.P7PairScorer(pair_model_dir)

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
            raise ValueError('P7 requires its exact frozen whole-query and joint admission configuration.')
        return (P7_CATALOG_ADMISSION_PROFILE if selected_edition_id is None
                else P7_SELECTED_EDITION_ADMISSION_PROFILE)

    def _requires_admission(self, profile):
        if profile not in (P7_CATALOG_ADMISSION_PROFILE, P7_SELECTED_EDITION_ADMISSION_PROFILE):
            raise ValueError('P7 requires its exact frozen joint admission profile.')
        return True

    def _admit_coverage(self, profile, query, scored, by_key, phrase_vectors, *, check):
        self._requires_admission(profile)
        return joint.admit_same_anchor(query, scored, by_key, self.pair_scorer,
            PAIR_SCORE_CUTOFF, selected_edition=profile.scope == 'selected_edition', check=check)

"""Explicit ordinary P5 candidate frozen from the first old384 joint scores.

The application default remains historical P3. This candidate preserves the
ordinary rank/search/source paths and replaces only same-window admission.
"""
from dataclasses import dataclass

from .semantic import OfflineSemanticRanker, SemanticAdmissionProfile, APPROVED_MANIFEST
from .semantic_cache import model_identity
from .semantic_p4 import (P4_CATALOG_ADMISSION_PROFILE, P4_SELECTED_EDITION_ADMISSION_PROFILE)
from . import semantic_p5 as joint
from . import semantic_p5_registry as registry

PAIR_SCORE_CUTOFF_HEX = '-0x1.7735e60000000p+2'
PAIR_SCORE_CUTOFF = float.fromhex(PAIR_SCORE_CUTOFF_HEX)
DEVELOPMENT_SOURCE = '13ebb5f303ad571d7b6e1c285562437160563bf1'
DEVELOPMENT_FEATURES_SHA256 = '1bccebdca32d41e923de8ad0aa059bb16273085d190619f15e10a621447f96c5'
DEVELOPMENT_SELECTION_SHA256 = '0bf7d019e2f429a5fcfb6d2648113adb317dbb62d3cdcfdf1a42ffb1895a21ae'
DEVELOPMENT_PROTOCOL_SHA256 = '577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b'


def pair_graph_contract():
    """Exact ABI read from the first hash-pinned publisher graph execution."""
    return {'inputs': [
        {'name': 'input_ids', 'shape': ['batch_size', 'sequence_length'], 'type': 'tensor(int64)'},
        {'name': 'attention_mask', 'shape': ['batch_size', 'sequence_length'], 'type': 'tensor(int64)'}],
        'outputs': [{'name': 'logits', 'shape': ['batch_size', 1], 'type': 'tensor(float)'}],
        'providers': ['CPUExecutionProvider']}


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
class P5SemanticAdmissionProfile(SemanticAdmissionProfile):
    minimum_pair_score: float = PAIR_SCORE_CUTOFF
    parent_profile_identity: str = ''

    def as_dict(self):
        value = super().as_dict()
        value.update(schema='carr-semantic-admission-profile/3',
            admission_generation='p5-joint-mmarco-minilm',
            minimum_pair_score=self.minimum_pair_score,
            minimum_pair_score_hex=PAIR_SCORE_CUTOFF_HEX,
            whole_query_model_identity=model_identity(APPROVED_MANIFEST),
            pair_model_identity=registry.manifest_identity(),
            joint_pair_protocol=joint_runtime_protocol(),
            features_sha256=DEVELOPMENT_FEATURES_SHA256,
            parent_profile_identity=self.parent_profile_identity)
        return value


def _profile(parent):
    return P5SemanticAdmissionProfile(parent.scope, parent.minimum_similarity,
        parent.minimum_query_similarity, None, DEVELOPMENT_SELECTION_SHA256,
        DEVELOPMENT_PROTOCOL_SHA256, parent_profile_identity=parent.identity)


P5_CATALOG_ADMISSION_PROFILE = _profile(P4_CATALOG_ADMISSION_PROFILE)
P5_SELECTED_EDITION_ADMISSION_PROFILE = _profile(P4_SELECTED_EDITION_ADMISSION_PROFILE)


def admission_policy_catalog():
    return {profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
            for profile in (P5_CATALOG_ADMISSION_PROFILE, P5_SELECTED_EDITION_ADMISSION_PROFILE)}


class P5OfflineSemanticRanker(OfflineSemanticRanker):
    """Two authenticated local resources; no floor knobs, downloads or activation."""

    def __init__(self, directory, *, pair_model_dir):
        super().__init__(directory)
        self.minimum_concept_coverage = None
        self.pair_scorer = joint.P5PairScorer(pair_model_dir)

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
            raise ValueError('P5 requires its exact frozen whole-query and joint admission configuration.')
        return (P5_CATALOG_ADMISSION_PROFILE if selected_edition_id is None
                else P5_SELECTED_EDITION_ADMISSION_PROFILE)

    def _requires_admission(self, profile):
        if profile not in (P5_CATALOG_ADMISSION_PROFILE, P5_SELECTED_EDITION_ADMISSION_PROFILE):
            raise ValueError('P5 requires its exact frozen joint admission profile.')
        return True

    def _admit_coverage(self, profile, query, scored, by_key, phrase_vectors, *, check):
        self._requires_admission(profile)
        return joint.admit_same_anchor(query, scored, by_key, self.pair_scorer,
            PAIR_SCORE_CUTOFF, selected_edition=profile.scope == 'selected_edition', check=check)

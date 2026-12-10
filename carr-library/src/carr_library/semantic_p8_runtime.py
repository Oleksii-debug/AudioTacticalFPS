"""Explicit development P8 adapter frozen from the first 384 pair scores.

This adapter prepares ordinary search replay; it is not production activation or
quality acceptance. Original/derived graph parity, actual ordinary replay and
fresh independent quality remain separate gates. The historical default stays
unchanged, as do whole-query ranking and exact-source authority.
"""
from dataclasses import dataclass

from .semantic import APPROVED_MANIFEST, OfflineSemanticRanker, SemanticAdmissionProfile
from .semantic_cache import model_identity
from .semantic_p5_runtime import (
    P5_CATALOG_ADMISSION_PROFILE, P5_SELECTED_EDITION_ADMISSION_PROFILE,
)
from . import semantic_p8 as joint
from . import semantic_p8_registry as registry

PAIR_SCORE_CUTOFF_HEX = '-0x1.d2ecd30000000p+2'
PAIR_SCORE_CUTOFF = float.fromhex(PAIR_SCORE_CUTOFF_HEX)
DEVELOPMENT_SOURCE = 'f4e0052574ac093ae83183fc533265a815c8dcd2'
DEVELOPMENT_FEATURES_SHA256 = 'dd3065b0db669f2c8d8080bb870cd188c9229f0c32e7b2be97fbca06ec758b0b'
DEVELOPMENT_SELECTION_SHA256 = '937ea56b85cdf4923287693a80fe390ac94ffb7da2392ebebddce1668d04af57'
DEVELOPMENT_PROTOCOL_SHA256 = '1380744b23421c0574b5847643674128dd041145aaf5cf14397ed0a3db4b7330'
DEVELOPMENT_CUTOFF_WITNESS_ORDINALS = (70,)


def pair_graph_contract():
    """The sealed 59-input causal graph ABI, including independent empty caches."""
    return registry.graph_contract()


def joint_runtime_protocol():
    # Keep the scorer's development/activation/quality status explicit. A source
    # adapter and inert contract tests do not qualify native model behavior.
    value = joint.descriptor()
    value.update(
        schema='carr-semantic-joint-runtime/1',
        admission='one complete query/window binary64 yes-minus-no score at or above the frozen inclusive cutoff',
        anchors='same first4 whole-query-eligible windows, preserving original order',
        atomic_and_context_coverage_used=False,
        development_protocol_sha256=DEVELOPMENT_PROTOCOL_SHA256,
    )
    return value


@dataclass(frozen=True)
class P8SemanticAdmissionProfile(SemanticAdmissionProfile):
    minimum_pair_score: float = PAIR_SCORE_CUTOFF
    parent_profile_identity: str = ''

    def as_dict(self):
        value = super().as_dict()
        del value['minimum_concept_coverage']
        value.update(
            schema='carr-semantic-admission-profile/4',
            admission_generation='p8-joint-qwen3-no-yes',
            minimum_pair_score=self.minimum_pair_score,
            minimum_pair_score_hex=PAIR_SCORE_CUTOFF_HEX,
            whole_query_model_identity=model_identity(APPROVED_MANIFEST),
            pair_model_identity=registry.manifest_identity(),
            joint_pair_protocol=joint_runtime_protocol(),
            features_sha256=DEVELOPMENT_FEATURES_SHA256,
            parent_profile_identity=self.parent_profile_identity,
        )
        return value


def _profile(parent):
    return P8SemanticAdmissionProfile(
        parent.scope, parent.minimum_similarity, parent.minimum_query_similarity,
        None, DEVELOPMENT_SELECTION_SHA256, DEVELOPMENT_PROTOCOL_SHA256,
        parent_profile_identity=parent.identity,
    )


P8_CATALOG_ADMISSION_PROFILE = _profile(P5_CATALOG_ADMISSION_PROFILE)
P8_SELECTED_EDITION_ADMISSION_PROFILE = _profile(P5_SELECTED_EDITION_ADMISSION_PROFILE)


def admission_policy_catalog():
    return {
        profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
        for profile in (P8_CATALOG_ADMISSION_PROFILE, P8_SELECTED_EDITION_ADMISSION_PROFILE)
    }


class P8OfflineSemanticRanker(OfflineSemanticRanker):
    """Explicit local candidate; no resource download, threshold knobs or default."""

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
                or (self.minimum_similarity, self.minimum_query_similarity,
                    self.minimum_concept_coverage) != (.25, .435, None)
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
        return joint.admit_same_anchor(
            query, scored, by_key, self.pair_scorer, PAIR_SCORE_CUTOFF,
            selected_edition=profile.scope == 'selected_edition', check=check,
        )

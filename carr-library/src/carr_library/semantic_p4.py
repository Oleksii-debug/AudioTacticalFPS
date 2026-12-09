"""Explicit P4 retrieval candidate, independently frozen at atomic coverage .335.

This class uses the ordinary OfflineSemanticRanker and LibraryApp paths.
Constructing it is an explicit candidate choice; the historical P3 constructor
and profiles remain available. Quality acceptance and default activation are
separate release decisions and are not encoded as a misleading profile flag.
"""
from dataclasses import dataclass

from .semantic import (
    OfflineSemanticRanker, SemanticAdmissionProfile,
    CATALOG_ADMISSION_PROFILE as P3_CATALOG_ADMISSION_PROFILE,
    SELECTED_EDITION_ADMISSION_PROFILE as P3_SELECTED_EDITION_ADMISSION_PROFILE,
)
from .search import semantic_atomic_coverage as atomic
from .search.semantic_coverage import MAX_CANDIDATE_WINDOWS, covers, phrases

ATOMIC_FLOOR = .335
DEVELOPMENT_FEATURES_SHA256 = '3f415d80e5ef7f9a9471e3f3e34b93e01906930544d0e6419c9dfc7a5da367bb'
DEVELOPMENT_SELECTION_SHA256 = 'd163b4fc8aa04e00375fdb487d12e6ade78240c89d056a2bcb2d6245d2c8cdce'
DEVELOPMENT_PROTOCOL_SHA256 = 'b7aa4d47aeb1df63066e657f1982026b814d7322bf87de49bdd5be0c2173cca5'


def atomic_runtime_protocol():
    """Describe the active algorithm, independently of release activation."""
    value = atomic.descriptor()
    del value['production_activation']
    value.update(schema='carr-semantic-atomic-runtime/1',
                 admission='atomic-AND-context-in-the-same-anchor',
                 atomic_before_context=True,
                 max_candidate_windows=MAX_CANDIDATE_WINDOWS,
                 development_protocol_sha256=DEVELOPMENT_PROTOCOL_SHA256)
    return value


@dataclass(frozen=True)
class P4SemanticAdmissionProfile(SemanticAdmissionProfile):
    minimum_atomic_coverage: float = ATOMIC_FLOOR
    features_sha256: str = DEVELOPMENT_FEATURES_SHA256
    parent_profile_identity: str = ''

    def as_dict(self):
        value = super().as_dict()
        value.update(schema='carr-semantic-admission-profile/2',
                     admission_generation='p4-content-atoms-335',
                     minimum_atomic_coverage=self.minimum_atomic_coverage,
                     atomic_coverage_protocol=atomic_runtime_protocol(),
                     features_sha256=self.features_sha256,
                     parent_profile_identity=self.parent_profile_identity)
        return value


def _profile(parent):
    return P4SemanticAdmissionProfile(
        parent.scope, parent.minimum_similarity, parent.minimum_query_similarity,
        parent.minimum_concept_coverage, DEVELOPMENT_SELECTION_SHA256,
        DEVELOPMENT_PROTOCOL_SHA256, parent_profile_identity=parent.identity)


P4_CATALOG_ADMISSION_PROFILE = _profile(P3_CATALOG_ADMISSION_PROFILE)
P4_SELECTED_EDITION_ADMISSION_PROFILE = _profile(P3_SELECTED_EDITION_ADMISSION_PROFILE)


def admission_policy_catalog():
    """Pure complete profile description; it loads no model or evidence file."""
    return {profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
            for profile in (P4_CATALOG_ADMISSION_PROFILE, P4_SELECTED_EDITION_ADMISSION_PROFILE)}


class P4OfflineSemanticRanker(OfflineSemanticRanker):
    """Fixed candidate admission over the same model, scope, ranking and cache."""

    def __init__(self, directory, manifest=None):
        # No floor/diagnostic knobs are offered for this frozen candidate.
        super().__init__(directory, manifest)

    def admission_profile(self, *, selected_edition_id=None):
        if selected_edition_id is not None:
            from .search.thematic import _validate_selected_edition
            _validate_selected_edition(selected_edition_id)
        configured = (self.minimum_similarity, self.minimum_query_similarity,
                      self.minimum_concept_coverage)
        if (any(type(value) not in (int, float) for value in configured)
                or configured != (.25, .435, .30)
                or self.__dict__.get('minimum_prominence') is not None
                or self.__dict__.get('diagnostic_numeric_cutoff') is not None):
            raise ValueError('P4 requires its exact frozen admission configuration.')
        return (P4_CATALOG_ADMISSION_PROFILE if selected_edition_id is None
                else P4_SELECTED_EDITION_ADMISSION_PROFILE)

    def _admit_coverage(self, profile, query, scored, by_key, phrase_vectors, *, check):
        if profile not in (P4_CATALOG_ADMISSION_PROFILE, P4_SELECTED_EDITION_ADMISSION_PROFILE):
            raise ValueError('P4 coverage requires its exact frozen profile.')
        query_atoms = atomic.query_terms(query, check=check)
        if not query_atoms:
            return False
        atomic_vectors = phrase_vectors(query_atoms)
        # Query context is embedded only after an anchor passes atomic coverage.
        # Each group is separately validated and persisted by the ordinary rank
        # helper. We do not combine pools across windows or exceed its512 bound.
        query_context = None
        anchor_floor = profile.minimum_query_similarity
        anchors = [(key, score) for key, score in sorted(scored, key=lambda pair: (-pair[1], pair[0]))
                   if score >= anchor_floor][:MAX_CANDIDATE_WINDOWS]
        for key, _ in anchors:
            check()
            source_atoms = atomic.source_supports(by_key[key], check=check)
            if not source_atoms:
                continue
            coverage = atomic.minimum_coverage(
                atomic_vectors, phrase_vectors(source_atoms, key), check=check)
            check()
            if coverage is None or coverage < profile.minimum_atomic_coverage:
                continue
            if query_context is None:
                query_parts = phrases(query, check=check)
                if not query_parts:
                    return False
                query_context = phrase_vectors(query_parts)
            source_parts = phrases(by_key[key], source=True, check=check)
            if source_parts and covers(query_context, phrase_vectors(source_parts, key),
                                       profile.minimum_concept_coverage, check=check):
                check()
                return True
        check()
        return False

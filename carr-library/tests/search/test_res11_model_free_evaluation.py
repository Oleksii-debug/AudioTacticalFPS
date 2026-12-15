"""Evaluation routing; real thematic component, controlled app adapter, no model."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest
import carr_library
from carr_library.search.thematic import Passage, search
# Load the test-only helper by its exact sibling path in both pytest import modes.
# Installed qualification uses --import-mode=importlib and must not extend sys.path.
SOURCE_FIXTURE = Path(__file__).resolve().with_name('_res11_source_fixture.py')
FIXTURE_SPEC = importlib.util.spec_from_file_location('_res11_source_fixture', SOURCE_FIXTURE)
assert FIXTURE_SPEC is not None and FIXTURE_SPEC.loader is not None
FIXTURE = importlib.util.module_from_spec(FIXTURE_SPEC)
FIXTURE_SPEC.loader.exec_module(FIXTURE)
bound_source = FIXTURE.bound_source

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/evaluate_retrieval.py'
SPEC = importlib.util.spec_from_file_location('evaluate_retrieval', SCRIPT)
evaluation = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluation)


def gold(query='water'):
    return json.dumps({'schema': 'carr-retrieval-gold/1',
        'documents': [{'id': 'a', 'text': 'clean water'}, {'id': 'b', 'text': 'blue sky'}],
        'queries': [{'language': 'en', 'text': query, 'relevant': ['a']},
                    {'language': 'uk', 'text': 'море', 'relevant': []}]}).encode()


@pytest.fixture
def app_adapter(monkeypatch, tmp_path):
    module = ModuleType('carr_library.application')
    source = tmp_path / 'adapter.py'
    source.write_text('# Controlled routing test adapter.\n', encoding='utf-8')
    module.__file__ = str(source)
    calls = []

    class LibraryApp:
        def __init__(self, path, *, semantic_ranker):
            assert semantic_ranker is None
            self.docs = {}
            self.titles = {}
            self.editions = {}
        def create_workspace(self, title):
            return 'selected'
        def add_text(self, workspace, title, text, *, work_id, edition_id, edition=None):
            assert workspace == 'selected'
            assert work_id == sha256(('res11-gold-work\0' + title).encode('utf-8')).hexdigest()[:32]
            assert edition_id == sha256(('res11-gold-edition\0' + title).encode('utf-8')).hexdigest()[:32]
            assert edition_id not in self.docs
            self.docs[edition_id] = text
            self.titles[edition_id] = title
            self.editions[edition_id] = edition
            return {'edition': edition_id, 'id': 'r1', 'asset': sha256(text.encode('utf-8')).hexdigest()}
        def search(self, workspace, query, *, mode, limit, on_status, ranking):
            assert mode == 'thematic'
            calls.append(query)
            if getattr(module, 'fallback', False):
                on_status('unexpected fallback')
            passages = [Passage(workspace, key, key, 'r1', key, 1, 0, len(text),
                                text, sha256(text.encode()).hexdigest())
                        for key, text in self.docs.items()]
            results = []
            self.contexts = {}
            for h in search(workspace, passages, query, limit, ranking=ranking):
                edition = h['edition_id']
                hit, page = bound_source(workspace, edition, 'r1', self.titles[edition],
                                         self.docs[edition], h['start'], h['end'])
                hit.ref = f"{edition}:{h['start']}:{h['end']}"
                assert hit.quote == h['raw_quote']
                self.contexts[hit.ref] = page
                results.append(hit)
            return results

        def context(self, workspace, ref, revision):
            assert revision == 'r1'
            return SimpleNamespace(pages=(self.contexts[ref],))

        def copy(self, workspace, ref, revision, field):
            assert revision == 'r1' and field == 'quote'
            return self.contexts[ref].anchor.quote

    module.LibraryApp = LibraryApp
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(carr_library, 'application', module, raising=False)
    # The explicit model-free mode must not import optional semantic components.
    for name in ('semantic', 'semantic_cache'):
        monkeypatch.setitem(sys.modules, 'carr_library.' + name, None)
        monkeypatch.delattr(carr_library, name, raising=False)
    return module, calls


def test_model_free_executes_only_thematic(app_adapter):
    module, calls = app_adapter
    result = evaluation.evaluate(gold(), None, 5, thematic_only=True)
    assert calls == ['water', 'море']
    assert result['executed_modes'] == ['thematic']
    assert result['semantic_status'] == 'NOT_RUN'
    assert set(result['modes']) == {'thematic'}
    assert result['model'] is result['model_identity'] is result['model_load_ms'] is None
    assert result['versions'] == {}
    assert result['runtime_profile']['requested_provider'] is None
    assert result['runtime_profile']['minimum_similarity'] is None
    assert result['runtime_profile']['diagnostic_threshold_override'] is False
    assert result['source_checks'] == 'NOT_RUN'
    assert result['executed_source_checks'] == 'PASS'
    assert result['source_evidence']['semantic']['status'] == 'NOT_RUN'
    assert result['source_evidence']['thematic']['verified_hits'] == 1
    assert result['modes']['thematic']['overall']['recall'] == 1
    assert result['modes']['thematic']['overall']['negative_false_positive_rate'] == 0
    assert result['qualification'] == 'NOT_DECIDED'


def test_model_free_no_hits_not_source_pass(app_adapter):
    result = evaluation.evaluate(gold('unmatched'), None, 5, thematic_only=True)
    assert result['source_checks'] == 'NOT_RUN'
    assert result['executed_source_checks'] == 'NOT_EXERCISED'
    assert result['source_evidence']['thematic']['verified_hits'] == 0
    assert result['modes']['thematic']['overall']['recall'] == 0


def test_model_free_status_rejects_fallback(app_adapter):
    app_adapter[0].fallback = True
    with pytest.raises(RuntimeError, match='mode did not complete'):
        evaluation.evaluate(gold(), None, 5, thematic_only=True)


@pytest.mark.parametrize('model,mode', [(None, False), ('unused', True), (None, 1), ('unused', None)])
def test_evaluation_mode_admission_before_import(model, mode):
    with pytest.raises(ValueError, match='exactly one evaluation mode'):
        evaluation.evaluate(b'', model, 5, thematic_only=mode)


@pytest.mark.parametrize('query', ['!!!', '…', '---'])
def test_model_free_invalid_concepts_do_not_construct_app(app_adapter, query):
    def forbidden(*args, **kwargs):
        pytest.fail('Application must not load before query validation')
    app_adapter[0].LibraryApp = forbidden
    with pytest.raises(ValueError, match='production search concept'):
        evaluation.evaluate(gold(query), None, 5, thematic_only=True)


def test_cli_explicit_model_free(app_adapter, monkeypatch, tmp_path, capsys):
    fixture = tmp_path / 'gold.json'
    fixture.write_bytes(gold())
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--fixture', str(fixture), '--thematic-only'])
    evaluation.main()
    result = json.loads(capsys.readouterr().out)
    assert result['semantic_status'] == 'NOT_RUN'
    assert result['executed_modes'] == ['thematic']


@pytest.mark.parametrize('args', [[], ['--thematic-only', '--model-dir', 'unused']])
def test_cli_rejects_missing_or_ambiguous_mode(monkeypatch, args):
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--fixture', 'unused', *args])
    with pytest.raises(SystemExit) as exc:
        evaluation.main()
    assert exc.value.code == 2


@pytest.mark.parametrize('threshold', [None, .4])
def test_original_two_mode_route_still_requires_real_rank_call_and_bundle_recheck(app_adapter, monkeypatch, tmp_path, threshold):
    """Protocol test only: the controlled ranker is not MiniLM inference."""
    from carr_library import search as search_package
    application, calls = app_adapter
    model = ModuleType('carr_library.semantic')
    cache = ModuleType('carr_library.semantic_cache')
    windows = ModuleType('carr_library.search.semantic_windows')
    for module, parent, short in ((model, carr_library, 'semantic'),
                                 (cache, carr_library, 'semantic_cache'),
                                 (windows, search_package, 'semantic_windows')):
        path = tmp_path / (short + '.py')
        path.write_text('# Controlled protocol fixture.\n', encoding='utf-8')
        module.__file__ = str(path)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        monkeypatch.setattr(parent, short, module, raising=False)
    observed = []

    class Ranker:
        def __init__(self, path, *, minimum_similarity=.25):
            observed.append(('load', path, minimum_similarity))
            self.minimum_similarity = minimum_similarity
            self.cache_statistics = {'test': 1}
        def rank(self, query, candidates):
            observed.append(('rank', query))
            return []

    model.OfflineSemanticRanker = Ranker
    model.APPROVED_MANIFEST = {'test_only': True}
    model.verify_model_bundle = lambda path: observed.append(('verify', path))
    cache.model_identity = lambda manifest: 'controlled-identity'
    monkeypatch.setattr(evaluation.importlib.metadata, 'version', lambda package: 'controlled')
    base_app = application.LibraryApp

    class TwoModeApp(base_app):
        def __init__(self, path, *, semantic_ranker):
            assert isinstance(semantic_ranker, Ranker)
            super().__init__(path, semantic_ranker=None)
            self.ranker = semantic_ranker
        def search(self, workspace, query, *, mode, limit, on_status, ranking):
            if mode == 'semantic':
                self.ranker.rank(query, tuple(self.docs.items()))
            return super().search(workspace, query, mode='thematic', limit=limit,
                                  on_status=on_status, ranking=ranking)

    application.LibraryApp = TwoModeApp
    result = evaluation.evaluate(gold(), 'controlled-model', 5, minimum_similarity=threshold)
    expected = .25 if threshold is None else threshold
    assert result['runtime_profile']['minimum_similarity'] == expected
    assert result['runtime_profile']['diagnostic_threshold_override'] is (threshold is not None)
    assert observed == [('load', 'controlled-model', expected), ('rank', 'water'), ('rank', 'море'),
                        ('verify', 'controlled-model')]
    assert result['executed_modes'] == ['thematic', 'semantic']
    assert result['semantic_status'] == 'EXECUTED'
    assert result['source_checks'] == result['executed_source_checks'] == 'PASS'
    assert result['model_identity'] == 'controlled-identity'
    assert result['modes']['semantic']['cases'][0]['cache'] == {'test': 1}
    assert calls == ['water', 'water', 'море', 'море']


@pytest.mark.parametrize('threshold', [True, False, '0.4', -0.01, 1.01, float('nan'), float('inf')],
                         ids=['true', 'false', 'string', 'negative', 'above-one', 'nan', 'inf'])
def test_invalid_diagnostic_threshold_rejected_before_model(threshold):
    with pytest.raises(ValueError, match='Diagnostic minimum similarity'):
        evaluation.evaluate(b'', 'unused', 5, minimum_similarity=threshold)


def test_model_free_rejects_diagnostic_threshold():
    with pytest.raises(ValueError, match='Diagnostic minimum similarity'):
        evaluation.evaluate(b'', None, 5, thematic_only=True, minimum_similarity=.4)


@pytest.mark.parametrize('args', [['--thematic-only', '--minimum-similarity', '.4'],
                                  ['--model-dir', 'unused', '--minimum-similarity', 'nan'],
                                  ['--model-dir', 'unused', '--minimum-similarity', '1.1']])
def test_cli_rejects_invalid_diagnostic_threshold(monkeypatch, args):
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--fixture', 'unused', *args])
    with pytest.raises(SystemExit) as exc:
        evaluation.main()
    assert exc.value.code == 2


@pytest.mark.parametrize('field,value', [('id', None), ('id', ''), ('asset', '0' * 64), ('edition', 'wrong-edition')])
def test_gold_import_identity_must_be_sealed(app_adapter, monkeypatch, field, value):
    module, _ = app_adapter
    original = module.LibraryApp.add_text
    def modified(self, *args, **kwargs):
        record = original(self, *args, **kwargs)
        record[field] = value
        return record
    monkeypatch.setattr(module.LibraryApp, 'add_text', modified)
    with pytest.raises(RuntimeError, match='Gold import did not preserve'):
        evaluation.evaluate(gold(), None, 5, thematic_only=True)


def test_returned_revision_must_be_original_import(app_adapter, monkeypatch):
    module, _ = app_adapter
    original = module.LibraryApp.search
    def modified(self, *args, **kwargs):
        hits = original(self, *args, **kwargs)
        for hit in hits:
            hit.revision = 'different-revision'
        return hits
    monkeypatch.setattr(module.LibraryApp, 'search', modified)
    def forbidden(*args, **kwargs):
        pytest.fail('Wrong revision must be rejected before context resolution')
    monkeypatch.setattr(module.LibraryApp, 'context', forbidden)
    with pytest.raises(RuntimeError, match='wrong imported revision'):
        evaluation.evaluate(gold(), None, 5, thematic_only=True)


def test_model_free_adapter_accepts_and_retains_optional_edition_metadata(app_adapter, tmp_path):
    module, _ = app_adapter
    app = module.LibraryApp(tmp_path, semantic_ranker=None)
    title = "Clean water"
    work_id = sha256(("res11-gold-work\0" + title).encode("utf-8")).hexdigest()[:32]
    edition_id = sha256(("res11-gold-edition\0" + title).encode("utf-8")).hexdigest()[:32]

    app.add_text("selected", title, "clean water", work_id=work_id,
                 edition_id=edition_id, edition="second edition")

    assert app.editions == {edition_id: "second edition"}


@pytest.mark.parametrize('ranking', ['diverse', 'relevance'])
def test_model_free_forwards_ranking_and_ungrouped_edition(app_adapter, monkeypatch, ranking):
    module, _ = app_adapter
    observed_rankings = []
    observed_editions = []
    original_search = search
    original_add = module.LibraryApp.add_text

    def recorded_search(*args, **kwargs):
        observed_rankings.append(kwargs['ranking'])
        return original_search(*args, **kwargs)

    def recorded_add(self, *args, **kwargs):
        observed_editions.append(kwargs['edition'])
        return original_add(self, *args, **kwargs)

    monkeypatch.setitem(globals(), 'search', recorded_search)
    monkeypatch.setattr(module.LibraryApp, 'add_text', recorded_add)
    result = evaluation.evaluate(gold(), None, 5, thematic_only=True, ranking=ranking)
    assert observed_rankings == [ranking, ranking]
    assert observed_editions == [None, None]
    assert result['executed_source_checks'] == 'PASS'
    assert result['modes']['thematic']['overall']['recall'] == 1

"""Read-only dependency comparison; no application, test suite or model run."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/workspace/scratch/1bc30265d702')
REPO = ROOT / 'repository'
OUT = ROOT / 'plan6-compat-review/final-common'
TARGET = '20806286ced6fd29c33dee02f41f9e323917f06d'
SCALE_ACCEPTED = '04d6c086d7e89303dc4a9e94f87081fcce983e20'
MIXED_TESTED = '3bf3b1bc724b482482dc8b26993efc850a6bf0f9'
MIXED_ACCEPTED = '03de044bc54a322474a51effc408603d089c7d8c'
GROUNDING_PENDING = '7ac6ecfae8117b86adb05da9df8b6c996070bf21'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def ident(path):
    raw = path.read_bytes()
    return dict(path=str(path), bytes=len(raw), sha256=sha(raw))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def blob(commit, path):
    return git('rev-parse', commit + ':' + path).decode().strip()


def nodes(raw):
    output = {}
    def walk(body, prefix=''):
        for node in body:
            if isinstance(node, ast.ClassDef):
                walk(node.body, prefix + node.name + '.')
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                output[prefix + node.name] = node
                walk(node.body, prefix + node.name + '.')
    walk(ast.parse(raw).body)
    return output


def ast_digest(node):
    return sha(ast.dump(node, include_attributes=False).encode())


def function_row(path, name, baseline):
    old = nodes(git('show', baseline + ':' + path))[name]
    new = nodes(git('show', TARGET + ':' + path))[name]
    return dict(path=path, function=name, baseline=baseline,
                baseline_ast_sha256=ast_digest(old), target_ast_sha256=ast_digest(new),
                ast_identical=ast_digest(old) == ast_digest(new))


class RemoveReviewedRankingWiring(ast.NodeTransformer):
    """Precisely the reviewed additions; not a claim about ranked modes."""
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        positions = [i for i, arg in enumerate(node.args.kwonlyargs) if arg.arg == 'ranking']
        for index in reversed(positions):
            del node.args.kwonlyargs[index]
            del node.args.kw_defaults[index]
        return node

    def visit_ImportFrom(self, node):
        if node.module in ('search.ranking', 'ranking') and len(node.names) == 1 and node.names[0].name == 'validate_ranking':
            return None
        return node

    def visit_Expr(self, node):
        if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == 'validate_ranking':
            return None
        return self.generic_visit(node)

    def visit_Call(self, node):
        self.generic_visit(node)
        node.keywords = [k for k in node.keywords if k.arg != 'ranking']
        if isinstance(node.func, ast.Name) and node.func.id == '_rank' and node.args and isinstance(node.args[-1], ast.Name) and node.args[-1].id == 'ranking':
            node.args.pop()
        return node

    def visit_If(self, node):
        if ast.unparse(node.test) == "ranking != 'diverse'":
            return None
        if (ast.unparse(node.test) == "mode in ('thematic', 'semantic')"
                and len(node.body) == 1 and isinstance(node.body[0], ast.AugAssign)
                and ast.unparse(node.body[0].target) == 'ordering'
                and 'Work diversity first.' in ast.unparse(node.body[0])):
            return None
        return self.generic_visit(node)


scale_primary = ROOT / 'plan6-compat-review/retained-capacity-current-review.json'
mixed_primary = ROOT / 'plan6-compat-review/plan6-source-compatibility.json'
scale = read(scale_primary)
scale_functions = [function_row(row['path'], row['function'], SCALE_ACCEPTED)
                   for row in scale['compatibility']['unchanged_called_methods']]
assert len(scale_functions) == 31
assert sum(row['ast_identical'] for row in scale_functions) == 29
mixed_names = ['__init__', 'read', 'create_workspace', 'create_collection', 'create_topic',
    'import_file', 'search', 'search_page', 'preview', 'copy', 'save_hit', 'set_evidence_tags',
    'evidence', 'save_query', 'run_query', 'search_notebook', 'get_notebook_hit', 'export_topic', 'backup']
app_path = 'carr-library/src/carr_library/application.py'
mixed_functions = [function_row(app_path, 'LibraryApp.' + name, MIXED_TESTED) for name in mixed_names]
assert sum(row['ast_identical'] for row in mixed_functions) == 17

ranking_rows = []
for path, name in [(app_path, 'LibraryApp.search'), (app_path, 'LibraryApp.search_page'),
                   ('carr-library/src/carr_library/search/pagination.py', 'candidates')]:
    old = nodes(git('show', SCALE_ACCEPTED + ':' + path))[name]
    new = nodes(git('show', TARGET + ':' + path))[name]
    normalized = RemoveReviewedRankingWiring().visit(copy.deepcopy(new))
    assert ast_digest(old) == ast_digest(normalized), (path, name)
    ranking_rows.append(dict(path=path, function=name,
        reviewed_default_literal_path_ast_identical_after_removing_ranking_wiring=True,
        baseline_ast_sha256=ast_digest(old), normalized_target_ast_sha256=ast_digest(normalized),
        changes='New ranking=diverse default, pure validation, forwarding; alternative ranking cursor binding and ranked-only label. Literal body, SQL, source order and existing default cursor fields unchanged.'))

module_paths = [r['path'] for r in scale['compatibility']['declared_and_direct_dependencies']]
module_paths += ['carr-library/src/carr_library/ingest/publication_identity.py',
    'carr-library/src/carr_library/native_file_metadata.py',
    'carr-library/src/carr_library/research/saved_evidence.py',
    'carr-library/src/carr_library/research/span_snapshot.py',
    'carr-library/src/carr_library/research/export_file.py',
    'carr-library/src/carr_library/research/anchored_export.py',
    'carr-library/src/carr_library/research/saved_topic_query.py',
    'carr-library/src/carr_library/research/topic_tree.py',
    'carr-library/src/carr_library/catalog/insights.py',
    'carr-library/src/carr_library/extract/docx_ordered.py',
    'carr-library/src/carr_library/extract/epub_ordered.py',
    'carr-library/src/carr_library/ingest/file_pdf.py',
    'carr-library/src/carr_library/ingest/file_pdf_ingest.py',
    'carr-library/src/carr_library/extract/document_formats.py',
    'carr-library/src/carr_library/extract/document_formats_text.py',
    'carr-library/src/carr_library/extract/document_formats_xml.py',
    'carr-library/src/carr_library/citations/csl.py',
    'carr-library/src/carr_library/search/literal.py',
    'carr-library/src/carr_library/search/federated.py',
    'carr-library/src/carr_library/search/federated_pages.py']
modules = []
for path in dict.fromkeys(module_paths):
    old = git('show', MIXED_ACCEPTED + ':' + path)
    new = git('show', TARGET + ':' + path)
    a, z = nodes(old), nodes(new)
    modules.append(dict(path=path, baseline=MIXED_ACCEPTED,
        baseline_blob=blob(MIXED_ACCEPTED, path), target_blob=blob(TARGET, path),
        identical=old == new, baseline_sha256=sha(old), target_sha256=sha(new),
        changed_function_asts=[n for n in sorted(set(a) | set(z)) if n not in a or n not in z or ast_digest(a[n]) != ast_digest(z[n])]))

future_paths = ['carr-library/src/carr_library/storage/revisions.py',
    'carr-library/src/carr_library/research/saved_evidence.py',
    'carr-library/src/carr_library/research/span_snapshot.py',
    'carr-library/src/carr_library/catalog/insights.py']
future = []
for path in future_paths:
    old = nodes(git('show', TARGET + ':' + path))
    new = nodes(git('show', GROUNDING_PENDING + ':' + path))
    future.append(dict(path=path, observed_pending_source=GROUNDING_PENDING,
        changed_functions=[n for n in sorted(set(old) | set(new))
                           if n not in old or n not in new or ast_digest(old[n]) != ast_digest(new[n])],
        classification='REACHED_BY_ORDINARY_NOTEBOOK_REOPEN_OR_RESTORE',
        acceptance='NOT_ACCEPTED_BY_THIS_REVIEW; exact7ac semantic qualification remains HOLD'))

report = dict(schema='plan6-d11-final-common-dependency-review/1',
    reviewer='/root/integration_audit', recorded_at_utc=datetime.now(timezone.utc).isoformat(),
    target_receiver=TARGET, target_runtime_tree=blob(TARGET, 'carr-library/src'),
    initial_receiver='a3fe2c1e6be6d34602990112d7851108b3e37a6b',
    snapshot_rule='Review one fixed receiver; future checks compare only the called-function/route watchset. Unrelated commits do not trigger new benchmarks.',
    decision='D11_EXISTING_SCOPES_TRANSFER_TO_208; FINAL_POST_GROUNDED_MIXED_COMPOSITION_STILL_PENDING',
    prior_reviews=[ident(scale_primary), ident(mixed_primary)],
    execution_provenance=dict(scale_run=47649091744, scale_tested_source=scale['tested_source'],
        mixed_run=48300912489, mixed_tested_source=MIXED_TESTED,
        mixed_control='a4be296f8840b54e2ec233b26d9b243cc75d41fb',
        new_application_execution=False, new_model_inference=False, new_ci=False),
    scale_scope=dict(profiles=[1000, 10000, 50000], construction='Existing retained/catalog/revision writers; not public bulk-import throughput',
        public_import_samples_per_profile=12, full_result_traversal=True,
        public_worker_cancel_resume_reopen=True, complete_backup_restore='Already passed in original2dce profiles',
        original_latency_and_rss='Remain historical2dce Linux observations; no new208 performance claim',
        post_restore_limit='Full manifest/catalog plus12 source samples and3 fresh startups; separate520 mixed route proves full restored search',
        new_50k_run='NOT_NEEDED', unchanged_called_methods=29, compared_called_methods=31,
        function_identities=scale_functions),
    mixed_scope=dict(originals=520, formats=['txt', 'pdf', 'docx', 'epub'],
        separate_scope_results=4, saved_immutable_evidence=3, exact_export_files=5,
        full_restored_collection_and_library_search=True,
        unchanged_direct_libraryapp_methods=17, compared_direct_libraryapp_methods=19,
        function_identities=mixed_functions),
    ranking_delta=ranking_rows,
    modules=modules,
    additional_changed_dependencies=[
        dict(path='native_file_metadata.py', functions=['stream_change_time', '_handle_change_time', 'path_change_time'],
             assessment='stream_change_time delegates its unchanged Windows API/validation body to a pure helper; Linux returns None as before. New path_change_time is outside this document import/backup route. The exact newer helper has independent actual D03 and Windows guard evidence; no new corpus-scaled allocation.'),
        dict(path='ingest/publication_identity.py', functions=['validate_configuration'],
             assessment='Only explicit OCR automatic-language/rotation shapes added. The mixed fixture uses native PDF text, TXT, DOCX and EPUB; no OCR rotation. Existing configuration validation/results unchanged for the selected shapes.'),
        dict(path='extract/document_formats_text.py', functions=['_decode', '_HTMLPreview', '_html', '_mail', '_mail_parts', 'extract_text_document'],
             assessment='HTML/XHTML/EML parser guards and provenance revision changes. The accepted mixed corpus contains none of those extended formats. Core docx_ordered, epub_ordered and file_pdf blobs are unchanged in208.'),
        dict(path='extract/document_formats.py', functions=['format_help_translations'],
             assessment='New helper returns a copied caption map; extractor dispatch and all old functions unchanged.'),
        dict(path='citations/csl.py', functions=['_date_part_integer', '_date'],
             assessment='Admits bounded numeric-string date parts while preserving original values; original integer-date behavior unchanged. The five mixed notebook exports do not import external CSL dates. Actual Zotero scope remains separately owned.')],
    future_material_watchset=future,
    existing_new_proofs=dict(
        ranking='Mergedaf69 proof: actual MiniLM48309111103 and native48318080086; ranking already separately accepted, no D12 admission promotion.',
        pagination_composition='Existing d007 five full suites:86PASS; approved e0aaf0ba blob adds per-hit fallback notice while retaining receiver ranking. Exact392 source jobs2022PASS+56subtests perOS. This is source proof, not successful whole native392.',
        native_before_ranking='75d16 actual48321914949: perlocale452source/53native/13speechPASS.',
        native_latest='170 actual48327838838: both OS source2048PASS+56subtests; Windows job148387723384 has27nativePASS/3FAIL, Linux148387724098SUCCESS. UK decline and EN/UK confirm fail in launch/foreground before Alt+I. Overall native170 is not accepted. Existing owner handles the narrow lifecycle/foreground fix; do not duplicate that run.',
        source_composed_candidate='ee67dd10fb336c97d8529a3501334916c6f1594f = owner1702301b84061fad6a124681abe50d9b57419e17 + receivera3fe2c1e6be6d34602990112d7851108b3e37a6b. Search package/suites exact d007; federated_pages exact receiver.'),
    final_bounded_action=dict(
        trigger='Once accepted grounded codec and library-route/ranking changes are composed at a stable final source, run the existing520 mixed restoration harness once to resolve changed ordinary evidence decode/reopen/restore integration.',
        harness='carr-library/scripts/qualify_res15_receiver_restored_notebook.py from controla4be296f8840b54e2ec233b26d9b243cc75d41fb',
        preserve='Keep all520 originals, three immutable evidence rows, full restored collection/library traversal, five exports, removal of original roots, and current strict source identity/zero-skip checks.',
        native='Let the existing native owner finish its narrow foreground/lifecycle correction and accept its next primary proof only if PASS. Reuse the accepted proof when its called route survives final composition. Only add one final bilingual native/restored-search run if the final composition changes that tested UI/controller closure; do not duplicate the active owner run.',
        excluded=['New50k benchmark', 'New model calibration/inference', 'New50k backup requirement', 'Repeated CI for unrelated commits', 'Full app build/install'],
        current_execution='NOT_RUN; root controls final stable-source publication'),
    not_accepted=['D12-B semantic qualification', 'Grounded7ac19/20 HOLD', 'Later unseen prompt/source', 'WholePlan6DONE'],
)
OUT.mkdir(exist_ok=True, parents=True)
path = OUT / 'd11-common-candidate-compatibility.json'
path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
md = OUT / 'd11-common-candidate-compatibility.md'
md.write_text('''# D11 common-candidate compatibility

**Existing retained-capacity and mixed-library scopes carry to exact receiver20806286ced6fd29c33dee02f41f9e323917f06d. No new50k execution is needed.** Historical measurements remain attributed to their original source/runner. Final post-grounded notebook composition remains a separate pending boundary.

| Scope | Changed called code | Decision |
|---|---|---|
| 1k/10k/50k retained corpus | 29/31 compared called methods are exact. `LibraryApp.search_page` and `pagination.candidates` add default ranking validation/forwarding only. | Carry functional counts/traversal/import/recovery/restore. Do not relabel old latency/RSS as current execution. |
| 520 mixed originals and restored search | 17/19 direct LibraryApp methods are exact. Only `search` and `search_page` change for ranking. Storage, catalog, literal search, saved evidence, notebook export and source reader remain exact. | Carry the existing literal mixed scope to208. |
| Default literal search | After removing only the reviewed ranking argument/validation/forwarding and ranked-only labels, all three changed functions have exactly the old AST. Pure validator admits the unchanged default `diverse`. | Same source order, SQL, scan loops and default cursor binding. No model result/admission promotion. |
| Windows source freshness | `stream_change_time` moves the same API/validation body to `_handle_change_time`; Linux still returns None. | Equivalent for this route; new `path_change_time` is outside document import/backup. |
| Extended HTML/MIME and OCR | Changed HTML/EML preview guards and optional OCR rotation shapes are outside the authored TXT/native-textPDF/DOCX/EPUB corpus. Core DOCX/EPUB/PDF extractor blobs remain exact at208. | No material mixed-route change from these deltas. |
| Pending grounded evidence codec | `Storage._check_research`, `SavedEvidenceStore.get_saved/iter_saved/save`, span snapshot decoder/referenced-span support and catalog `_evidence_links` are reached during ordinary reopen/restore. | Do not blindly transfer the old unchanged-file assertion after that merge. Resolve once on the final composed candidate. |

## The one bounded final integration check

After the accepted grounded implementation and library-route/ranking source are composed, run the existing **520 mixed restoration harness once** on that stable source. Retain the current assertions: all520 originals, exact full restored collection and library results, three immutable evidence rows, five byte-identical exports, original input/library removal, source identity before/after, zero failures or skips. This is a short integration check of the reached evidence codec and restored notebook boundary, not a new scale benchmark.

For native UI, let the existing owner finish its narrow foreground/lifecycle correction; reuse its next accepted primary proof if the called route survives composition unchanged. Native392 and native170 remain FAIL. A final bilingual Windows native/restored-search rerun is needed only if accepted composition changes the already-tested UI/controller closure. Unrelated captions or docs outside that route are not a rerun trigger, and the active owner run must not be duplicated.

## Existing evidence and limits

- Scale: run47649091744 at2dce22bb4428ac0a837503a45967532296d5cd2c. Construction used retained writers;12 public imports per profile are separately measured. Original runs already include complete backup/restore. Restored source sampling and three process startups do not imply a second full50k search; the separate520 mixed run supplies full restored traversal.
- Mixed: run48300912489 at actual source3bf3b1bc724b482482dc8b26993efc850a6bf0f9, controla4be296f8840b54e2ec233b26d9b243cc75d41fb. Accepted carry previously reached03de044bc54a322474a51effc408603d089c7d8c.
- Current ranking was independently accepted ataf69. Source pagination reconciliation has86PASS across five full suites; exact392 has2022PASS+56subtests on each OS. None of those claims turn native392 into PASS.
- Existing75d16 restored-native run48321914949 has452source/53native/13speech checks per locale. Owner170 run48327838838 has2048 source PASS plus56 subtests on each OS, but Windows native27PASS/3FAIL. UK decline and EN/UK confirm fail during launch/foreground before Alt+I; the owner is correcting this bounded route. Whole native170 is not accepted. Composed source ee67dd10fb336c97d8529a3501334916c6f1594f retains the reviewed search package and suites.

This is a fixed-snapshot dependency review. It does not accept D12-B, grounded7ac qualification (19/20 HOLD), a later prompt, or whole Plan6. No source was changed, no app/model was executed, and no CI was started. Exact function and module identities are in the companion JSON; later comparisons need only this called route/watchset.
''', encoding='utf-8')
print(json.dumps(dict(decision=report['decision'], target=TARGET,
                     scale_ast_identical=29, scale_methods=31,
                     mixed_direct_ast_identical=17, mixed_direct_methods=19,
                     files=[ident(path), ident(md)]), indent=2))

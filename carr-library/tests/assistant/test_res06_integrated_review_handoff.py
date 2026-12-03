"""Exercise the shared source-level review, plan and detached Studio boundaries.

The report reader is a controlled JSON-file adapter, not the durable JobStore.
No native window, model inference, render or installed application is required.
"""
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.local_tools import execute, validate_admission
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.assistant.validation import validate_arguments
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


SOURCE = ('[role Narrator voice=explicit:narrator language=en]\r\n'
          'Narrator: Hello.\r\n[pause 1.5]\r\nAlice: Привіт.\r\n'
          '[role Bob pan=left]\r\nBob: Test.')
VOICE = 'fixture:voice'
BUDGET = 8 * 1024 ** 2


class Catalogue:
    languages = ('uk', 'en')

    def voices(self, *, cancelled=lambda: False):
        return (SimpleNamespace(id=VOICE, languages=self.languages, available=True),)


class ReportReader(AssistantService):
    def __init__(self, production, path):
        self.production = production
        self.validation_cancelled = lambda: False
        self.path = path
        self.reads = []

    def validate(self, plan):
        for step in plan.steps:
            validate_arguments(step)
            validate_admission(self, step, plan.scope, cancelled=self.validation_cancelled)

    def get(self, identity):
        self.reads.append(identity)
        return SimpleNamespace(**json.loads(self.path.read_text(encoding='utf-8')))


def write_report(path, row):
    path.write_text(json.dumps(dict(id='fixture-job', status='complete', completed=1,
                                    total=1, results=[row]), ensure_ascii=False), encoding='utf-8')


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('mode', ['open-edit', 'stale-result', 'cancel-reopen'])
def test_review_handoff_roundtrip(tmp_path, legacy, mode):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    source = tmp_path / 'source.txt'
    source.write_bytes(SOURCE.encode('utf-8'))
    original_bytes = source.read_bytes()
    manual = replace(parse_script(SOURCE, voice=VOICE, language='uk', title='Scene'),
                     output_format='flac', export_stems=False, disk_budget_bytes=BUDGET)
    args = {'script': manual.to_dict()} if legacy else dict(text=SOURCE, input_kind='script',
        voice_ids=[VOICE], title='Scene', format='flac', stems=False)
    raw = json.dumps(dict(schema='carr-assistant-plan/1', summary='Review only',
                          steps=[dict(tool='audio.plan', arguments=args)]), ensure_ascii=False)
    scope = Scope(output_root=output, max_bytes=BUDGET)
    catalogue = Catalogue()

    def forbidden(*args, **kwargs):
        pytest.fail('A reviewed plan or detached copy must not render.')

    adapter = LocalProduction(private, registry=catalogue, renderer=forbidden)
    saved = tmp_path / 'synthetic-result.json'
    service = ReportReader(adapter, saved)
    proposal = parse_local_proposal(raw, scope)
    approved = service.review(proposal)
    assert approved.scope is scope
    if not legacy:
        assert 'language' not in proposal.steps[0].arguments
        assert approved.steps[0].arguments['language'] == 'uk'
        assert approved.digest != proposal.digest
    assert not saved.exists() and not list(output.iterdir())
    # The explicit Run boundary is represented by this typed execution call.
    # Changing catalogue order after review must not change the approved plan.
    catalogue.languages = ('en', 'uk')
    row = execute(service, approved.steps[0], scope, workspace=None, cancelled=lambda: False)
    assert row['rendered'] is False
    assert ProductionPlan.from_dict(row['production_plan']) == manual
    assert row.get('studio_defaults') == (None if legacy else {'voice': VOICE, 'language': 'uk'})
    write_report(saved, row)
    stored = saved.read_bytes()
    captured = studio_results(service.get('fixture-job'))
    if mode == 'stale-result':
        altered = json.loads(json.dumps(row))
        altered['production_plan']['title'] = 'Unreviewed change'
        write_report(saved, altered)
        with pytest.raises(ValueError, match='changed or needs attention'):
            current_studio_result(service, captured, 0)
    elif mode == 'cancel-reopen':
        reads = list(service.reads)
        with pytest.raises(InterruptedError):
            current_studio_result(service, captured, 0, cancelled=lambda: True)
        assert service.reads == reads
        assert saved.read_bytes() == stored
    else:
        reopened = current_studio_result(service, captured, 0)
        controller = StudioController.from_production_plan(private,
            ProductionPlan.from_dict(reopened['production_plan']),
            studio_defaults=reopened.get('studio_defaults'))
        assert controller.plan() == manual
        assert controller.script == SOURCE
        controller.configure(voice='fixture:edited', language='en')
        assert controller.plan() != manual
        assert current_studio_result(service, captured, 0) == row
        assert saved.read_bytes() == stored
    assert source.read_bytes() == original_bytes
    assert not list(output.iterdir())

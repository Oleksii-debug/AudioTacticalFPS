"""Source contracts only; generated files here are never native input evidence."""
from __future__ import annotations

from array import array
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import qualify_res04_native_input as q
from carr_library.audio.recording import RecordingDevice


SOURCE = 'a' * 40
ENDPOINT = dict(endpoint_id='owned-render', adapter_device_id='owned-adapter',
    adapter_instance_id='owned-instance', data_flow='eRender', state=1, connector_count=1)


def receipt():
    return dict(schema=1, preparation='pinned_distribution_portable_copy', existing_nvda='ABSENT',
        source_commit=SOURCE, run_id='123', run_attempt='1', audio_endpoint=dict(schema=2,
            status='PASS', preparation='ordinary_signed_vbcable_pack46_win10_x64',
            initial_state='ABSENT', installation_started=True, run_id='123', run_attempt='1',
            signing_policy='UNCHANGED', trust_store_changes='NOT_RUN',
            kernel_policy='CURRENT_HOST_DEFAULT_WITH_EXPLICIT_KP_AND_MATCHING_CATALOG',
            held_inputs_unchanged='PASS', device_ids=['owned-instance']),
        render_capture=dict(schema=1, backend='wasapi-loopback', endpoint=dict(ENDPOINT)))


class BindingContracts(unittest.TestCase):
    def test_only_exact_owned_fixture_is_admitted(self):
        admitted = q.require_fixture(receipt(), source=SOURCE, run_id='123', attempt='1')
        self.assertEqual(admitted, ENDPOINT)
        for field, value in (('source_commit', 'b'*40), ('run_id', '124'), ('run_attempt', '2'),
                             ('existing_nvda', 'PRESENT'), ('schema', 2)):
            changed=receipt();changed[field]=value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                q.require_fixture(changed, source=SOURCE, run_id='123', attempt='1')
        for field, value in (('initial_state','PRESENT'), ('signing_policy','CHANGED'),
                             ('device_ids',['owned-instance','other']), ('held_inputs_unchanged','FAIL'),
                             ('status','FAIL'), ('run_attempt','2')):
            changed=receipt();changed['audio_endpoint'][field]=value
            with self.subTest(audio=field), self.assertRaises(AssertionError):
                q.require_fixture(changed, source=SOURCE, run_id='123', attempt='1')
        changed=receipt();changed.pop('render_capture')
        with self.assertRaises(AssertionError):
            q.require_fixture(changed, source=SOURCE, run_id='123', attempt='1')

    def test_capture_is_exact_adapter_and_unique(self):
        # A capture topology filter has its own device ID. Ownership binds the
        # native PnP instance observed through that filter, never the display name.
        row={**ENDPOINT,'endpoint_id':'owned-capture','data_flow':'eCapture',
             'adapter_device_id':'owned-capture-topology'}
        self.assertEqual(q.select_capture([row],ENDPOINT),row)
        self.assertEqual(q.select_capture([row,{**row,'adapter_instance_id':'other'}],ENDPOINT),row)
        for rows in ([],[row,row],[{**row,'adapter_device_id':''}],
                     [{**row,'endpoint_id':''}],[{**row,'connector_count':0}],
                     [{**row,'adapter_instance_id':'unrelated'}],[{**row,'state':2}],
                     [{**row,'data_flow':'eRender'}]):
            with self.subTest(rows=rows), self.assertRaises(AssertionError):
                q.select_capture(rows,ENDPOINT)

    def test_recorded_capture_and_render_topologies_bind_the_same_owned_pnp_instance(self):
        # Actual failed run48500150571, artifact16379982003, native/result.json:
        # two stable eCapture observations and the independent owned eRender
        # receipt have different full topology IDs for one proven PnP instance.
        # This source regression does not promote that failed capture to PASS.
        captured = dict(
            endpoint_id='{0.0.1.00000000}.{163b9d42-9d8a-4828-b7a7-7bd843b646a8}',
            adapter_device_id=r'{2}.\\?\root#media#0000#{6994ad04-93ef-11d0-a3cc-00a0c9223196}\vbaudiovacwdm2022_in1_topo_e51a78a01fb200001',
            adapter_instance_id=r'ROOT\MEDIA\0000', data_flow='eCapture', state=1, connector_count=1)
        render = dict(
            endpoint_id='{0.0.0.00000000}.{297e0e2d-f00f-48dd-8212-40de56e562b9}',
            adapter_device_id=r'{2}.\\?\root#media#0000#{6994ad04-93ef-11d0-a3cc-00a0c9223196}\vbaudiovacwdm2022_out1_topo_e51a78a01fb100001',
            adapter_instance_id=r'ROOT\MEDIA\0000', data_flow='eRender', state=1, connector_count=1)
        self.assertNotEqual(captured['adapter_device_id'],render['adapter_device_id'])
        self.assertEqual(q.select_capture([captured],render),captured)
        foreign={**captured,'adapter_instance_id':r'ROOT\MEDIA\0001'}
        self.assertEqual(q.select_capture([foreign,captured],render),captured)
        with self.assertRaises(AssertionError):
            q.select_capture([foreign],render)
        with self.assertRaises(AssertionError):
            q.select_capture([captured,{**captured,'endpoint_id':'second-capture'}],render)

    def test_recording_name_cannot_substitute_for_exact_moniker_binding(self):
        alternative='@device_pnp_own'
        device=RecordingDevice(sha256(alternative.encode()).hexdigest(), 'CABLE Output', alternative)
        inputs=[dict(index=2,interface='interface-2',endpoint_id='owned-capture')]
        endpoint={'endpoint_id':'owned-capture'}
        monikers=[dict(alternative=alternative,wavein_id=2)]
        self.assertEqual(q.choose_recording([device],inputs,monikers,endpoint),device)
        for rows in ([],[dict(alternative='@device_pnp_other',wavein_id=2)],
                     [dict(alternative=alternative,wavein_id=3)],monikers*2,
                     [dict(alternative=alternative,wavein_id=True)]):
            with self.subTest(rows=rows), self.assertRaises(AssertionError):
                q.choose_recording([device],inputs,rows,endpoint)
        with self.assertRaises(AssertionError):
            q.choose_recording([device,device],inputs,monikers,endpoint)
        with self.assertRaises(AssertionError):
            q.choose_recording([device],inputs*2,monikers,endpoint)

    def test_native_variant_layout_is_exact_x64(self):
        self.assertEqual(q.C.sizeof(q._Variant),24)
        self.assertEqual(q._Variant.value.offset,8)

    def test_actual_application_namespace_and_module_inventory_are_source_bound(self):
        # The real application contains namespace packages with no __file__.
        # Inventory them without excluding or fabricating an application module.
        from carr_library.application import LibraryApp
        source=subprocess.check_output(['git','rev-parse','HEAD'],cwd=q.ROOT,text=True).strip()
        report=q.source_inventory(source)
        self.assertIn('carr_library.catalog',report['namespaces'])
        self.assertIn('carr_library.application',report['modules'])
        self.assertTrue(all(len(value)==40 for value in report['namespaces'].values()))


class AudioContracts(unittest.TestCase):
    def test_every_master_sample_requires_both_stems_and_unchanged_ceiling(self):
        first=[100,-200,300,400];second=[400,200,-200,-100]
        master=[round((a+b)*10**(-3/20)) for a,b in zip(first,second)]
        peak,error=q.check_master_sum(master,first,second)
        self.assertLessEqual(error,1)
        for altered,a,b in ((master[:-1],first,second), (master,first,[0]*4),
                            ([round(a*10**(-3/20)) for a in first],first,second),
                            ([master[0]+2,*master[1:]],first,second),
                            ([round(32000*10**(-3/20))],[16000],[16000])):
            with self.subTest(altered=altered), self.assertRaises(AssertionError):
                q.check_master_sum(altered,a,b)

    def test_each_retained_segment_must_match_pcm_and_two_existing_tone_cycles(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'synthetic-source.wav'
            q.player_proof.write_source(source)
            geometry,values,raw=q.pcm(source)
            segments=[dict(frames=9*q.RATE,pcm_sha256=sha256(raw[i*q.RATE*2:(i+9)*q.RATE*2]).hexdigest())
                      for i in (0,9)]
            retained=Path(tmp)/'retained.wav'
            with wave.open(str(retained),'wb') as target:
                target.setparams((1,2,q.RATE,0,'NONE','not compressed'));target.writeframes(raw[:18*q.RATE*2])
            take=dict(source=dict(backend='SOURCE_CONTRACT_FIXTURE'),segments=segments)
            report={};q.inspect_take(take,retained,report)
            self.assertEqual(report['capture']['status'],'PASS')
            self.assertEqual(len(report['capture']['segments']),2)
            changed=deepcopy(take);changed['segments'][1]['pcm_sha256']='0'*64
            with self.assertRaises(AssertionError):q.inspect_take(changed,retained,{})
            changed=deepcopy(take);changed['segments'][1]['frames']-=1
            with self.assertRaises(AssertionError):q.inspect_take(changed,retained,{})
            with wave.open(str(retained),'wb') as target:
                target.setparams((1,2,q.RATE,0,'NONE','not compressed'));target.writeframes(bytes(18*q.RATE*2))
            with self.assertRaises(AssertionError):q.inspect_take(take,retained,{})

    def test_truncated_pcm_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'truncated.wav'
            with wave.open(str(path),'wb') as target:
                target.setparams((1,2,q.RATE,0,'NONE','not compressed'));target.writeframes(b'\x01\x00'*100)
            path.write_bytes(path.read_bytes()[:-2])
            with self.assertRaises(AssertionError):q.pcm(path)

    def test_normal_clip_edit_ffmpeg_two_stem_master_and_reopen(self):
        from carr_library.application import LibraryApp
        from carr_library.operations.broker import ResourceBroker
        from carr_library.operations.models import ResourceLimits
        binary=os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
        self.assertIsNotNone(binary,'Source integration requires actual FFmpeg; never skip this contract.')
        with tempfile.TemporaryDirectory() as tmp:
            # Hosted Windows TEMP may use an 8.3 alias. Product publishers
            # require the same canonical local parent for staging and target.
            root=Path(tmp).resolve(strict=True);source=root/'source.wav';q.player_proof.write_source(source)
            app=LibraryApp(root/'library');app.create_workspace('Source contract fixture')
            broker=ResourceBroker.for_app(app.root,limits=ResourceLimits(cpu_slots=2,
                memory_bytes=1024**3,disk_bytes=512*1024**2,min_free_disk_bytes=32*1024**2))
            result,master=q.mix_take(source,root/'project',Path(binary),broker)
            self.assertEqual(result['status'],'PASS')
            self.assertEqual(len(result['stems']),2)
            self.assertLessEqual(result['maximum_sample_error'],1)
            self.assertEqual(q.owned_cleanup_status(broker)['status'],'PASS')


class PlaybackStartupContracts(unittest.TestCase):
    """Original qualifier control flow; synthetic peers are not native proof."""

    def exercise(self, states, *, delayed_wakeup=False):
        from carr_library.audio.playback import PlaybackStatus
        clock = [0.0]
        seen = []
        owner = SimpleNamespace(closed=False, stopped=False, state='idle', plays=0)
        capture_owner = SimpleNamespace(entered=False, closed=False)
        selected = dict(selected=dict(index=7))
        class Player:
            def play(self, path, *, device_id):
                self.index = device_id
                owner.plays += 1
                owner.state = 'starting'
            def status(self):
                if owner.stopped:
                    state = 'stopped'
                else:
                    state = states[min(len(seen), len(states)-1)]
                    seen.append(state)
                return PlaybackStatus(state=state, device_id=self.index)
            def stop(self):
                owner.stopped = True
                owner.stopped_at = clock[0]
            def close(self):
                owner.closed = True
        class Capture:
            def __init__(self, endpoint, path):
                self.path = path
            def __enter__(self):
                capture_owner.entered = True
                # The unchanged real tone scorer consumes generated PCM here;
                # no source contract claims this file came from WASAPI.
                samples=q.player_proof.synthetic_samples(cycles=4)
                if sys.byteorder!='little': samples.byteswap()
                with wave.open(str(self.path),'wb') as target:
                    target.setparams((1,2,q.RATE,0,'NONE','not compressed'))
                    target.writeframes(samples.tobytes())
                return self
            def __exit__(self, *args):
                capture_owner.closed = True
            def evidence(self):
                return dict(status='SOURCE_CONTRACT_FIXTURE',actual_native='NOT_RUN')
        report={}
        error=None
        with tempfile.TemporaryDirectory() as temporary, \
             patch('carr_library.audio.player.WavePlayer', Player), \
             patch.object(q.render_capture,'OwnedWasapiCapture',Capture), \
             patch.object(q.player_proof,'observe_player_device',lambda endpoint:selected), \
             patch.object(q,'monotonic',lambda:clock[0]), \
             patch.object(q,'sleep',lambda seconds:clock.__setitem__(0,clock[0]+(10.1 if delayed_wakeup else seconds))):
            try:
                q.actual_playback(Path(temporary)/'master.wav',ENDPOINT,7,Path(temporary),report)
            except BaseException as caught:
                error=caught
        self.assertTrue(owner.closed)
        self.assertTrue(capture_owner.entered and capture_owner.closed)
        self.assertEqual(owner.plays,1)
        return error,report,clock[0],owner,seen

    def test_async_starting_must_settle_before_the_existing_nine_second_interval(self):
        error,report,elapsed,owner,seen=self.exercise(['starting','starting','playing'])
        self.assertIsNone(error)
        self.assertEqual(report['playback']['started']['state'],'playing')
        self.assertEqual(report['playback']['started']['device_id'],7)
        self.assertGreaterEqual(elapsed,9)
        self.assertLess(elapsed,10)
        self.assertTrue(owner.stopped)
        self.assertEqual(report['playback']['tone_match']['cycles'],2)
        self.assertEqual(report['playback']['tone_match']['speed'],1.0)

    def test_stalled_start_has_finite_deadline_and_no_success_receipt(self):
        error,report,elapsed,owner,seen=self.exercise(['starting'])
        self.assertIsInstance(error,AssertionError)
        self.assertIn('startup',str(error).lower())
        self.assertGreaterEqual(elapsed,10)
        self.assertLess(elapsed,10.05)
        self.assertNotIn('playback',report)
        self.assertFalse(owner.stopped)

    def test_startup_error_is_not_waited_out_or_accepted(self):
        error,report,elapsed,owner,seen=self.exercise(['starting','error'])
        self.assertIsInstance(error,AssertionError)
        self.assertIn('error',str(error).lower())
        self.assertLess(elapsed,.1)
        self.assertNotIn('playback',report)
        self.assertFalse(owner.stopped)

    def test_playing_observed_after_startup_deadline_is_not_accepted(self):
        error,report,elapsed,owner,seen=self.exercise(['starting','playing'],delayed_wakeup=True)
        self.assertIsInstance(error,AssertionError)
        self.assertIn('startup',str(error).lower())
        self.assertEqual(elapsed,10.1)
        self.assertNotIn('playback',report)
        self.assertFalse(owner.stopped)


if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    verdict=dict(status='PASS' if result.wasSuccessful() and not result.skipped else 'FAIL',
        tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),
        actual_native_input='NOT_RUN',implementation='new reconstruction; no pre-outage PASS inherited')
    if len(sys.argv)==2:q.save(sys.argv[1],verdict)
    print(json.dumps(verdict),flush=True)
    raise SystemExit(0 if verdict['status']=='PASS' else 1)

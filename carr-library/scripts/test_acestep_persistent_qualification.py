#!/usr/bin/env python3
"""Synthetic qualification contracts; no model, inference or listening result."""
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import struct
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import acestep_persistent_qualification as q
import acestep_turbo_outpaint_qualification as bounded
from acestep_dependency_lock import expected


def wav(path, samples, rate=100):
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")


class PersistentTests(unittest.TestCase):
    def test_long_plan_and_old_bounded_contract(self):
        for windows in (720, 721, 1440):
            self.assertEqual(q.long_plan(windows, 1), windows*10)
            self.assertEqual(q.long_plan(windows, None), windows*10)
        for windows,stop in ((719,1),(1441,1),(True,1),(720,0),(720,720),(720,False)):
            with self.subTest(windows=windows,stop=stop), self.assertRaises(ValueError):
                q.long_plan(windows,stop)
        self.assertEqual(bounded.window_plan(12,4,8),(120,12,4))
        with self.assertRaises(ValueError):
            bounded.window_plan(720,1)

    def test_stop_bound_to_ordered_parent_chain_and_plan(self):
        rows = [dict(sha256="a"*64,parent_sha256=None,frames=10),
                dict(sha256="b"*64,parent_sha256="a"*64,frames=10)]
        receipt = dict(status="CONTROLLED_STOP",count=2,plan_sha256="plan",
                       prefix_sha256=q.chain_identity(rows),invocation="first")
        self.assertEqual(q.validate_stop(receipt,rows,"plan"),2)
        for changed in (rows[::-1], rows[:1], [rows[0],dict(rows[1],parent_sha256=None)]):
            with self.assertRaises(ValueError):
                q.validate_stop(receipt,changed,"plan")
        with self.assertRaises(ValueError):
            q.validate_stop(receipt,rows,"different")

    def test_streaming_pcm_and_uniform_attenuation(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            a=[100,-200,300,-400]*9000
            b=[200,-300,400,-500]*9000
            for i,samples in enumerate((a,b)):
                wav(root/f"part-{i:08d}.wav",samples)
            target=root/"long.wav"
            wav(target,a+b)
            result=q.streaming_pcm_audit(target,root,count=2,chunk_frames=len(a),rate=100)
            self.assertEqual(result["frames"],len(a)+len(b))
            self.assertEqual(result["sample_peak"],500)
            self.assertEqual(result["maximum_pcm_quantization_error"],0)
            wav(target,[x//2 for x in a+b])
            guard=dict(gain_factor=.5,output_dbtp=-1.2)
            result=q.streaming_pcm_audit(target,root,count=2,chunk_frames=len(a),rate=100,guard=guard)
            self.assertEqual(result["sample_peak"],250)
            with self.assertRaises(ValueError):
                q.streaming_pcm_audit(target,root,count=2,chunk_frames=len(a),rate=100)
            with self.assertRaises(ValueError):
                q.streaming_pcm_audit(target,root,count=2,chunk_frames=len(a),rate=100,
                                      guard=dict(gain_factor=.5,output_dbtp=-.9))
            corrupt=[x//2 for x in a+b]
            corrupt[-1]+=2
            wav(target,corrupt)
            with self.assertRaises(ValueError):
                q.streaming_pcm_audit(target,root,count=2,chunk_frames=len(a),rate=100,guard=guard)
            wav(target,a+b+[1])
            with self.assertRaises(ValueError):
                q.streaming_pcm_audit(target,root,count=2,chunk_frames=len(a),rate=100)

    def test_exact_test_only_profile(self):
        p=SimpleNamespace(model_id=q.REPO,revision=q.REVISION,license="MIT",
            personal_noncommercial=True,trusted_weights=True,license_accepted=True,
            settings=dict(source_revision=q.PIN,continuation_mode="right-outpaint-v1",
                chunk_seconds=10,output_rights_notice=q.NOTICE),
            files=tuple(("checkpoints/"+name,d) for name,d in q.PINNED.items()))
        q.require_profile(p)
        for k,v in (("continuation_mode","independent"),("chunk_seconds",20),("output_rights_notice","commercial")):
            with patch.dict(p.settings,{k:v}), self.assertRaises(ValueError):
                q.require_profile(p)
        with patch.object(p,"files",()), self.assertRaises(ValueError):
            q.require_profile(p)
        with patch.object(p,"personal_noncommercial",False), self.assertRaises(ValueError):
            q.require_profile(p)

    def test_live_dependency_inventory_rejects_drift_and_external_metadata(self):
        for platform, label in (("linux", "linux"), ("win32", "windows")):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                local = root / "site-packages"
                local.mkdir()
                def dist(name, version, path=local):
                    return SimpleNamespace(metadata={"Name": name}, version=version,
                                           locate_file=lambda _: path)
                want = expected(label)
                rows = [dist(name, version) for name, version in want.items()]
                with patch.object(q.sys, "platform", platform), patch.object(q.metadata, "distributions", return_value=rows):
                    good = q.runtime_dependency_identity(root)
                    self.assertEqual(good["count"], len(want))
                    self.assertEqual(good["platform"], label)
                    self.assertEqual(len(good["sha256"]), 64)
                    with patch.object(q.metadata, "distributions", return_value=rows[::-1]):
                        self.assertEqual(q.runtime_dependency_identity(root), good)
                    first = next(iter(want))
                    invalid = (rows[1:], rows + [rows[0]],
                               rows + [dist("unreviewed-package", "1.0")],
                               [dist(first, "0.0")] + rows[1:],
                               [dist(first, want[first], root.parent)] + rows[1:])
                    for changed in invalid:
                        with patch.object(q.metadata, "distributions", return_value=changed):
                            with self.assertRaises(ValueError):
                                q.runtime_dependency_identity(root)

    def test_separate_invocations_stop_resume_and_final_audit(self):
        # A tiny synthetic renderer tests orchestration only. The real local
        # model is never imported or invoked in this source-only gate.
        with tempfile.TemporaryDirectory() as temp:
            top=Path(temp)
            source,root,work=[top/name for name in ("source","runtime","qualification")]
            for p in (source,root,work):
                p.mkdir()
            binary=top/"ffmpeg"
            binary.write_bytes(b"synthetic executable identity")
            checkpoint=work/"long.music-work"
            target=work/"long.wav"
            state_path=checkpoint/"state.json"
            identity=dict(engine="ace-step",model_id=q.REPO,revision=q.REVISION,
                          license="MIT",manifest_sha256="test-only")
            manifest=SimpleNamespace(cache_identity=lambda:identity)
            module=ModuleType("carr_library.audio.music")
            module._audio_cue_lock=lambda p:nullcontext()
            module._verify_music_manifest=lambda *args:None
            module._music_profile=lambda *args:None
            calls=[]

            def admit(*args,**kwargs):
                if not state_path.exists():
                    return 0,()
                state=json.loads(state_path.read_text())
                records=tuple((int(k),v["sha256"]) for k,v in sorted(state["chunks"].items()))
                return len(records)*200,records

            def render(path,*,resume_chunks,cancelled,on_status,**kwargs):
                calls.append(len(resume_chunks))
                checkpoint.mkdir(exist_ok=True)
                settings=dict(engine="ace-step",frames=300,sample_rate=100,mood="dark",tempo=123,
                    seed=77,gain=.8,model=identity,ffmpeg_sha256=digest(binary),
                    description=q.DESCRIPTION,acestep_outpaint_revision=1)
                settings_hash=hashlib.sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),
                    allow_nan=False).encode()).hexdigest()
                state=json.loads(state_path.read_text()) if state_path.exists() else dict(
                    schema_version=1,settings=settings,settings_sha256=settings_hash,chunks={})
                parent=None
                for i in range(3):
                    part=checkpoint/f"part-{i:08d}.wav"
                    if str(i) not in state["chunks"]:
                        wav(part,[100+i]*100)
                        state["chunks"][str(i)]=dict(sha256=digest(part),frames=100,parent_sha256=parent)
                        write_json(state_path,state)
                    parent=state["chunks"][str(i)]["sha256"]
                    on_status(f"Music chunk {i+1} of 3 verified;")
                    if cancelled():
                        raise InterruptedError()
                wav(path,[100]*100+[101]*100+[102]*100)
                provenance=dict(engine="ace-step",model=identity,chunks=3,frames=300,
                    reused_chunks=len(resume_chunks),assembly="right-outpainting",
                    settings_sha256=settings_hash,sha256=digest(path))
                write_json(path.with_suffix(".music.json"),provenance)
                return dict(provenance=provenance)

            module.neural_resume_admission=admit
            module.render_music=render
            jobs=ModuleType("carr_library.audio.jobs")
            jobs.atomic_json=write_json
            jobs.regular_file=lambda p:p.stat()
            mm=ModuleType("carr_library.audio.model_manifest")
            mm.LocalModelManifest=SimpleNamespace(load=lambda *args,**kwargs:manifest)
            mm.digest_file=digest
            mm.local_path=lambda p:Path(p).resolve()
            mm.read_json=lambda p,**kwargs:json.loads(p.read_text())
            package=ModuleType("carr_library")
            audio=ModuleType("carr_library.audio")
            package.audio=audio
            audio.music=module
            modules={"carr_library":package,"carr_library.audio":audio,
                "carr_library.audio.music":module,"carr_library.audio.jobs":jobs,
                "carr_library.audio.model_manifest":mm}
            a=SimpleNamespace(root=root,work=work,source_root=source,ffmpeg=binary,windows=3,
                              stop_after=1,tested_sha="synthetic",blocked_ip=None,parent_netns="fake")
            network=dict(network_isolated=True)
            locked=dict(platform="linux",count=57,sha256="a"*64,python="3.11.9")
            resource=ModuleType("resource")
            resource.RUSAGE_CHILDREN=0
            resource.getrusage=lambda _:SimpleNamespace(ru_maxrss=1)
            modules["resource"]=resource
            with patch.dict("sys.modules",modules), patch.object(q,"long_plan",return_value=3), \
                    patch.object(q,"RATE",100),patch.object(q,"CHUNK",1), \
                    patch.object(bounded,"RATE",100),patch.object(bounded,"CHUNK",1), \
                    patch.object(q,"require_source"),patch.object(q,"require_profile"), \
                    patch.object(q,"runtime_dependency_identity",return_value=locked), \
                    patch.object(q,"network_boundary",return_value=network), \
                    patch.object(q.sys,"platform","linux"), patch("builtins.print"), \
                    patch.object(q.subprocess,"run",return_value=SimpleNamespace(
                        stderr='{"input_i":"-18.0","input_tp":"-1.2"}')):
                q.stage(a,network,"first")
                stop=work/"stop-00000001.json"
                self.assertEqual(json.loads(stop.read_text())["status"],"CONTROLLED_STOP")
                self.assertEqual(json.loads(stop.read_text())["dependency_lock"],locked)
                self.assertEqual(json.loads((work/"plan.json").read_text())["dependency_lock"],locked)
                self.assertFalse(target.exists())
                a.stop_after=None
                with patch.object(q,"runtime_dependency_identity",return_value=dict(locked,python="3.11.10")):
                    with self.assertRaisesRegex(ValueError,"plan changed"):
                        q.stage(a,network,"wrong-runtime")
                self.assertEqual(calls,[0])
                q.stage(a,network,"second")
                receipt=json.loads((work/"final-acceptance.json").read_text())
                self.assertEqual(receipt["reused_windows"],1)
                self.assertEqual(receipt["dependency_lock"],locked)
                self.assertEqual(receipt["listening"],"NOT_RUN")
                self.assertEqual(receipt["pcm"]["frames"],300)
                self.assertEqual(calls,[0,1])
                with self.assertRaises(FileExistsError):
                    q.stage(a,network,"third")
                # If only the last receipt is lost, audit immutable output;
                # no second neural render may be attributed.
                (work/"final-acceptance.json").unlink()
                with patch.object(q,"runtime_dependency_identity",side_effect=[locked,dict(locked,sha256="b"*64)]):
                    with self.assertRaisesRegex(ValueError,"dependency identity changed"):
                        q.stage(a,network,"drifted-audit")
                self.assertFalse((work/"final-acceptance.json").exists())
                q.stage(a,network,"audit")
                self.assertTrue(json.loads((work/"final-acceptance.json").read_text())["audit_only"])
                self.assertEqual(calls,[0,1])


if __name__ == "__main__":
    unittest.main(verbosity=2)

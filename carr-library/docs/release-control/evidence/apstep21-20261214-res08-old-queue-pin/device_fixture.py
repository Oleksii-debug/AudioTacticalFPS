from pathlib import Path
from dataclasses import replace
from threading import Event
from hashlib import sha256
import shutil, wave, sys, json
import pytest
from carr_library.audio import playback_processing as proc
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.playback import PlaybackStatus
from carr_library.audio.player import WavePlayer
from carr_library.audio.ffmpeg import wav_info
from carr_library.operations import ResourceBroker
from carr_library.ui import playback_controls as ui

class Device:
    def __init__(self):
        self.snapshot = PlaybackStatus()
        self.plays = []
    def status(self): return self.snapshot
    def play(self,path,*,start_seconds=0,end_seconds=None,device_id=None, start_paused=False):
        info=wav_info(path)
        self.plays.append((Path(path),start_seconds,device_id))
        self.snapshot=PlaybackStatus(state='paused' if start_paused else 'playing',path=str(path),total_frames=info.frames,sample_rate=info.rate,channels=info.channels,position_frames=round(start_seconds*info.rate),position_accuracy='completed_buffers')
    def stop(self): self.snapshot=replace(self.snapshot,state='stopped',position_frames=0)
    def pause(self): self.snapshot=replace(self.snapshot,state='paused')
    def resume(self): self.snapshot=replace(self.snapshot,state='playing')


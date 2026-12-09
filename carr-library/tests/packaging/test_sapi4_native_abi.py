"""Actual x86 COM/Win32 ABI checks, without installing or synthesizing a voice.

These tests prove the client boundary, not the availability or license of a
SAPI 4 engine. The separate real-voice qualification must use an approved input.
"""
import base64
import json
import os
from pathlib import Path
import textwrap

import pytest

from carr_library.audio import sapi4_worker
from carr_library.audio.engines import EngineUnavailable, _run
from carr_library.audio.jobs import verified_reader
from carr_library.audio.model_manifest import offline_environment

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Requires the actual Windows x86 COM ABI.')


def _host32():
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    function = kernel.GetWindowsDirectoryW
    function.argtypes, function.restype = (wintypes.LPWSTR, wintypes.UINT), wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    count = function(buffer, len(buffer))
    assert 0 < count < len(buffer)
    root = Path(buffer.value)
    host = root / 'SysWOW64/WindowsPowerShell/v1.0/powershell.exe'
    if not host.is_file():
        host = root / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    assert host.is_file()
    return host


def _worker(request, directory):
    source = directory / 'sapi4-worker.cs'
    source.write_text(sapi4_worker.CSHARP, encoding='utf-8', newline='\n')
    payload = json.dumps({'protocol': sapi4_worker.PROTOCOL, **request}, ensure_ascii=True).encode('ascii')
    with verified_reader(source), verified_reader(_host32()):
        raw = _run(sapi4_worker.command(_host32(), source), data=payload,
                   cancelled=lambda: False, timeout=90, cwd=directory, env=offline_environment())
    reply = json.loads(raw.decode('utf-8-sig'))
    assert reply['protocol'] == sapi4_worker.PROTOCOL and type(reply['architecture']) is int
    assert reply['architecture'] == 32 and reply['operation'] == request['operation']
    return reply['result']


def test_actual_32bit_worker_layout_and_unicode_message_pump(tmp_path):
    result = _worker({'operation': 'abi'}, tmp_path)
    assert {key: result[key] for key in ('pointer_bytes', 'language_bytes', 'mode_bytes', 'data_bytes',
            'mode_id_offset', 'language_offset', 'features_offset', 'message_bytes', 'message_private_offset')} == {
        'pointer_bytes': 4, 'language_bytes': 130, 'mode_bytes': 2800, 'data_bytes': 8,
        'mode_id_offset': 1064, 'language_offset': 1604, 'features_offset': 2788,
        'message_bytes': 32, 'message_private_offset': 28}
    assert result['message_roundtrip'] is True
    expected = {
        'IEnum': ('6b837b20-4a47-101b-931a-00aa0047ba4f', ['Next', 'Skip', 'Reset', 'Clone', 'Select']),
        'ICentral': ('28016060-4a47-101b-931a-00aa0047ba4f',
            ['Inject', 'ModeGet', 'Phoneme', 'PosnGet', 'TextData', 'ToFileTime', 'AudioPause',
             'AudioResume', 'AudioReset', 'Register', 'UnRegister']),
        'IAttributes': ('1287a280-4a47-101b-931a-00aa0047ba4f',
            ['PitchGet', 'PitchSet', 'RealTimeGet', 'RealTimeSet', 'SpeedGet', 'SpeedSet', 'VolumeGet', 'VolumeSet']),
        'IAudioFile': ('fd7c2320-3d6d-11b9-c000-fed6cba3b1a9',
            ['Register', 'Set', 'Add', 'Flush', 'RealTimeSet', 'RealTimeGet']),
        'INotify': ('c0fa8f40-4a46-101b-931a-00aa0047ba4f',
            ['AttribChanged', 'AudioStart', 'AudioStop', 'Visual']),
        'IBufferNotify': ('e4963d40-c743-11cd-80e5-00aa003e4b50',
            ['TextDataDone', 'TextDataStarted', 'BookMark', 'WordPosition']),
    }
    assert set(result['interfaces']) == set(expected)
    for name, (iid, methods) in expected.items():
        assert result['interfaces'][name] == {'iid': iid, 'methods': methods}


NATIVE_PROBE = r'''
namespace Resonance.Sapi4.Tests {
  using System;
  using System.Collections.Generic;
  using System.IO;
  using System.Reflection;
  using System.Runtime.InteropServices;
  using Microsoft.Win32;

  [ComVisible(true), ClassInterface(ClassInterfaceType.None)]
  public sealed class EchoCentral : ICentral {
    public string Received; public int Charset; public uint Flags, Bytes; public Guid BufferIid;
    public int Inject(string value) { return unchecked((int)0x80004001); }
    public int ModeGet(out Mode value) { value=new Mode(); return unchecked((int)0x80004001); }
    public int Phoneme(int c,uint f,Data text,out Data value) { value=new Data(); return unchecked((int)0x80004001); }
    public int PosnGet(out ulong value) { value=0; return 0; }
    public int TextData(int charset,uint flags,Data data,IntPtr sink,Guid iid) {
      Charset=charset; Flags=flags; Bytes=data.Bytes; BufferIid=iid;
      Received=Marshal.PtrToStringUni(data.Pointer,checked((int)data.Bytes/2-1));
      return 0;
    }
    public int ToFileTime(ref ulong p,out FileTime value) { value=new FileTime(); return 0; }
    public int AudioPause() { return 0; } public int AudioResume() { return 0; }
    public int AudioReset() { return 0; }
    public int Register(IntPtr p,Guid g,out uint key) { key=1; return 0; }
    public int UnRegister(uint key) { return 0; }
  }
  [ComVisible(true), ClassInterface(ClassInterfaceType.None)]
  public sealed class EchoEnum : IEnum {
    public Guid Selected;
    public static readonly Guid Identity=new Guid("11223344-5566-7788-99aa-bbccddeeff00");
    public int Next(uint count,out Mode mode,out uint fetched) {
      mode=new Mode {Engine=Identity,Id=Identity,Manufacturer="ABI",Product="Boundary",
        Name="\u0413\u043e\u043b\u043e\u0441",Language=new Language {Id=0x409,Dialect="test"},
        Speaker="Person",Style="",Gender=1,Age=27,Features=14,Interfaces=7,EngineFeatures=3};
      fetched=count==1 ? 1U : 0U; return count==1 ? 0 : unchecked((int)0x80070057);
    }
    public int Skip(uint count) { return 0; } public int Reset() { return 0; }
    public int Clone(out IEnum other) { other=null; return unchecked((int)0x80004001); }
    public int Select(Guid mode,out ICentral central,object audio) {
      Selected=mode; central=null; return unchecked((int)0x80004001);
    }
  }
  public static class NativeProbe {
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int NextCall(IntPtr self,uint count,IntPtr mode,out uint fetched);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int SelectCall(IntPtr self,Guid mode,out IntPtr central,IntPtr audio);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int TextCall(IntPtr self,int charset,uint flags,Data data,IntPtr sink,Guid iid);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int StopCall(IntPtr self,ulong position);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    delegate int DoneCall(IntPtr self,ulong position,uint flags);
    [DllImport("ole32.dll")] static extern int CoInitializeEx(IntPtr reserved,uint model);
    [DllImport("ole32.dll")] static extern void CoUninitialize();
    static void Need(bool value,string text) { if(!value) throw new Exception(text); }
    static T Slot<T>(IntPtr instance,int index) where T:class {
      return (T)(object)Marshal.GetDelegateForFunctionPointer(
        Marshal.ReadIntPtr(Marshal.ReadIntPtr(instance),index*IntPtr.Size),typeof(T));
    }
    public static object Roundtrip() {
      Need(IntPtr.Size==4,"Native pointer width");
      int initialized=CoInitializeEx(IntPtr.Zero,2);
      Marshal.ThrowExceptionForHR(initialized);
      var enumerator=new EchoEnum(); var central=new EchoCentral(); var completion=new Completion();
      IntPtr ep=IntPtr.Zero,cp=IntPtr.Zero,np=IntPtr.Zero,bp=IntPtr.Zero,buffer=IntPtr.Zero,text=IntPtr.Zero;
      try {
        ep=Marshal.GetComInterfaceForObject(enumerator,typeof(IEnum));
        cp=Marshal.GetComInterfaceForObject(central,typeof(ICentral));
        np=Marshal.GetComInterfaceForObject(completion,typeof(INotify));
        bp=Marshal.GetComInterfaceForObject(completion,typeof(IBufferNotify));
        buffer=Marshal.AllocHGlobal(2816);
        for(int index=0;index<2816;index++) Marshal.WriteByte(buffer,index,0xa5);
        uint fetched;
        Need(Slot<NextCall>(ep,3)(ep,1,buffer,out fetched)==0 && fetched==1,"Enum Next slot");
        var mode=(Mode)Marshal.PtrToStructure(buffer,typeof(Mode));
        Need(mode.Id==EchoEnum.Identity && mode.Name=="\u0413\u043e\u043b\u043e\u0441"
          && mode.Language.Id==0x409 && mode.Features==14,"UTF-16 mode buffer layout");
        for(int index=2800;index<2816;index++) Need(Marshal.ReadByte(buffer,index)==0xa5,"Mode overrun");
        Guid exact=new Guid("f1234567-89ab-cdef-0123-456789abcdef"); IntPtr selected;
        Need(Slot<SelectCall>(ep,7)(ep,exact,out selected,IntPtr.Zero)==unchecked((int)0x80004001)
          && enumerator.Selected==exact && selected==IntPtr.Zero,"GUID by-value Select");
        string literal="\\rst\\ <speak>\u041f\u0440\u0438\u0432\u0456\u0442</speak> \ud83d\ude00";
        text=Marshal.StringToCoTaskMemUni(literal);
        var data=new Data {Pointer=text,Bytes=(uint)((literal.Length+1)*2)};
        Need(Slot<TextCall>(cp,7)(cp,0,0,data,bp,typeof(IBufferNotify).GUID)==0
          && central.Received==literal && central.Charset==0 && central.Flags==0
          && central.Bytes==data.Bytes && central.BufferIid==typeof(IBufferNotify).GUID,
          "Literal Unicode SDATA or buffer sink ABI");
        completion.Armed=true;
        Need(Slot<StopCall>(np,5)(np,0x123456789abcdef0UL)==0 && completion.Stopped,"AudioStop callback slot");
        Need(Slot<DoneCall>(bp,3)(bp,0x1020304050607080UL,0x76543210)==0
          && completion.Done && completion.DoneFlags==0x76543210,"TextDataDone callback ABI");
        return new Dictionary<string,object> {{"pointer_bytes",IntPtr.Size},{"mode_guard_bytes",16},
          {"mode_unicode",mode.Name},{"mode_guid",enumerator.Selected.ToString("D")},
          {"literal_text",central.Received},{"text_bytes",central.Bytes},{"callbacks",true}};
      } finally {
        if(ep!=IntPtr.Zero) Marshal.Release(ep); if(cp!=IntPtr.Zero) Marshal.Release(cp);
        if(np!=IntPtr.Zero) Marshal.Release(np); if(bp!=IntPtr.Zero) Marshal.Release(bp);
        if(buffer!=IntPtr.Zero) Marshal.FreeHGlobal(buffer); if(text!=IntPtr.Zero) Marshal.FreeCoTaskMem(text);
        GC.KeepAlive(enumerator); GC.KeepAlive(central); GC.KeepAlive(completion);
        CoUninitialize();
      }
    }
    public static object RefuseLocalServer(string marker,string command) {
      Guid clsid=Guid.NewGuid();
      string relative=@"Software\Classes\CLSID\"+clsid.ToString("B");
      using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry32)) {
        using(var old=root.OpenSubKey(relative,false)) Need(old==null,"New owned CLSID collision");
        string value="\""+command+"\" /d /c echo started>\""+marker+"\"";
        using(var key=root.CreateSubKey(relative+@"\LocalServer32")) key.SetValue("",value,RegistryValueKind.String);
        try {
          int initialized=CoInitializeEx(IntPtr.Zero,2); Marshal.ThrowExceptionForHR(initialized);
          bool refused=false; int error=0;
          try {
            var method=typeof(Worker).GetMethod("New",BindingFlags.Static|BindingFlags.NonPublic);
            try { method.Invoke(null,new object[] {clsid}); }
            catch(TargetInvocationException cause) { refused=true; error=cause.InnerException.HResult; }
          } finally { CoUninitialize(); }
          Need(refused && error==unchecked((int)0x80040154),"INPROC-only factory did not refuse LocalServer32");
          Need(!File.Exists(marker),"A local server escaped the owned worker route");
          return new Dictionary<string,object> {{"inproc_refused",true},{"server_started",false}};
        } finally {
          // Delete only the untouched, uniquely owned registration; preserve replacements.
          bool ours=false;
          using(var key=root.OpenSubKey(relative,false))
          using(var local=root.OpenSubKey(relative+@"\LocalServer32",false))
            ours=key!=null && key.ValueCount==0 && key.SubKeyCount==1 && local!=null
              && local.ValueCount==1 && local.SubKeyCount==0 && (string)local.GetValue("")==value;
          if(ours) root.DeleteSubKeyTree(relative);
        }
      }
    }
  }
}
'''


def _native(tmp_path, expression):
    source = tmp_path / 'abi-combined.cs'
    source.write_text(sapi4_worker.CSHARP + '\n' + NATIVE_PROBE, encoding='utf-8', newline='\n')
    path = "'" + str(source).replace("'", "''") + "'"
    script = ("$ErrorActionPreference='Stop';"
        "[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false);"
        "$code=[IO.File]::ReadAllText(" + path + ",[Text.Encoding]::UTF8);"
        "Add-Type -TypeDefinition $code -ReferencedAssemblies System.Web.Extensions.dll,System.Core.dll,System.dll;"
        "$value=" + expression + ";[Console]::Write((ConvertTo-Json -InputObject $value -Compress -Depth 8))")
    command = [_host32(), '-NoLogo', '-NoProfile', '-NonInteractive', '-Sta',
               '-EncodedCommand', base64.b64encode(script.encode('utf-16-le')).decode('ascii')]
    with verified_reader(source):
        result = _run(command, cancelled=lambda: False, timeout=90,
                      cwd=tmp_path, env=offline_environment())
    return json.loads(result.decode('utf-8-sig'))


def test_actual_x86_com_vtables_unicode_and_guid_by_value(tmp_path):
    result = _native(tmp_path, '[Resonance.Sapi4.Tests.NativeProbe]::Roundtrip()')
    assert result == {'pointer_bytes': 4, 'mode_guard_bytes': 16, 'mode_unicode': 'Голос',
        'mode_guid': 'f1234567-89ab-cdef-0123-456789abcdef',
        'literal_text': r'\rst\ <speak>Привіт</speak> 😀',
        'text_bytes': len((r'\rst\ <speak>Привіт</speak> 😀' + '\0').encode('utf-16-le')),
        'callbacks': True}


def test_actual_x86_factory_never_activates_localserver32(tmp_path):
    marker = "'" + str(tmp_path / 'not-started.txt').replace("'", "''") + "'"
    command = "'" + str(_host32().parents[2] / 'cmd.exe').replace("'", "''") + "'"
    # host lives SysWOW64/WindowsPowerShell/v1.0; the marker server is never launched.
    assert Path(_host32().parents[2] / 'cmd.exe').is_file()
    result = _native(tmp_path, '[Resonance.Sapi4.Tests.NativeProbe]::RefuseLocalServer(' + marker + ',' + command + ')')
    assert result == {'inproc_refused': True, 'server_started': False}
    assert not (tmp_path / 'not-started.txt').exists()


def test_clean_windows_runner_reports_missing_sapi4_without_substitution(tmp_path):
    import winreg
    for identity in ('d67c0280-c743-11cd-80e5-00aa003e4b50', 'd4623720-e4b9-11cf-8d56-00a0c9034a7e'):
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, 'CLSID\\{' + identity + '}\\InprocServer32',
                               0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY):
                pytest.fail('This ABI-only gate requires a clean runner; do not execute an unreviewed installed SAPI 4 engine.')
        except FileNotFoundError:
            pass
    with pytest.raises(EngineUnavailable, match='exit code 1'):
        _worker({'operation': 'voices'}, tmp_path)
    raw = (tmp_path / 'failure.json').read_bytes()
    assert len(raw) <= 4096
    detail = json.loads(raw)
    assert detail['protocol'] == sapi4_worker.PROTOCOL and detail['hresult'] == '80040154'
    assert detail['reason'] in sapi4_worker.SAFE_REASONS
    assert not list(tmp_path.glob('*.wav'))

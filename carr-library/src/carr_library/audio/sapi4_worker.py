"""Fixed source for the isolated 32-bit SAPI 4 COM worker.

No voice, SDK redistributable or third-party driver implementation is included.
The script compiled by Windows PowerShell is a constant; document text crosses
the boundary only as bounded JSON stdin. See SAPI4_ABI.md for interface sources.
"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

PROTOCOL = 'carr-sapi4-1'
MAX_REQUEST_BYTES = 1024 * 1024

CSHARP = r'''// Fixed SAPI 4.0 Unicode COM client. ABI facts, not an imported driver implementation.
// See SAPI4_ABI.md for API sources and the distinct engine/ModeID identifiers.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace Resonance.Sapi4 {
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
  public struct Language { public ushort Id; [MarshalAs(UnmanagedType.ByValTStr, SizeConst=64)] public string Dialect; }
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
  public struct Mode {
    public Guid Engine;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=262)] public string Manufacturer;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=262)] public string Product;
    public Guid Id;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=262)] public string Name;
    public Language Language;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=262)] public string Speaker;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=262)] public string Style;
    public ushort Gender, Age;
    public uint Features, Interfaces, EngineFeatures;
  }
  [StructLayout(LayoutKind.Sequential)] public struct Data { public IntPtr Pointer; public uint Bytes; }
  [StructLayout(LayoutKind.Sequential)] public struct FileTime { public uint Low, High; }
  [StructLayout(LayoutKind.Sequential)] struct Message {
    public IntPtr Hwnd; public uint Id; public UIntPtr Wparam; public IntPtr Lparam;
    public uint Time; public int X, Y; public uint Private;
  }
  [ComImport, Guid("6B837B20-4A47-101B-931A-00AA0047BA4F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IEnum {
    [PreserveSig] int Next(uint count, out Mode mode, out uint fetched);
    [PreserveSig] int Skip(uint count);
    [PreserveSig] int Reset();
    [PreserveSig] int Clone(out IEnum other);
    [PreserveSig] int Select(Guid mode, out ICentral central, [MarshalAs(UnmanagedType.IUnknown)] object audio);
  }
  [ComImport, Guid("28016060-4A47-101B-931A-00AA0047BA4F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface ICentral {
    [PreserveSig] int Inject([MarshalAs(UnmanagedType.LPWStr)] string text);
    [PreserveSig] int ModeGet(out Mode mode);
    [PreserveSig] int Phoneme(int charset, uint flags, Data text, out Data phonemes);
    [PreserveSig] int PosnGet(out ulong position);
    [PreserveSig] int TextData(int charset, uint flags, Data text, IntPtr sink, Guid iid);
    [PreserveSig] int ToFileTime(ref ulong position, out FileTime value);
    [PreserveSig] int AudioPause();
    [PreserveSig] int AudioResume();
    [PreserveSig] int AudioReset();
    [PreserveSig] int Register(IntPtr sink, Guid iid, out uint key);
    [PreserveSig] int UnRegister(uint key);
  }
  [ComImport, Guid("1287A280-4A47-101B-931A-00AA0047BA4F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IAttributes {
    [PreserveSig] int PitchGet(out ushort value);
    [PreserveSig] int PitchSet(ushort value);
    [PreserveSig] int RealTimeGet(out uint value);
    [PreserveSig] int RealTimeSet(uint value);
    [PreserveSig] int SpeedGet(out uint value);
    [PreserveSig] int SpeedSet(uint value);
    [PreserveSig] int VolumeGet(out uint value);
    [PreserveSig] int VolumeSet(uint value);
  }
  [ComImport, Guid("FD7C2320-3D6D-11B9-C000-FED6CBA3B1A9"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IAudioFile {
    [PreserveSig] int Register(IntPtr sink);
    [PreserveSig] int Set([MarshalAs(UnmanagedType.LPWStr)] string path, uint id);
    [PreserveSig] int Add([MarshalAs(UnmanagedType.LPWStr)] string path, uint id);
    [PreserveSig] int Flush();
    [PreserveSig] int RealTimeSet(ushort value);
    [PreserveSig] int RealTimeGet(out ushort value);
  }
  [ComVisible(true), Guid("C0FA8F40-4A46-101B-931A-00AA0047BA4F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface INotify {
    [PreserveSig] int AttribChanged(uint attribute);
    [PreserveSig] int AudioStart(ulong position);
    [PreserveSig] int AudioStop(ulong position);
    [PreserveSig] int Visual(ulong position, ushort ipa, ushort engine, uint hints, IntPtr mouth);
  }
  [ComVisible(true), Guid("E4963D40-C743-11CD-80E5-00AA003E4B50"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IBufferNotify {
    [PreserveSig] int TextDataDone(ulong position, uint flags);
    [PreserveSig] int TextDataStarted(ulong position);
    [PreserveSig] int BookMark(ulong position, uint mark);
    [PreserveSig] int WordPosition(ulong position, uint offset);
  }
  [ComVisible(true), ClassInterface(ClassInterfaceType.None)]
  public sealed class Completion : INotify, IBufferNotify {
    public volatile bool Armed, Stopped, Done;
    public uint DoneFlags;
    public int AttribChanged(uint value) { return 0; }
    public int AudioStart(ulong value) { return 0; }
    public int AudioStop(ulong value) { if (Armed) Stopped=true; return 0; }
    public int Visual(ulong p, ushort a, ushort b, uint c, IntPtr d) { return 0; }
    public int TextDataDone(ulong value, uint flags) { if (Armed) { DoneFlags=flags; Done=true; } return 0; }
    public int TextDataStarted(ulong value) { return 0; }
    public int BookMark(ulong value, uint mark) { return 0; }
    public int WordPosition(ulong value, uint offset) { return 0; }
  }

  sealed class WorkerFault : Exception {
    public WorkerFault(string message) : base(message) { }
  }

  public static class Worker {
    public const string Protocol="carr-sapi4-1";
    public const int MaxJson=1048576, MaxText=8000, MaxModules=256;
    public const long MaxPcm=268435456;
    public static readonly Guid Enumerator=new Guid("D67C0280-C743-11CD-80E5-00AA003E4B50");
    public static readonly Guid FileDestination=new Guid("D4623720-E4B9-11CF-8D56-00A0C9034A7E");
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer { MaxJsonLength=MaxJson, RecursionLimit=16 };
    [DllImport("user32.dll", EntryPoint="PeekMessageW", ExactSpelling=true)] static extern bool PeekMessage(out Message message, IntPtr hwnd, uint min, uint max, uint remove);
    [DllImport("user32.dll")] static extern bool TranslateMessage(ref Message message);
    [DllImport("user32.dll", EntryPoint="DispatchMessageW", ExactSpelling=true)] static extern IntPtr DispatchMessage(ref Message message);
    [DllImport("user32.dll", EntryPoint="PostThreadMessageW", ExactSpelling=true, SetLastError=true)]
    static extern bool PostThreadMessage(uint thread, uint message, UIntPtr wparam, IntPtr lparam);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("ole32.dll", ExactSpelling=true)]
    static extern int CoInitializeEx(IntPtr reserved, uint model);
    [DllImport("ole32.dll", ExactSpelling=true)] static extern void CoUninitialize();
    [DllImport("ole32.dll", ExactSpelling=true)]
    static extern int CoCreateInstance(ref Guid clsid, IntPtr outer, uint context, ref Guid iid, out IntPtr result);
    static void Check(int hr) { if (hr<0) Marshal.ThrowExceptionForHR(hr); }
    static void Need(bool value, string message) { if (!value) throw new WorkerFault(message); }
    static Dictionary<string,object> Map(object value) {
      var result=value as Dictionary<string,object>;
      Need(result!=null, "Expected a JSON object."); return result;
    }
    static void Fields(Dictionary<string,object> value, params string[] expected) {
      Need(value.Count==expected.Length && expected.All(value.ContainsKey), "Unexpected request fields.");
    }
    static string Text(object value, int maximum, bool nonempty) {
      var text=value as string;
      Need(text!=null && text.Length<=maximum && (!nonempty || text.Trim().Length>0)
        && text.IndexOf('\0')<0, "Invalid text field.");
      new UTF8Encoding(false,true).GetBytes(text); return text;
    }
    static long Integer(object value, long minimum, long maximum) {
      Need(value is int || value is long || value is uint, "Expected an integer.");
      long number=Convert.ToInt64(value, CultureInfo.InvariantCulture);
      Need(number>=minimum && number<=maximum, "Integer outside its bound."); return number;
    }
    static string Local(string value) {
      Need(value.Length<=32700 && Path.IsPathRooted(value) && !value.StartsWith(@"\\")
        && !value.StartsWith("//") && value.IndexOf(':',2)<0, "Expected an absolute local path.");
      string full=Path.GetFullPath(value);
      Need(String.Equals(full,value,StringComparison.OrdinalIgnoreCase), "Path must be canonical.");
      return full;
    }
    public static Dictionary<string,object> FileRecord(string path) {
      path=Local(path);
      var original=new FileInfo(path);
      Need(original.Exists && (original.Attributes&(FileAttributes.Directory|FileAttributes.ReparsePoint))==0,
        "Runtime file is not regular.");
      string parent=Path.GetDirectoryName(path);
      while (!String.IsNullOrEmpty(parent)) {
        Need((File.GetAttributes(parent)&FileAttributes.ReparsePoint)==0, "Runtime parent is a reparse point.");
        parent=Path.GetDirectoryName(parent);
      }
      long size=original.Length; DateTime stamp=original.LastWriteTimeUtc;
      Need(size>0 && size<=2147483648L, "Runtime file exceeds its bound.");
      string digest;
      using (var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read))
      using (var hash=SHA256.Create()) {
        Need(stream.Length==size, "Runtime file changed.");
        digest=BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
      }
      var after=new FileInfo(path);
      Need(after.Exists && after.Length==size && after.LastWriteTimeUtc==stamp
        && (after.Attributes&FileAttributes.ReparsePoint)==0, "Runtime file changed.");
      return new Dictionary<string,object> {{"path",path},{"bytes",size},{"sha256",digest}};
    }
    static void VerifyRecords(object value) {
      var rows=value as object[];
      Need(rows!=null && rows.Length>=1 && rows.Length<=MaxModules, "Runtime inventory is missing or oversized.");
      var paths=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
      foreach (object item in rows) {
        var row=Map(item); Fields(row,"path","bytes","sha256");
        string path=Local(Text(row["path"],32700,true));
        Need(paths.Add(path), "Duplicate runtime path.");
        var actual=FileRecord(path);
        Need(Integer(row["bytes"],1,2147483648L)==(long)actual["bytes"]
          && Text(row["sha256"],64,true)==(string)actual["sha256"], "Runtime file changed.");
      }
    }
    public static List<Dictionary<string,object>> Modules() {
      // Warm the OS hashing provider before capturing the admitted native module set.
      using(var current=Process.GetCurrentProcess()) FileRecord(current.MainModule.FileName);
      var names=new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
      string compiledClient=typeof(Worker).Assembly.Location;
      using (var process=Process.GetCurrentProcess()) {
        foreach (ProcessModule module in process.Modules) {
          string path=module.FileName;
          // CLR's in-memory assembly is the fixed, source-hashed client itself.
          if (path=="RefEmit_InMemoryManifestModule"
            || (!String.IsNullOrEmpty(compiledClient) && String.Equals(path,compiledClient,StringComparison.OrdinalIgnoreCase))) continue;
          names.Add(Local(path));
          Need(names.Count<=MaxModules, "Too many loaded runtime modules.");
        }
      }
      return names.Select(FileRecord).ToList();
    }
    static void AdmittedModules(object expected, object registrations, string voiceRoot) {
      var allowed=new Dictionary<string,Dictionary<string,object>>(StringComparer.OrdinalIgnoreCase);
      foreach(object item in (object[])expected) {
        var row=Map(item); allowed.Add((string)row["path"],row);
      }
      var loaded=Modules();
      RequireOrigins(loaded,registrations,voiceRoot);
      foreach(var actual in loaded) {
        Dictionary<string,object> row;
        Need(allowed.TryGetValue((string)actual["path"],out row)
          && (string)actual["sha256"]==(string)row["sha256"]
          && (long)actual["bytes"]==Integer(row["bytes"],1,2147483648L),
          "A loaded module is outside the locally verified runtime.");
      }
    }
    static void RequireOrigins(List<Dictionary<string,object>> loaded, object registrations, string voiceRoot) {
      var rows=registrations as object[];
      if(rows==null) rows=((IEnumerable<Dictionary<string,object>>)registrations).Cast<object>().ToArray();
      foreach(object item in rows) {
        var expected=Map(item);
        Need(loaded.Any(actual=>String.Equals((string)actual["path"],(string)expected["path"],StringComparison.OrdinalIgnoreCase)
          && (long)actual["bytes"]==Integer(expected["bytes"],1,2147483648L)
          && (string)actual["sha256"]==(string)expected["sha256"]),
          "A registered SAPI 4 runtime DLL is not loaded in the owned process.");
      }
      string prefix=Local(voiceRoot).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
      Need(loaded.Any(row=>((string)row["path"]).StartsWith(prefix,StringComparison.OrdinalIgnoreCase)),
        "The selected voice folder contains no loaded engine module.");
    }
    static string Server(Guid clsid) {
      using(var root=RegistryKey.OpenBaseKey(RegistryHive.ClassesRoot,RegistryView.Registry32))
      using(var key=root.OpenSubKey(@"CLSID\"+clsid.ToString("B")+@"\InprocServer32",false)) {
        Need(key!=null, "The selected 32-bit COM registration is missing.");
        string path=key.GetValue(null,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
        path=Text(path,32700,true);
        path=Environment.ExpandEnvironmentVariables(path);
        if (path.Length>1 && path[0]=='"' && path[path.Length-1]=='"') path=path.Substring(1,path.Length-2);
        return Local(path);
      }
    }
    static List<Dictionary<string,object>> Registrations() {
      return new[] {Enumerator,FileDestination}.Select(g=> {
        var row=FileRecord(Server(g)); row.Add("clsid",g.ToString("D")); return row;
      }).ToList();
    }
    static void AdmittedRegistrations(object expected) {
      var rows=expected as object[];
      Need(rows!=null && rows.Length==2, "Expected both SAPI 4 runtime registrations.");
      var current=Registrations();
      for(int i=0;i<2;i++) {
        var row=Map(rows[i]); Fields(row,"clsid","path","bytes","sha256");
        Need(Text(row["clsid"],36,true)==(string)current[i]["clsid"]
          && String.Equals(Text(row["path"],32700,true),(string)current[i]["path"],StringComparison.OrdinalIgnoreCase)
          && Integer(row["bytes"],1,2147483648L)==(long)current[i]["bytes"]
          && Text(row["sha256"],64,true)==(string)current[i]["sha256"],
          "A SAPI 4 COM registration changed.");
      }
    }
    static Dictionary<string,object> Describe(Mode mode) {
      Need(mode.Id!=Guid.Empty && mode.Engine!=Guid.Empty, "A voice has an empty identity.");
      string language=CultureInfo.GetCultureInfo(mode.Language.Id).Name;
      Need(!String.IsNullOrEmpty(language), "A voice has no explicit language.");
      return new Dictionary<string,object> {
        {"mode_id",mode.Id.ToString("D")},{"engine_id",mode.Engine.ToString("D")},
        {"name",Text(mode.Name,261,true)},{"manufacturer",Text(mode.Manufacturer,261,false)},
        {"product",Text(mode.Product,261,false)},{"speaker",Text(mode.Speaker,261,false)},
        {"style",Text(mode.Style,261,false)},{"dialect",Text(mode.Language.Dialect,63,false)},
        {"language",language},{"lcid",(int)mode.Language.Id},{"gender",(int)mode.Gender},
        {"age",(int)mode.Age},{"features",(long)mode.Features},{"interfaces",(long)mode.Interfaces},
        {"engine_features",(long)mode.EngineFeatures}
      };
    }
    static void SameMode(Mode current, object expected) {
      var actual=Describe(current); var row=Map(expected);
      Need(actual.Count==row.Count && actual.Keys.All(row.ContainsKey), "Voice descriptor fields changed.");
      foreach(var pair in actual) {
        if(pair.Value is string) Need(pair.Value.Equals(row[pair.Key]), "The selected voice identity changed.");
        else Need(Convert.ToInt64(pair.Value)==Integer(row[pair.Key],0,UInt32.MaxValue),
          "The selected voice attributes changed.");
      }
    }
    static object New(Guid clsid) {
      Guid iid=new Guid("00000000-0000-0000-C000-000000000046");
      IntPtr pointer=IntPtr.Zero;
      Check(CoCreateInstance(ref clsid,IntPtr.Zero,1,ref iid,out pointer)); // CLSCTX_INPROC_SERVER only.
      Need(pointer!=IntPtr.Zero,"The SAPI 4 in-process factory returned no interface.");
      try { return Marshal.GetObjectForIUnknown(pointer); }
      finally { Marshal.Release(pointer); }
    }
    static void Release(object value) { if(value!=null && Marshal.IsComObject(value)) Marshal.FinalReleaseComObject(value); }
    static List<Dictionary<string,object>> Voices() {
      IEnum enumerator=null;
      try {
        enumerator=(IEnum)New(Enumerator);
        var rows=new List<Dictionary<string,object>>(); var seen=new HashSet<Guid>();
        while(true) {
          Mode mode; uint fetched; int hr=enumerator.Next(1,out mode,out fetched); Check(hr);
          if(fetched==0) { Need(hr==1,"Invalid end of voice enumeration."); break; }
          Need(hr==0 && fetched==1 && rows.Count<256 && seen.Add(mode.Id), "Invalid or oversized voice enumeration.");
          rows.Add(Describe(mode));
        }
        return rows;
      } finally { Release(enumerator); }
    }
    static Dictionary<string,object> Defaults(IAttributes attributes, Mode mode) {
      var result=new Dictionary<string,object>();
      uint speed, volume; ushort pitch;
      if((mode.Features&4)!=0) { Check(attributes.SpeedGet(out speed)); Need(speed>0,"Invalid native speed."); result.Add("rate",speed); }
      if((mode.Features&8)!=0) { Check(attributes.PitchGet(out pitch)); Need(pitch>0,"Invalid native pitch."); result.Add("pitch",(int)pitch); }
      if((mode.Features&2)!=0) { Check(attributes.VolumeGet(out volume)); result.Add("volume",UInt32.MaxValue); }
      return result;
    }
    static void Controls(IAttributes attributes, Mode mode, Dictionary<string,object> values) {
      var supported=new List<string>();
      if((mode.Features&4)!=0) supported.Add("rate");
      if((mode.Features&8)!=0) supported.Add("pitch");
      if((mode.Features&2)!=0) supported.Add("volume");
      Fields(values,supported.ToArray());
      uint speed, volume; ushort pitch;
      if(values.ContainsKey("rate")) {
        uint value=(uint)Integer(values["rate"],1,UInt32.MaxValue);
        Check(attributes.SpeedSet(value)); Check(attributes.SpeedGet(out speed));
        Need(speed==value,"The engine did not apply the requested speech rate.");
      }
      if(values.ContainsKey("pitch")) {
        ushort value=(ushort)Integer(values["pitch"],1,UInt16.MaxValue);
        Check(attributes.PitchSet(value)); Check(attributes.PitchGet(out pitch));
        Need(pitch==value,"The engine did not apply the requested speech pitch.");
      }
      if(values.ContainsKey("volume")) {
        uint value=(uint)Integer(values["volume"],0,UInt32.MaxValue);
        Check(attributes.VolumeSet(value)); Check(attributes.VolumeGet(out volume));
        Need(volume==value,"The engine did not apply the requested speech volume.");
      }
    }
    static Dictionary<string,object> Render(Dictionary<string,object> request, bool probe) {
      Fields(request,"protocol","operation","mode","text","output","controls","runtime","registrations","voice_root");
      string text=Text(request["text"],MaxText,true), output=Local(Text(request["output"],32700,true));
      Need(Path.GetFileName(output)=="speech.wav" && !File.Exists(output) && !Directory.Exists(output)
        && Directory.Exists(Path.GetDirectoryName(output)), "Choose a new private speech WAV.");
      Need((File.GetAttributes(Path.GetDirectoryName(output))&FileAttributes.ReparsePoint)==0,
        "Speech output directory is a reparse point.");
      string voiceRoot=Local(Text(request["voice_root"],32700,true));
      Need(Directory.Exists(voiceRoot),"The selected voice directory is unavailable.");
      var requestedMode=Map(request["mode"]);
      Guid selected=new Guid(Text(requestedMode["mode_id"],36,true));
      Need(selected!=Guid.Empty, "Choose a concrete voice ModeID.");
      if(!probe) { VerifyRecords(request["runtime"]); AdmittedRegistrations(request["registrations"]); }
      else {
        Need(request["runtime"]==null && request["registrations"]==null
          && Map(request["controls"]).Count==0,"A probe cannot impersonate a verified runtime.");
      }
      IEnum enumerator=null; ICentral central=null; IAudioFile audio=null;
      var signal=new Completion(); uint registration=0; bool registered=false;
      IntPtr notify=IntPtr.Zero, buffer=IntPtr.Zero, memory=IntPtr.Zero;
      try {
        enumerator=(IEnum)New(Enumerator); audio=(IAudioFile)New(FileDestination);
        Check(enumerator.Select(selected,out central,audio));
        Mode current; Check(central.ModeGet(out current)); SameMode(current,request["mode"]);
        Check(audio.Set(output,1));
        IAttributes attributes=(IAttributes)central;
        var controls=probe ? Defaults(attributes,current) : Map(request["controls"]);
        Controls(attributes,current,controls);
        notify=Marshal.GetComInterfaceForObject(signal,typeof(INotify));
        buffer=Marshal.GetComInterfaceForObject(signal,typeof(IBufferNotify));
        Check(central.Register(notify,typeof(INotify).GUID,out registration)); registered=true;
        memory=Marshal.StringToCoTaskMemUni(text);
        var data=new Data { Pointer=memory, Bytes=checked((uint)((text.Length+1)*2)) };
        if(!probe) AdmittedModules(request["runtime"],request["registrations"],voiceRoot);
        else RequireOrigins(Modules(),Registrations(),voiceRoot);
        signal.Armed=true;
        // CHARSET_TEXT=0, flags=0: backslash commands and markup stay literal text.
        Check(central.TextData(0,0,data,buffer,typeof(IBufferNotify).GUID));
        var clock=Stopwatch.StartNew();
        while(!signal.Done || !signal.Stopped) {
          Need(clock.ElapsedMilliseconds<240000,"SAPI 4 synthesis timed out.");
          if(File.Exists(output)) Need(new FileInfo(output).Length<=MaxPcm+4096,"SAPI 4 PCM byte budget exceeded.");
          Message message;
          while(PeekMessage(out message,IntPtr.Zero,0,0,1)) {
            Need(message.Id!=0x12,"The SAPI 4 message loop was stopped.");
            TranslateMessage(ref message); DispatchMessage(ref message);
          }
          Thread.Sleep(5);
        }
        // TTSBNS_ABORTED=1 is never a completed render.
        Need((signal.DoneFlags&1)==0,"SAPI 4 aborted its text buffer.");
        Check(audio.Flush());
        Check(central.ModeGet(out current)); SameMode(current,request["mode"]);
        if(!probe) { VerifyRecords(request["runtime"]); AdmittedRegistrations(request["registrations"]); AdmittedModules(request["runtime"],request["registrations"],voiceRoot); }
        var runtime=Modules(); var registrations=Registrations();
        var file=new FileInfo(output);
        Need(file.Exists && file.Length>44 && file.Length<=MaxPcm+4096
          && (file.Attributes&FileAttributes.ReparsePoint)==0,"SAPI 4 did not finish a bounded WAV.");
        return new Dictionary<string,object> {{"complete",true},{"mode",Describe(current)},
          {"controls",controls},{"runtime",runtime},{"registrations",registrations}};
      } finally {
        signal.Armed=false;
        if(central!=null) {
          try { central.AudioReset(); } catch { }
          if(registered) { try { central.UnRegister(registration); } catch { } }
        }
        Release(central); Release(audio); Release(enumerator);
        if(buffer!=IntPtr.Zero) Marshal.Release(buffer);
        if(notify!=IntPtr.Zero) Marshal.Release(notify);
        if(memory!=IntPtr.Zero) Marshal.FreeCoTaskMem(memory);
        GC.KeepAlive(signal);
        // Parent owns the private staging directory and cleans failed output after family shutdown.
      }
    }
    static bool MessageRoundtrip() {
      Need(Marshal.SizeOf(typeof(Message))==32
        && (int)Marshal.OffsetOf(typeof(Message),"Private")==28, "Win32 MSG ABI differs.");
      Message value;
      const uint marker=0x8000+0x431;
      // Create this owned STA thread's queue, then exercise the real Unicode APIs.
      PeekMessage(out value,IntPtr.Zero,marker,marker,0);
      Need(PostThreadMessage(GetCurrentThreadId(),marker,new UIntPtr(0x12345678),new IntPtr(0x23456789)),
        "Could not post the ABI probe message.");
      Need(PeekMessage(out value,IntPtr.Zero,marker,marker,1)
        && value.Hwnd==IntPtr.Zero && value.Id==marker
        && value.Wparam.ToUInt32()==0x12345678 && value.Lparam.ToInt32()==0x23456789,
        "The native MSG roundtrip changed its fields.");
      TranslateMessage(ref value); DispatchMessage(ref value);
      Need(!PeekMessage(out value,IntPtr.Zero,marker,marker,1), "The ABI probe message was not removed.");
      return true;
    }
    public static object Abi() {
      return new Dictionary<string,object> {
        {"pointer_bytes",IntPtr.Size},{"language_bytes",Marshal.SizeOf(typeof(Language))},
        {"message_bytes",Marshal.SizeOf(typeof(Message))},{"message_private_offset",(int)Marshal.OffsetOf(typeof(Message),"Private")},
        {"message_roundtrip",MessageRoundtrip()},
        {"mode_bytes",Marshal.SizeOf(typeof(Mode))},{"data_bytes",Marshal.SizeOf(typeof(Data))},
        {"mode_id_offset",(int)Marshal.OffsetOf(typeof(Mode),"Id")},
        {"language_offset",(int)Marshal.OffsetOf(typeof(Mode),"Language")},
        {"features_offset",(int)Marshal.OffsetOf(typeof(Mode),"Features")},
        {"interfaces",new[] {typeof(IEnum),typeof(ICentral),typeof(IAttributes),typeof(IAudioFile),typeof(INotify),typeof(IBufferNotify)}
          .ToDictionary(t=>t.Name,t=>(object)new Dictionary<string,object> {
            {"iid",t.GUID.ToString("D")},{"methods",t.GetMethods().OrderBy(m=>m.MetadataToken).Select(m=>m.Name).ToArray()}})}
      };
    }
    public static int Main() {
      bool initialized=false;
      try {
        Need(IntPtr.Size==4 && Environment.OSVersion.Platform==PlatformID.Win32NT
          && Thread.CurrentThread.GetApartmentState()==ApartmentState.STA,
          "SAPI 4 requires the fixed 32-bit Windows host.");
        Check(CoInitializeEx(IntPtr.Zero,2)); initialized=true; // COINIT_APARTMENTTHREADED.
        Console.OutputEncoding=new UTF8Encoding(false,true);
        string raw;
        using(var input=Console.OpenStandardInput())
        using(var captured=new MemoryStream()) {
          var block=new byte[8192]; int count;
          while((count=input.Read(block,0,block.Length))>0) {
            Need(captured.Length+count<=MaxJson,"SAPI 4 request exceeds its byte budget.");
            captured.Write(block,0,count);
          }
          raw=new UTF8Encoding(false,true).GetString(captured.ToArray());
        }
        var request=Map(Json.DeserializeObject(raw));
        Need(request.ContainsKey("protocol") && (string)request["protocol"]==Protocol,"Unsupported SAPI 4 protocol.");
        string operation=Text(request["operation"],16,true);
        object result;
        if(operation=="abi") { Fields(request,"protocol","operation"); result=Abi(); }
        else if(operation=="voices") { Fields(request,"protocol","operation"); result=Voices(); }
        else if(operation=="probe" || operation=="render") result=Render(request,operation=="probe");
        else throw new InvalidOperationException("Unsupported SAPI 4 operation.");
        string reply=Json.Serialize(new Dictionary<string,object>{{"protocol",Protocol},{"architecture",32},{"operation",operation},{"result",result}});
        Need(new UTF8Encoding(false,true).GetByteCount(reply)<=MaxJson,"SAPI 4 response exceeds its byte budget.");
        Console.Write(reply); return 0;
      } catch(Exception error) {
        // Only fixed first-party reason strings are exposed. Never echo a driver
        // exception, source text, registry values or personal paths.
        string reason=error is WorkerFault ? error.Message
          : "The installed SAPI 4 provider failed. Recheck the selected voice and runtime.";
        string hr=error.HResult.ToString("X8",CultureInfo.InvariantCulture);
        try {
          string report=Json.Serialize(new Dictionary<string,object> {
            {"protocol",Protocol},{"reason",reason},{"hresult",hr}});
          using(var output=new FileStream(Path.Combine(Environment.CurrentDirectory,"failure.json"),
                    FileMode.CreateNew,FileAccess.Write,FileShare.None))
          using(var writer=new StreamWriter(output,new UTF8Encoding(false,true))) writer.Write(report);
        } catch { }
        Console.Error.Write("SAPI 4 operation failed (HRESULT "+hr+").");
        return 1;
      } finally { if(initialized) CoUninitialize(); }
    }
  }
}
'''

SOURCE_SHA256 = hashlib.sha256(CSHARP.encode('utf-8')).hexdigest()
SAFE_REASONS = frozenset((
    "A SAPI 4 COM registration changed.",
    "A loaded module is outside the locally verified runtime.",
    "A probe cannot impersonate a verified runtime.",
    "A registered SAPI 4 runtime DLL is not loaded in the owned process.",
    "A voice has an empty identity.",
    "A voice has no explicit language.",
    "Choose a concrete voice ModeID.",
    "Choose a new private speech WAV.",
    "Could not post the ABI probe message.",
    "Duplicate runtime path.",
    "Expected a JSON object.",
    "Expected an absolute local path.",
    "Expected an integer.",
    "Expected both SAPI 4 runtime registrations.",
    "Integer outside its bound.",
    "Invalid end of voice enumeration.",
    "Invalid native pitch.",
    "Invalid native speed.",
    "Invalid or oversized voice enumeration.",
    "Invalid text field.",
    "Path must be canonical.",
    "Runtime file changed.",
    "Runtime file exceeds its bound.",
    "Runtime file is not regular.",
    "Runtime inventory is missing or oversized.",
    "Runtime parent is a reparse point.",
    "SAPI 4 PCM byte budget exceeded.",
    "SAPI 4 aborted its text buffer.",
    "SAPI 4 did not finish a bounded WAV.",
    "SAPI 4 request exceeds its byte budget.",
    "SAPI 4 requires the fixed 32-bit Windows host.",
    "SAPI 4 response exceeds its byte budget.",
    "SAPI 4 synthesis timed out.",
    "Speech output directory is a reparse point.",
    "The ABI probe message was not removed.",
    "The SAPI 4 in-process factory returned no interface.",
    "The SAPI 4 message loop was stopped.",
    "The engine did not apply the requested speech pitch.",
    "The engine did not apply the requested speech rate.",
    "The engine did not apply the requested speech volume.",
    "The installed SAPI 4 provider failed. Recheck the selected voice and runtime.",
    "The native MSG roundtrip changed its fields.",
    "The selected 32-bit COM registration is missing.",
    "The selected voice attributes changed.",
    "The selected voice directory is unavailable.",
    "The selected voice folder contains no loaded engine module.",
    "The selected voice identity changed.",
    "Too many loaded runtime modules.",
    "Unexpected request fields.",
    "Unsupported SAPI 4 operation.",
    "Unsupported SAPI 4 protocol.",
    "Voice descriptor fields changed.",
    "Win32 MSG ABI differs.",
))

def command(host, source_path):
    """The generated source path is the only interpolated value, never speech."""
    source = str(Path(source_path))
    if not Path(source).is_absolute() or any(char in source for char in '\x00\r\n'):
        raise ValueError('The fixed SAPI 4 worker needs an absolute private source path.')
    quoted = "'" + source.replace("'", "''") + "'"
    script = (
        "$ErrorActionPreference='Stop';"
        "[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false);"
        "$s=[IO.File]::Open(" + quoted + ",[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read);"
        "try {"
        "if($s.Length -gt 131072){throw 'Worker source budget'};"
        "$h=[Security.Cryptography.SHA256]::Create();"
        "try{$d=([BitConverter]::ToString($h.ComputeHash($s))).Replace('-','').ToLowerInvariant()}"
        "finally{$h.Dispose()};"
        "if($d -cne '" + SOURCE_SHA256 + "'){throw 'Worker source changed'};"
        "$s.Position=0;"
        "$r=New-Object IO.StreamReader($s,(New-Object Text.UTF8Encoding($false,$true)));"
        "$code=$r.ReadToEnd();"
        "Add-Type -TypeDefinition $code -Language CSharp -ReferencedAssemblies System.Web.Extensions.dll,System.Core.dll,System.dll;"
        "}finally{$s.Dispose()};"
        "[Environment]::Exit([Resonance.Sapi4.Worker]::Main())"
    )
    return [str(host), '-NoLogo', '-NoProfile', '-NonInteractive', '-Sta',
            '-EncodedCommand', base64.b64encode(script.encode('utf-16-le')).decode('ascii')]

"""Bounded read-only UIA observation of one owned native confirmation.

TaskDialog text can live in virtual DirectUI elements without child HWNDs.
The separate MTA process lets the application's real GUI loop service UIA.
No expected body, profile data, button action or modal result enters the helper.
"""
import base64
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryFile
from time import monotonic


MAX_NODES = 128
MAX_TEXT_UNITS = 32768
MAX_RECEIPT_BYTES = 262144


_UIA_TEXT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$stage = 'assemblies'
try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class ReadOnlyDialogOwner {
    [DllImport("user32.dll")]
    public static extern IntPtr GetWindow(IntPtr window, uint command);
}
'@
    $stage = 'dialog_identity'
    $dialog = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]([long]$request.hwnd))
    $current = $dialog.Current
    if ($current.ProcessId -ne $request.pid -or $current.Name -cne $request.title -or
            $current.NativeWindowHandle -ne $request.hwnd -or $current.ClassName -ne '#32770' -or
            -not $current.IsEnabled -or $current.IsOffscreen) {
        throw 'The accessible dialog identity changed'
    }
    $stage = 'owner_chain'
    $seen = @{}
    $owned = $false
    $parent = [ReadOnlyDialogOwner]::GetWindow([IntPtr]([long]$request.hwnd), 4)
    for ($depth = 0; $parent -ne [IntPtr]::Zero -and $depth -lt 32; $depth++) {
        $value = $parent.ToInt64()
        if ($seen.ContainsKey($value)) { break }
        $seen[$value] = $true
        if ($value -eq $request.owner) { $owned = $true; break }
        $parent = [ReadOnlyDialogOwner]::GetWindow($parent, 4)
    }
    if (-not $owned) { throw 'The accessible dialog owner changed' }
    $stage = 'text_lookup'
    $elements = $dialog.FindAll([System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    if ($elements.Count -gt 128) { throw 'Too many accessible dialog elements' }
    $rows = @()
    $units = 0
    foreach ($element in $elements) {
        $info = $element.Current
        if ($info.ProcessId -ne $request.pid) { throw 'A dialog element changed process' }
        $name = [string]$info.Name
        $units += $name.Length
        if ($units -gt 32768) { throw 'Accessible dialog text exceeded its bound' }
        $rows += @{
            pid=[long]$info.ProcessId; hwnd=[long]$info.NativeWindowHandle
            type=[int]$info.ControlType.Id; name=$name
            enabled=[bool]$info.IsEnabled; offscreen=[bool]$info.IsOffscreen
        }
    }
    @{
        status='NATIVE_DIALOG_TEXT'; method='UIA_Name'; pid=[long]$current.ProcessId
        hwnd=[long]$current.NativeWindowHandle; owner=[long]$request.owner
        title=[string]$current.Name; class=[string]$current.ClassName
        enabled=[bool]$current.IsEnabled; offscreen=[bool]$current.IsOffscreen
        text_units=[long]$units; elements=@($rows)
    } | ConvertTo-Json -Depth 4 -Compress
    exit 0
} catch {
    @{
        status='UIA_TEXT_FAILURE'; pid=[long]$request.pid; hwnd=[long]$request.hwnd
        owner=[long]$request.owner; stage=$stage; hresult=[int]$_.Exception.HResult
    } | ConvertTo-Json -Compress
    exit 1
}
"""


def admit_dialog_text(output, request):
    """Admit actual observed names; never insert expected review body text."""
    if type(output) is not bytes or len(output) > MAX_RECEIPT_BYTES:
        raise AssertionError('Owned accessible text receipt exceeded its bound')
    try:
        value = json.loads(output.decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise AssertionError('Invalid owned accessible text receipt') from None
    expected = dict(status='NATIVE_DIALOG_TEXT', method='UIA_Name',
                    pid=request['pid'], hwnd=request['hwnd'], owner=request['owner'],
                    title=request['title'], **{'class': '#32770'}, enabled=True, offscreen=False)
    if (type(value) is not dict or set(value) != {*expected, 'text_units', 'elements'}
            or any(type(value.get(key)) is not type(item) or value[key] != item
                   for key, item in expected.items())
            or type(value['elements']) is not list or len(value['elements']) > MAX_NODES
            or type(value['text_units']) is not int):
        raise AssertionError('Owned accessible text receipt does not match the dialog')
    units, names = 0, []
    for row in value['elements']:
        if (type(row) is not dict
                or set(row) != {'pid', 'hwnd', 'type', 'name', 'enabled', 'offscreen'}
                or type(row['pid']) is not int or row['pid'] != request['pid']
                or type(row['hwnd']) is not int or row['hwnd'] < 0
                or type(row['type']) is not int or not 50000 <= row['type'] <= 50100
                or type(row['name']) is not str
                or type(row['enabled']) is not bool or type(row['offscreen']) is not bool):
            raise AssertionError('Invalid owned accessible text element')
        units += len(row['name'].encode('utf-16-le', errors='surrogatepass')) // 2
        if units > MAX_TEXT_UNITS:
            raise AssertionError('Owned accessible dialog text exceeded its bound')
        if not row['offscreen']:
            names.append(row['name'])
    if units != value['text_units']:
        raise AssertionError('Owned accessible text length does not match the receipt')
    return value, '\n'.join(names)


class AccessibleDialogText:
    """One read-only helper, polled without blocking the real GUI event loop."""

    def __init__(self, *, pid, hwnd, owner, title):
        self.request = dict(pid=pid, hwnd=hwnd, owner=owner, title=title)
        if (any(type(value) is not int or value <= 0 for value in (pid, hwnd, owner))
                or type(title) is not str or not title or len(title) > 1024):
            raise AssertionError('Invalid owned accessible dialog identity')
        payload = base64.b64encode(json.dumps(self.request).encode('utf-8')).decode('ascii')
        program = ("$request = ConvertFrom-Json ([Text.Encoding]::UTF8.GetString("
                   "[Convert]::FromBase64String('" + payload + "')))\n" + _UIA_TEXT)
        encoded = base64.b64encode(program.encode('utf-16-le')).decode('ascii')
        executable = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        # File-backed output cannot fill a pipe and deadlock a completed reader.
        # The helper itself bounds nodes/text; admission also bounds bytes.
        self.output, self.error = TemporaryFile(), TemporaryFile()
        self.process = None
        self.result = None
        self.deadline = monotonic() + 8
        try:
            self.process = subprocess.Popen(
                [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Mta',
                 '-EncodedCommand', encoded], stdin=subprocess.DEVNULL,
                stdout=self.output, stderr=self.error,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            if self.process is not None and self.process.poll() is None:
                self.process.kill()  # Only this bounded read-only helper, never the app.
                self.process.wait(timeout=1)
        finally:
            self.output.close()
            self.error.close()

    def poll(self):
        if self.result is not None:
            return self.result
        if self.process.poll() is None:
            if monotonic() >= self.deadline:
                self.close()
                raise AssertionError('Owned accessible text lookup exceeded eight seconds')
            return None
        self.output.seek(0)
        output = self.output.read(MAX_RECEIPT_BYTES + 1)
        if self.process.returncode:
            self.error.seek(0)
            error = self.error.read(8192).decode('utf-8', errors='replace')
            raise AssertionError('Owned accessible text observation failed: '
                                 + output[:8192].decode('utf-8-sig', errors='replace') + error)
        self.result = admit_dialog_text(output, self.request)
        return self.result

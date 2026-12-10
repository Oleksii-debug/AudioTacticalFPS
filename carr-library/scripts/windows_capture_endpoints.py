"""Read-only eCapture topology and DirectShow/WinMM identity observation.

Only the separate qualification harness uses this helper. It never opens an
input, changes defaults or permissions, or selects by a friendly device name.
The existing render helper owns the COM ABI, pointers, apartment and cleanup.

Primary contracts:
https://learn.microsoft.com/windows/win32/directshow/selecting-a-capture-device
https://learn.microsoft.com/windows/win32/coreaudio/device-roles-for-legacy-windows-multimedia-applications
https://ffmpeg.org/doxygen/trunk/dshow_8c_source.html (dshow_cycle_devices)
"""
from __future__ import annotations

import ctypes as C
from dataclasses import asdict
import os
import threading
import time

import windows_render_endpoints as topology

PVOID, DWORD, HRESULT = topology.PVOID, topology.DWORD, topology.HRESULT
GUID = topology._GUID
require = topology.require
CLSID_DEVENUM = GUID.parse('62be5d10-60eb-11d0-bd3b-00a0c911ce86')
IID_DEVENUM = GUID.parse('29840822-5b84-11d0-bd3b-00a0c911ce86')
CLSID_AUDIO_INPUT = GUID.parse('33d9a762-90c8-11d0-bd43-00a0c911ce86')
IID_PROPERTY_BAG = GUID.parse('55272a00-42cb-11ce-8135-00aa004bb851')
FUNCTION_INSTANCE_ID = 2065
FUNCTION_INSTANCE_ID_SIZE = 2066


class _VariantValue(C.Union):
    _fields_ = [('signed', C.c_int32), ('pointer', PVOID), ('extent', C.c_ubyte * 16)]


class _Variant(C.Structure):
    _fields_ = [('vt', C.c_uint16), ('reserved', C.c_uint16 * 3), ('value', _VariantValue)]


def dshow_alternative(display_name):
    """The one documented FFmpeg transformation, never a partial-name match."""
    topology._text(display_name, 'DirectShow moniker')
    require(display_name.startswith('@device:'), 'The native moniker is not a device moniker.')
    return display_name.replace(':', '_')


class _CaptureNative(topology._Native):
    def __init__(self, library, winmm, automation, **kwargs):
        super().__init__(library, **kwargs)
        self.winmm, self.automation = winmm, automation
        library.CreateBindCtx.argtypes = [DWORD, C.POINTER(PVOID)]
        library.CreateBindCtx.restype = HRESULT
        automation.VariantClear.argtypes = [C.POINTER(_Variant)]
        automation.VariantClear.restype = HRESULT
        winmm.waveInGetNumDevs.argtypes, winmm.waveInGetNumDevs.restype = [], DWORD
        winmm.waveInMessage.argtypes = [PVOID, DWORD, C.c_size_t, C.c_size_t]
        winmm.waveInMessage.restype = DWORD

    def row(self, enumerator, device):
        state = self.state(device)
        endpoint_id = self.string('IMMDevice.GetId',
            lambda out: self.call(device, 5, [C.POINTER(PVOID)], out))
        with self.pointer('IMMEndpoint.QueryInterface',
                lambda out: self.call(device, 0, [C.POINTER(GUID), C.POINTER(PVOID)],
                                      C.byref(topology.IID_ENDPOINT), out)) as endpoint:
            flow = HRESULT()
            topology._hr(self.call(endpoint, 3, [C.POINTER(HRESULT)], C.byref(flow)), 'GetDataFlow')
            require(flow.value == 1, 'An enumerated input is not eCapture.')
        with self.pointer('IMMDevice.Activate(IDeviceTopology)',
                lambda out: self.call(device, 3, [C.POINTER(GUID), DWORD, PVOID, C.POINTER(PVOID)],
                                      C.byref(topology.IID_TOPOLOGY), 23, None, out)) as owner:
            count = DWORD()
            topology._hr(self.call(owner, 3, [C.POINTER(DWORD)], C.byref(count)), 'GetConnectorCount')
            require(count.value == 1, 'The capture endpoint needs its single native connector.')
            with self.pointer('IDeviceTopology.GetConnector',
                    lambda out: self.call(owner, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as connector:
                adapter_id = self.string('IConnector.GetDeviceIdConnectedTo',
                    lambda out: self.call(connector, 10, [C.POINTER(PVOID)], out))
        with self.pointer('IMMDeviceEnumerator.GetDevice(adapter)',
                lambda out: self.call(enumerator, 5, [C.c_wchar_p, C.POINTER(PVOID)], adapter_id, out)) as adapter:
            actual = self.string('Adapter.GetId',
                lambda out: self.call(adapter, 5, [C.POINTER(PVOID)], out))
            require(actual == adapter_id, 'The capture adapter changed during resolution.')
            with self.pointer('Adapter.OpenPropertyStore',
                    lambda out: self.call(adapter, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as properties:
                instance = self.instance_id(properties)
        with self.pointer('Endpoint.OpenPropertyStore',
                lambda out: self.call(device, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as properties:
            factor = self.form_factor(properties)
        require(self.state(device) == state, 'The capture endpoint state changed.')
        return dict(endpoint_id=endpoint_id, adapter_device_id=adapter_id,
                    adapter_instance_id=instance, state=state, data_flow='eCapture',
                    connector_count=1, form_factor=factor)

    def endpoints(self, enumerator):
        rows = []
        with self.pointer('EnumAudioEndpoints(eCapture)',
                lambda out: self.call(enumerator, 3, [HRESULT, DWORD, C.POINTER(PVOID)], 1, 1, out)) as collection:
            count = DWORD()
            topology._hr(self.call(collection, 3, [C.POINTER(DWORD)], C.byref(count)), 'GetCount')
            require(count.value <= topology.MAX_ENDPOINTS, 'The capture inventory exceeds its bound.')
            for index in range(count.value):
                with self.pointer('IMMDeviceCollection.Item',
                        lambda out: self.call(collection, 4, [DWORD, C.POINTER(PVOID)], index, out)) as device:
                    rows.append(self.row(enumerator, device))
        require(len({row['endpoint_id'] for row in rows}) == len(rows), 'Duplicate capture endpoint IDs.')
        return sorted(rows, key=lambda row: row['endpoint_id'])

    def wavein_string(self, index, size_message, value_message, size, maximum):
        self.check()
        code = self.winmm.waveInMessage(PVOID(index), size_message, C.addressof(size), 0)
        self.check()
        require(code == 0, 'waveInMessage identity-size query failed: ' + str(code))
        require(4 <= size.value <= maximum and size.value % 2 == 0, 'Invalid waveIn identity byte extent.')
        raw = C.create_string_buffer(size.value)
        C.memset(C.addressof(raw), 0xff, size.value)
        code = self.winmm.waveInMessage(PVOID(index), value_message, C.addressof(raw), size.value)
        self.check()
        require(code == 0 and raw.raw[-2:] == b'\0\0', 'The native waveIn identity is absent or unterminated.')
        return topology._text(raw.raw[:-2].decode('utf-16-le', 'strict'), 'waveIn identity')

    def wavein_rows(self):
        from carr_library.audio.playback_devices import DRV_QUERYDEVICEINTERFACE, DRV_QUERYDEVICEINTERFACESIZE
        count = self.winmm.waveInGetNumDevs()
        self.check()
        require(0 < count <= 128, 'No bounded native waveIn inventory is available.')
        result = []
        for index in range(count):
            result.append(dict(index=index,
                interface=self.wavein_string(index, DRV_QUERYDEVICEINTERFACESIZE,
                    DRV_QUERYDEVICEINTERFACE, DWORD(0xffffffff), 8192),
                endpoint_id=self.wavein_string(index, FUNCTION_INSTANCE_ID_SIZE,
                    FUNCTION_INSTANCE_ID, C.c_size_t(0), 4096)))
        require(self.winmm.waveInGetNumDevs() == count, 'The waveIn inventory changed during observation.')
        require(len({row['endpoint_id'].casefold() for row in result}) == len(result),
                'The native waveIn endpoint identities are ambiguous.')
        return result

    def wavein_property(self, bag):
        value, primary = _Variant(), None
        try:
            code = self.call(bag, 3, [C.c_wchar_p, C.POINTER(_Variant), PVOID],
                             'WaveInID', C.byref(value), None)
            # Some DirectShow devices are not waveIn wrappers. They are reported
            # without a binding and cannot be selected by this qualification.
            if code < 0:
                return dict(hresult=code & 0xffffffff, wave_in_id=None)
            require(code == 0 and value.vt == 3 and 0 <= value.value.signed < 128,
                    'DirectShow WaveInID is not a bounded VT_I4 device ID.')
            return dict(hresult=0, wave_in_id=value.value.signed)
        except BaseException as error:
            primary = error
            raise
        finally:
            topology._cleanup(primary, 'WaveInID VariantClear',
                lambda: topology._hr(self.automation.VariantClear(C.byref(value)), 'VariantClear'))

    def monikers(self):
        result = []
        with self.pointer('CoCreateInstance(ICreateDevEnum)',
                lambda out: self.library.CoCreateInstance(C.byref(CLSID_DEVENUM), None, 1,
                    C.byref(IID_DEVENUM), out)) as system:
            with self.pointer('CreateClassEnumerator(AudioInput)',
                    lambda out: self.call(system, 3, [C.POINTER(GUID), C.POINTER(PVOID), DWORD],
                        C.byref(CLSID_AUDIO_INPUT), out, 0)) as collection:
                with self.pointer('CreateBindCtx', lambda out: self.library.CreateBindCtx(0, out)) as context:
                    for _ in range(129):
                        moniker, fetched, primary = PVOID(), DWORD(), None
                        try:
                            code = self.call(collection, 3, [DWORD, C.POINTER(PVOID), C.POINTER(DWORD)],
                                             1, C.byref(moniker), C.byref(fetched))
                            if code == 1:
                                require(not moniker.value and fetched.value == 0, 'Malformed end of moniker enumeration.')
                                break
                            require(code == 0 and moniker.value and fetched.value == 1,
                                    'DirectShow moniker enumeration failed.')
                            require(len(result) < 128, 'The DirectShow moniker inventory exceeds its bound.')
                            display = self.string('IMoniker.GetDisplayName',
                                lambda out: self.call(moniker, 20, [PVOID, PVOID, C.POINTER(PVOID)], context, None, out))
                            with self.pointer('IMoniker.BindToStorage',
                                    lambda out: self.call(moniker, 9, [PVOID, PVOID, C.POINTER(GUID), C.POINTER(PVOID)],
                                        None, None, C.byref(IID_PROPERTY_BAG), out)) as bag:
                                result.append(dict(display_name=display, alternative=dshow_alternative(display),
                                                   **self.wavein_property(bag)))
                        except BaseException as error:
                            primary = error
                            raise
                        finally:
                            if moniker.value:
                                topology._cleanup(primary, 'IMoniker.Release', lambda: self.release(moniker))
        require(len({row['alternative'] for row in result}) == len(result), 'Ambiguous DirectShow alternatives.')
        return sorted(result, key=lambda row: row['alternative'])

    def snapshot(self, enumerator):
        return dict(endpoints=self.endpoints(enumerator), wavein=self.wavein_rows(), monikers=self.monikers())


def observe_capture_inputs():
    """Two equal complete native observations on one bounded MTA owner."""
    require(os.name == 'nt' and C.sizeof(PVOID) == 8, 'Input observation requires actual x64 Windows.')
    require(C.sizeof(GUID) == 16 and C.sizeof(topology._PropertyKey) == 20
            and C.sizeof(topology._PropVariant) == 24 and topology._PropVariant.value.offset == 8
            and C.sizeof(_Variant) == 24 and _Variant.value.offset == 8, 'Native property ABI mismatch.')
    outcome, deadline = {}, time.monotonic() + topology.MAX_SECONDS
    def run():
        try:
            remaining = deadline - time.monotonic()
            require(remaining > 0, 'The input observer expired before COM initialization.')
            owner = _CaptureNative(topology._system_library(), C.WinDLL('winmm.dll', winmode=0x0800),
                C.WinDLL('oleaut32.dll', winmode=0x0800), timeout=min(remaining, topology.MAX_SECONDS))
            outcome['rows'] = owner.observe()
        except BaseException as error:
            outcome['error'] = error
    worker = threading.Thread(target=run, name='res04-capture-topology', daemon=True)
    worker.start()
    worker.join(topology.MAX_SECONDS + topology.CLEANUP_WAIT_SECONDS)
    if worker.is_alive():
        raise topology.InventoryCleanupPending('The capture topology owner did not retire; stop this probe process.')
    if 'error' in outcome:
        raise outcome['error']
    require('rows' in outcome, 'The capture topology owner produced no complete result.')
    return dict(observation_passes=2, cleanup='OWNED_RESOURCES_CLOSED', **outcome['rows'])


def select_input(devices, observation, adapter_instance_id):
    """Join complete native identities; a display name grants no authority."""
    require(observation.get('observation_passes') == 2
            and observation.get('cleanup') == 'OWNED_RESOURCES_CLOSED', 'Input observation is incomplete.')
    endpoint_rows = observation['endpoints']
    waves, monikers = observation['wavein'], observation['monikers']
    require(0 < len(devices) <= 128 and len(endpoint_rows) <= 64
            and 0 < len(waves) <= 128 and len(monikers) <= 128, 'Input inventories are unbounded.')
    require(len({item.id for item in devices}) == len(devices), 'Duplicate RecordingService device IDs.')
    require(len({row['index'] for row in waves}) == len(waves)
            and len({row['endpoint_id'].casefold() for row in waves}) == len(waves), 'Ambiguous waveIn inventory.')
    require(len({row['endpoint_id'].casefold() for row in endpoint_rows}) == len(endpoint_rows)
            and len({row['alternative'] for row in monikers}) == len(monikers), 'Ambiguous native input identity.')
    matches = []
    for device in devices:
        selected_moniker = None
        if device.backend == 'dshow':
            rows = [row for row in monikers if row['alternative'] == device.alternative
                    and row['hresult'] == 0 and type(row['wave_in_id']) is int]
            if len(rows) != 1:
                continue
            selected_moniker = rows[0]
            bound = [row for row in waves if row['index'] == selected_moniker['wave_in_id']]
        elif device.backend == 'winmm':
            bound = [row for row in waves if row['interface'] == device.alternative]
        else:
            continue
        if len(bound) != 1:
            continue
        endpoints = [row for row in endpoint_rows
            if row['endpoint_id'].casefold() == bound[0]['endpoint_id'].casefold()
            and row['adapter_instance_id'] == adapter_instance_id
            and row['data_flow'] == 'eCapture' and row['state'] == 1 and row['connector_count'] == 1]
        if len(endpoints) == 1:
            matches.append(dict(device=asdict(device), wavein=bound[0], endpoint=endpoints[0], moniker=selected_moniker))
    require(len(matches) == 1, 'Exactly one discovered microphone must bind to the complete owned adapter; found '
            + str(len(matches)) + '. No name or default fallback is permitted.')
    return matches[0]

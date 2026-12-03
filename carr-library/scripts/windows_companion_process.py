"""Native Windows loopback ownership for already owned companion processes.

The caller retains the existing product process-family owner and its own model
readiness contract. These helpers never start, find-by-name or terminate a process.
"""
from __future__ import annotations

import ctypes
import os
import socket
import struct


def listener_owners(port):
    """Read actual Windows IPv4 LISTEN ownership, without finding or killing PIDs."""
    if os.name != "nt":
        raise RuntimeError("Native TCP ownership requires Windows.")
    from ctypes import wintypes
    api = ctypes.WinDLL("iphlpapi", use_last_error=True).GetExtendedTcpTable
    api.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.BOOL,
                    wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    api.restype = wintypes.ULONG
    size = wintypes.ULONG(0)
    error = api(None, ctypes.byref(size), False, socket.AF_INET, 3, 0)
    if error not in (0, 122):
        raise OSError(error, "Cannot read native TCP ownership.")
    for _ in range(3):
        if not 4 <= size.value <= 4 * 1024**2:
            raise ValueError("The native TCP table exceeds its allowance.")
        buffer = ctypes.create_string_buffer(size.value)
        error = api(buffer, ctypes.byref(size), False, socket.AF_INET, 3, 0)
        if error == 122:
            continue
        if error:
            raise OSError(error, "Cannot read native TCP ownership.")
        count = struct.unpack_from("<I", buffer)[0]
        if count > 65536 or 4 + count * 24 > len(buffer):
            raise ValueError("The native TCP ownership table is incomplete.")
        result = set()
        for index in range(count):
            offset = 4 + index * 24
            state, address, local_port, _remote, _remote_port, pid = struct.unpack_from("<6I", buffer, offset)
            if state == 2 and socket.ntohs(local_port & 0xFFFF) == port:
                result.add((socket.inet_ntoa(struct.pack("<I", address)), pid))
        return result
    raise RuntimeError("The native TCP ownership table did not stabilize.")


def refuse_occupied_port(port):
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Use an explicit local unprivileged port.")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        if os.name == "nt":
            reservation.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        reservation.bind(("127.0.0.1", port))

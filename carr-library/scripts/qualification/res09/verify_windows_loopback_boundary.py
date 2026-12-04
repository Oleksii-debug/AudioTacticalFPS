"""Require exactly non-loopback IPv4 plus all IPv6 in a Windows firewall readback.

NetSecurity accepts prefix, IPv4 netmask, individual-address and range notation:
https://learn.microsoft.com/powershell/module/netsecurity/new-netfirewallrule
Only numeric addresses are admitted here; symbolic firewall keywords are refused.
This source qualification helper changes no firewall rule and starts no model.
"""
from __future__ import annotations

import ipaddress
import json
import sys

MAX_INPUT_BYTES = 16 * 1024
MAX_ADDRESSES = 64
MAX_ADDRESS_CHARS = 128
APPROVED_INTERVALS = {
    4: ((0, int(ipaddress.IPv4Address('126.255.255.255'))),
        (int(ipaddress.IPv4Address('128.0.0.0')), (1 << 32) - 1)),
    6: ((0, (1 << 128) - 1),),
}


def _interval(value):
    if (type(value) is not str or not 0 < len(value) <= MAX_ADDRESS_CHARS
            or not value.isascii() or any(character.isspace() for character in value)
            or '%' in value):
        raise ValueError('Expected one bounded numeric address, subnet or range.')
    if '-' in value:
        if value.count('-') != 1 or '/' in value:
            raise ValueError('Invalid numeric address range.')
        start, finish = (ipaddress.ip_address(part) for part in value.split('-'))
        if start.version != finish.version or int(start) > int(finish):
            raise ValueError('Address range changes family or is reversed.')
        return start.version, int(start), int(finish)
    if '/' in value:
        if value.count('/') != 1:
            raise ValueError('Invalid subnet.')
        address, mask = value.split('/')
        address = ipaddress.ip_address(address)
        if mask.isdecimal():
            prefix = int(mask)
        elif address.version == 4:
            netmask = int(ipaddress.IPv4Address(mask))
            inverse = ((1 << 32) - 1) ^ netmask
            if inverse & (inverse + 1):
                raise ValueError('IPv4 netmask must contain contiguous leading ones.')
            prefix = netmask.bit_count()
        else:
            raise ValueError('IPv6 requires a numeric prefix length.')
        if not 0 <= prefix <= address.max_prefixlen:
            raise ValueError('Subnet prefix is outside its address family.')
        network = ipaddress.ip_network(str(address) + '/' + str(prefix), strict=False)
        return network.version, int(network.network_address), int(network.broadcast_address)
    address = ipaddress.ip_address(value)
    return address.version, int(address), int(address)


def canonical_intervals(addresses):
    if type(addresses) is not list or not 0 < len(addresses) <= MAX_ADDRESSES:
        raise ValueError('Expected a bounded nonempty address list.')
    families = {4: [], 6: []}
    for address in addresses:
        version, start, finish = _interval(address)
        families[version].append((start, finish))
    result = {}
    for version, intervals in families.items():
        merged = []
        for start, finish in sorted(intervals):
            if merged and start <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], finish))
            else:
                merged.append((start, finish))
        result[version] = tuple(merged)
    return result


def require_exact_boundary(expected, observed):
    expected_set = canonical_intervals(expected)
    observed_set = canonical_intervals(observed)
    if expected_set != APPROVED_INTERVALS:
        raise ValueError('The requested boundary differs from the approved non-loopback set.')
    if observed_set != APPROVED_INTERVALS:
        raise ValueError('The observed boundary differs from the approved non-loopback set.')
    return {
        'status': 'PASS',
        'scope': 'Exact numeric address-set equality; no rule, executable or model claim.',
        'intervals': {
            'ipv' + str(version): [[str(ipaddress.ip_address(start) if version == 4
                                      else ipaddress.IPv6Address(start)),
                                    str(ipaddress.ip_address(finish) if version == 4
                                      else ipaddress.IPv6Address(finish))]
                                   for start, finish in intervals]
            for version, intervals in observed_set.items()
        },
    }


def _object(pairs):
    value = {}
    for name, item in pairs:
        if name in value:
            raise ValueError('Duplicate address-observation JSON field.')
        value[name] = item
    return value


def read_observation(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_INPUT_BYTES:
        raise ValueError('Address observation exceeds its byte budget.')
    value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_object)
    if type(value) is not dict or set(value) != {'expected', 'observed'}:
        raise ValueError('Unexpected address-observation schema.')
    return value


def main(incoming=None, outgoing=None):
    incoming = incoming or sys.stdin.buffer
    outgoing = outgoing or sys.stdout
    try:
        value = read_observation(incoming.read(MAX_INPUT_BYTES + 1))
        result = require_exact_boundary(value['expected'], value['observed'])
    except (ValueError, TypeError, UnicodeError) as error:
        print(json.dumps({'status': 'FAIL', 'error': str(error)}, sort_keys=True), file=outgoing)
        return 1
    print(json.dumps(result, sort_keys=True), file=outgoing)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

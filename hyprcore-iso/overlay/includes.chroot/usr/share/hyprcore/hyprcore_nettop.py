#!/usr/bin/env python3
"""Per-process / per-host network activity probe for hyprCore Settings.

Inspired by nettop (GPL-3): capture TCP/UDP with libpcap, map local sockets
to PIDs via /proc, emit JSON snapshots for the Settings UI.

Usage:
  python3 hyprcore_nettop.py probe [--interval 2] [--no-resolve] [--filter-zero]
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import socket
import struct
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

SOCKET_RE = re.compile(r"^socket:\[(\d+)\]$")

# Aggregates for the current interval (reset after each snapshot).
_lock = threading.Lock()
_by_pid: dict[int, dict[str, Any]] = {}
_packets = 0
_skipped = 0
_unmapped_recv = 0
_unmapped_sent = 0
_local_ips: set[str] = set()
_name_cache: dict[str, str] = {}
_resolve = True
_stop = threading.Event()


def _human_cmd(pid: int) -> str:
    try:
        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        comm = ""
    base = ""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        parts = [p.decode("utf-8", "replace") for p in raw.split(b"\0") if p]
        if parts:
            base = os.path.basename(parts[0])
    except OSError:
        pass
    label = comm or base or f"[{pid}]"
    return label[:72]


def _refresh_local_ips() -> None:
    ips: set[str] = {"127.0.0.1", "::1"}
    try:
        import psutil

        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family in (socket.AF_INET, socket.AF_INET6) and a.address:
                    ips.add(a.address.split("%", 1)[0])
    except Exception:
        # Fallback: hostname resolution
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                ips.add(info[4][0].split("%", 1)[0])
        except OSError:
            pass
    with _lock:
        _local_ips.clear()
        _local_ips.update(ips)


def _parse_hex_ip(hex_s: str) -> str:
    # /proc/net/{tcp,udp}{,6} stores addresses as little-endian hex words.
    if len(hex_s) == 8:
        return socket.inet_ntoa(struct.pack("<I", int(hex_s, 16)))
    if len(hex_s) == 32:
        raw = b"".join(struct.pack("<I", int(hex_s[i : i + 8], 16)) for i in range(0, 32, 8))
        return socket.inet_ntop(socket.AF_INET6, raw)
    raise ValueError(hex_s)


def _inode_to_pid() -> dict[int, int]:
    out: dict[int, int] = {}
    try:
        pids = [int(p.name) for p in Path("/proc").iterdir() if p.name.isdigit()]
    except OSError:
        return out
    for pid in pids:
        fd_dir = Path(f"/proc/{pid}/fd")
        try:
            entries = list(fd_dir.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                target = os.readlink(entry)
            except OSError:
                continue
            m = SOCKET_RE.match(target)
            if not m:
                continue
            inode = int(m.group(1))
            out.setdefault(inode, pid)
    return out


def _load_socket_table() -> dict[tuple[str, int, str], list[int]]:
    """Map (local_ip, local_port, proto) -> [inode, ...]."""
    table: dict[tuple[str, int, str], list[int]] = defaultdict(list)
    for proto, v6 in (("tcp", False), ("tcp", True), ("udp", False), ("udp", True)):
        path = Path(f"/proc/net/{proto}{'6' if v6 else ''}")
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            cols = line.split()
            if len(cols) < 10:
                continue
            try:
                lip_s, lport_s = cols[1].split(":")
                lip = _parse_hex_ip(lip_s)
                lport = int(lport_s, 16)
                inode = int(cols[9])
            except (ValueError, IndexError):
                continue
            if inode <= 0:
                continue
            # Normalize IPv4-mapped IPv6
            try:
                ip_obj = ipaddress.ip_address(lip)
                if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
                    lip = str(ip_obj.ipv4_mapped)
            except ValueError:
                pass
            table[(lip, lport, proto)].append(inode)
            if lip in ("0.0.0.0", "::"):
                table[("*", lport, proto)].append(inode)
    return table


def _lookup_pid(
    local_ip: str,
    local_port: int,
    proto: str,
    sock_table: dict[tuple[str, int, str], list[int]],
    inode_map: dict[int, int],
) -> int:
    for key in ((local_ip, local_port, proto), ("*", local_port, proto)):
        for inode in sock_table.get(key, ()):
            pid = inode_map.get(inode)
            if pid is not None:
                return pid
    return 0


def _host_label(ip: str) -> str:
    if not _resolve:
        return ip
    cached = _name_cache.get(ip)
    if cached is not None:
        return cached
    try:
        name = socket.getnameinfo((ip, 0), socket.NI_NAMEREQD)[0]
    except (socket.gaierror, OSError, socket.herror):
        name = ip
    _name_cache[ip] = name
    return name


def _acct(pid: int, cmd: str, remote: str, recv: int, sent: int) -> None:
    with _lock:
        slot = _by_pid.get(pid)
        if slot is None:
            slot = {"pid": pid, "cmd": cmd, "recv": 0, "sent": 0, "hosts": defaultdict(lambda: {"recv": 0, "sent": 0})}
            _by_pid[pid] = slot
        slot["recv"] += recv
        slot["sent"] += sent
        host = slot["hosts"][remote]
        host["recv"] += recv
        host["sent"] += sent


def _is_local(ip: str) -> bool:
    with _lock:
        return ip in _local_ips


def _handle_flow(src: str, dst: str, sport: int, dport: int, length: int, proto: str,
                 sock_table, inode_map) -> None:
    global _unmapped_recv, _unmapped_sent
    src_local = _is_local(src)
    dst_local = _is_local(dst)
    if src_local and not dst_local:
        local_ip, local_port, remote, sent, recv = src, sport, dst, length, 0
    elif dst_local and not src_local:
        local_ip, local_port, remote, sent, recv = dst, dport, src, 0, length
    else:
        # Loopback / undetermined — still try sport side as local
        if src_local and dst_local:
            local_ip, local_port, remote, sent, recv = src, sport, dst, length, 0
        else:
            return
    pid = _lookup_pid(local_ip, local_port, proto, sock_table, inode_map)
    if pid == 0:
        with _lock:
            if recv:
                _unmapped_recv += recv
            if sent:
                _unmapped_sent += sent
        cmd = "kernel"
    else:
        cmd = _human_cmd(pid)
    _acct(pid, cmd, remote, recv, sent)


def _parse_ipv4(data: bytes, offset: int) -> tuple[str, str, int, int, str, int] | None:
    if len(data) < offset + 20:
        return None
    ver_ihl = data[offset]
    if (ver_ihl >> 4) != 4:
        return None
    ihl = (ver_ihl & 0x0F) * 4
    if ihl < 20 or len(data) < offset + ihl:
        return None
    total_len = struct.unpack("!H", data[offset + 2 : offset + 4])[0]
    proto_n = data[offset + 9]
    src = socket.inet_ntoa(data[offset + 12 : offset + 16])
    dst = socket.inet_ntoa(data[offset + 16 : offset + 20])
    payload = offset + ihl
    if proto_n == 6 and len(data) >= payload + 4:
        sport, dport = struct.unpack("!HH", data[payload : payload + 4])
        return src, dst, sport, dport, "tcp", total_len or (len(data) - offset)
    if proto_n == 17 and len(data) >= payload + 4:
        sport, dport = struct.unpack("!HH", data[payload : payload + 4])
        return src, dst, sport, dport, "udp", total_len or (len(data) - offset)
    return None


def _parse_ipv6(data: bytes, offset: int) -> tuple[str, str, int, int, str, int] | None:
    if len(data) < offset + 40:
        return None
    if (data[offset] >> 4) != 6:
        return None
    payload_len = struct.unpack("!H", data[offset + 4 : offset + 6])[0]
    next_hdr = data[offset + 6]
    src = socket.inet_ntop(socket.AF_INET6, data[offset + 8 : offset + 24])
    dst = socket.inet_ntop(socket.AF_INET6, data[offset + 24 : offset + 40])
    payload = offset + 40
    # Skip a few common extension headers
    for _ in range(6):
        if next_hdr in (0, 43, 60) and len(data) >= payload + 2:
            hdr_len = (data[payload + 1] + 1) * 8
            next_hdr = data[payload]
            payload += hdr_len
            continue
        if next_hdr == 44 and len(data) >= payload + 8:
            next_hdr = data[payload]
            payload += 8
            continue
        break
    length = 40 + payload_len
    if next_hdr == 6 and len(data) >= payload + 4:
        sport, dport = struct.unpack("!HH", data[payload : payload + 4])
        return src, dst, sport, dport, "tcp", length
    if next_hdr == 17 and len(data) >= payload + 4:
        sport, dport = struct.unpack("!HH", data[payload : payload + 4])
        return src, dst, sport, dport, "udp", length
    return None


def _decode_packet(pkt: bytes, dlt: int) -> tuple[str, str, int, int, str, int] | None:
    import pcapy

    if dlt == pcapy.DLT_EN10MB:
        if len(pkt) < 14:
            return None
        ethertype = struct.unpack("!H", pkt[12:14])[0]
        if ethertype == 0x0800:
            return _parse_ipv4(pkt, 14)
        if ethertype == 0x86DD:
            return _parse_ipv6(pkt, 14)
        if ethertype == 0x8100 and len(pkt) >= 18:
            ethertype = struct.unpack("!H", pkt[16:18])[0]
            if ethertype == 0x0800:
                return _parse_ipv4(pkt, 18)
            if ethertype == 0x86DD:
                return _parse_ipv6(pkt, 18)
        return None
    if dlt == pcapy.DLT_LINUX_SLL:
        if len(pkt) < 16:
            return None
        proto = struct.unpack("!H", pkt[14:16])[0]
        if proto == 0x0800:
            return _parse_ipv4(pkt, 16)
        if proto == 0x86DD:
            return _parse_ipv6(pkt, 16)
        return None
    if dlt == pcapy.DLT_RAW:
        if not pkt:
            return None
        ver = pkt[0] >> 4
        if ver == 4:
            return _parse_ipv4(pkt, 0)
        if ver == 6:
            return _parse_ipv6(pkt, 0)
    return None


def _capture_loop(iface: str) -> None:
    global _packets, _skipped
    import pcapy

    try:
        cap = pcapy.open_live(iface, 65535, 1, 250)
    except Exception as exc:
        print(json.dumps({"error": f"open_live({iface}): {exc}"}), flush=True)
        _stop.set()
        return
    try:
        cap.setfilter("tcp or udp")
    except Exception:
        pass
    dlt = cap.datalink()
    sock_table = _load_socket_table()
    inode_map = _inode_to_pid()
    last_map = time.monotonic()

    while not _stop.is_set():
        now = time.monotonic()
        if now - last_map >= 1.0:
            sock_table = _load_socket_table()
            inode_map = _inode_to_pid()
            last_map = now
        try:
            hdr, pkt = cap.next()
        except Exception:
            continue
        if hdr is None or not pkt:
            continue
        with _lock:
            _packets += 1
        decoded = _decode_packet(bytes(pkt), dlt)
        if not decoded:
            with _lock:
                _skipped += 1
            continue
        src, dst, sport, dport, proto, length = decoded
        _handle_flow(src, dst, sport, dport, length, proto, sock_table, inode_map)


def _snapshot(filter_zero: bool) -> dict[str, Any]:
    with _lock:
        procs = []
        for pid, slot in _by_pid.items():
            recv, sent = slot["recv"], slot["sent"]
            if filter_zero and (recv + sent) == 0:
                continue
            hosts = []
            for hip, h in slot["hosts"].items():
                if filter_zero and (h["recv"] + h["sent"]) == 0:
                    continue
                hosts.append(
                    {
                        "host": hip,
                        "name": _host_label(hip),
                        "recv": h["recv"],
                        "sent": h["sent"],
                    }
                )
            hosts.sort(key=lambda h: h["recv"] + h["sent"], reverse=True)
            procs.append(
                {
                    "pid": pid,
                    "cmd": slot["cmd"],
                    "recv": recv,
                    "sent": sent,
                    "hosts": hosts,
                }
            )
        procs.sort(key=lambda p: p["recv"] + p["sent"], reverse=True)
        snap = {
            "procs": procs,
            "stats": {
                "packets": _packets,
                "skipped": _skipped,
                "unmapped_recv": _unmapped_recv,
                "unmapped_sent": _unmapped_sent,
            },
        }
        _by_pid.clear()
        # keep counters cumulative for header, or reset? Reset interval totals in procs;
        # keep packet counters cumulative for the session.
    return snap


def run_probe(interval: float, resolve: bool, filter_zero: bool, iface: str) -> int:
    global _resolve
    _resolve = resolve
    try:
        import pcapy  # noqa: F401
    except ImportError:
        print(json.dumps({"error": "python3-pcapy is not installed"}), flush=True)
        return 2

    _refresh_local_ips()
    thr = threading.Thread(target=_capture_loop, args=(iface,), daemon=True)
    thr.start()
    try:
        while not _stop.is_set():
            time.sleep(max(0.5, interval))
            _refresh_local_ips()
            snap = _snapshot(filter_zero)
            snap["interval_s"] = interval
            print(json.dumps(snap, separators=(",", ":")), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        _stop.set()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="hyprCore network activity probe")
    sub = parser.add_subparsers(dest="cmd", required=True)
    probe = sub.add_parser("probe", help="Emit JSON snapshots on stdout")
    probe.add_argument("--interval", type=float, default=2.0)
    probe.add_argument("--no-resolve", action="store_true")
    probe.add_argument("--filter-zero", action="store_true")
    probe.add_argument("--interface", default="any")
    args = parser.parse_args(argv)
    if args.cmd == "probe":
        return run_probe(
            interval=args.interval,
            resolve=not args.no_resolve,
            filter_zero=args.filter_zero,
            iface=args.interface,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

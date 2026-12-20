"""A fake Fortress/LuxPower inverter: a real Modbus TCP server with realistic registers."""
from __future__ import annotations

import asyncio

import struct

UNIT = 1

# Realistic snapshot of a split-phase hybrid inverter with two batteries.
INPUT_SNAPSHOT: dict[int, int] = {
    0: 0x14,            # On-grid: PV + battery
    1: 3601, 2: 3550, 3: 0,   # PV voltages x10
    4: 532,             # battery voltage x10 -> 53.2 V
    5: (97 << 8) | 85,  # SOH 97, SOC 85
    7: 2400, 8: 1900, 9: 0,   # PV power W
    10: 0, 11: 1300,    # charge / discharge W
    12: 2401, 13: 65535, 14: 0,  # grid V x10 (S is 0xFFFF -> invalid)
    15: 5999,           # 59.99 Hz
    16: 3100, 17: 0, 18: 1290, 19: 998,
    24: 2950, 26: 0, 27: 0,
    28: 112, 29: 87, 31: 350, 33: 120, 34: 80, 36: 15, 37: 22,
    38: 3900, 39: 3900,
    # lifetime totals (u32 low word first, x10)
    40: 0x1234, 41: 0x0001,       # pv1 total = (1<<16 | 0x1234)/10
    42: 3000, 43: 0,              # pv2 total = 300.0 kWh
    44: 0, 45: 0,                 # pv3 total = 0.0 kWh
    46: 5000, 56: 100, 58: 250,
    60: 0, 61: 0, 62: 1 << 0, 63: 0,  # warning: battery comm failure (bit0)
    64: 41, 65: 38, 66: 39, 67: 25,
    69: (86400 * 3 + 120) & 0xFFFF, 70: (86400 * 3 + 120) >> 16,  # u32, low word first
    77: 0,
    81: 10000, 82: 10000, 83: 576, 84: 480,
    96: 2, 97: 210, 98: (65536 - 130), 101: 3340, 102: 3331, 103: 265, 104: 241, 106: 42,
    193: 1202, 194: 1199, 201: 0, 202: 0, 203: 410, 204: 395,   # US split-phase legs
    170: 3050, 171: 211, 172: 90000 & 0xFFFF, 173: 90000 >> 16,
}

HOLDING_SNAPSHOT: dict[int, int] = {
    21: (1 << 7) | (1 << 15),   # AC charge on, feed-in on
    64: 100, 65: 100, 66: 50, 67: 100,
    68: (30 << 8) | 22, 69: (0 << 8) | 6,      # AC charge slot 1: 22:30 -> 06:00
    82: 25, 83: 20,
    84: 0, 85: 0,
    99: 576, 100: 440, 101: 140, 102: 140,
    105: 10, 125: 20, 144: 552,
    160: 20, 161: 100, 176: 12000,
}


def _battery_block(serial: str, soc: int, voltage_cv: int = 5320, amps_dA: int = 130) -> dict[int, int]:
    regs = [0] * 30
    regs[2] = 0xC002
    regs[3] = 105          # Ah
    regs[4] = 210
    regs[5] = 1000
    regs[6] = 1000
    regs[8] = voltage_cv
    regs[9] = amps_dA & 0xFFFF
    regs[10] = (99 << 8) | soc
    regs[11] = 17
    regs[12] = 265
    regs[13] = 241
    regs[14] = 3350
    regs[15] = 3330
    regs[18] = (1 << 8) | 7
    padded = serial.ljust(14, "\x00").encode("ascii")
    for i in range(7):
        regs[19 + i] = padded[2 * i] | (padded[2 * i + 1] << 8)
    return regs


class FakeInverter:
    """Minimal Modbus-TCP server. Registers missing from a map answer with
    exception 2 (illegal data address), exactly like a real inverter does."""

    def __init__(self, batteries: int = 2, unsupported_input: tuple[range, ...] = ()) -> None:
        self.input: dict[int, int] = {a: 0 for a in range(0, 240)}
        self.input.update(INPUT_SNAPSHOT)
        self.holding: dict[int, int] = {a: 0 for a in range(0, 200)}
        self.holding.update(HOLDING_SNAPSHOT)
        for rng in unsupported_input:
            for a in rng:
                self.input.pop(a, None)
        self.batteries = batteries
        for i in range(batteries):
            for off, val in enumerate(_battery_block(f"FP{i:02d}ABC123", 80 + i)):
                self.input[5000 + 30 * i + off] = val
        self.writes: list[tuple[int, int]] = []
        self.requests: list[tuple[int, int, int]] = []  # (function, address, count)
        self.unit = UNIT
        self.reject_writes = False
        self.drop_next = 0      # close the socket instead of answering N requests
        self.silent = False     # swallow requests (timeout)
        self.port = 0
        self._server: asyncio.AbstractServer | None = None
        self._writers: set[asyncio.StreamWriter] = set()

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            for writer in list(self._writers):
                writer.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), 2)
            except asyncio.TimeoutError:  # pragma: no cover
                pass

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.add(writer)
        try:
            while True:
                header = await reader.readexactly(7)
                tid, _pid, length, unit = struct.unpack(">HHHB", header)
                pdu = await reader.readexactly(length - 1)
                fc = pdu[0]
                if self.silent:
                    continue
                if self.drop_next > 0:
                    self.drop_next -= 1
                    writer.close()
                    return
                if unit != self.unit:
                    continue  # real devices ignore other unit ids
                body = self._respond(fc, pdu[1:])
                writer.write(struct.pack(">HHHB", tid, 0, len(body) + 1, unit) + body)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionResetError):
            pass
        finally:
            self._writers.discard(writer)
            writer.close()

    def _respond(self, fc: int, data: bytes) -> bytes:
        if fc in (3, 4):
            address, count = struct.unpack(">HH", data[:4])
            self.requests.append((fc, address, count))
            table = self.holding if fc == 3 else self.input
            assert all(0 <= v <= 0xFFFF for v in table.values()), 'fixture holds a value that is not a 16-bit register'
            if count < 1 or count > 125:
                return bytes([fc | 0x80, 3])
            if any(a not in table for a in range(address, address + count)):
                return bytes([fc | 0x80, 2])
            regs = b"".join(struct.pack(">H", table[a]) for a in range(address, address + count))
            return bytes([fc, len(regs)]) + regs
        if fc == 6:
            address, value = struct.unpack(">HH", data[:4])
            if self.reject_writes or address not in self.holding:
                return bytes([fc | 0x80, 2])
            self.holding[address] = value
            self.writes.append((address, value))
            return bytes([fc]) + data[:4]
        return bytes([fc | 0x80, 1])

    # helpers for tests
    def set_input(self, address: int, value: int) -> None:
        self.input[address] = value

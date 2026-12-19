"""Thin async wrapper around pymodbus.

Why a wrapper: pymodbus has renamed the unit-id keyword twice (``unit`` ->
``slave`` -> ``device_id``) and changed how errors surface between releases.
Everything version specific lives here so the rest of the integration just
calls :meth:`FortressClient.read` and :meth:`FortressClient.write_register`.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any

from pymodbus import FramerType
from pymodbus.client import AsyncModbusSerialClient, AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

from .const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_RTU_OVER_TCP,
    CONF_SERIAL_PORT,
    CONF_SLAVE,
    CONNECTION_SERIAL,
    DEFAULT_BAUDRATE,
    DEFAULT_PORT,
    DEFAULT_SLAVE,
    REQUEST_DELAY,
    REQUEST_RETRIES,
    REQUEST_TIMEOUT,
)
from .registers import INPUT

_LOGGER = logging.getLogger(__name__)

# Modbus exception codes that mean "I will never answer this request".
_PERMANENT_EXCEPTIONS = {1, 2, 3}  # illegal function / address / value


class FortressModbusError(Exception):
    """Base class for client errors."""


class FortressConnectionError(FortressModbusError):
    """The link is down or the device did not answer (timeout, closed socket)."""


class FortressRejectedError(FortressModbusError):
    """The device answered but refused the request (e.g. illegal address)."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code

    @property
    def permanent(self) -> bool:
        return self.code in _PERMANENT_EXCEPTIONS


def _detect_unit_kwarg() -> str:
    """Return the keyword pymodbus uses for the unit id in this version."""
    try:
        params = inspect.signature(AsyncModbusTcpClient.read_input_registers).parameters
    except (TypeError, ValueError):  # pragma: no cover
        return "device_id"
    for candidate in ("device_id", "slave", "unit"):
        if candidate in params:
            return candidate
    return "device_id"  # pragma: no cover


UNIT_KWARG = _detect_unit_kwarg()


class FortressClient:
    """Serialised, self-healing Modbus client."""

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
        self._unit = int(config.get(CONF_SLAVE, DEFAULT_SLAVE))
        self._client: AsyncModbusTcpClient | AsyncModbusSerialClient | None = None
        self._lock = asyncio.Lock()

    # -- lifecycle -----------------------------------------------------------
    def _build(self) -> AsyncModbusTcpClient | AsyncModbusSerialClient:
        cfg = self._config
        if cfg.get(CONF_CONNECTION_TYPE) == CONNECTION_SERIAL:
            return AsyncModbusSerialClient(
                cfg[CONF_SERIAL_PORT],
                framer=FramerType.RTU,
                baudrate=int(cfg.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)),
                bytesize=8,
                parity="N",
                stopbits=1,
                timeout=REQUEST_TIMEOUT,
                retries=REQUEST_RETRIES,
            )
        framer = FramerType.RTU if cfg.get(CONF_RTU_OVER_TCP) else FramerType.SOCKET
        return AsyncModbusTcpClient(
            cfg["host"],
            port=int(cfg.get("port", DEFAULT_PORT)),
            framer=framer,
            timeout=REQUEST_TIMEOUT,
            retries=REQUEST_RETRIES,
        )

    @property
    def connected(self) -> bool:
        return bool(self._client and self._client.connected)

    async def connect(self) -> None:
        """(Re)connect, raising FortressConnectionError on failure."""
        if self.connected:
            return
        await self._drop()
        try:
            self._client = self._build()
            ok = await self._client.connect()
        except RuntimeError as err:  # pymodbus: serial support (pyserial) missing
            await self._drop()
            raise FortressConnectionError(f"Serial support unavailable: {err}") from err
        except (OSError, ModbusException, asyncio.TimeoutError) as err:
            await self._drop()
            raise FortressConnectionError(f"Cannot connect: {err}") from err
        if not ok or not self._client.connected:
            await self._drop()
            raise FortressConnectionError("Cannot connect")

    async def _drop(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001 - closing must never raise
                _LOGGER.debug("Error while closing Modbus client", exc_info=True)

    async def close(self) -> None:
        async with self._lock:
            await self._drop()

    # -- I/O -----------------------------------------------------------------
    async def read(self, function: str, address: int, count: int) -> list[int]:
        """Read ``count`` registers. ``function`` is 'input' or 'holding'."""
        async with self._lock:
            await self.connect()
            assert self._client is not None
            method = (
                self._client.read_input_registers
                if function == INPUT
                else self._client.read_holding_registers
            )
            response = await self._call(method, address, count=count)
            registers = list(getattr(response, "registers", []) or [])
            if len(registers) < count:
                raise FortressConnectionError(
                    f"Short response for {function} {address}+{count}: got {len(registers)}"
                )
            return registers[:count]

    async def write_register(self, address: int, value: int) -> None:
        """Write one holding register (function 0x06)."""
        async with self._lock:
            await self.connect()
            assert self._client is not None
            await self._call(self._client.write_register, address, value)

    async def _call(self, method, address: int, *args: int, **kwargs: int) -> Any:
        kwargs[UNIT_KWARG] = self._unit
        try:
            response = await method(address, *args, **kwargs)
        except (ModbusException, OSError, asyncio.TimeoutError) as err:
            await self._drop()
            raise FortressConnectionError(f"Modbus I/O error: {err}") from err
        finally:
            await asyncio.sleep(REQUEST_DELAY)
        return self._check(response, address)

    @staticmethod
    def _check(response: Any, address: int) -> Any:
        if response is None:
            raise FortressConnectionError(f"No response for register {address}")
        if response.isError():
            code = getattr(response, "exception_code", None)
            raise FortressRejectedError(
                f"Device rejected register {address} (exception {code})", code
            )
        return response

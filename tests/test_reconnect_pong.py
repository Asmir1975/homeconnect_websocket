from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, call

import pytest
from aiohttp import ClientConnectionResetError
from homeconnect_websocket import ConnectionState, HCSessionReconnect
from homeconnect_websocket.testutils import TEST_APP_ID, TEST_APP_NAME

from const import DEVICE_MESSAGE_SET_1

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from utils import ApplianceServer


async def _connected_session(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
    callback: AsyncMock,
) -> tuple[ApplianceServer, HCSessionReconnect, AsyncMock]:
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    session = HCSessionReconnect(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
        connection_state_callback=callback,
    )
    await session.connect()
    assert session.connected
    # A closing transport makes the automatic PONG raise while the
    # websocket is still marked open.
    failed_pong = AsyncMock(
        side_effect=ClientConnectionResetError("Cannot write to closing transport")
    )
    session._socket._websocket.pong = failed_pong
    return appliance, session, failed_pong


@pytest.mark.asyncio
async def test_reconnect_after_failed_auto_pong(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Receive loop ends with the socket still open: close it and reconnect."""
    callback = AsyncMock()
    appliance, session, failed_pong = await _connected_session(
        appliance_server, callback
    )
    old_websocket = session._socket._websocket

    await appliance.ws.ping()
    await asyncio.sleep(1)

    failed_pong.assert_awaited_once()
    assert old_websocket.closed
    assert session._socket._websocket is not old_websocket
    assert session.connected
    callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.RECONNECTING),
            call(ConnectionState.CONNECTED),
        ]
    )
    await session.close()


@pytest.mark.asyncio
async def test_no_close_when_reconnect_disabled(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """With reconnect off the loop ends as before, nothing is closed."""
    callback = AsyncMock()
    appliance, session, failed_pong = await _connected_session(
        appliance_server, callback
    )
    socket_close = session._socket.close
    session._socket.close = AsyncMock()
    session._reconnect = False

    await appliance.ws.ping()
    await asyncio.sleep(0.5)

    failed_pong.assert_awaited_once()
    session._socket.close.assert_not_awaited()
    assert call(ConnectionState.RECONNECTING) not in callback.await_args_list
    await socket_close()

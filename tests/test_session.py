from __future__ import annotations

import asyncio
import logging
from base64 import urlsafe_b64encode
from typing import TYPE_CHECKING
from unittest.mock import ANY, AsyncMock, MagicMock, call, patch

import pytest
from aiohttp import ServerTimeoutError, WSMessage, WSMsgType
from Crypto.Random import get_random_bytes
from homeconnect_websocket import (
    AllreadyConnectedError,
    AuthenticationError,
    ConnectionFailedError,
    ConnectionState,
    DisconnectedError,
    HCHandshakeError,
    HCSession,
    HCSessionReconnect,
)
from homeconnect_websocket.const import (
    DEFAULT_HANDSHAKE_TIMEOUT,
    MAX_CONNECT_TIMEOUT,
    TIMEOUT_INCREASE_FACTOR,
)
from homeconnect_websocket.message import Action, Message
from homeconnect_websocket.testutils import TEST_APP_ID, TEST_APP_NAME

from const import (
    CLIENT_MESSAGE_ID,
    DEVICE_MESSAGE_SET_1,
    DEVICE_MESSAGE_SET_2,
    DEVICE_MESSAGE_SET_3,
    SERVER_MESSAGE_ID,
    SESSION_ID,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from tests.utils import ApplianceServerAes

    from utils import ApplianceServer


@pytest.mark.asyncio
async def test_session_connect_tls(
    appliance_server_tls: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection."""
    appliance_server = await appliance_server_tls(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()
    message_handler = AsyncMock()

    session = HCSession(
        appliance_server.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=appliance_server.psk64,
        message_handler=message_handler,
        handshake=False,
        connection_state_callback=connection_callback,
    )

    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED
    await session.connect()
    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await session.close()
    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )
    message_handler.assert_called_once_with(
        Message(
            sid=SESSION_ID,
            msg_id=SERVER_MESSAGE_ID,
            resource="/ei/initialValues",
            version=2,
            action=Action.POST,
            data=[{"edMsgID": CLIENT_MESSAGE_ID}],
            code=None,
        )
    )


@pytest.mark.asyncio
async def test_session_connect_aes(
    appliance_server_aes: Callable[..., Awaitable[ApplianceServerAes]],
) -> None:
    """Test Session connection failing."""
    appliance_server = await appliance_server_aes(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()
    message_handler = AsyncMock()

    session = HCSession(
        appliance_server.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=appliance_server.psk64,
        iv64=appliance_server.iv64,
        message_handler=message_handler,
        handshake=False,
        connection_state_callback=connection_callback,
    )

    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED
    await session.connect()
    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await session.close()
    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )
    message_handler.assert_called_once_with(
        Message(
            sid=SESSION_ID,
            msg_id=SERVER_MESSAGE_ID,
            resource="/ei/initialValues",
            version=2,
            action=Action.POST,
            data=[{"edMsgID": CLIENT_MESSAGE_ID}],
            code=None,
        )
    )


@pytest.mark.asyncio
async def test_session_handshake_1(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session Handshake with Message set 1."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()
    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        connection_state_callback=connection_callback,
    )

    await session.connect()
    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.HANDSHAKE),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )

    assert appliance.messages[0] == Message(
        sid=10,
        msg_id=20,
        resource="/ei/initialValues",
        version=2,
        action=Action.RESPONSE,
        data=[
            {
                "deviceType": "Application",
                "deviceName": "Test Device",
                "deviceID": "c6683b15",
            }
        ],
    )
    assert list(appliance.messages[0].data[0].items()) == list(
        {
            "deviceType": "Application",
            "deviceName": "Test Device",
            "deviceID": "c6683b15",
        }.items()
    )

    assert appliance.messages[1] == Message(
        sid=10, msg_id=30, resource="/ci/services", version=1, action=Action.GET
    )

    assert appliance.messages[2] == Message(
        sid=10, msg_id=31, resource="/iz/info", version=1, action=Action.GET
    )

    assert appliance.messages[3] == Message(
        sid=10, msg_id=32, resource="/ei/deviceReady", version=2, action=Action.NOTIFY
    )

    assert appliance.messages[4] == Message(
        sid=10, msg_id=33, resource="/ni/info", version=1, action=Action.GET
    )


@pytest.mark.asyncio
async def test_session_handshake_2(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session Handshake with Message set 2."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_2)
    connection_callback = AsyncMock()

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        connection_state_callback=connection_callback,
    )

    await session.connect()
    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.HANDSHAKE),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )

    assert appliance.messages[0] == Message(
        sid=10,
        msg_id=20,
        resource="/ei/initialValues",
        version=1,
        action=Action.RESPONSE,
        data=[
            {
                "deviceType": 2,
                "deviceName": "Test Device",
                "deviceID": "c6683b15",
            }
        ],
    )
    assert list(appliance.messages[0].data[0].items()) == list(
        {
            "deviceType": 2,
            "deviceName": "Test Device",
            "deviceID": "c6683b15",
        }.items()
    )

    assert appliance.messages[1] == Message(
        sid=10, msg_id=30, resource="/ci/services", version=1, action=Action.GET
    )

    assert appliance.messages[2] == Message(
        sid=10,
        msg_id=31,
        resource="/ci/authentication",
        version=1,
        action=Action.GET,
        data=[{"nonce": ANY}],
    )

    assert appliance.messages[3] == Message(
        sid=10, msg_id=32, resource="/ci/info", version=1, action=Action.GET
    )


@pytest.mark.asyncio
async def test_session_handshake_3(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session Handshake with Message set 2."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_3)
    connection_callback = AsyncMock()

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        connection_state_callback=connection_callback,
    )

    await session.connect()
    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.HANDSHAKE),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )

    assert appliance.messages[0] == Message(
        sid=10,
        msg_id=20,
        resource="/ei/initialValues",
        version=2,
        action=Action.RESPONSE,
        data=[
            {
                "deviceType": "Application",
                "deviceName": "Test Device",
                "deviceID": "c6683b15",
            }
        ],
    )
    assert list(appliance.messages[0].data[0].items()) == list(
        {
            "deviceType": "Application",
            "deviceName": "Test Device",
            "deviceID": "c6683b15",
        }.items()
    )

    assert appliance.messages[1] == Message(
        sid=10, msg_id=30, resource="/ci/services", version=1, action=Action.GET
    )

    assert appliance.messages[2] == Message(
        sid=10,
        msg_id=31,
        resource="/ci/authentication",
        version=2,
        action=Action.GET,
        data=[{"nonce": ANY}],
    )

    assert appliance.messages[3] == Message(
        sid=10, msg_id=32, resource="/ci/info", version=2, action=Action.GET
    )

    assert appliance.messages[4] == Message(
        sid=10, msg_id=33, resource="/ei/deviceReady", version=2, action=Action.NOTIFY
    )

    assert appliance.messages[5] == Message(
        sid=10, msg_id=34, resource="/ni/info", version=1, action=Action.GET
    )


@pytest.mark.asyncio
async def test_session_connect_failed() -> None:
    """Test Session connection failing."""
    connection_callback = AsyncMock()

    session = HCSession(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        connection_state_callback=connection_callback,
    )

    with pytest.raises(ConnectionFailedError):
        await session.connect()

    assert not session.connected
    assert session.connection_state == ConnectionState.ABNORMAL_CLOSURE

    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.ABNORMAL_CLOSURE),
        ]
    )


@pytest.mark.asyncio
async def test_session_auth_error_tls(
    appliance_server_tls: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection failing."""
    appliance_server = await appliance_server_tls(DEVICE_MESSAGE_SET_1)

    session = HCSession(
        appliance_server.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64="DucPCx_bN2d0fP07ptJDas_umP6YK63aAsrgl7kUWZk",
    )

    with pytest.raises(AuthenticationError):
        await session.connect()

    await session.close()


@pytest.mark.asyncio
async def test_session_auth_error_aes(
    appliance_server_aes: Callable[..., Awaitable[ApplianceServerAes]],
) -> None:
    """Test Session connection failing."""
    appliance_server = await appliance_server_aes(DEVICE_MESSAGE_SET_1)

    session = HCSession(
        appliance_server.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64="DucPCx_bN2d0fP07ptJDas_umP6YK63aAsrgl7kUWZk",
        iv64="8sJeiM2Hofw3XA7M1WB91E==",
    )

    with pytest.raises(AuthenticationError):
        await session.connect()

    await session.close()


@pytest.mark.asyncio
async def test_session_allready_connected(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection failing."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_3)
    connection_callback = AsyncMock()

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
        connection_state_callback=connection_callback,
    )

    await session.connect()
    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    with pytest.raises(AllreadyConnectedError):
        await session.connect()

    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )


@pytest.mark.asyncio
async def test_session_connection_closed(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_3)
    connection_callback = AsyncMock()

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
        connection_state_callback=connection_callback,
    )

    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED

    await session.connect()

    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await appliance.ws.close()

    await asyncio.sleep(1)

    assert not session.connected
    assert session.connection_state == ConnectionState.ABNORMAL_CLOSURE

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.ABNORMAL_CLOSURE),
        ]
    )

    await session.close()


@pytest.mark.asyncio
async def test_close_resolves_pending_send_sync_with_disconnected_error(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """close() must fail a pending send_sync() immediately, not after its timeout."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_3)

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
    )
    await session.connect()
    assert session.connected

    # Swallow the server's reply so the request is left waiting, like a
    # response that never arrives because the connection dies in transit.
    appliance._send = AsyncMock()

    pending = asyncio.ensure_future(
        session.send_sync(Message(resource="/ro/noResponse"), timeout=5)
    )
    await asyncio.sleep(0.1)  # let the request register its response queue

    loop = asyncio.get_event_loop()
    start = loop.time()
    await session.close()
    elapsed = loop.time() - start

    assert elapsed < 1  # close() must not block on the 5s send timeout

    with pytest.raises(DisconnectedError):
        await pending


@pytest.mark.asyncio
async def test_close_after_abnormal_closure_still_closes_socket() -> None:
    """close() must close the socket even without the CLOSING/CLOSED transition."""
    session = HCSession(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session.connection_state = ConnectionState.ABNORMAL_CLOSURE
    session._socket.close = AsyncMock()

    await session.close()

    session._socket.close.assert_awaited_once()
    assert session.connection_state == ConnectionState.ABNORMAL_CLOSURE


@pytest.mark.asyncio
async def test_session_reconnect_manual(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
        connection_state_callback=connection_callback,
    )

    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED
    await session.connect()
    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await appliance.ws.close()

    await asyncio.sleep(1)

    assert not session.connected
    assert session.connection_state == ConnectionState.ABNORMAL_CLOSURE

    await session.connect()

    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.ABNORMAL_CLOSURE),
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )


@pytest.mark.asyncio
async def test_session_reconnect_auto(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()

    session = HCSessionReconnect(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
        connection_state_callback=connection_callback,
    )

    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED

    await session.connect()

    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await appliance.ws.close()

    await asyncio.sleep(0)

    assert not session.connected
    assert session.connection_state == ConnectionState.RECONNECTING

    await asyncio.sleep(1)

    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.RECONNECTING),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )


@pytest.mark.asyncio
async def test_session_reconnect_auto_handshake(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """Test Session connection."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()

    session = HCSessionReconnect(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=True,
        connection_state_callback=connection_callback,
    )

    assert not session.connected
    assert session.connection_state == ConnectionState.CLOSED

    await session.connect()

    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await appliance.ws.close()

    await asyncio.sleep(0)

    assert not session.connected
    assert session.connection_state == ConnectionState.RECONNECTING

    await asyncio.sleep(1)

    assert session.connected
    assert session.connection_state == ConnectionState.CONNECTED

    await session.close()

    connection_callback.assert_has_awaits(
        [
            call(ConnectionState.CONNECTING),
            call(ConnectionState.HANDSHAKE),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.RECONNECTING),
            call(ConnectionState.HANDSHAKE),
            call(ConnectionState.CONNECTED),
            call(ConnectionState.CLOSING),
            call(ConnectionState.CLOSED),
        ]
    )


@pytest.mark.asyncio
async def test_reconnect_loop_backoff_on_failure() -> None:
    """The reconnect loop waits with growing backoff between failed attempts."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session._socket.connect = AsyncMock(
        side_effect=[ConnectionFailedError, ConnectionFailedError, None]
    )
    session._wrap_recv_loop = AsyncMock()

    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    sleep_mock.assert_has_awaits([call(1.0), call(1.2)])
    assert session._retry_count == 0


@pytest.mark.asyncio
async def test_reconnect_loop_retries_timeout_error() -> None:
    """A plain TimeoutError while connecting is retried like other connect failures."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session._socket.connect = AsyncMock(side_effect=[TimeoutError, TimeoutError, None])
    session._wrap_recv_loop = AsyncMock()
    session.close = AsyncMock()

    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    sleep_mock.assert_has_awaits([call(1.0), call(1.2)])
    session.close.assert_not_awaited()
    assert session._retry_count == 0


@pytest.mark.asyncio
async def test_reconnect_loop_resets_retry_count_after_handshake_success() -> None:
    """A successful reconnect through the handshake path resets the backoff."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=True,
    )
    session._retry_count = 3
    session._socket.connect = AsyncMock(return_value=None)
    session._pre_handshake = AsyncMock(return_value=Message())
    session._handshake = AsyncMock()
    session._wrap_recv_loop = AsyncMock()

    await session._reconnect_loop()

    assert session._retry_count == 0


@pytest.mark.asyncio
async def test_reconnect_loop_retries_aes_timeout_before_init_message() -> None:
    """A PONG timeout while waiting for the init message is retried on AES too."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=urlsafe_b64encode(get_random_bytes(32)).decode(),
        iv64=urlsafe_b64encode(get_random_bytes(16)).decode(),
        handshake=True,
    )
    session._socket.connect = AsyncMock(return_value=None)
    session._socket._websocket = MagicMock()
    session._socket._websocket.receive = AsyncMock(
        return_value=WSMessage(
            type=WSMsgType.ERROR,
            data=ServerTimeoutError("No PONG received after 10.0 seconds"),
            extra=None,
        )
    )
    real_pre_handshake = session._pre_handshake
    pre_handshake_calls = 0

    async def pre_handshake() -> Message:
        # The first attempt reads the timeout frame through the real AES socket,
        # the second one gets a valid init message.
        nonlocal pre_handshake_calls
        pre_handshake_calls += 1
        if pre_handshake_calls == 1:
            return await real_pre_handshake()
        return Message()

    session._pre_handshake = pre_handshake
    session._handshake = AsyncMock()
    session._wrap_recv_loop = AsyncMock()
    session.close = AsyncMock()

    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    assert pre_handshake_calls == 2
    sleep_mock.assert_awaited_once_with(1.0)
    session._handshake.assert_awaited_once()
    session.close.assert_not_awaited()
    assert session._retry_count == 0


def _reconnect_session() -> HCSessionReconnect:
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=urlsafe_b64encode(get_random_bytes(32)).decode(),
        iv64=urlsafe_b64encode(get_random_bytes(16)).decode(),
        handshake=True,
    )
    session._socket.connect = AsyncMock(return_value=None)
    session._socket.close = AsyncMock()
    session._handshake = AsyncMock()
    session._wrap_recv_loop = AsyncMock()
    session.close = AsyncMock()
    return session


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        ConnectionFailedError("First received message is not init message"),
        HCHandshakeError("Invalid init message"),
        TimeoutError(),
    ],
)
async def test_reconnect_loop_closes_socket_after_failed_init_message(
    error: Exception,
) -> None:
    """A failed init message closes the socket and is retried after a pause."""
    session = _reconnect_session()
    session._pre_handshake = AsyncMock(side_effect=[error, Message()])

    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    session._socket.close.assert_awaited_once()
    sleep_mock.assert_awaited_once_with(1.0)
    session._handshake.assert_awaited_once()
    session.close.assert_not_awaited()
    assert session.connection_state != ConnectionState.CLOSING
    assert session._retry_count == 0


@pytest.mark.asyncio
async def test_reconnect_loop_stops_on_unexpected_init_error() -> None:
    """An unexpected error still ends the loop and does not retry forever."""
    session = _reconnect_session()
    session._pre_handshake = AsyncMock(side_effect=RuntimeError)

    await session._reconnect_loop()

    session._socket.close.assert_not_awaited()
    session.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconnect_loop_backoff_capped_at_max() -> None:
    """The backoff never exceeds MAX_CONNECT_TIMEOUT, however high the retry count."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session._retry_count = 30
    session._socket.connect = AsyncMock(side_effect=[ConnectionFailedError, None])
    session._wrap_recv_loop = AsyncMock()

    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    sleep_mock.assert_awaited_once_with(MAX_CONNECT_TIMEOUT)


@pytest.mark.asyncio
async def test_close_during_backoff_cancels_reconnect_task() -> None:
    """close() during a backoff sleep must not leave the reconnect task running."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session._socket.connect = AsyncMock(side_effect=ConnectionFailedError)

    session._reconnect_task = session._task_manager.create_background_task(
        session._reconnect_loop()
    )
    await asyncio.sleep(0)  # let the loop reach the backoff sleep

    await session.close()
    await asyncio.sleep(0)

    assert session._reconnect_task.done()
    assert not session.connected


@pytest.mark.asyncio
async def test_connect_after_aborted_retry_starts_backoff_fresh() -> None:
    """A fresh connect() after an aborted retry must not inherit the old retry count."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session._retry_count = 5

    session._socket.connect = AsyncMock(return_value=None)
    session._wrap_recv_loop = AsyncMock()

    await session.connect()
    assert session._retry_count == 0

    session._socket.connect = AsyncMock(
        side_effect=[ConnectionFailedError, ConnectionFailedError, None]
    )
    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    sleep_mock.assert_has_awaits([call(1.0), call(1.2)])


@pytest.mark.asyncio
async def test_superseded_handshake_backs_off_and_stays_connected(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Closes during the handshake back off and a superseded handshake is harmless."""
    # The appliance closes the first two reconnect connections right after the
    # service request (code 1008). Every close starts a new reconnect loop while
    # the previous loop still waits in its handshake. After the third connection
    # succeeded, the two stale handshakes time out. They must wait between the
    # attempts, log a warning instead of an error and leave the state alone.
    real_sleep = asyncio.sleep
    waits: list[float] = []

    async def fast_sleep(seconds: float) -> None:
        waits.append(seconds)
        await real_sleep(0.01)

    monkeypatch.setattr(HCSessionReconnect.send_sync, "__defaults__", (0.5,))
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    connection_callback = AsyncMock()

    session = HCSessionReconnect(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=True,
        message_handler=AsyncMock(),
        connection_state_callback=connection_callback,
    )
    await session.connect()
    assert session.connected

    original_handler = appliance.message_handler
    closes = 0

    async def closing_handler(msg: Message) -> None:
        nonlocal closes
        if msg.resource == "/ci/services" and closes < 2:
            closes += 1
            await appliance.ws.close(code=1008)
            return
        await original_handler(msg)

    appliance.message_handler = closing_handler

    with (
        caplog.at_level(logging.DEBUG, logger="homeconnect_websocket"),
        patch("homeconnect_websocket.session.asyncio.sleep", new=fast_sleep),
    ):
        await appliance.ws.close()
        # stale handshakes need the (shortened) send timeout to expire
        await real_sleep(1.5)

    assert closes == 2
    assert session.connection_state == ConnectionState.CONNECTED
    assert session.connected
    assert ConnectionState.CLOSING not in [
        c.args[0] for c in connection_callback.await_args_list
    ]
    assert [w for w in waits if w >= 1] == [1.0, TIMEOUT_INCREASE_FACTOR]
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert [r for r in caplog.records if r.levelno == logging.WARNING]

    await session.close()


@pytest.mark.asyncio
async def test_handshake_failure_without_newer_attempt_is_logged_as_error(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A handshake that fails on its own keeps the error with traceback."""
    monkeypatch.setattr(HCSession.send_sync, "__defaults__", (0.3,))
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)

    async def silent_handler(_msg: Message) -> None:
        return None

    appliance.message_handler = silent_handler

    session = HCSession(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        message_handler=AsyncMock(),
    )
    with (
        caplog.at_level(logging.DEBUG, logger="homeconnect_websocket"),
        pytest.raises(HCHandshakeError),
    ):
        await session.connect()

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info is not None
    await session.close()


@pytest.mark.asyncio
async def test_reconnect_loop_survives_huge_retry_count() -> None:
    """A very high retry count must not break the backoff calculation."""
    session = HCSessionReconnect(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
    )
    session._retry_count = 4000
    session._socket.connect = AsyncMock(side_effect=[ConnectionFailedError, None])
    session._wrap_recv_loop = AsyncMock()

    with patch(
        "homeconnect_websocket.session.asyncio.sleep", new=AsyncMock()
    ) as sleep_mock:
        await session._reconnect_loop()

    sleep_mock.assert_awaited_once_with(MAX_CONNECT_TIMEOUT)
    assert session.connection_state == ConnectionState.CONNECTED


@pytest.mark.asyncio
async def test_pre_handshake_has_a_timeout() -> None:
    """An appliance that never sends the init message must not block forever."""
    session = HCSession(
        "127.0.0.1",
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=urlsafe_b64encode(get_random_bytes(32)).decode(),
        iv64=urlsafe_b64encode(get_random_bytes(16)).decode(),
        handshake=True,
    )
    session._socket.receive = AsyncMock(side_effect=TimeoutError)

    with pytest.raises(TimeoutError):
        await session._pre_handshake()

    session._socket.receive.assert_awaited_once_with(DEFAULT_HANDSHAKE_TIMEOUT)


@pytest.mark.asyncio
async def test_session_unreadable_message_keeps_receiving(
    appliance_server: Callable[..., Awaitable[ApplianceServer]],
) -> None:
    """A message that can't be decoded must not end the receive loop."""
    appliance = await appliance_server(DEVICE_MESSAGE_SET_1)
    message_handler = AsyncMock()
    session = HCSessionReconnect(
        appliance.host,
        app_name=TEST_APP_NAME,
        app_id=TEST_APP_ID,
        psk64=None,
        handshake=False,
        message_handler=message_handler,
    )
    await session.connect()
    await asyncio.sleep(0.1)
    message_handler.reset_mock()

    head = '{"sID":1,"msgID":1,"resource":"/ro/values","version":1,'
    await appliance.ws.send_str(head + '"action":"UNKNOWN"}')
    await appliance.ws.send_str(head + '"action":"NOTIFY"}')
    await asyncio.sleep(0.5)

    assert session.connected
    message_handler.assert_awaited_once()

    await session.close()

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import homeconnect_websocket.appliance
import pytest
from homeconnect_websocket.appliance import HomeAppliance
from homeconnect_websocket.entities import Access, EntityDescription
from homeconnect_websocket.testutils import (
    BASE_DESCRIPTION,
    TEST_APP_ID,
    TEST_APP_NAME,
    TEST_PSK64,
)

# Seen on CIT36YWBB: a list without own entity (uid 11830) changes availability,
# next to a known status (uid 11831).
LIST_ON = {"uid": 11830, "parentUID": 258, "available": True}
LIST_OFF = {"uid": 11830, "parentUID": 258, "available": False}


def _appliance(monkeypatch: pytest.MonkeyPatch) -> HomeAppliance:
    description = BASE_DESCRIPTION.copy()
    description["status"] = [
        *description["status"],
        EntityDescription(
            uid=11831,
            name="Test.Status",
            available=True,
            access=Access.READ,
            protocolType="Integer",
        ),
    ]
    monkeypatch.setattr(homeconnect_websocket.appliance, "HCSession", MagicMock())
    return HomeAppliance(
        description, "127.0.0.1", TEST_APP_NAME, TEST_APP_ID, TEST_PSK64
    )


@pytest.mark.asyncio
async def test_list_availability_is_stored_and_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A list availability is stored and the list callbacks get the uid."""
    appliance = _appliance(monkeypatch)
    callback = AsyncMock()
    appliance.register_list_callback(callback)

    await appliance._update_entities([LIST_ON])
    await appliance._task_manager.block_till_done()
    assert appliance.list_availability == {11830: True}
    callback.assert_awaited_once_with(11830)

    await appliance._update_entities([LIST_OFF])
    await appliance._task_manager.block_till_done()
    assert appliance.list_availability == {11830: False}
    assert callback.await_count == 2

    appliance.unregister_list_callback(callback)
    await appliance._update_entities([LIST_ON])
    await appliance._task_manager.block_till_done()
    assert callback.await_count == 2


@pytest.mark.asyncio
async def test_known_entities_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    """Known entities and their callbacks are not touched by list updates."""
    appliance = _appliance(monkeypatch)
    entity = appliance.entities_uid[11831]
    entity_callback = AsyncMock()
    entity.register_callback(entity_callback)

    await appliance._update_entities([LIST_ON, LIST_OFF])
    await appliance._task_manager.block_till_done()
    entity_callback.assert_not_awaited()
    assert entity.available is True

    await appliance._update_entities([{"uid": 11831, "value": 3}, LIST_ON])
    await appliance._task_manager.block_till_done()
    entity_callback.assert_awaited_once_with(entity)
    assert entity.value == 3


@pytest.mark.asyncio
async def test_unknown_value_is_not_a_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown uid with a value is ignored as before."""
    appliance = _appliance(monkeypatch)
    await appliance._update_entities([{"uid": 999, "value": 1, "available": True}])
    assert appliance.list_availability == {}


@pytest.mark.asyncio
async def test_snapshot_drops_missing_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    """A list missing in a snapshot is forgotten and reported."""
    # Seen on CIT36YWBB: allDescriptionChanges of a cold hob has no F zone list,
    # of a hot hob it has them with available true.
    appliance = _appliance(monkeypatch)
    callback = AsyncMock()
    appliance.register_list_callback(callback)

    await appliance._update_entities([LIST_ON], snapshot=True)
    await appliance._task_manager.block_till_done()
    assert appliance.list_availability == {11830: True}

    await appliance._update_entities([{"uid": 11831, "value": 1}], snapshot=True)
    await appliance._task_manager.block_till_done()
    assert appliance.list_availability == {}
    assert callback.await_count == 2

    await appliance._update_entities([LIST_ON])
    await appliance._update_entities([{"uid": 11831, "value": 2}])
    await appliance._task_manager.block_till_done()
    assert appliance.list_availability == {11830: True}

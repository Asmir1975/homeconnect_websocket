from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .callback_manager import CallbackManager
from .entities import (
    Access,
    ActiveProgram,
    Command,
    DeviceDescription,
    DeviceInfo,
    Entity,
    EntityDescription,
    Event,
    Option,
    Program,
    SelectedProgram,
    Setting,
    Status,
)
from .errors import DisconnectedError
from .message import Action, Message
from .session import ConnectionState, HCSession, HCSessionReconnect
from .task_manager import TaskManager

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine

    from aiohttp import ClientSession

# Option attributes an appliance may report per program in a description change.
_OPTION_STATE_KEYS = ("available", "access", "min", "max", "stepSize")


class HomeAppliance:
    """HomeConnect Appliance."""

    session: HCSession
    info: DeviceInfo
    entities_uid: dict[int, Entity]
    "entities by uid"

    entities: dict[str, Entity]
    "entities by name"

    status: dict[str, Status]
    "status entities by name"

    settings: dict[str, Setting]
    "setting entities by name"

    events: dict[str, Event]
    "event entities by name"

    commands: dict[str, Command]
    "command entities by name"

    options: dict[str, Option]
    "option entities by name"

    programs: dict[str, Program]
    "program entities by name"

    _selected_program: SelectedProgram | None = None
    _active_program: ActiveProgram | None = None
    _task_manager: TaskManager
    _ext_connection_state_callback: Callable[[ConnectionState], Awaitable[None]] | None
    callback_manager: CallbackManager

    list_availability: dict[int, bool]
    "availability of description lists without own entity, by uid"

    _list_callbacks: set[Callable[[int], Coroutine]]

    def __init__(  # noqa: PLR0913
        self,
        description: DeviceDescription,
        host: str,
        app_name: str,
        app_id: str,
        psk64: str,
        iv64: str | None = None,
        *,
        session: ClientSession | None = None,
        logger: logging.Logger | None = None,
        reconect: bool = True,
        connection_callback: Callable[[ConnectionState], Awaitable[None]] | None = None,
    ) -> None:
        """
        HomeConnect Appliance.

        Args:
        ----
            description (DeviceDescription): parsed Device description
            host (str): Host
            app_name (str): Name used to identify this App
            app_id (str): ID used to identify this App
            psk64 (str): urlsafe base64 encoded psk key
            iv64 (Optional[str]): urlsafe base64 encoded iv64 key (only AES)
            session (Optional[aiohttp.ClientSession]): ClientSession
            logger (Optional[Logger]): Logger
            reconect (bool): Automatic Reconect
            connection_callback (Optional[Callable[[ConnectionState], Awaitable[None]]]): Called when connection state changes

        """  # noqa: E501
        if logger is None:
            self._logger = logging.getLogger(__name__)
        else:
            self._logger = logger.getChild("appliance")

        self._task_manager = TaskManager()

        if reconect:
            self.session = HCSessionReconnect(
                host,
                app_name,
                app_id,
                psk64,
                iv64,
                message_handler=self._message_handler,
                aiohttp_session=session,
                logger=logger,
                connection_state_callback=self._connection_callback,
                task_manager=self._task_manager,
            )
        else:
            self.session = HCSession(
                host,
                app_name,
                app_id,
                psk64,
                iv64,
                message_handler=self._message_handler,
                aiohttp_session=session,
                logger=logger,
                connection_state_callback=self._connection_callback,
                task_manager=self._task_manager,
            )
        self.info = description.get("info", {})
        self.callback_manager = CallbackManager(self._task_manager, self._logger)
        self._ext_connection_state_callback = connection_callback

        self.entities_uid = {}
        self.entities = {}
        self.status = {}
        self.settings = {}
        self.events = {}
        self.commands = {}
        self.options = {}
        self.programs = {}
        self.list_availability = {}
        self._list_callbacks = set()
        self._create_entities(description)

    async def connect(self) -> None:
        """Open Connection with Appliance."""
        await self.session.connect()

    async def close(self) -> None:
        """Close Connection with Appliance."""
        await self.session.close()
        await self._task_manager.shutdown()

    async def _message_handler(self, message: Message) -> None:
        """Handel received messages."""
        if message.data is None:
            return
        if message.action == Action.NOTIFY:
            if message.resource in ("/ro/descriptionChange", "/ro/values"):
                await self._update_entities(message.data)
        elif message.action == Action.RESPONSE:
            if message.resource == "/ro/allDescriptionChanges":
                await self._update_entities(message.data, snapshot=True)
            elif message.resource == "/ro/allMandatoryValues":
                await self._update_entities(message.data)
            elif message.resource in ("/iz/info", "/ci/info"):
                # Update device Info
                self.info.update(message.data[0])

    async def _update_entities(
        self, data: list[dict], *, snapshot: bool = False
    ) -> None:
        """
        Update entities from Message data.

        With snapshot, data is the complete list of description changes, so
        program specific Option states not listed anymore are dropped.
        """
        async with self.callback_manager:
            recompute = snapshot
            if snapshot:
                self._option_overlays.clear()
            seen_lists: set[int] = set()
            for entity in data:
                uid = int(entity["uid"])
                if uid not in self.entities_uid:
                    self._logger.debug("Recived Update for unkown entity %s", uid)
                    await self._update_list(entity, seen_lists)
                    continue
                target = self.entities_uid[uid]
                if isinstance(target, Option):
                    state = self._normalize_option_state(entity)
                    if entity.get("parentUID") in self._favorite_uids:
                        if "value" in entity:
                            await target.update({"value": entity["value"]})
                        continue
                    if entity.get("parentUID") in self._program_uids:
                        if state:
                            self._option_overlays.setdefault(
                                entity["parentUID"], {}
                            ).setdefault(uid, {}).update(state)
                            recompute = True
                        if "value" in entity:
                            await target.update({"value": entity["value"]})
                        continue
                    if state:
                        self._option_base[uid].update(state)
                        recompute = True
                await target.update(entity)

            if snapshot:
                await self._drop_lists(seen_lists)

            context = self._current_program_uid()
            if recompute or context != self._option_context:
                self._option_context = context
                await self._apply_option_context()

    async def _update_list(self, entity: dict, seen: set[int]) -> None:
        """Store the availability of a list and call the list callbacks."""
        if "available" not in entity or "value" in entity:
            return
        uid = int(entity["uid"])
        seen.add(uid)
        self.list_availability[uid] = bool(entity["available"])
        for callback in self._list_callbacks:
            await self.callback_manager.schedule_callback(callback, uid)

    async def _drop_lists(self, keep: set[int]) -> None:
        """Forget lists missing in a snapshot, they are at their default again."""
        for uid in [uid for uid in self.list_availability if uid not in keep]:
            del self.list_availability[uid]
            for callback in self._list_callbacks:
                await self.callback_manager.schedule_callback(callback, uid)

    def register_list_callback(self, callback: Callable[[int], Coroutine]) -> None:
        """Register a callback for list availability, called with the list uid."""
        self._list_callbacks.add(callback)

    def unregister_list_callback(self, callback: Callable[[int], Coroutine]) -> None:
        """Unregister a list callback."""
        self._list_callbacks.discard(callback)

    def _current_program_uid(self) -> int | None:
        """UID of the active program, else of the selected program, else None."""
        for root in (self._active_program, self._selected_program):
            if root is not None and root.value not in (0, None):
                return int(root.value)
        return None

    @staticmethod
    def _normalize_option_state(values: dict) -> dict:
        """Option state from a description (change), typed like on the Option."""
        state = {}
        for key in _OPTION_STATE_KEYS:
            if key not in values:
                continue
            value = values[key]
            if value is None:
                state[key] = None
            elif key == "available":
                state[key] = bool(value)
            elif key == "access":
                state[key] = Access(str(value).lower())
            else:
                state[key] = float(value)
        return state

    @staticmethod
    def _option_state(option: Option) -> dict:
        return HomeAppliance._normalize_option_state(
            {
                "available": option.available,
                "access": option.access,
                "min": option.min,
                "max": option.max,
                "stepSize": option.step,
            }
        )

    async def _apply_option_context(self) -> None:
        """Apply each Option's own state plus the states of the current program."""
        overlay = self._option_overlays.get(self._option_context, {})
        for uid, base in self._option_base.items():
            option = self.entities_uid[uid]
            effective = {**base, **overlay.get(uid, {})}
            current = self._option_state(option)
            if effective == current:
                continue
            option._available = effective["available"]  # noqa: SLF001
            option._access = effective["access"]  # noqa: SLF001
            option._min = effective["min"]  # noqa: SLF001
            option._max = effective["max"]  # noqa: SLF001
            option._step = effective["stepSize"]  # noqa: SLF001
            await option.update({})

    def _create_entities(self, description: DeviceDescription) -> None:
        """Create Entities from Device description."""
        for status in description.get("status", []):
            entity = self._create_entity(status, Status)
            self.status[entity.name] = entity

        for setting in description.get("setting", []):
            entity = self._create_entity(setting, Setting)
            self.settings[entity.name] = entity

        for event in description.get("event", []):
            entity = self._create_entity(event, Event)
            self.events[entity.name] = entity

        for command in description.get("command", []):
            entity = self._create_entity(command, Command)
            self.commands[entity.name] = entity

        for option in description.get("option", []):
            entity = self._create_entity(option, Option)
            self.options[entity.name] = entity

        for program in description.get("program", []):
            entity = self._create_entity(program, Program)
            self.programs[entity.name] = entity

        if "activeProgram" in description:
            entity = self._create_entity(description["activeProgram"], ActiveProgram)
            self._active_program = entity

        if "selectedProgram" in description:
            entity = self._create_entity(
                description["selectedProgram"], SelectedProgram
            )
            self._selected_program = entity

        # An appliance describes an Option also inside a single program: a
        # description change whose parentUID is a program (e.g. a favorite)
        # only applies while that program is selected or active. Keep those
        # per program, apart from the Option's own state.
        self._program_uids = {program.uid for program in self.programs.values()}
        # Favorites never restrict Options.
        self._favorite_uids = {
            program.uid
            for program in self.programs.values()
            if program.name.startswith("BSH.Common.Program.Favorite.")
        }
        self._option_base = {
            option.uid: self._option_state(option) for option in self.options.values()
        }
        self._option_overlays: dict[int, dict[int, dict]] = {}
        self._option_context: int | None = None

    def _create_entity(
        self, description: EntityDescription, cls: type[Entity]
    ) -> Entity:
        try:
            entity = cls(description, self)
        except Exception:
            self._logger.exception("Failed to add Entity %s", description.get("name"))
        self.entities[entity.name] = entity
        self.entities_uid[entity.uid] = entity
        return entity

    async def get_wifi_networks(self) -> list[dict]:
        """Get info on avalibel WiFi networks."""
        msg = Message(resource="/ci/wifiNetworks", action=Action.GET)
        rsp = await self.session.send_sync(msg)
        return rsp.data

    async def get_network_config(self) -> list[dict]:
        """Get current network config."""
        msg = Message(resource="/ni/info", action=Action.GET)
        rsp = await self.session.send_sync(msg)
        return rsp.data

    def dump(self) -> dict:
        """Dump Appliance state."""
        return {
            "entities": [entity.dump() for entity in self.entities.values()],
            "service_versions": self.session.service_versions,
        }

    @property
    def active_program(self) -> Program | None:
        """Return the current Active Program entity or None if no Program is active."""
        if self._active_program is None or self._active_program.value_shadow in (
            0,
            None,
        ):
            return None
        uid = self._active_program.value
        if uid not in self.entities_uid:
            # Appliance reports a program UID our DeviceDescription doesn't
            # know, typically a stale/outdated profile - stay usable instead
            # of crashing the whole update.
            self._logger.debug(
                "Active program UID %s not found in device description", uid
            )
            return None
        return self.entities_uid[uid]

    @property
    def selected_program(self) -> Program | None:
        """Return current selected Program entity or None if no Program is selected."""
        if self._selected_program is None or self._selected_program.value_shadow in (
            0,
            None,
        ):
            return None
        uid = self._selected_program.value
        if uid not in self.entities_uid:
            self._logger.debug(
                "Selected program UID %s not found in device description", uid
            )
            return None
        return self.entities_uid[uid]

    async def _init_request(self, resource: str) -> Message:
        """Send an init request, retry once after a timeout."""
        try:
            return await self.session.send_sync(Message(resource=resource))
        except TimeoutError:
            if not self.session.connected:
                raise
            self._logger.debug("Retrying %s after timeout", resource)
            return await self.session.send_sync(Message(resource=resource))

    async def _init(self) -> None:
        try:
            async with self.callback_manager:
                # request description changes
                description_changes = await self._init_request(
                    "/ro/allDescriptionChanges"
                )
                await self._update_entities(description_changes.data, snapshot=True)

                # request mandatory values
                mandatory_values = await self._init_request("/ro/allMandatoryValues")
                await self._update_entities(mandatory_values.data)
        except DisconnectedError:
            self._logger.debug("Appliance init aborted, session disconnected")
        except Exception:
            self._logger.exception("Exception during Appliance init")

    async def _connection_callback(self, new_state: ConnectionState) -> None:
        if new_state == ConnectionState.CONNECTED:
            await self._init()
            if not self.session.connected:
                # The session was closed while _init() was still waiting on a
                # response; this CONNECTED event is stale and must not reach
                # the external callback.
                return
        if self._ext_connection_state_callback:
            try:
                await self._ext_connection_state_callback(new_state)
            except Exception:
                self._logger.exception("Exception in connection state callback")

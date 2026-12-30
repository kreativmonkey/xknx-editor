import functools
from collections import Counter
from collections.abc import (
    Callable,
    Mapping,
)
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

from xknxeditor.app.concurrency import io_guarded
from xknxeditor.app.device import (
    ComObject,
    Device,
    com_object_display_name,
)
from xknxeditor.app.dpt import dpt_from_token
from xknxeditor.app.plugin_providers import fixed_priority
from xknxeditor.app.plugins.project.messages import S
from xknxeditor.app.plugins.project.object_linking import (
    LinkParticipant,
    LinkPreview,
    datapoint_effect,
    link_dpt_name,
)
from xknxeditor.app.plugins.project.service_mixins._declared import Declared
from xknxeditor.app.plugins.project.service_mixins.security_rules import (
    flags_let_send,
)
from xknxeditor.namespaces.intermediate import (
    ComObjectInstanceRef,
)
from xknxeditor.namespaces.intermediate.enable_t import Enable
from xknxeditor.proj.core.addressing import (
    GroupAddressStyle,
    format_ga,
)
from xknxeditor.proj.core.dpt import normalize_datapoint_type

if TYPE_CHECKING:
    from xknxeditor.proj.core.service import (
        LinkAddress,
    )
    from xknxeditor.proj.models import ComObject as ComObjectRow

__all__ = [
    "_FLAG_COLUMNS",
    "ComObjectsMixin",
    "_co_instance_ref_from_row",
    "object_history_target",
]


_FLAG_COLUMNS: dict[str, str] = {
    "communication": "communication_flag",
    "read": "read_flag",
    "write": "write_flag",
    "transmit": "transmit_flag",
    "update": "update_flag",
    "read_on_init": "read_on_init_flag",
}


def _co_instance_ref_from_row(
    row: Any, ref_id: str | None = None
) -> ComObjectInstanceRef | None:
    def _e(v: bool | None) -> Enable | None:
        return None if v is None else (Enable.ENABLED if v else Enable.DISABLED)

    from xknxeditor.namespaces.intermediate import ComObjectPriority

    priority = getattr(row, "priority", None)
    datapoint_type = getattr(row, "datapoint_type_override", None)
    if (
        priority is None
        and datapoint_type is None
        and all(
            getattr(row, col) is None
            for col in (
                "communication_flag",
                "read_flag",
                "write_flag",
                "transmit_flag",
                "update_flag",
                "read_on_init_flag",
            )
        )
    ):
        return None
    return ComObjectInstanceRef(
        ref_id=ref_id if ref_id is not None else row.ref_id,
        priority=ComObjectPriority(priority) if priority is not None else None,
        datapoint_type=[datapoint_type] if datapoint_type else [],
        communication_flag=_e(row.communication_flag),
        read_flag=_e(row.read_flag),
        write_flag=_e(row.write_flag),
        transmit_flag=_e(row.transmit_flag),
        update_flag=_e(row.update_flag),
        read_on_init_flag=_e(row.read_on_init_flag),
    )


def object_history_target(device: Device, co: ComObject) -> str:
    """A group object as the history names it: the device's individual address (its name
    without one), the object's number and name ("1.1.5 #1 Step")."""
    return " ".join(
        part
        for part in (
            device.individual_address or device.display_name,
            f"#{co.number}",
            co.name,
        )
        if part
    )


class ComObjectsMixin(Declared):
    def set_flag(self, device: Device, co_id: str, flag_name: str, value: bool) -> None:
        if self._pid is None or self._edit_blocked(device.node_id):
            return
        co = device.find_com_object(co_id)
        column = _FLAG_COLUMNS.get(flag_name)
        if co is None or co.db_id is None or column is None:
            return
        row = self._find_com_object_row(co.db_id)
        if row is None or (
            getattr(row, column) == value
            and getattr(row, column + "_override") == value
        ):
            return
        target = object_history_target(device, co)
        if self._set_native_object_fields(
            device,
            co_id,
            {column: value, column + "_override": value},
            S.HISTORY_EV_SET_FLAG,
            {
                "type": "SetComObjectFlag",
                "data": {"target": target, "flag": column, "value": value},
            },
        ):
            return
        step = functools.partial(
            self._svc.set_com_object_flag,
            self._pid,
            co.db_id,
            column,
            value,
            target=target,
        )
        # Once it can send, the object takes a place in the tables of the devices that hear it.
        starts_sending = not flags_let_send(co.flags) and flags_let_send(
            replace(co.flags, **{flag_name: value})
        )
        if (
            self._step_blocked(step)
            or (starts_sending and self._tables_full(step))
            or not step()
        ):
            return
        # In place instead of a full rebuild (which would reset the Configure panel's tree/edit
        # state): reflect on the live com-object and push the com-object's full override set into the
        # live dynamic UI — exactly what a rebuild reconstructs from the DB — then bump non-structurally
        # so revision-keyed panels (Health/Cockpit) refresh.
        setattr(co.flags, flag_name, value)
        device.edited_in_place = True
        row = self._find_com_object_row(co.db_id)
        if row is not None:
            coir = _co_instance_ref_from_row(row, ref_id=co_id) or ComObjectInstanceRef(
                ref_id=co_id
            )
            device.set_com_obj_instance_ref(co_id, coir)
        self._bump(structural=False)

    def set_com_object_datapoint_type(
        self, device: Device, co_id: str, value: str | None
    ) -> None:
        """Pin (or clear with an empty/``None`` ``value``) the per-instance DatapointType of a group
        object. ``value`` is a dotted code (``5.001``) or ETS token (``DPST-5-1``); clearing inherits
        the application/product default again."""
        if self._pid is None or self._edit_blocked(device.node_id):
            return
        co = device.find_com_object(co_id)
        if co is None or co.db_id is None:
            return
        token = normalize_datapoint_type(value) if value else None
        if not self._svc.set_com_object_datapoint_type(
            self._pid, co.db_id, token, target=object_history_target(device, co)
        ):
            return
        # Reflect on the live com-object. With a value, update the override and the resolved display
        # DPT in place (non-structural bump keeps the Configure tree/edit state). On a clear, the
        # default DPT is only known after a rebuild, so bump structurally to pull it from the catalog.
        co.datapoint_type_override = token
        row = self._find_com_object_row(co.db_id)
        if row is not None:
            device.set_com_obj_instance_ref(
                co_id,
                _co_instance_ref_from_row(row, co_id)
                or ComObjectInstanceRef(ref_id=co_id),
            )
        if token:
            co.dpt = dpt_from_token(token)
        device.edited_in_place = True
        self._bump(structural=token is None)

    def set_com_object_priority(
        self, device: Device, co_id: str, value: str | None
    ) -> None:
        """Set (or clear with ``None``, inherit the default) the per-instance Priority of a group
        object."""
        if self._pid is None or self._edit_blocked(device.node_id):
            return
        co = device.find_com_object(co_id)
        if co is None or co.db_id is None:
            return
        from xknxeditor.proj.core.events import COM_OBJECT_PRIORITIES

        if value is not None and value not in COM_OBJECT_PRIORITIES:
            raise ValueError(f"Unknown com-object priority {value!r}")
        row = self._find_com_object_row(co.db_id)
        if row is None:
            return
        # The value stored already is no edit, unless the device cannot get it: then it is
        # refused below like any other.
        if row.priority == value and (
            value is None or fixed_priority(device) in (None, value)
        ):
            return
        target = object_history_target(device, co)
        if self._set_native_object_fields(
            device,
            co_id,
            {"priority": value},
            S.HISTORY_EV_SET_PRIORITY,
            {
                "type": "SetComObjectPriority",
                "data": {"target": target, "priority": value},
            },
        ):
            return
        if not self._svc.set_com_object_priority(
            self._pid, co.db_id, value, target=target
        ):
            return
        row = self._find_com_object_row(co.db_id)
        if row is not None:
            device.set_com_obj_instance_ref(
                co_id,
                _co_instance_ref_from_row(row, co_id)
                or ComObjectInstanceRef(ref_id=co_id),
            )
        # Set: reflect in place (non-structural). Clear: the default is only known after a rebuild.
        if value:
            co.priority = value
        device.edited_in_place = True
        self._bump(structural=value is None)

    def _set_native_object_fields(
        self,
        device: Device,
        reference: str,
        fields: Mapping[str, Any],
        label: str,
        label_as: Mapping[str, Any] | None = None,
    ) -> bool:
        """Change a group object of a device configured through a plug-in; ``label_as`` names
        the step in the history as that event (worded when shown)."""
        from xknxeditor.app.plugin_providers import (
            NativeObjectEditValidator,
            provider_for,
        )

        with self._io_lock:
            current = self.find_device_by_node_id(device.node_id) or device
            provider = provider_for(current)
            if provider is None:
                return False
            if hasattr(provider, "validate_object_edit"):
                cast(NativeObjectEditValidator, provider).validate_object_edit(
                    current, fields
                )
            state = provider.read(current)
            sources = (
                state.objects if state.source_objects is None else state.source_objects
            )
            source = next((obj for obj in sources if obj.reference == reference), None)
            if source is None:
                raise ValueError("Group object has no unique compatible native role")
            target = next(obj for obj in state.objects if obj.key == source.key)
            self._configure_plugin(
                current,
                provider,
                state,
                label=label,
                object_changes={target.reference: fields},
                label_as=label_as,
            )
            return True

    def set_com_object_description(
        self, device: Device, co_id: str, value: str | None
    ) -> None:
        """Set (or clear with an empty/``None`` value) the per-instance Description of a group
        object. The description is shown as a tooltip; it has no application default to fall back to,
        so a clear just empties it."""
        if self._pid is None:
            return
        co = device.find_com_object(co_id)
        if co is None or co.db_id is None:
            return
        normalized = value or None
        if not self._svc.set_com_object_description(
            self._pid, co.db_id, normalized, target=object_history_target(device, co)
        ):
            return
        co.description = normalized or ""
        device.edited_in_place = True
        self._bump(structural=False)

    def _find_com_object_row(self, co_db_id: int) -> "ComObjectRow | None":
        """The core ComObject ORM row for ``co_db_id`` (to rebuild its instance-ref overrides)."""
        if self._pid is None:
            return None
        from xknxeditor.proj.models import ComObject as ComObjectRow

        return self._svc.row(self._pid, ComObjectRow, co_db_id)

    def com_object_link_error(self, object_id: int, address_id: int) -> str | None:
        """Preview security checks for one link without making an edit or logging a refusal."""
        if self._pid is None or object_id not in self._objects_by_id():
            return S.GA_SECURE_LINK_REFUSED
        with self._svc.address_for_link(self._pid, address_id, object_id) as ga:
            if ga is None:
                return S.GA_SECURE_LINK_REFUSED
            device, _ = self._objects_by_id()[object_id]
            if ga.effective_security_mode == "On" and not self.secure_commissioning(
                device
            ):
                return S.GA_SECURE_LINK_REFUSED
            return self._link_security_error(object_id, ga, False)

    def _link_security_error(
        self, object_id: int, ga: "LinkAddress", sending: bool
    ) -> str | None:
        if self._link_would_unsecure(object_id, ga):
            return S.GA_SECURE_REQUIRED
        full = self._security_tables_overflow(object_id, ga, is_sending=sending)
        return S.GA_SECURE_TABLES_FULL.format(device=full) if full is not None else None

    @io_guarded(lambda: None)
    def preview_com_object_link(
        self, com_object_id: int, group_address_id: int
    ) -> LinkPreview | None:
        """Describe a link without editing the project. DPT differences are advisory."""
        objects = self._objects_by_id()
        entry = objects.get(com_object_id)
        ga = self.get_group_address(group_address_id)
        if entry is None or ga is None:
            return None

        def participant(db_id: int, device: Device, obj: ComObject) -> LinkParticipant:
            return LinkParticipant(
                db_id,
                device.node_id,
                device.individual_address,
                device.display_name,
                com_object_display_name(obj),
            )

        linked_ids = [link.com_object_id for link in self.get_assignments_for_ga(ga.id)]
        participants = {
            db_id: participant(db_id, *objects[db_id])
            for db_id in linked_ids
            if db_id in objects
        }
        if missing := set(linked_ids) - participants.keys():
            for link in self.device_links():
                if link.group_address_id == ga.id and link.com_object_id in missing:
                    info = self.get_device_info(link.device_id)
                    participants[link.com_object_id] = LinkParticipant(
                        link.com_object_id,
                        link.device_id,
                        (info.individual_address or "") if info else "",
                        (info.name or info.product_name) if info else "",
                        "",
                    )

        obj = entry[1]
        token = obj.dpt.token
        majority = None
        if token and self.group_address_style is GroupAddressStyle.THREE_LEVEL:
            siblings = Counter(
                sibling.datapoint_type
                for sibling in self.group_addresses
                if sibling.id != ga.id
                and sibling.raw >> 8 == ga.raw >> 8
                and sibling.datapoint_type
            )
            if siblings:
                common, count = siblings.most_common(1)[0]
                if (
                    common
                    and token not in common.split()
                    and count * 2 > siblings.total()
                ):
                    majority = common
        return LinkPreview(
            ga.address,
            ga.name,
            participant(com_object_id, *entry),
            com_object_id in linked_ids,
            token,
            ga.datapoint_type,
            datapoint_effect(token, ga.datapoint_type, obj.object_size),
            majority,
            tuple(participants[db_id] for db_id in linked_ids if db_id in participants),
        )

    def link_com_object_to_ga(
        self,
        com_object_id: int,
        group_address_id: int,
        is_sending: bool = False,
        *,
        on_refused: Callable[[str], None] | None = None,
    ) -> int | None:
        """Link a group object to a group address; the id of the link, or None when it was
        refused. ``on_refused`` gets the reason when KNX Secure does not allow the link, before
        it is logged."""
        if self._pid is None or self._link_blocked(com_object_id, group_address_id):
            return None
        from xknxeditor.proj import GroupAddressSecurityError

        def refuse(reason: str) -> None:
            if on_refused is not None:
                on_refused(reason)
            self._log.error(reason)

        with self._svc.address_for_link(
            self._pid, group_address_id, com_object_id
        ) as ga:
            if ga is None:
                return None
            error = self._link_security_error(com_object_id, ga, is_sending)
            if error is not None:
                refuse(error)
                return None
            entry = self._objects_by_id().get(com_object_id)
            obj = entry[1] if entry else None
            token = obj.dpt.token if obj else None
            effect = datapoint_effect(
                token, ga.datapoint_type, obj.object_size if obj else ""
            )
            derive = token if effect == "adopt_dpt" else None
            step = functools.partial(
                self._svc.link_com_object,
                self._pid,
                com_object_id,
                group_address_id,
                sending=is_sending,
                derive_datapoint_type=derive,
                target=self._object_history_target_of(com_object_id),
            )
            if self._step_blocked(step):
                return None
            try:
                with self.noticing_unsecured():
                    link_id = step()
            except GroupAddressSecurityError:
                refuse(S.GA_SECURE_LINK_REFUSED)
                return None
            if effect in ("same_size", "different_size", "unknown_size"):
                self._report_link_dpt(com_object_id, ga)
            elif derive:
                self._log.info(
                    S.LINK_DPT_ADOPTED.format(
                        address=format_ga(ga.address, self.group_address_style),
                        dpt=link_dpt_name(derive),
                    )
                )
        self._bump(structural=False)
        return link_id

    def set_com_object_sending(self, com_object_id: int, group_address_id: int) -> bool:
        """Let a group object send on this one of the group addresses it is linked to, in place
        of the one it sent on, as one undo step. Checked like a new link; refused also when the
        device's plug-in configuration decides on it. Returns whether the object sends on the
        group address now; raises ``ValueError`` when it is not linked to it."""
        if self._pid is None:
            return False
        link = next(
            (
                link
                for link in self.get_links_for_com_object(com_object_id)
                if link.group_address_id == group_address_id
            ),
            None,
        )
        if link is None:
            raise ValueError("The group object is not linked to this group address")
        if link.is_sending:
            return True
        if self._plugin_decides_sending(com_object_id):
            self._refuse_edit(S.PLUGIN_DECIDES_SENDING)
            return False
        with self._svc.address_for_link(
            self._pid, group_address_id, com_object_id
        ) as ga:
            if ga is None:
                return False
            full = self._security_tables_overflow(com_object_id, ga, link.id)
            if full is not None:
                self._refuse_edit(S.GA_SECURE_TABLES_FULL.format(device=full))
                return False
            step = functools.partial(
                self._svc.set_com_object_sending,
                self._pid,
                link.id,
                target=self._object_history_target_of(com_object_id),
            )
            if self._step_blocked(step):
                return False
            step()
            self._report_link_dpt(com_object_id, ga)
        self._bump(structural=False)
        return True

    def _plugin_decides_sending(self, com_object_id: int) -> bool:
        """Whether the plug-in configuration of the group object's device decides on which
        address the object sends, so that the project's choice would not reach the device."""
        from xknxeditor.app.plugin_providers import SendingAddressProvider, provider_for

        entry = self._objects_by_id().get(com_object_id)
        if entry is None:
            return False
        device, co = entry
        provider = provider_for(device)
        return isinstance(
            provider, SendingAddressProvider
        ) and provider.decides_sending(device, co.id)

    def _object_history_target_of(self, co_db_id: int) -> str:
        """The group object with the database id ``co_db_id`` as the history names it ("" when
        it is not shown)."""
        entry = self._objects_by_id().get(co_db_id)
        return object_history_target(*entry) if entry else ""

    def _report_link_dpt(self, com_object_id: int, ga: "LinkAddress") -> None:
        entry = self._objects_by_id().get(com_object_id)
        if entry is None:
            return
        device, obj = entry
        if datapoint_effect(obj.dpt.token, ga.datapoint_type, obj.object_size) not in (
            "same_size",
            "different_size",
            "unknown_size",
        ):
            return
        self._warn_of_edit(
            S.LINK_DPT_KEPT.format(
                address=format_ga(ga.address, self.group_address_style),
                address_dpt=link_dpt_name(ga.datapoint_type),
                device=device.display_name,
                object=com_object_display_name(obj),
                object_dpt=link_dpt_name(obj.dpt.token),
            )
        )

    def unlink_com_object_from_ga(
        self,
        assignment_id: int,
        com_object_id: int = 0,
        group_address_id: int = 0,
        is_sending: bool = False,
    ) -> None:
        if self._pid is None:
            return
        co_db_id = com_object_id or self._svc.com_object_of_link(
            self._pid, assignment_id
        )
        if self.programming_conflict(None) is not None and any(
            self._edit_blocked(node)
            for node in self._svc.devices_affected_by_unlink(self._pid, assignment_id)
        ):
            return
        step = functools.partial(
            self._svc.unlink_com_object,
            self._pid,
            assignment_id,
            target=self._object_history_target_of(co_db_id) if co_db_id else "",
        )
        if self._step_blocked(step):
            return
        with self.noticing_outgrown():
            step()
        self._bump(structural=False)

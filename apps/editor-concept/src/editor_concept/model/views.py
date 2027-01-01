"""A revision's lightweight indexes. Product evaluators belong to the service."""

from collections import OrderedDict, defaultdict
from functools import cached_property

from editor_concept import contract as c
from xknxeditor.app.device import Device
from xknxeditor.app.dpt import dpt_from_token
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.prod import MasterData
from xknxeditor.proj.core.service import (
    DeviceInfo,
    GroupRangeInfo,
    SpaceDeviceInfo,
    SpaceInfo,
)
from xknxeditor.proj.core.space_rules import SPACE_TYPES, holds_devices

from .building import choices
from .common import missing, tr
from .device_types import device_class
from .history import History
from .pages import Pages
from .points import code, group, hint_sizes, side
from .rooms import FOLD_AFTER, Rooms
from .search import Index


class Building:
    def __init__(self, p: ProjectService, revision: int) -> None:
        self.rooms = Rooms()
        self.spaces: dict[int, c.Node] = {}
        self.devices: dict[int, c.Node] = {}
        self.paths: dict[int, list[str]] = {}
        self.locations: dict[int, list[str]] = {}
        self.space_of: dict[int, int] = {}
        self.descriptions: dict[int, str] = {}  # Of the spaces.
        view = p.buildings_view()

        self.tree = c.Tree(
            device_types=[kind for kind in SPACE_TYPES if holds_devices(kind)],
            child_types={kind: choices(kind) for kind in SPACE_TYPES},
            fold_after=FOLD_AFTER,
            revision=revision,
            spaces=[self.branch(s, []) for s in view.spaces],
            unplaced=[self.leaf(d, []) for d in view.unassigned],
        )

    def leaf(self, d: SpaceDeviceInfo, path: list[str]) -> c.Node:
        self.locations[d.id] = path
        node = c.Node(
            id=d.id,
            kind="device",
            device_class="unknown",
            is_rail_mounted=None,
            type="Device",
            name=d.name or d.product_name or d.hardware_name,
            device_name=d.name,
            description=d.description,
            product=d.product_name or d.hardware_name,
            address=d.individual_address or None,
            holds_devices=False,
            children=[],
        )
        self.devices[d.id] = node
        return node

    def branch(self, s: SpaceInfo, path: list[str]) -> c.Node:
        self.rooms.add(s)
        path = [*path, s.name]
        self.paths[s.id] = path
        self.descriptions[s.id] = s.description
        self.space_of.update((d.id, s.id) for d in s.devices)
        node = c.Node(
            id=s.id,
            kind="space",
            device_class="unknown",
            is_rail_mounted=None,
            type=s.space_type,
            name=s.name,
            device_name="",
            description=s.description,
            product="",
            address=None,
            holds_devices=holds_devices(s.space_type),
            children=[self.branch(child, path) for child in s.children]
            + [self.leaf(d, path) for d in s.devices],
        )
        self.spaces[s.id] = node
        return node


class Addresses:
    def __init__(self, p: ProjectService) -> None:
        self.raw = {g.id: g for g in p.group_addresses}
        self.ranges: dict[int, GroupRangeInfo] = {}
        paths: dict[int, list[str]] = {}
        self.folders: dict[int, GroupRangeInfo] = {}
        self.range_ids: dict[int, list[int]] = {}

        stack: list[tuple[GroupRangeInfo, list[str], list[int]]] = [
            (folder, [], []) for folder in p.get_group_range_tree()
        ]
        while stack:
            folder, parents, parent_ids = stack.pop()
            self.folders[folder.id] = folder
            path = [*parents, folder.name]
            ids = [*parent_ids, folder.id]
            for ga in folder.group_addresses:
                self.range_ids[ga.id] = ids
                self.ranges[ga.id] = folder
                paths[ga.id] = path
            stack.extend((child, path, ids) for child in folder.children)
        self.by_id = {
            g.id: c.GroupAddress(
                id=g.id,
                name=g.name,
                address=g.address,
                dpt=code(dpt_from_token(g.datapoint_type)),
                range=paths.get(g.id, []),
                links=0,
            )
            for g in self.raw.values()
        }
        self.links: dict[int, list[c.Link]] = defaultdict(list)
        self.members: dict[int, list[tuple[int, int, bool]]] = defaultdict(list)
        for link in p.device_links():
            ga = self.by_id.get(link.group_address_id)
            if ga is None:
                continue
            ga["links"] += 1
            self.links[link.com_object_id].append(
                c.Link(
                    group_address_id=ga["id"],
                    address=ga["address"],
                    name=ga["name"],
                    sending=link.is_sending,
                )
            )
            self.members[ga["id"]].append(
                (
                    link.device_id,
                    link.com_object_id,
                    bool(link.is_sending and link.communication and link.transmit),
                )
            )


class Views:
    @cached_property
    def history(self) -> History:
        return History(self)

    def __init__(
        self, p: ProjectService, revision: int, master: MasterData | None = None
    ) -> None:
        self.p = p
        self.link_edit: tuple[int, set[int]] | None = None
        self._rooms: Rooms | None = None
        self._index: Index | None = None
        self._previous_index: Index | None = None
        self.generation = p.generation
        self.sizes = hint_sizes(master)
        self.has_master = master is not None and master.raw is not None
        self.revision = revision
        self.service_revision = p.revision
        self.product_names: dict[int, tuple[str, ...]] = {}
        self.command_classes: dict[int, c.DeviceClass] = {}
        self.cards: dict[int, c.DeviceCard] = {}
        self.points: dict[int, list[c.Point]] = {}
        self.objects: dict[int, tuple[c.Point, c.ObjectView]] = {}
        self.pages: OrderedDict[int, Pages] = OrderedDict()
        self.menus: dict[int, list[c.Page]] = {}
        self.pending: set[int] = set()
        self.priority: set[int] = set()
        self.last_candidates: (
            tuple[tuple[bool, tuple[int, ...]], int, list[c.Candidate]] | None
        ) = None
        self.problems: dict[int, str] = {}

    @cached_property
    def building(self) -> Building:
        building = Building(self.p, self.revision)
        self._rooms = building.rooms
        # One bulk project read, shared with cards and search. Catalog summaries
        # are indexed by product reference and require no application program.
        refs = {d.product_ref_id for d in self.stored.values() if d.product_ref_id}
        products = {ref: self.p.catalog.find_product(ref) for ref in refs}
        for id, node in building.devices.items():
            info = self.stored.get(id)
            product = products.get(info.product_ref_id) if info else None
            names = (node["product"], info.hardware_name if info else "")
            if product:
                node["is_rail_mounted"] = product.is_rail_mounted
                names += (product.main_name or product.name or "",)
                if (
                    info
                    and product.hardware2program_ref_id == info.hardware2program_ref_id
                ):
                    names += (product.application_name or "",)
            self.product_names[id] = names
            node["device_class"] = self.command_classes.get(id) or device_class(*names)

        return building

    @cached_property
    def addresses(self) -> Addresses:
        return Addresses(self.p)

    @cached_property
    def devices(self) -> dict[int, Device]:
        return {d.node_id: d for d in self.p.devices}

    @property
    def index(self) -> Index:
        if self._index is None:
            index = Index(self)
            if self._previous_index:
                for id in self.points:
                    index.retain(self, self._previous_index, id)
                self._previous_index = None
            self._index = index
        return self._index

    def refreshed_links(
        self, obj: c.ObjectView, changed: set[int] | None
    ) -> list[c.Link]:
        # Only a successful link plan on the immediately following service
        # revision can tell us exactly which assignments changed.
        if changed is None:
            return self.addresses.links.get(obj["id"], [])
        if obj["id"] not in changed:
            return obj["links"]
        return [
            c.Link(
                group_address_id=ga.id,
                address=ga.address,
                name=ga.name,
                sending=link.is_sending,
            )
            for link in self.p.get_links_for_com_object(obj["id"])
            if (ga := self.p.get_group_address(link.group_address_id))
        ]

    @cached_property
    def stored(self) -> dict[int, DeviceInfo]:
        return self.p.get_device_infos()

    @cached_property
    def owners(self) -> dict[int, int]:
        return {
            o.db_id: d.node_id
            for d in self.devices.values()
            for o in d.com_objects
            if o.db_id is not None
        }

    @cached_property
    def board_points(self) -> dict[int, list[c.Point]]:
        rooms = self._rooms or self.building.rooms
        return rooms.annotate(self.points)

    def retain(self, previous: "Views") -> None:
        """The service keeps Device identity only for unchanged product inputs.

        Device names and individual addresses can change in place. Project structure
        and links are revision-specific, even when every product is unchanged.
        """
        if not previous.points or self.sizes != previous.sizes:
            return
        self._previous_index = previous._index or previous._previous_index
        edit = previous.link_edit
        changed = edit[1] if edit and edit[0] == self.service_revision else None
        if changed is not None:
            self._rooms = previous._rooms
        self.pending.update(previous.pending.intersection(self.devices))
        self.priority.update(previous.priority.intersection(self.devices))
        for id, points in previous.points.items():
            device = self.devices.get(id)
            if not device or (changed is None and id not in self.building.devices):
                continue
            if previous.devices[id] is not device or device.edited_in_place:
                self.pending.add(id)
                continue
            if kind := previous.command_classes.get(id):
                self.command_classes[id] = kind
                # A link-only revision builds its tree lazily from command_classes.
                if changed is None:
                    self.building.devices[id]["device_class"] = kind
            location = self.building.locations.get(id, []) if changed is None else []
            self.points[id] = []
            for point in points:
                # A link-only edit cannot move or rename a device.
                if changed is not None and not any(
                    obj["id"] in changed for obj in point["objects"]
                ):
                    self.points[id].append(point)
                    for obj in point["objects"]:
                        self.objects[obj["id"]] = previous.objects[obj["id"]]
                    continue
                objects: list[c.ObjectView] = []
                for obj in point["objects"]:
                    links = self.refreshed_links(obj, changed)
                    objects.append(
                        obj if links == obj["links"] else {**obj, "links": links}
                    )
                updated: c.Point = {
                    **point,
                    "device_name": device.display_name,
                    "device_address": device.individual_address or None,
                    "space": point["space"]
                    if changed is not None
                    else (location[-1] if location else ""),
                    "objects": objects,
                }
                if point["kind"] == "unit":
                    updated["label"] = device.display_name
                self.points[id].append(updated)
                self.objects.update((o["id"], (updated, o)) for o in objects)
            self.menus[id] = previous.menus[id]
        self.pages.update(
            (id, pages) for id, pages in previous.pages.items() if id in self.points
        )

    def prepare(self, id: int, *, parameters: bool = False) -> bool:
        if id in self.points and (not parameters or id in self.pages):
            if parameters:
                self.pages.move_to_end(id)
            return True
        d = self.devices.get(id)
        if not d or id in self.problems:
            self.pending.discard(id)
            return False
        if not self.p.application_ready(d):
            self.pending.add(id)
            if parameters:
                self.priority.add(id)
            return False
        self.pending.discard(id)
        self.priority.discard(id)
        try:
            pages = Pages()
            pages.visit(d.get_ui())
            pages.count_changed()
            if id not in self.points:
                path = self.building.locations.get(id, [])
                points = group(
                    d, pages, path[-1] if path else "", self.addresses.links, self.sizes
                )
                index = self.index
                self.points[id] = points
                self.objects.update(
                    (o["id"], (pt, o)) for pt in points for o in pt["objects"]
                )
                self.menus[id] = pages.roots
                index.device(self, id, pages)
            if parameters:
                self.pages[id] = pages
            if len(self.pages) > 4:
                self.pages.popitem(last=False)
            return True
        except (ValueError, KeyError, IndexError, RuntimeError) as e:
            self.problems[id] = str(e)
            return False

    @cached_property
    def needs_master(self) -> set[str]:
        """Only embedded products absent from the local catalog need wrapping."""
        if self.has_master or not self.p.pid:
            return set()
        metadata = self.p.get_project_metadata()
        if not metadata or metadata.master_data_size:
            return set()
        # Only the core service exposes which programs the file carries. Reuse
        # the same query as the project importer, without opening a second database.
        carried = self.p._svc.product_data_programs(self.p.pid)  # pyright: ignore[reportPrivateUsage]
        unloaded = {d.program_ref for d in self.p.unloaded_devices}
        return {
            ref
            for ref in carried
            if ref in unloaded and not self.p.catalog.has_product_file(ref)
        }

    def _problem(self, id: int, device: DeviceInfo | None) -> str:
        if id in self.problems:
            return self.problems[id]
        if id in self.devices:
            return tr("Loading product data…", "Produktdaten werden geladen…")
        if device and device.hardware2program_ref_id in self.needs_master:
            return tr(
                "KNX master data is missing. Reopen the project with internet access.",
                "KNX-Stammdaten fehlen. Bitte das Projekt mit Internetzugang erneut öffnen.",
            )
        return tr("Product data missing.", "Produktdaten fehlen.")

    def card(self, id: int) -> c.DeviceCard:
        if id in self.cards:
            return self.cards[id]
        node = self.building.devices.get(id)
        if not node:
            missing()
        d = self.stored.get(id)
        loaded = self.prepare(id)
        points = self.points.get(id, [])
        problem = None if loaded else self._problem(id, d)
        # Only use points that this view already requested. A switch command
        # alone says little, since dimmers have one too.
        if points and node["device_class"] == "unknown":
            commands = {
                o["dpt"]
                for pt in points
                if pt["side"] == "load"
                for o in pt["objects"]
                if o["role"] == "command"
                and o["can_receive"]
                and o["dpt"]
                and not o["dpt_from_text"]
            }
            node["device_class"] = device_class(
                *self.product_names[id], commands=commands
            )
            if node["device_class"] != "unknown":
                self.command_classes[id] = node["device_class"]
        card = c.DeviceCard(
            device_class=node["device_class"],
            id=id,
            name=node["name"],
            address=node["address"],
            manufacturer=d.manufacturer_name if d else "",
            order_number=d.order_number if d else "",
            product=d.product_name if d else "",
            loaded=loaded,
            problem=problem,
            points=len(points),
            linked_points=sum(any(o["links"] for o in pt["objects"]) for pt in points),
            side=side(pt["side"] for pt in points),
        )
        if loaded:
            self.cards[id] = card
        return card

    def participant(
        self, id: int, sends: bool, device: int | None = None
    ) -> c.Participant:
        if id in self.objects:
            pt, obj = self.objects[id]
            label = " · ".join(
                dict.fromkeys(filter(None, [pt["label"], obj["name"], obj["function"]]))
            )
            if sends and obj["role"] == "value" and obj["can_receive"]:
                sends = False
                label += " · " + tr("May request a value", "Kann einen Wert abfragen")
            return c.Participant(
                object_id=id,
                device_id=pt["device_id"],
                device=pt["device_name"],
                space=pt["space"],
                label=label,
                role=obj["role"],
                sends=sends,
                receives=obj["can_receive"],
            )
        if device is None:
            missing()
        path = self.building.locations.get(device, [])
        node = self.building.devices.get(device)
        d = self.devices.get(device)
        co = next((o for o in d.com_objects if o.db_id == id), None) if d else None
        return c.Participant(
            object_id=id,
            device_id=device,
            device=node["name"] if node else str(device),
            space=path[-1] if path else "",
            label=f"#{co.number} {co.name} {co.function_text}" if co else f"#{id}",
            role="unknown",
            sends=sends,
            receives=not co or (co.flags.communication and co.flags.write),
        )

    def participants(self, id: int) -> list[c.Participant]:
        members = self.addresses.members.get(id, [])
        return [
            self.participant(obj, sends, device) for device, obj, sends in members
        ] + self.users(id)

    def unlisted(self, id: int) -> list[c.Participant]:
        """The participants no point stands for, now or after its product is read."""
        members = self.addresses.members.get(id, [])
        return [
            self.participant(obj, sends, device)
            for device, obj, sends in members
            if device not in self.devices or device in self.problems
        ] + self.users(id)

    def address_uses(self, id: int, participants: list[c.Participant]) -> list[str]:
        labels = [
            " · ".join(dict.fromkeys((x["device"], x["label"])))
            for x in participants
            if x["object_id"] is None
        ]
        ga = self.addresses.raw[id]
        if ga.central:
            labels.append(tr("Central address", "Zentraladresse"))
        for device in self.p.embedded_group_addresses().get(ga.raw, ()):
            labels.append(tr("Plug-in data", "Plug-in-Daten") + " · " + device)
        return labels

    def users(self, id: int) -> list[c.Participant]:
        """What uses the address without a group object."""
        result: list[c.Participant] = []
        for use in self.p.group_address_uses().get(id, ()):
            label = {
                "tunnel": tr("Bus interface", "Busschnittstelle"),
                "function": tr("Function", "Funktion"),
                "another_program": tr("Another program", "Anderes Programm"),
            }.get(use.kind, self.p.integration_label(use.kind))
            participant = c.Participant(
                object_id=None,
                device_id=None,
                device=label,
                space="",
                label=use.name or label,
                role="unknown",
                sends=use.kind == "another_program"
                or any(
                    i.name == use.kind and self.addresses.raw[id].raw in i.senders()
                    for i in self.p.integrations
                ),
                receives=True,
            )
            if use.kind == "tunnel":
                participant["interface"] = True
            result.append(participant)
        return result

"""Rooms served by a channel, independent of where the actuator is mounted."""

import re
from collections import defaultdict

from editor_concept import contract as c
from xknxeditor.proj.core.service import SpaceInfo

FOLD_AFTER = 5


class RoomNames:
    def __init__(self, rooms: dict[int, tuple[str, str]]) -> None:
        self.tokens: dict[str, dict[int, str]] = defaultdict(dict)
        for room, labels in rooms.items():
            for value in labels:
                key = value.strip().casefold()
                if len(key) < 3 or key in {
                    "room",
                    "raum",
                    "zimmer",
                    "space",
                    "bereich",
                    "neu",
                    "new",
                    "default",
                    "standard",
                }:
                    continue
                self.tokens[key][room] = value
        choices = "|".join(map(re.escape, sorted(self.tokens, key=len, reverse=True)))
        self.pattern = re.compile(r"(?<!\w)(?:" + choices + r")(?!\w)")

    def find(self, text: str) -> dict[int, str]:
        result: dict[int, str] = {}
        if self.tokens:
            for match in self.pattern.finditer(text.casefold()):
                result.update(self.tokens[match[0]])
        return result


class Rooms:
    def __init__(self) -> None:
        self.labels: dict[int, tuple[str, str]] = {}
        self.devices: dict[int, int] = {}
        self.functions: dict[int, set[int]] = defaultdict(set)

    def add(self, space: SpaceInfo) -> None:
        if space.space_type != "Room":
            return
        self.labels[space.id] = (space.name, space.number)
        self.devices.update((d.id, space.id) for d in space.devices)
        for fn in space.functions:
            for ref in fn.group_addresses:
                self.functions[ref.group_address_id].add(space.id)

    def annotate(self, points: dict[int, list[c.Point]]) -> dict[int, list[c.Point]]:
        if not self.labels:
            return points
        names = RoomNames(self.labels)
        members: dict[int, set[int]] = defaultdict(set)
        listeners: dict[int, set[str]] = defaultdict(set)
        for device, channels in points.items():
            for point in channels:
                for obj in point["objects"]:
                    for link in obj["links"]:
                        ga = link["group_address_id"]
                        if device in self.devices:
                            members[ga].add(device)
                        if obj["can_receive"]:
                            listeners[ga].add(point["id"])

        def evidence(pt: c.Point) -> list[c.RoomEvidence]:
            addresses = {
                link["group_address_id"]: link["name"]
                for o in pt["objects"]
                for link in o["links"]
            }
            linked = {
                self.devices[d]
                for ga in addresses
                if len(listeners[ga]) <= FOLD_AFTER
                for d in members[ga]
                if d != pt["device_id"]
            }
            if linked:
                return [
                    c.RoomEvidence(room=r, via="link", text=self.labels[r][0])
                    for r in sorted(linked)
                ]
            assigned = {r for ga in addresses for r in self.functions[ga]}
            if assigned:
                return [
                    c.RoomEvidence(room=r, via="function", text=self.labels[r][0])
                    for r in sorted(assigned)
                ]
            found = names.find(pt["label"])
            for name in addresses.values():
                found.update(names.find(name))
            return [
                c.RoomEvidence(room=r, via="name", text=text)
                for r, text in found.items()
            ]

        return {
            device: [
                {**pt, "room_id": self.devices.get(device), "serves": evidence(pt)}
                for pt in channels
            ]
            for device, channels in points.items()
        }

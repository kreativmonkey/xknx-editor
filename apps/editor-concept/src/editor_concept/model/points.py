"""Conservative interpretation of product texts, independent of device brands."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import replace

from editor_concept import contract as c
from xknxeditor.app.device import ComObject, Device, object_size_text
from xknxeditor.app.device_channels import com_object_channels
from xknxeditor.app.dpt import DPT, dpt_from_token
from xknxeditor.app.plugins.health.type_sizes import datapoint_type_size
from xknxeditor.prod import MasterData

from .common import tr
from .pages import Pages
from .recognition import INPUT, manufacturer, plain_status, received
from .recognition import role as role


def code(dpt: DPT) -> str | None:
    if not dpt.major:
        return None
    return dpt.code if dpt.has_subtype else str(dpt.major)


def object_view(
    obj: ComObject,
    links: list[c.Link],
    sizes: dict[str, str] | None = None,
    fixed: ComObject | None = None,
) -> c.ObjectView:
    assert obj.db_id is not None
    f = obj.flags
    fixed = fixed or manufacturer(obj)
    hint = None
    if not obj.dpt.major and sizes:
        matches = re.findall(
            r"\b(?:DPT[ _](\d+)\.(\d{3})|DPST-(\d+)-(\d+))\b",
            fixed.name + " " + fixed.function_text,
            re.I,
        )
        if len(matches) == 1:
            main, sub, dpst_main, dpst_sub = matches[0]
            token = f"{int(main or dpst_main)}.{int(sub or dpst_sub):03}"
            if sizes.get(token) == obj.object_size:
                hint = token
                fixed.dpt = dpt_from_token(token)
    return c.ObjectView(
        id=obj.db_id,
        number=obj.number,
        name=obj.name,
        function=obj.function_text,
        dpt=code(obj.dpt) or hint,
        dpt_from_text=bool(hint),
        dpt_name=obj.dpt.name if obj.dpt.major else None,
        size=object_size_text(obj.object_size),
        flags="".join(
            k if v else "-"
            for k, v in zip(
                "CRWTU",
                (f.communication, f.read, f.write, f.transmit, f.update),
                strict=True,
            )
        ),
        role=role(fixed),
        can_send=f.communication and f.transmit,
        can_receive=f.communication and f.write,
        links=links,
    )


def side(sides: Iterable[c.Side]) -> c.Side:
    known = set(sides) - {"unknown"}
    if "both" in known or len(known) > 1:
        return "both"
    return "control" if "control" in known else "load" if "load" in known else "unknown"


def hint_sizes(master: MasterData | None) -> dict[str, str]:
    if not master or not master.raw or not master.raw.datapoint_types:
        return {}
    return {
        f"{main.number}.{sub.number:03}": size
        for main in master.raw.datapoint_types.datapoint_type
        if main.datapoint_subtypes and (size := datapoint_type_size(main.number))
        for sub in main.datapoint_subtypes.datapoint_subtype
    }


CHANNEL = re.compile(
    r"^(?:(?:light |licht)?(?:channel|kanal)|button|taste|rocker|wippe|eingang|input|ausgang|output|in|k|f)\s*(?:\d+|[a-z])\b",
    re.I,
)
KEY = re.compile(
    r"^(F\d+(?:/\d+)?(?=:|$)|(?:slap-button|patsch-taste) (?:short|long|kurz|lang))",
    re.I,
)
PREFIX = re.compile(
    r"^(.+?(?:\d+|\b[a-z]))\s*(?=[:,]|- |\b(?:kurz|lang|short|long)\b)", re.I
)


def prefix(o: ComObject) -> str:
    for value in (o.name, o.function_text):
        name = re.sub(r"\[.*?\]", "", value).strip()
        if match := KEY.match(name) or PREFIX.match(name):
            return match[1]
    return ""


def function_name(o: ComObject) -> str:
    if match := re.fullmatch(
        r"(.*) [-\u2013] (?:setting|vorgabe|status)", o.function_text, re.I
    ):
        return match[1]
    return (
        re.sub(
            r"^(?:control_|status_)\s*|\s*\[(?:DPT|DPST).*?\]|\s*\(set\)|\s* - (?:input|output|eingang|ausgang)$",
            "",
            o.name,
            flags=re.I,
        )
        .strip()
        .removeprefix("AC ")
    )


def channel_function(obj: c.ObjectView, fixed: ComObject) -> str:
    text = fixed.function_text.strip().casefold()
    dpt = obj["dpt"]
    if obj["role"] == "command" and dpt == "1.001" and not re.search("stopp?", text):
        return "switch"
    if obj["role"] == "status" and dpt in {"1.001", "1.011"} and plain_status(text):
        return "switch"
    if dpt == "5.001" and "position" in text:
        return "slat" if re.search("lamellen|slat", text) else "position"
    if re.search(r" [-\u2013] (?:setting|vorgabe|status)$", text):
        return function_name(fixed).casefold()
    return ""


def finish(pt: c.Point, fixed: dict[int, ComObject]) -> None:
    commands = [o for o in pt["objects"] if o["role"] == "command"]
    pt["side"] = side(
        "load" if received(fixed[o["id"]]) or not o["can_send"] else "control"
        for o in commands
    )

    def main(source: bool) -> int | None:
        if pt["kind"] != "channel":
            return None
        for d in ("1.001", "1.008", "3.007", "5.001"):
            options = [
                o
                for o in commands
                if o["dpt"] == d
                and not o["dpt_from_text"]
                and (
                    o["can_send"] and not received(fixed[o["id"]])
                    if source
                    else o["can_receive"]
                    and not re.match(INPUT, fixed[o["id"]].name, re.I)
                )
                and not re.search(
                    r"\b(?:extension input|auxiliary input|nebenstelle|additional|zusatz)",
                    fixed[o["id"]].name,
                    re.I,
                )
                and not re.search("stopp?$", fixed[o["id"]].function_text, re.I)
            ]
            if d == "5.001":
                if not source and any(
                    o["role"] == "unknown"
                    and o["can_receive"]
                    and o["dpt"] in {"1.007", "1.008"}
                    for o in pt["objects"]
                ):
                    return None
                options = [
                    o
                    for o in options
                    if not re.search(
                        "slat|lamellen", fixed[o["id"]].function_text, re.I
                    )
                ] or options
            if options:
                return options[0]["id"] if len(options) == 1 else None
        return None

    pt["main_source_id"] = main(True)
    pt["main_target_id"] = main(False)
    buckets: dict[str, list[c.ObjectView]] = defaultdict(list)
    for o in pt["objects"]:
        product = fixed[o["id"]]
        key = function_name(product).casefold()
        if pt["kind"] != "unit":
            function = channel_function(o, product)
            key = f"{function}:{o['size']}" if function and o["size"] else ""
        buckets[key].append(o)
    for key, items in buckets.items():
        writes = [o for o in items if o["can_receive"] and o["role"] == "command"]
        sends = [
            o
            for o in items
            if o["can_send"] and not o["can_receive"] and o["role"] == "status"
        ]
        pair: list[int] = []
        if pt["kind"] == "unit":
            writes = [o for o in items if o["can_receive"]]
            sends = [o for o in items if o["can_send"] and not o["can_receive"]]
        if key and len(writes) == len(sends) == 1:
            pair = [writes[0]["id"], sends[0]["id"]]
            pt["functions"].append(
                c.Function(
                    label=(
                        function_name(fixed[pair[0]])
                        if pt["kind"] == "unit"
                        else writes[0]["function"] or writes[0]["name"]
                    ),
                    objects=pair,
                )
            )
        for o in items:
            if o["id"] not in pair:
                pt["functions"].append(
                    c.Function(
                        label=(o["name"] if pt["kind"] == "unit" else o["function"])
                        or o["name"],
                        objects=[o["id"]],
                    )
                )
    mains = {pt["main_source_id"], pt["main_target_id"]}
    pt["functions"].sort(
        key=lambda fn: (
            0
            if fn["objects"][0] in mains
            else 1
            if re.search("on/off|ein/aus", fn["label"], re.I)
            else 2
        )
    )


def group(
    device: Device,
    pages: Pages,
    space: str,
    links: dict[int, list[c.Link]],
    sizes: dict[str, str] | None = None,
) -> list[c.Point]:
    channels = com_object_channels(device.get_ui())
    editable = (
        {
            row["ref_id"]: c.ChannelName(
                ref_id=row["ref_id"],
                maximum=int(row["maximum"]) if row["maximum"] is not None else None,
            )
            for rows in pages.rows.values()
            for row in rows
            if row["kind"] == "text" and row["editable"] and not row["value"]
        }
        if pages.name_refs
        else {}
    )
    modules = device.get_com_object_modules()
    for key, label in modules.items():
        if key and (device.native_objects is not None or "_CH-" in key):
            for co in device.get_filtered_com_objects([key]):
                channels.setdefault(co.id, (key, label, 0))
    originals = {
        o.db_id: o for o in device.get_visible_com_objects() if o.db_id is not None
    }
    fixed = {
        i: manufacturer(o, device, pages.rendered.get(o.id, ("", "")))
        for i, o in originals.items()
    }
    objects = {
        i: object_view(o, links.get(i, []), sizes, fixed[i])
        for i, o in originals.items()
    }
    if any(
        v["role"] == "command" and v["can_send"] and not v["can_receive"]
        for v in objects.values()
    ):
        for i, v in objects.items():
            if (
                v["can_receive"]
                and re.match(r"^(?:status )?led", fixed[i].name, re.I)
                and (
                    v["role"] == "command"
                    or (
                        v["role"] == "unknown"
                        and not v["can_send"]
                        and role(replace(fixed[i], name="")) == "command"
                    )
                )
            ):
                v["role"] = "other"
    unit = (
        not channels
        and any(
            received(o) or re.match("status_", o.name, re.I) for o in fixed.values()
        )
        and not any(
            CHANNEL.match(o.name)
            or CHANNEL.match(pages.labels.get(pages.objects.get(o.id, ""), ""))
            for o in fixed.values()
        )
    )
    identities = {
        i: match.group() for i, o in fixed.items() if (match := CHANNEL.match(o.name))
    }
    duplicates = Counter(
        (identities[i], fixed[i].function_text, code(fixed[i].dpt)) for i in identities
    )
    ambiguous = {name for (name, _, _), count in duplicates.items() if count > 1}
    from_name: set[str] = set()
    groups: dict[str, list[int]] = defaultdict(list)
    labels: dict[str, tuple[str, str, c.PointKind]] = {}
    for i, o in fixed.items():
        page = pages.objects.get(o.id, "")
        kind: c.PointKind = "channel"
        if re.match(INPUT, o.name, re.I):
            key = label = o.name.split(" - ")[0]
            reason = tr("Input", "Eingang")
        elif unit:
            key, label, reason, kind = (
                "unit",
                device.display_name,
                tr("Device functions", "Gerätefunktionen"),
                "unit",
            )
        elif channel := channels.get(o.id):
            key, label, _ = channel
            reason = tr("ETS channel", "ETS-Kanal")
        elif instance := re.match(r".*?_MI-\d+", o.id):
            key = instance.group()
            label = modules.get(key) or pages.labels.get(page) or o.name
            reason = tr("Module instance", "Modulinstanz")
        elif page and (i not in identities or identities[i] in ambiguous):
            key, label = page, pages.labels[page]
            reason = tr("Parameter page", "Parameterseite")
            if not CHANNEL.match(label):
                kind = "other"
        else:
            key = label = identities.get(i) or o.name or o.id
            from_name.add(key)
            reason = tr("Object name", "Objektname")
            if not CHANNEL.match(label):
                kind = "other"
        if not unit and not CHANNEL.match(label) and not CHANNEL.match(o.name):
            if re.search(r"\b(?:zentral|central|gesamt|total)", o.name, re.I):
                kind = (
                    "other"
                    if o.dpt.major in {9, 10, 11, 14, 16, 27}
                    or (
                        o.flags.transmit
                        and not o.flags.write
                        and objects[i]["role"] != "command"
                    )
                    or re.search(
                        "status|in betrieb|in operation", o.function_text, re.I
                    )
                    or re.search("gesamt|total", o.name, re.I)
                    else "central"
                )
                from_name.add(kind + ":" + o.name)
                key, label, reason = (
                    kind + ":" + o.name,
                    o.name,
                    tr("Object name", "Objektname"),
                )
            elif re.fullmatch("general|allgemein|device|gerät", label, re.I):
                kind = "other"
        groups[key].append(i)
        labels[key] = label, reason, kind
    result: list[c.Point] = []
    for key, ids in groups.items():
        base, why, category = labels[key]
        prefixes = {i: prefix(fixed[i]) for i in ids}
        # A missing rendered key can still have an unambiguous module sibling.
        for i in ids:
            if (
                not prefixes[i]
                and originals[i].text_override
                and (instance := re.match(r".*?_MI-\d+_", fixed[i].id))
            ):
                siblings = {
                    prefixes[j]
                    for j in ids
                    if prefixes[j] and fixed[j].id.startswith(instance.group())
                }
                prefixes[i] = (
                    next(iter(siblings))
                    if len(siblings) == 1
                    else instance.group().rstrip("_")
                )
        counts = Counter(filter(None, prefixes.values()))
        split = sum(n >= 2 for n in counts.values()) >= 2
        parts: dict[str, list[int]] = defaultdict(list)
        for i, value in prefixes.items():
            separate = (
                category not in {"central", "unit"}
                and value
                and (
                    (split and counts[value] >= 2)
                    or KEY.match(value)
                    or "_MI-" in value
                    or re.fullmatch(r"(?:zähler|counter) \d+", value, re.I)
                )
            )
            parts[value if separate else ""].append(i)
        for part, members in parts.items():
            label = part or base
            if key in from_name and not part:
                rendered: set[str] = set()
                for i in members:
                    obj = originals[i]
                    title = (
                        pages.rendered.get(obj.id, ("", ""))[0]
                        if obj.text_override
                        else obj.name
                    )
                    if not title:
                        continue
                    if key == identities.get(i):
                        # Strip only a manufacturer suffix. A user label can itself
                        # include words like "Input" or "Status".
                        direction = re.search(
                            r" - (?:input|output|eingang|ausgang|status)\b[^:]*$",
                            fixed[i].name,
                            re.I,
                        )
                        if direction:
                            title = title.removesuffix(direction.group())
                    rendered.add(title.strip())
                if len(rendered) == 1:
                    label = next(iter(rendered)) or label
            label = re.sub(r"\s*\(\s*\)", "", label).strip().rstrip(":").strip() or base
            reason = tr("Object prefix", "Objektpräfix") if part else why
            if (
                not part
                and (name := pages.names.get(key))
                and name.casefold() not in label.casefold()
            ):
                label += f" · {name}"
                reason += tr(" · name from parameters", " · Name aus Parametern")
            point = c.Point(
                id=f"{device.node_id}:{key}:{part}",
                device_id=device.node_id,
                device_name=device.display_name,
                device_address=device.individual_address or None,
                product=device.product_name,
                space=space,
                label=label,
                reason=reason,
                side="unknown",
                kind="channel" if part else category,
                objects=[objects[i] for i in members],
                functions=[],
                main_source_id=None,
                main_target_id=None,
            )
            if (
                not part
                and category == "channel"
                and label == pages.labels.get(key)
                and (ref := pages.name_refs.get(key))
                and ref in editable
            ):
                point["name_parameter"] = editable[ref]
            if (
                not part
                and category == "channel"
                and (note := pages.additional.get(key))
                and note.casefold() != label.casefold()
            ):
                point["additional_text"] = note
            finish(point, fixed)
            result.append(point)
    repeated = Counter(pt["label"] for pt in result)
    for pt in result:
        if repeated[pt["label"]] > 1:
            first = fixed[pt["objects"][0]["id"]]
            match = re.match(r"\[[^]]+\]", first.name)
            page = pages.labels.get(pages.objects.get(first.id, ""))
            suffix = match.group() if match else page
            if not suffix or suffix == pt["label"]:
                suffix = first.name
            if suffix and suffix != pt["label"]:
                pt["label"] += " · " + suffix
    repeated = Counter(pt["label"] for pt in result)
    used: set[str] = set()
    for pt in result:
        if repeated[pt["label"]] > 1:
            first = fixed[pt["objects"][0]["id"]]
            suffix = {
                "central": tr("Commands", "Befehle"),
                "other": tr("Reports", "Meldungen"),
            }.get(pt["kind"], first.name)
            if suffix and suffix not in pt["label"]:
                pt["label"] += f" · {suffix}"
        base = pt["label"]
        number = 1
        while pt["label"] in used:
            number += 1
            pt["label"] = f"{base} ({number})"
        used.add(pt["label"])
    return sorted(result, key=lambda pt: pt["kind"] == "central")

import {
  el,
  row,
  hint,
  title,
  button,
  tool,
  item,
  select,
  field,
  close,
  pop,
  api,
  windowed,
  notify,
  image,
  pic,
} from "./ui.js"
import { keyIcon } from "./art.js"
import { t, count } from "./words.js"
import { arrange, groups, network, shortened } from "./network.js"
import { addObject, connect, join, preview, removal } from "./preview.js"
import {
  addresses as pointAddresses,
  centralLast,
  flow,
  main,
  manufacturer,
  picker,
  pointDetails,
  scope,
  score,
  usable,
  what,
  alike,
  speaks,
} from "./objects.js"
export { addObject, connect, removal }
export function details(ctx, point, choose) {
  pointDetails(
    ctx,
    point,
    (id, ga) => removal(ctx, id, ga),
    (id) => connect(ctx, point, null, id),
    choose,
  )
}
const plan = { source: [0, 50], target: [50, 100] }
// Rows have one height, so a wire also leads to a partner that isn't on screen.
function draw(rows, wires, marked) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg")
  svg.classList.add("wires")
  svg.setAttribute("aria-hidden", "true")
  rows.querySelector(".wires")?.remove()
  const lines = [...rows.querySelectorAll(".line")]
  const first = +lines[0].dataset.index
  svg.setAttribute("viewBox", "0 0 100 " + lines.length * 100)
  svg.setAttribute("preserveAspectRatio", "none")
  const paths = new Map()
  for (const { from, to, id, side, far } of new Set(lines.flatMap((x) => wires.get(+x.dataset.index) ?? []))) {
    const [a, b] = plan[side]
    const y = 100 * (from - first) + 50,
      z = 100 * (to - first) + 50
    if (!far) {
      const middle = (a + b) / 2
      paths.set(`M${a} ${y} C${middle} ${y} ${middle} ${z} ${b} ${z}`, id)
      continue
    }
    // A long wire would run behind all addresses between: show where it leaves.
    const down = Math.sign(z - y)
    for (const [x, at, way] of [
      [a, y, down],
      [b, z, -down],
    ]) {
      const bend = x === 0 ? 8 : x === 100 ? 92 : 50
      paths.set(`M${x} ${at} Q${bend} ${at} ${bend} ${at + 55 * way}`, id)
    }
  }
  for (const [d, id] of paths) {
    const path = document.createElementNS(svg.namespaceURI, "path")
    path.setAttribute("d", d)
    path.group = id
    if (d.includes("Q")) path.classList.add("stub")
    svg.append(path)
  }
  rows.append(svg)
  marked()
}
const foldKey = "concept-connect-folded"
const explanation = () =>
  el(
    "p",
    "how",
    [
      "Eine Gruppenadresse ist die gemeinsame Leitung: Was eine Quelle links darauf sendet, kommt bei allen Zielen rechts an.",
      "Wähle eine Quelle und dann ein oder mehrere Ziele, oder ziehe die Quelle auf ein Ziel oder eine Gruppenadresse.",
      "Vor dem Übernehmen siehst du immer, welche Adresse benutzt wird und wen das betrifft.",
    ]
      .map((x) => t(x))
      .join(" "),
  )
// Everything one tile or address is connected with, also what is not on screen.
const direction = (x) => el("small", x.sends ? "sends" : "", flow(x))
function partners(ctx, net, subject) {
  const { point } = subject
  const ids = point ? groups(point) : [subject.group]
  const list = el("div", "links")
  for (const id of ids) {
    const g = net.groups.get(id)
    if (!g) continue
    const open = button(
      g.address + " · " + (g.name || t("Ohne Namen")),
      "layers",
      () => ctx.go({ kind: "groups", id }),
      "link",
    )
    const own = point && net.members.get(id).filter((x) => x.point === point)
    if (own)
      open.append(direction({ sends: own.some((x) => x.sends), receives: own.some((x) => x.receives) }))
    const people = net.members.get(id).filter((x) => x.point !== point || !point)
    const rows = people
      .sort((a, b) => Number(b.sends) - Number(a.sends))
      .map((x) =>
        el(
          "li",
          "",
          el("b", "", x.device),
          " · " + [x.label, x.space].filter(Boolean).join(" · "),
          direction(x),
        ),
      )
    list.append(
      el("section", "", open, rows.length ? el("ul", "", ...rows) : hint(t("Noch keine Partner"))),
    )
  }
  return list
}

export async function board(ctx, hero) {
  const { r, go, redraw } = ctx
  const [all, device] = await Promise.all([ctx.points(), r.id == null ? null : api("devices/" + r.id)])
  if (ctx.refresh && (!all.length || (device && !device.card.loaded))) return null
  // A device chosen above the diagram may be loading, be gone or have nothing left to link.
  for (const [key, isSource] of [["left", true], ["right", false]]) {
    const id = r[key]
    if (!id || all.some((p) => p.device_id === id && usable(p, isSource).length)) continue
    const found =
      id === r.id
        ? device
        : await api("devices/" + id).catch((error) => {
            if (error.code !== "not_found") throw error
          })
    if (!found || found.card.loaded) r[key] = 0
    else if (ctx.refresh) return null
  }
  if (device && !device.card.loaded)
    return [
      title(t("Nicht geladen", true)),
      hint(device.card.problem),
      button(t("Erneut laden"), "undo", redraw),
    ]
  const head = device ? hero(ctx, device.card, device.card.product, device.path, "device", device) : title(ctx.state.project)
  if (!all.length) return [head, hint(t("Keine Einträge"))]
  const net = await network(ctx)
  const owner = (id) => net.objects.get(id)?.point
  const source = all.filter((p) => usable(p, true).length).sort(centralLast)
  const target = all.filter((p) => usable(p, false).length).sort(centralLast)
  if (!r.sources) {
    r.sources = []
    r.targets = []
    r.mode = "shared"
    r.left = device?.card.side === "control" ? r.id : 0
    r.right = device?.card.side === "load" ? r.id : 0
    if (r.chosen) {
      r.left = r.chosen.source ? r.id : 0
      r.right = r.chosen.source ? 0 : r.id
      r[r.chosen.source ? "sources" : "targets"] = [r.chosen.id]
      r.shown = owner(r.chosen.id)?.id
    }
    const point = source.find((p) => p.id === r.point)
    if (point) {
      r.shown = point.id
      if (main(point, true) != null) r.sources.push(main(point, true))
    }
  }
  // What was picked may be gone: an edit in the other pane, an undo or somebody else.
  if ([...r.sources, ...r.targets].some((id) => !net.objects.has(id))) {
    for (const key of ["sources", "targets"]) r[key] = r[key].filter((id) => net.objects.has(id))
    if (r.mode === "pairs") r.addresses = null
  }
  r.addresses &&= r.addresses.map((a) =>
    a.group_address_id && !net.groups.has(a.group_address_id) ? { kind: "suggest" } : a,
  )
  function bank(list, key, label) {
    const choices = new Map([[0, t("Alle")]])
    for (const x of list)
      choices.set(x.device_id, [x.device_name, x.device_address, x.space].filter(Boolean).join(" · "))
    return field(
      t(label),
      select(t(label), choices, r[key], (id) => {
        r[key] = +id
        redraw()
      }),
    )
  }
  const left = source.filter((x) => !r.left || x.device_id === r.left)
  const right = target.filter((x) => !r.right || x.device_id === r.right)
  const position = new Map(left.map((p, i) => [p, i]))
  const inView = new Set([...left, ...right])
  let prompt
  if (device && ["unknown", "both"].includes(device.card.side) && !r.left && !r.right) {
    function direction(list, key, label) {
      return (
        list.some((p) => p.device_id === r.id) &&
        button(
          t(label),
          null,
          () => {
            r[key] = r.id
            redraw()
          },
          "outline",
        )
      )
    }
    prompt = el(
      "div",
      "notice",
      t("Wie möchtest du dieses Gerät verbinden?"),
      row(direction(source, "left", "Als Quelle"), direction(target, "right", "Als Ziel")),
    )
  }
  let candidates = new Map()
  const requests = new Map()
  function fits(ids) {
    const key = ids.join(",")
    if (!requests.has(key))
      requests.set(
        key,
        api("links/candidates", { sources: ids }).then((data) => new Map(data.map((x) => [x.object_id, x]))),
      )
    return requests.get(key)
  }
  const area = el("div", "board")
  const ports = () => area.querySelectorAll(".port")
  let highlights = 0
  async function highlight() {
    const ids = [...r.sources]
    if (r.mode === "pairs" && r.sources.length > r.targets.length)
      ids.splice(0, ids.length, r.sources[r.targets.length])
    const turn = ++highlights
    const data = ids.length ? await fits(ids) : new Map()
    if (turn !== highlights) return
    candidates = data
    ports().forEach((b) => b.update())
  }

  // The panel below keeps its size, so pointing at a tile moves nothing.
  const panel = el("section", "partners")
  panel.ariaLabel = t("Verbindungen der Auswahl")
  try {
    panel.classList.toggle("folded", localStorage.getItem(foldKey) === "yes")
  } catch {}
  function fold() {
    const folded = panel.classList.contains("folded")
    const b = tool(t(folded ? "Aufklappen" : "Zuklappen"), folded ? "up" : "down", () => {
      const next = panel.classList.toggle("folded")
      try {
        localStorage.setItem(foldKey, next ? "yes" : "no")
      } catch {}
      const again = fold()
      b.replaceWith(again)
      again.focus()
    })
    b.ariaExpanded = String(!folded)
    return b
  }
  const last = () => {
    const point = r.shown != null && all.find((p) => p.id === r.shown)
    return point ? { point } : null
  }
  // The panel stays on it as long as it is selected.
  const pinned = () => {
    const next = last()
    return next && [...r.sources, ...r.targets].some((id) => owner(id) === next.point) ? next : null
  }
  // "subject" is what is highlighted, "told" what the panel tells about, "over" whether
  // the pointer is on a tile: only then the others step back.
  let subject, told, timer, dwell, over
  const same = (a, b) => a?.point === b?.point && a?.group === b?.group
  // The panel links a tile as the side it was reached from.
  const exact = (a, b) => same(a, b) && a?.source === b?.source
  function mark() {
    const ids = new Set(subject && (subject.point ? groups(subject.point) : [subject.group]))
    const points = new Set([subject?.point])
    for (const id of ids) for (const x of net.members.get(id) ?? []) points.add(x.point)
    area.classList.toggle("lit", !!ids.size)
    area.classList.toggle("hovering", !!over && !!ids.size && !same(subject, pinned()))
    area.querySelectorAll(".port").forEach((b) => b.classList.toggle("on", points.has(b.point)))
    area.querySelectorAll(".ga,.wires path").forEach((x) => x.classList.toggle("on", ids.has(x.group)))
  }
  function light(next, pointing = false) {
    clearTimeout(timer)
    if (same(subject, next) && over === pointing) return
    subject = next
    over = pointing
    mark()
  }
  function show(next) {
    clearTimeout(dwell)
    const known = panel.children.length && exact(told, next)
    told = next
    light(next, over)
    mark()
    if (known) return
    if (!next)
      return panel.replaceChildren(
        el(
          "div",
          "row",
          el("b", "grow title", t("Zeige auf eine Kachel oder wähle sie, um alle ihre Verbindungen zu sehen.")),
          fold(),
        ),
        explanation(),
      )
    const { point } = next
    const g = net.groups.get(next.group)
    const text = point
      ? [point.label, point.device_name, point.space].filter(Boolean).join(" · ")
      : g.address + " · " + (g.name || t("Ohne Namen"))
    const heading = el("b", "grow clip title", text)
    heading.title = text
    const side = point && (next.source ?? (usable(point, true).length ? true : false))
    const chosen = () => (side ? r.sources : r.targets).find((id) => owner(id) === point)
    panel.replaceChildren(
      el(
        "div",
        "row",
        heading,
        point
          ? button(t("Mit Gruppenadresse verbinden …"), "link", () => connect(ctx, point, side, chosen()), "outline")
          : button(t("Objekt hinzufügen …"), "plus", () => addObject(ctx, g), "outline"),
        fold(),
      ),
      point && !groups(point).length
        ? hint(t("Noch mit keiner Gruppenadresse verbunden."))
        : partners(ctx, net, next),
    )
    panel.scrollTop = 0
  }
  const later = (next, delay, pointing) => {
    clearTimeout(timer)
    timer = setTimeout(() => area.isConnected && light(next, pointing), delay)
  }
  const pointed = (e) => {
    const b = e.target.closest(".port,.ga,.more")
    if (!b) return null
    return b.point ? { point: b.point, source: !!b.closest(".end")?.querySelector("[data-source]") } : { group: b.group }
  }
  let dragPoint
  area.addEventListener("pointerover", (e) => {
    if (e.pointerType === "touch" || dragPoint) return
    const next = pointed(e)
    clearTimeout(dwell)
    if (!next) return later(told, 180)
    later(next, 70, true)
    // The way to the panel leads over other tiles. Only a rest on one changes what
    // the panel tells, and nothing but a click does once a tile is selected.
    if (!pinned() && !exact(next, told)) dwell = setTimeout(() => area.isConnected && show(next), 500)
  })
  area.addEventListener("pointerleave", (e) => {
    if (e.pointerType === "touch") return
    clearTimeout(dwell)
    later(told, 180)
  })
  area.addEventListener("focusin", (e) => {
    const next = pointed(e)
    if (!next || !e.target.matches(":focus-visible")) return
    if (pinned()) light(next)
    else show(next)
  })

  // What is picked so far and the way on, always in view above the panel.
  const review = button("", "check", () => preview(ctx, r), "primary")
  const picked = el("div", "row picked")
  const both = () => r.sources.length > 1 && r.targets.length > 1
  function clear() {
    Object.assign(r, { mode: "shared", sources: [], targets: [], addresses: null, shown: null })
    show(null)
    refresh()
  }
  const way = (mode, label) => {
    const b = button(
      t(label),
      null,
      () => {
        Object.assign(r, { mode, addresses: null })
        refresh()
      },
      r.mode === mode ? "sel" : "",
    )
    b.ariaPressed = String(r.mode === mode)
    return b
  }
  // Selecting only changes tiles that are there; the page isn't built again.
  function refresh() {
    const { sources, targets } = r
    if (!both()) r.mode = "shared"
    ports().forEach((b) => b.update())
    // Which object of the targets is meant: it may have been taken over from the first one.
    const names = [...new Set(targets.map((id) => what(net.objects.get(id).object)))]
    // One source is named, as its tile often is out of view.
    const { point, object } = net.objects.get(sources[0]) ?? {}
    const from =
      sources.length === 1
        ? [...new Set([point.label, what(object)])].join(" · ")
        : count(sources.length, "Quelle", "Quellen")
    const text = [
      from + " → " + count(targets.length, "Ziel", "Ziele"),
      names.length && shortened(names),
      !targets.length && t("Wähle ein oder mehrere Ziele."),
      !sources.length && t("Wähle die Quelle."),
    ]
    const label = [t("Vorschau"), targets.length && count(targets.length, "Ziel", "Ziele")].filter(Boolean).join(" · ")
    review.replaceChildren(pic("check"), label)
    review.title = review.ariaLabel = label
    review.disabled = !(sources.length && targets.length)
    const focused = picked.contains(document.activeElement) && document.activeElement.ariaLabel
    picked.hidden = !sources.length && !targets.length
    picked.replaceChildren(
      el("span", "grow", text.filter(Boolean).join(" · ")),
      ...(both() ? [way("shared", "Alle auf eine Adresse"), way("pairs", "Paarweise")] : []),
      tool(t("Auswahl aufheben"), "close", clear),
      review,
    )
    if (focused) [...picked.querySelectorAll("button")].find((b) => b.ariaLabel === focused)?.focus()
    if (pickTarget) pickTarget.disabled = !sources.length
    highlight()
  }
  let pickTarget
  // Finds the object of a tile that suits those opposite, or lets the person choose.
  async function objectOf(point, source, opposite, accept, force = false, first = null) {
    const wanted = ctx.waiting()
    const matches = new Map()
    if (!source && opposite.length) for (const [id, c] of await fits(opposite)) matches.set(id, c)
    else if (opposite.length)
      // The endpoint is indexed by sources. Only query objects of the selected point.
      for (const o of usable(point, true)) {
        const map = await fits([o.id])
        matches.set(o.id, opposite.map((id) => map.get(id)).sort((a, b) => score(b) - score(a))[0])
      }
    if (!wanted()) return refresh()
    const id = main(point, source)
    // The next channel of the same product means the same object as the first one.
    const same = first ? alike(point, source, first) : null
    if (same != null && matches.get(same)?.fit !== "no") {
      if (same !== id || (matches.size && matches.get(id)?.fit !== "fits"))
        notify(t("Wie beim ersten gewählt") + " · " + what(first))
      return accept(same)
    }
    if (force || id == null || (matches.size && matches.get(id)?.fit !== "fits"))
      picker(point, source, accept, matches)
    else accept(id)
  }
  // Tiles are collected on both sides, a second time takes one out again.
  function choose(point, key, force = false) {
    const source = key === "sources"
    const at = r[key].findIndex((id) => owner(id) === point)
    if (at >= 0 && !force) {
      r[key] = r[key].filter((_, i) => i !== at)
      r.addresses = null
      r.shown = null
      show(null)
      return refresh()
    }
    r.shown = point.id
    show({ point, source })
    mark()
    const other = source ? r.targets : r.sources
    const place = at >= 0 ? at : r[key].length
    const opposite = r.mode === "pairs" ? other.slice(place, place + 1) : other
    const first = r[key]
      .map((x) => net.objects.get(x))
      .find((x) => x.point.product === point.product && x.point.kind === point.kind)?.object
    const accept = (id) => {
      const now = r[key].findIndex((x) => owner(x) === point)
      r[key] = now >= 0 ? r[key].map((x, i) => (i === now ? id : x)) : [...r[key], id]
      r.addresses = null
      refresh()
    }
    return objectOf(point, source, opposite, accept, force, force ? null : first)
  }
  // One source dropped on one target says it all: the preview opens at once and
  // what was collected stays as it is.
  function drop(from, to) {
    const link = (source) =>
      objectOf(to, false, [source], (target) =>
        preview(ctx, { mode: "shared", sources: [source], targets: [target], addresses: null }),
      )
    const own = r.sources.find((id) => owner(id) === from)
    return own == null ? objectOf(from, true, [], link) : link(own)
  }
  // Reserve space for stacked cards without measuring individual points.
  const rowHeight = (width) => (width < 850 ? 132 : 100)
  function port(point, isSource, loose) {
    const key = isSource ? "sources" : "targets"
    const label = [point.label, point.device_name, point.device_address].join(" · ")
    const b = button(label, null, () => choose(point, key), "port" + (isSource ? "" : " target"), true)
    b.point = point
    const links = loose ? point.objects.flatMap((o) => o.links) : pointAddresses(point, isSource)
    const linked = [...new Set(links.map((l) => l.group_address_id))]
    const tile = el("span", "tile" + (isSource ? "" : " lamp"))
    b.append(
      tile,
      el(
        "span",
        "grow",
        point.kind === "central" && el("strong", "scope", t(scope)),
        el("b", "clamp", point.label),
        el("small", "clip", point.device_name + " · " + (point.device_address || point.space)),
        // Where the middle column doesn't tell it, the tile itself does.
        (loose || linked.length > 1) &&
          el("small", "clip at" + (linked.length ? "" : " free"), linked.length ? net.groups.get(linked[0]).address : t("Frei")),
      ),
      ...(!r.table ? [el("span", "socket" + (linked.length ? " used" : ""))] : []),
    )
    b.update = () => {
      const selected = r[key].findIndex((id) => owner(id) === point)
      b.classList.toggle("ison", selected >= 0)
      b.ariaPressed = String(selected >= 0)
      tile.replaceChildren(
        selected >= 0
          ? r.mode === "pairs"
            ? String(selected + 1)
            : pic("check")
          : point.side === "control"
            ? image(keyIcon((position.get(point) ?? 0) % 4))
            : pic("chip"),
      )
      if (isSource) return
      const c = usable(point, false)
        .map((o) => candidates.get(o.id))
        .sort((a, b) => score(a) - score(b))[0]
      b.classList.toggle("fits", c?.fit === "fits")
      b.title = label + (c?.reason ? " · " + c.reason : "")
    }
    b.update()
    // A button of its own beside the tile, so it neither selects nor drags it.
    b.more = (loose || linked.length > 1) && more(point, linked)
    if (isSource) {
      b.dataset.source = ""
      b.draggable = true
      b.ondragstart = (e) => {
        dragPoint = point
        show({ point, source: true })
        e.dataTransfer.setData("text/plain", point.label)
        const id = main(point, true)
        if (id != null)
          fits([id]).then((data) => {
            if (dragPoint === point) {
              candidates = data
              ports().forEach((b) => b.update())
            }
          })
      }
      b.ondragend = () => {
        dragPoint = null
        show(pinned() ?? told)
      }
    } else {
      b.dataset.target = ""
      dropzone(b, () => drop(dragPoint, point))
    }
    return b
  }
  function dropzone(b, drop) {
    b.ondragover = (e) => {
      if (dragPoint) {
        e.preventDefault()
        b.classList.add("hover")
      }
    }
    b.ondragleave = () => b.classList.remove("hover")
    b.ondrop = (e) => {
      e.preventDefault()
      b.classList.remove("hover")
      if (dragPoint) drop()
    }
  }
  // Every address of a tile below the function that uses it, what it receives apart
  // from what it sends. The function is what is looked for, so it is named once.
  function uses(point) {
    const ways = new Map()
    for (const o of point.objects)
      for (const l of o.links) {
        const way = flow({ sends: speaks(o, l), receives: o.can_receive })
        if (!ways.has(way)) ways.set(way, new Map())
        const functions = ways.get(way)
        if (!functions.has(o)) functions.set(o, [])
        functions.get(o).push(l.group_address_id)
      }
    // Objects with the same function are told apart by their name.
    const named = (o, all) =>
      ([...all].some((x) => x !== o && what(x) === what(o)) ? manufacturer(o) : what(o)) || point.label
    return [...ways].map(([way, functions]) =>
      el(
        "section",
        "uses",
        el("h3", "", way),
        ...[...functions].map(([o, ids]) =>
          el(
            "div",
            "use",
            el("b", "", named(o, functions.keys())),
            el(
              "div",
              "",
              ...ids.map((id) => {
                const g = net.groups.get(id)
                const name = g.name || t("Ohne Namen")
                const b = button(g.address + " · " + name, null, () => go({ kind: "groups", id }), "line", true)
                b.append(el("b", "", g.address), el("span", "", name))
                b.ariaLabel = [b.title, way, named(o, functions.keys())].join(" · ")
                return b
              }),
            ),
          ),
        ),
      ),
    )
  }
  function more(point, ids) {
    const rest = ids.slice(1)
    if (!rest.length) return null
    const name = [point.label, point.device_name].join(" · ")
    const label = count(rest.length, "weitere Gruppenadresse", "weitere Gruppenadressen") + " · " + name
    const open = () => pop(point.label, hint([point.device_name, point.device_address].filter(Boolean).join(" · ")), ...uses(point))
    const b = button(label, null, open, "more", true)
    b.point = point
    b.append(el("span", "", "+" + rest.length))
    return b
  }
  function side(point, src, loose = false) {
    if (!point) return el("span", "")
    const b = port(point, src, loose)
    return el(
          "div",
          "end",
          el("div", "holder", b, b.more),
          tool(t("Details") + " · " + point.label, "info", () =>
            details(ctx, point, (source) => choose(point, source ? "sources" : "targets", true)),
          ),
        )
  }
  function address(id, far = 0) {
    const g = net.groups.get(id)
    const members = net.members.get(id)
    const hidden = members.filter((x) => !inView.has(x.point)).length
    const more = [
      far && "↕ " + far + " " + t("weiter weg"),
      hidden && "+" + hidden + " " + t("ausgeblendet"),
      members.length < 2 && t("Noch kein Partner"),
    ].filter(Boolean)
    const text = g.address + " · " + (g.name || t("Ohne Namen"))
    const b = button(text + " · " + t("Gruppenadresse öffnen"), null, () => go({ kind: "groups", id }), "ga", true)
    b.group = id
    b.append(el("b", "", g.address), el("span", "clip", g.name || t("Ohne Namen")))
    if (more.length) b.append(el("small", "", more.join(" · ")))
    dropzone(b, () => {
      const point = dragPoint
      const use = (chosen) => join(ctx, net.objects.get(chosen).object, id)
      const own = main(point, true)
      own == null ? picker(point, true, use) : use(own)
    })
    return b
  }
  let jump
  function diagram() {
    const { rows, wires, far, rest, sources, targets } = arrange(left, right, !!r.right && !r.left)
    const render = (x) =>
      x.heading
        ? el(
            "div",
            "apart",
            el("b", "", t("Hier nicht miteinander verbunden")),
            hint(t("Was unten nebeneinander steht, gehört nicht zusammen.")),
          )
        : el(
            "div",
            "diagram",
            side(x.source, true, x.loose),
            x.group == null ? el("span", "") : address(x.group, far.get(x.group)),
            side(x.target, false, x.loose),
          )
    const list = windowed(rows, rowHeight, render, "diagramRows", () => 1, (box) => draw(box, wires, mark))
    if (rest) {
      const free = [
        sources && count(sources, "freie Quelle", "freie Quellen"),
        targets && count(targets, "freies Ziel", "freie Ziele"),
      ].filter(Boolean)
      jump = button(
          [t("Zum Verbinden"), ...free].join(" · "),
          "down",
          () => {
            const scroller = area.closest(".work")
            const height = area.querySelector(".line").clientHeight
            scroller.scrollTop +=
              list.getBoundingClientRect().top - scroller.getBoundingClientRect().top + rest * height
          },
          "jump outline",
        )
    }
    area.append(list)
  }
  function table() {
    // Keep actual links together even when the two filters have different orders.
    const destinations = new Map()
    for (const point of right)
      for (const id of groups(point, false)) {
        if (!destinations.has(id)) destinations.set(id, [])
        destinations.get(id).push(point)
      }

    const columns = (header, ...values) => {
      const tr = el("div", "gridrow")
      tr.role = "row"
      for (const value of values) {
        const cell = el("div", "cell", value)
        cell.role = header ? "columnheader" : "cell"
        tr.append(cell)
      }
      return tr
    }
    const table = el("div", "table", columns(true, t("Quelle"), t("Gruppenadresse"), t("Verknüpfte Ziele")))
    table.role = "table"
    function entry(point) {
      const ids = groups(point, true)
      const links = ids.map((id) => net.groups.get(id))
      const names = ids
        .flatMap((id) => destinations.get(id) || [])
        .filter((p) => p !== point)
        .map((p) => p.device_name + " · " + p.label)
      const address = links.length
        ? el(
            "span",
            "row",
            button(links[0].address, null, () => go({ kind: "groups", id: ids[0] }), "link"),
            more(point, ids),
          )
        : "—"
      return columns(false, side(point, true), address, el("span", "clamp", [...new Set(names)].join(", ") || "—"))
    }
    table.append(windowed(left, rowHeight, entry))
    const pick = () =>
      pop(
        t("Ziele"),
        el(
          "div",
          "scroll results",
          windowed(right, 76, (point) => {
            const b = item(
              point.label,
              (point.kind === "central" ? t(scope) + " · " : "") + point.device_name + " · " + point.space,
              "chip",
              () => {
                close()
                choose(point, "targets")
              },
            )
            if (r.targets.some((id) => owner(id) === point)) b.classList.add("sel")
            return row(
              b,
              tool(t("Anderes Objekt wählen") + " · " + point.label, "sl", () =>
                choose(point, "targets", true),
              ),
            )
          }),
        ),
      )
    pickTarget = button(t("Ziel auswählen"), "plus", pick, "outline")
    area.append(pickTarget, table)
  }
  if (r.table) table()
  else diagram()
  const change = (table) => {
    r.table = table
    redraw()
  }
  const tools = el(
    "div",
    "boardTools row",
    el("div", "grow"),
    jump,
    tool(t("Diagramm"), "wire", () => change(false), !r.table ? "sel" : ""),
    tool(t("Tabelle"), "table", () => change(true), r.table ? "sel" : ""),
  )
  const controls = el(
    "div",
    "banks",
    bank(source, "left", "Quellen"),
    el("span", "between", pic("arrow"), el("span", "", t("Gruppenadressen")), pic("arrow")),
    bank(target, "right", "Ziele"),
  )
  refresh()
  show(last())
  return [
    head,
    title(t("Verbindungen")),
    prompt,
    controls,
    tools,
    area,
    el("div", "dock", picked, panel),
  ]
}

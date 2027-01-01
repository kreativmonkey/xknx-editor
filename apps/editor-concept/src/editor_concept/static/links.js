import {
  el,
  row,
  hint,
  title,
  button,
  tool,
  item,
  showDevice,
  deviceNames,
  field,
  close,
  dialog,
  pop,
  api,
  windowed,
  notify,
  input,
  mount,
  dispose,
  image,
  pic,
  deviceSymbol,
  findKeys,
  mac,
} from "./ui.js"
import { keyIcon } from "./art.js"
import { t, count } from "./words.js"
import { arrange, groups, network, roomGroups, roomReason, shortened } from "./network.js"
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
  distance,
  fitLine,
  levels,
  loosely,
  plain,
  unfit,
  usable,
  what,
  alike,
  preference,
  speaks,
} from "./objects.js"
export { addObject, connect, removal }
export function details(ctx, point, choose) {
  pointDetails(
    ctx,
    point,
    (id, ga, back) => removal(ctx, id, ga, back),
    (id, back) => connect(ctx, point, null, id, null, back),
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

// Dialogs can outlive a board when more products load. Only a mounted board
// owns the route. Two panes have distinct routes, even for the same device.
const boards = new WeakMap()
const missed = () => notify(t("Die Auswahl wurde nicht übernommen. Bitte wähle das Objekt erneut."))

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
  // Keep the destination until a board actually mounts. A product load can
  // supersede this request while the compatible objects are being ranked.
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
    const point = r.point
      ? all.find((p) => p.id === r.point)
      : r.firstFree && (r.left || r.right)
        ? (r.left ? source : target).find((p) => p.device_id === r.id && !groups(p).length)
        : null
    if (point) {
      const sends = r.point ? source.includes(point) && (!target.includes(point) || point.side !== "load") : !!r.left
      r.left = sends ? r.id : 0
      r.right = sends ? 0 : r.id
      r.destination = { id: point.id, sends }
      if (!sends) {
        r.expanded = groups(point, false)
        r.others = true
      }
      if (r.point) {
        r.shown = point.id
        r.shownSource = sends
        const id = main(point, sends)
        if (id != null) r[sends ? "sources" : "targets"].push(id)
      }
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
    const current = list.find((x) => x.device_id === r[key])
    const name = current ? [current.device_address, current.device_name].filter(Boolean).join(" · ") : t("Alle")
    const b = button(name, null, () => chooseDevice(ctx, list, key, label), "outline", true)
    b.append(el("span", "clip grow", name), pic("down"))
    b.ariaLabel = t(label)
    b.setAttribute("value", r[key])
    return field(t(label), b)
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
  const area = el("div", "board")
  const revision = ctx.state.revision
  const selection = () => JSON.stringify([r.sources, r.targets, r.mode])
  let pendingSearch
  area.mount = () => {
    // Even an inactive or obscured board consumes the initial jump.
    delete r.destination
    const pending = boards.get(r)?.pending()
    boards.set(r, { area, owner, choose, pointById: (id) => all.find((p) => p.id === id), pending: () => pendingSearch })
    const chooser = dialog.open && dialog.querySelector(".chooser")?.state
    if (chooser?.route === r)
      chooseDevice(ctx, chooser.key === "left" ? source : target, chooser.key, chooser.label, chooser)
    // A product load can replace the board without changing the route or revision.
    const open = dialog.open && dialog.querySelector("#query")?.partner
    const search = pending?.wanted() ? pending : open
    if (search?.route !== r) return
    if (search.revision === revision && search.selection === selection())
      findPartner(search.typed, search)
    else {
      if (open?.route === r) close()
      missed()
    }
  }
  function current() {
    const live = boards.get(r)
    return live?.area.isConnected && ctx.state.revision === revision ? live : null
  }
  let candidates = new Map()
  const requests = new Map()
  function fits(ids, targets = false) {
    const key = targets + ids.join(",")
    if (!requests.has(key)) {
      const result = api("links/candidates", { [targets ? "targets" : "sources"]: ids })
        .then((data) => new Map(data.map((x) => [x.object_id, x])))
        .catch(() => {
          requests.delete(key)
          if (area.isConnected) notify(t("Verbindung unterbrochen"))
          return null
        })
      requests.set(key, result)
    }
    return requests.get(key)
  }
  // With one side picked, the other one shows what suits it first. The order stays
  // while more is picked there, and is gone with the selection.
  function nextOrder() {
    const now = r.order ?? null
    if (r.sources.length && r.targets.length) return now
    const ids = [...r.sources, ...r.targets]
    if (!ids.length) return null
    const side = r.sources.length ? "targets" : "sources"
    if (now?.side === side && now.ids.join() === ids.join()) return now
    return { side, ids, start: 0, all: false }
  }
  async function rankOf(next) {
    if (!next) return null
    const isSource = next.side === "sources"
    const data = await fits(next.ids, isSource)
    const suits = (p) =>
      p.objects.some((o) => next.ids.includes(o.id))
        ? unfit
        : Math.min(...usable(p, isSource).map((o) => score(data.get(o.id))))
    return data && new Map((isSource ? source : target).map((p) => [p, suits(p)]))
  }
  r.order = nextOrder()
  if (r.order?.ids.some((id) => !net.objects.has(id))) r.order = null
  let rank = await rankOf(r.order)
  let sorting = 0,
    pressed = false
  async function sort() {
    const turn = ++sorting
    const next = nextOrder()
    if (next === (r.order ?? null)) return
    const found = next && (await rankOf(next))
    // Rows replaced under a pressed button would swallow the click.
    while ((pressed || dragPoint) && turn === sorting && area.isConnected) await new Promise((done) => setTimeout(done, 20))
    if (turn !== sorting || !area.isConnected) return
    if (next) next.start = firstLoose()
    r.order = next
    rank = found
    rebuild()
    // The selection controls can shrink the work area on a phone.
    if (next) area.querySelector(".port.ison:focus")?.closest(".line")?.scrollIntoView({ block: "nearest" })
    // Selection and panel cover half a phone: move what was picked up, to show its partners.
    const line = next && matchMedia("(max-width: 570px)").matches && area.querySelector(".port.ison")?.closest(".line")
    if (line) {
      const work = area.closest(".work")
      work.scrollTop += Math.max(0, line.getBoundingClientRect().top - work.getBoundingClientRect().top - 8)
    }
  }
  area.addEventListener("pointerdown", () => {
    pressed = true
    const done = () => setTimeout(() => (pressed = false))
    for (const type of ["pointerup", "pointercancel", "dragend"]) addEventListener(type, done, { once: true })
  })
  const ports = () => area.querySelectorAll(".port")
  let highlights = 0
  const pendingSources = () =>
    r.mode === "pairs" ? r.sources.slice(r.targets.length, r.targets.length + 1) : r.sources
  async function highlight() {
    const ids = pendingSources()
    const turn = ++highlights
    const data = ids.length ? await fits(ids) : new Map()
    if (turn !== highlights || dragPoint) return
    candidates = data ?? new Map()
    ports().forEach((b) => b.update())
  }

  // The panel below keeps its size, so pointing at a tile moves nothing.
  const panel = el("section", "partners")
  panel.ariaLabel = t("Verbindungen der Auswahl")
  try {
    const saved = localStorage.getItem(foldKey)
    r.folded ??= saved === "yes"
    if (saved == null) localStorage.setItem(foldKey, "yes")
    r.full ??= localStorage.getItem("concept-connect-full") === "yes"
  } catch {}
  panel.classList.toggle("folded", !!r.folded)
  function fold() {
    const folded = panel.classList.contains("folded")
    const b = tool(t(folded ? "Aufklappen" : "Zuklappen"), folded ? "up" : "down", () => {
      const next = panel.classList.toggle("folded")
      r.folded = next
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
    if (!point) return null
    const source = r.targets.some((id) => owner(id) === point)
      ? r.sources.some((id) => owner(id) === point) && r.shownSource
      : r.sources.some((id) => owner(id) === point) || undefined
    return { point, source }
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
    if (point?.additional_text) heading.append(el("small", "clip additional", point.additional_text))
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
  function endDrag() {
    if (!dragPoint) return
    dragPoint = null
    document.removeEventListener("pointerdown", endDrag, true)
    document.removeEventListener("pointermove", endDrag, true)
    if (!area.isConnected) return
    highlight()
    show(pinned() ?? told)
  }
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
  let phonePicked = false
  function refresh() {
    const { sources, targets } = r
    if (sources.length && !phonePicked && matchMedia("(max-width: 570px)").matches) {
      panel.classList.add("folded")
      panel.querySelector(".sq")?.replaceWith(fold())
    }
    phonePicked = !!sources.length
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
      possible(),
      !targets.length && t("Wähle ein oder mehrere Ziele."),
      !sources.length && t("Wähle die Quelle."),
    ]
    const label = [t("Vorschau"), targets.length && count(targets.length, "Ziel", "Ziele")].filter(Boolean).join(" · ")
    review.replaceChildren(pic("check"), label)
    review.title = review.ariaLabel = label
    review.disabled = !(sources.length && targets.length)
    const opposite = r.point && sources.length + targets.length === 1
      ? "Partner suchen" : sources.length ? "Ziel suchen" : "Quelle suchen"
    const partner = button(t(opposite), "find", () => findPartner(), "outline")
    partner.append(el("kbd", "", findKeys))
    const focused = picked.contains(document.activeElement) && document.activeElement.ariaLabel
    picked.hidden = !sources.length && !targets.length
    picked.replaceChildren(
      el("span", "grow", text.filter(Boolean).join(" · ")),
      partner,
      ...(both() ? [way("shared", "Alle auf eine Adresse"), way("pairs", "Paarweise")] : []),
      tool(t("Auswahl aufheben"), "close", clear),
      review,
    )
    if (focused) [...picked.querySelectorAll("button")].find((b) => b.ariaLabel === focused)?.focus()
    if (pickTarget) pickTarget.disabled = !sources.length
    highlight()
    sort()
  }
  let pickTarget
  // Finds the object of a tile that suits those opposite, or lets the person choose.
  async function objectOf(point, source, opposite, accept, force = false, first = null) {
    const wanted = ctx.waiting()
    const matches = opposite.length ? await fits(opposite, source) : new Map()
    if (!matches || !wanted()) return
    if (!current()) return missed()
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
    if (!area.isConnected) {
      const live = current()
      const next = live?.pointById(point.id)
      if (!next) return missed()
      return live.choose(next, key, force)
    }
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
    r.shownSource = source
    show({ point, source })
    mark()
    const other = source ? r.targets : r.sources
    const place = at >= 0 ? at : r[key].length
    const opposite = r.mode === "pairs" ? other.slice(place, place + 1) : other
    const first = r[key]
      .map((x) => net.objects.get(x))
      .find((x) => x.point.product === point.product && x.point.kind === point.kind)?.object
    const accept = (id) => {
      const live = current()
      const next = live?.owner(id)
      if (!next || next.id !== point.id || !usable(next, source).some((o) => o.id === id)) return missed()
      const now = r[key].findIndex((x) => live.owner(x) === next)
      r[key] = now >= 0 ? r[key].map((x, i) => (i === now ? id : x)) : [...r[key], id]
      r.addresses = null
      if (live.area === area) refresh()
      else redraw()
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
  const rowHeight = (width) => (r.full ? (width < 850 ? 260 : 132) : width < 850 ? 132 : 76)
  function sourceRoom(ids) {
    if (!ids.length) return r.left ? left[0]?.room_id : null
    const rooms = new Set(ids.map((id) => owner(id)?.room_id))
    return rooms.size === 1 ? owner(ids[0])?.room_id : null
  }
  function section(x, open, toggle) {
    if (!x.toggleOthers || !toggle) return el("b", "roomSection", x.section)
    const b = button(x.section, open ? "up" : "down", toggle, "others outline")
    b.ariaExpanded = String(open)
    return b
  }
  function port(point, isSource, loose) {
    const key = isSource ? "sources" : "targets"
    const reason = !isSource && loose && roomReason(point, sourceRoom(pendingSources()))
    const label = [point.label, point.additional_text, point.device_name, point.device_address, reason].filter(Boolean).join(" · ")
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
        point.additional_text && el("small", "clip additional", point.additional_text),
        el("small", "clip deviceName", [point.device_address || point.space, r.full ? point.device_name : point.device_line].filter(Boolean).join(" · ")),
        reason && el("small", "roomReason", reason),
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
            : deviceSymbol(ctx.deviceClass(point.device_id)),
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
        // A virtual row may be removed before its dragend. Native dragging
        // suppresses pointer events, so the next one also ends a lost drag.
        document.addEventListener("pointerdown", endDrag, true)
        document.addEventListener("pointermove", endDrag, true)
        show({ point, source: true })
        e.dataTransfer.setData("text/plain", point.label)
        const id = main(point, true)
        if (id != null)
          fits([id]).then((data) => {
            if (dragPoint === point && data) {
              candidates = data ?? new Map()
              ports().forEach((b) => b.update())
            }
          })
      }
      b.ondragend = endDrag
    } else {
      b.dataset.target = ""
      dropzone(b, (from) => drop(from, point))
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
      const from = dragPoint
      endDrag()
      if (from) drop(from)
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
    if (point.section) return section(point, r.others, () => {
      r.others = !r.others
      rebuild()
      area.querySelector(".others")?.focus({ preventScroll: true })
    })
    if (point.toggle != null) {
      const id = point.toggle
      const b = button(count(point.count, "Ziel", "Ziele"), point.open ? "up" : "down", () => {
        r.expanded = point.open ? r.expanded.filter((x) => x !== id) : [...(r.expanded ?? []), id]
        rebuild()
        area.querySelector(`[data-toggle="${id}"]`)?.focus({ preventScroll: true })
      }, "outline")
      b.dataset.toggle = id
      b.ariaExpanded = String(point.open)
      return b
    }
    if (point.fold) {
      const b = button(
        count(point.fold, "passt nicht", "passen nicht"),
        r.order.all ? "up" : "down",
        () => {
          r.order.all = !r.order.all
          rebuild()
          area.querySelector(".fold")?.focus({ preventScroll: true })
        },
        "fold",
      )
      b.ariaExpanded = String(r.order.all)
      return b
    }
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
    const name = g.name || t("Ohne Namen")
    const label = el("span", "addressName", name)
    b.append(el("b", "", g.address), label)
    if (more.length) b.append(el("small", "", more.join(" · ")))
    dropzone(b, (point) => {
      const use = (chosen) => join(ctx, net.objects.get(chosen).object, id)
      const own = main(point, true)
      own == null ? picker(point, true, use) : use(own)
    })
    return b
  }
  let jump, rest
  function diagram() {
    area.classList.toggle("full", !!r.full)
    const order = rank && { ...r.order, rank }
    const showTargets = !!(r.right || r.targets.length || order?.side === "targets")
    const { rows, wires, far, sources, targets, ...at } =
      arrange(left, right, !!r.right && !r.left, order, r.expanded, showTargets, ctx.tree.fold_after, sourceRoom(pendingSources()), r.others)
    rest = at.rest
    // Keep a focused tile at the same offset when new groups precede it.
    area.rowShift = (tile) => {
      const key = tile.hasAttribute("data-source") ? "source" : "target"
      const index = rows.findIndex((x) => x[key]?.id === tile.point.id)
      return index < 0 ? 0 : (index - Number(tile.closest(".line").dataset.index)) * lineHeight()
    }
    if (r.destination) {
      const { id, sends } = r.destination
      const index = rows.findIndex((x) => (sends ? x.source : x.target)?.id === id)
      if (index >= 0) {
        // Start the compatible list alongside a distant free channel.
        if (order && rows[index].loose && !order.start && index > rest + 1) {
          r.order.start = index - rest - 1
          return diagram()
        }
        area.reveal = () => {
          const point = sends ? rows[index].source : rows[index].target
          const work = area.closest(".work")
          work.scrollTop += listTop() + (index + 0.5) * lineHeight() - work.clientHeight / 2
          // windowed mounts the destination only after the scroll position changes.
          work.dispatchEvent(new Event("scroll"))
          const tile = [...ports()].find((b) => b.point === point && b.hasAttribute(sends ? "data-source" : "data-target"))
          tile?.focus({ preventScroll: true })
          if (tile && r.point && main(point, sends) == null)
            choose(point, sends ? "sources" : "targets")
        }
      }
    }
    const render = (x) =>
      x.central ? el("b", "apart", t("Zentral")) : x.heading
        ? el(
            "div",
            "apart",
            el("b", "", t(showTargets ? "Quellen und Ziele zum Verbinden" : "Weitere Quellen")),
            showTargets && hint(t("Was unten nebeneinander steht, gehört nicht zusammen.")),
          )
        : el(
            "div",
            "diagram",
            side(x.source, true, x.loose),
            x.group == null ? el("span", "") : address(x.group, far.get(x.group)),
            side(x.target, false, x.loose),
          )
    const list = windowed(rows, rowHeight, render, "diagramRows", () => 1, (box) => {
      // Preserve the distinguishing suffix when two lines aren't enough.
      if (!r.full) for (const label of box.querySelectorAll(".addressName")) {
        if (label.scrollHeight <= label.clientHeight + 1) continue
        const name = net.groups.get(label.parentElement.group).name
        let low = 0, high = name.length
        while (low + 1 < high) {
          const n = Math.floor((low + high) / 2)
          label.textContent = "…" + name.slice(-n)
          if (label.scrollHeight > label.clientHeight + 1) high = n
          else low = n
        }
        label.textContent = "…" + name.slice(-low)
      }
      draw(box, wires, mark)
    })
    jump = null
    if (rest) {
      const free = [
        sources && count(sources, "freie Quelle", "freie Quellen"),
        targets && count(targets, "freies Ziel", "freie Ziele"),
      ].filter(Boolean)
      jump = button(
          [t("Zum Verbinden"), ...free].join(" · "),
          "down",
          () => toRow(rest),
          "jump outline",
        )
    }
    area.append(list)
    if (!showTargets) area.append(button(t("Neue Verbindung …"), "plus", () => findPartner(), "outline"))
  }
  const listTop = () =>
    area.querySelector(".window").getBoundingClientRect().top - area.closest(".work").getBoundingClientRect().top
  const lineHeight = () => area.querySelector(".line").clientHeight
  function toRow(i) {
    area.closest(".work").scrollTop += listTop() + i * lineHeight()
  }
  // The first free row in view, counted from the divider.
  const firstLoose = () =>
    r.table || rest == null ? 0 : Math.max(0, Math.ceil(-listTop() / lineHeight()) - rest - 1)
  // Finds a partner for what is picked: what can be linked first, the rest greyed out.
  async function findPartner(typed = "", previous = null) {
    const isSource = !r.sources.length
    const ids = isSource ? r.targets : pendingSources()
    const opener = previous?.opener ?? (picked.contains(document.activeElement) && document.activeElement.ariaLabel)
    const old = previous?.query
    const pending = { typed, opener, query: old, route: r, revision, selection: selection(), wanted: ctx.waiting() }
    pendingSearch = pending
    const suits = ids.length ? await rankOf({ side: isSource ? "sources" : "targets", ids: [...ids] }) : null
    if (pendingSearch !== pending) return
    pendingSearch = null
    if (!pending.wanted() || !area.isConnected || (ids.length && !suits && !old)) return
    if (pending.selection !== selection() || revision !== ctx.state.revision) return
    const key = isSource ? "sources" : "targets"
    const texts = (isSource ? source : target).filter((p) => !ids.some((id) => owner(id) === p)).map((p) => {
      const links = p.objects.flatMap((o) => o.links.map((l) => net.groups.get(l.group_address_id)))
      const names = [p.label, p.additional_text, p.device_name, p.device_address, p.space, p.product, ...p.objects.map(what)]
      return { p, links, preference: preference(p, isSource), text: plain([...names, ...links.flatMap((g) => [g?.address, g?.name])].join(" · ")) }
    })
    const q = input("search", t(isSource ? "Quelle suchen …" : "Ziel suchen …"), old?.value ?? pending.typed)
    q.id = "query"
    q.partner = { route: r, revision, selection: selection(), opener, query: q }
    const list = el("div", "scroll results")
    let hits = [],
      at = 0
    const entries = () => [...list.querySelectorAll(".option")]
    const point = (i) => {
      at = Math.max(0, Math.min(i, entries().length - 1))
      entries().forEach((b, i) => b.classList.toggle("cur", i === at))
      entries()[at]?.scrollIntoView({ block: "nearest" })
    }
    async function take(p, more) {
      if (!area.isConnected) return
      if (!more) close()
      await choose(p, key)
      if (more && list.isConnected && dialog.open) {
        q.partner.selection = selection()
        if (r.mode === "pairs") {
          // Don't allow another Enter to choose from the previous pair while loading.
          hits = []
          q.oninput = null
          list.replaceChildren(hint(t("Wird geladen …")))
          q.focus()
          return findPartner("", q.partner)
        }
        fill(at)
        q.focus()
      }
    }
    const room = !isSource ? sourceRoom(ids) : null
    let others = false
    function fill(keep) {
      const term = plain(q.value).trim()
      const words = term.split(/\s+/).filter(Boolean)
      hits = texts
        .map((x) => ({ ...x, far: distance(x.text, words), fit: suits?.get(x.p) ?? score(null) }))
        .filter((x) => x.far != null)
        .map((x) => ({
          ...x,
          order: [
            x.fit === unfit, x.far >= loosely, x.fit, !!term && plain(x.p.label) !== term,
            x.preference, x.links.length > 0, x.far,
          ],
        }))
        .sort((a, b) => a.order.reduce((found, v, i) => found || v - b.order[i], 0))
      // Group the best search results without changing what Enter selects.
      const best = term && hits[0]
      const ranked = term ? hits.slice(0, 60) : hits
      const possible = ranked.filter((h) => h.fit !== unfit)
      const sections = roomGroups(possible, room, !!term || others)
      const rows = [...sections, ...ranked.slice(possible.length)]
      const remaining = hits.length - ranked.length
      hits = rows.filter((x) => x.p)
      let index = 0
      const shown = []
      for (const x of rows) {
        if (index >= 60) break
        if (x.section) {
          shown.push(section(x, others, term ? null : () => {
            others = !others
            fill(at)
            list.querySelector(".others")?.focus()
          }))
          continue
        }
        const { p, links, fit } = x
        const i = index++
        const where = links[0]?.address ?? t("Frei")
        const b = item(
          p.label,
          [p.device_name, p.device_address, p.space, where, roomReason(p, room)].filter(Boolean).join(" · "),
          r[key].some((id) => owner(id) === p) ? "check" : "chip",
          fit === unfit ? null : (e) => {
            at = i
            take(p, e.ctrlKey || e.metaKey)
          },
          p.additional_text,
        )
        if (ids.length) b.append(fitLine({ fit: levels[fit] }))
        shown.push(b)
      }
      const rest = remaining + hits.length - index
      list.replaceChildren(
        ...(shown.length ? shown : [hint(t("Keine Einträge"))]),
        ...(rest > 0 ? [hint("+" + rest + " " + t("weitere") + " · " + t("Tippe weiter, um einzugrenzen."))] : []),
      )
      point(keep ?? (best ? hits.indexOf(best) : 0))
    }
    q.oninput = () => fill()
    q.onkeydown = (e) => {
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key]
      if (step) point(at + step)
      // The field would only empty itself first.
      else if (e.key === "Escape") close()
      else if (e.key === "Enter" && !e.isComposing) {
        if (hits[at] && hits[at].fit !== unfit) take(hits[at].p, e.ctrlKey || e.metaKey)
      } else return
      e.preventDefault()
    }
    pop(
      t(isSource ? "Quelle suchen" : "Ziel suchen"),
      ids.length > 0 && hint(
        t(isSource ? "Passend zu" : "Passend für") + " " +
          shortened(ids.map((id) => [owner(id).label, owner(id).device_name].join(" · "))),
      ),
      q,
      list,
      hint(t("Enter wählt aus, Strg+Enter wählt mehrere nacheinander.").replace(/Strg|Ctrl/, mac ? "⌘" : "$&")),
    )
    dialog.revisionBound = true
    dialog.restoreFocus = () => {
      if (opener && area.isConnected)
        [...picked.querySelectorAll("button")].find((b) => b.ariaLabel === opener)?.focus()
    }

    fill()
    q.focus()
    if (old) q.setSelectionRange(old.selectionStart, old.selectionEnd, old.selectionDirection)
  }
  area.addEventListener("find", (e) => {
    if (!r.sources.length && !r.targets.length) return
    e.preventDefault()
    findPartner()
  })
  // Typing on a picked tile starts the search with it.
  area.addEventListener("keydown", (e) => {
    if (e.key.length !== 1 || (!pendingSearch && e.key === " ") || e.ctrlKey || e.metaKey || e.altKey) return
    if (!r.sources.length && !r.targets.length) return
    e.preventDefault()
    if (pendingSearch) pendingSearch.typed += e.key
    else findPartner(e.key)
  })
  // How many there are to choose from while the other side is still open.
  function possible() {
    if (!rank || (r.sources.length && r.targets.length)) return null
    const isSource = r.order.side === "sources"
    const n = (isSource ? left : right).filter((p) => rank.get(p) !== unfit).length
    return isSource
      ? count(n, "mögliche Quelle", "mögliche Quellen")
      : count(n, "mögliches Ziel", "mögliche Ziele")
  }
  // Draws the rows again where they are; the fields and the panel stay.
  function rebuild() {
    const focused = area.contains(document.activeElement) ? document.activeElement : null
    const tile = focused?.closest(".end")?.querySelector(".port")
    const scroller = area.closest(".work")
    const top = scroller.scrollTop
    dispose(area)
    area.replaceChildren()
    if (r.table) table()
    else diagram()
    hop.replaceChildren(...[jump].filter(Boolean))
    mount(area)
    // The page was shorter for a moment, which moved it.
    scroller.scrollTop = top
    scroller.dispatchEvent(new Event("scroll"))
    if (tile) {
      const match = [...ports()].find((b) =>
        b.point === tile.point && b.classList.contains("target") === tile.classList.contains("target"))
      const selector = focused.matches(".more") ? ".more" : focused.matches(".sq") ? ".sq" : ".port"
      match?.closest(".end").querySelector(selector)?.focus({ preventScroll: true })
    }
    refresh()
    mark()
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
    table.append(windowed(left, (width) => width < 850 ? 132 : 60, entry))
    const pick = () =>
      pop(
        t("Ziele"),
        el(
          "div",
          "scroll results",
          windowed(rank && r.order.side === "targets" ? right.toSorted((a, b) => rank.get(a) - rank.get(b)) : right, 76, (point) => {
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
  const hop = el("span", "hop", jump)
  const change = (table) => {
    r.table = table
    redraw()
  }
  const display = () => button(t(r.full ? "Kompakt" : "Ganzer Text"), null, () => {
    r.full = !r.full
    try {
      localStorage.setItem("concept-connect-full", r.full ? "yes" : "no")
    } catch {}
    const next = display()
    tools.firstElementChild.replaceWith(next)
    rebuild()
    next.focus()
  }, "outline")
  const tools = el(
    "div",
    "boardTools row",
    !r.table && display(),
    el("div", "grow"),
    hop,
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

function chooseDevice(ctx, points, key, label, old) {
  const { r, tree } = ctx
  const allowed = new Set(points.map((p) => p.device_id))
  const devices = []
  function collect(nodes, path = []) {
    for (const n of nodes) {
      if (n.kind === "space") collect(n.children, [...path, n.name])
      else {
        const name = ctx.deviceLabel(n)
        const room = path.join(" / ") || t("Ohne Standort")
        const text = plain([room, name, n.address, n.name, n.description, n.product].join(" "))
        devices.push({ n, name, room, text, disabled: !allowed.has(n.id) })
      }
    }
  }
  collect(tree.spaces)
  collect(tree.unplaced)
  const kinds = Object.keys(deviceNames).filter((kind) => devices.some(({ n }) => n.device_class === kind))
  const q = input("search", t("Suchen …"), old?.q.value)
  const list = el("div", "scroll results chooser")
  const state = list.state = { route: r, key, label, q, kind: kinds.includes(old?.kind) ? old.kind : null }
  const filters = row(...[null, ...kinds].map((kind) => {
    const b = button(t(deviceNames[kind] ?? "Alle"), null, () => {
      state.kind = kind
      enter = false
      fill()
      q.focus()
    })
    b.kind = kind
    return b
  }))
  const height = 60
  let rows, at, timer, enter = false, extra = new Set()
  function take(id) {
    close()
    if (r.order) r.order.start = 0
    r[key] = id
    ctx.redraw()
  }
  function render({ heading, n, name, disabled }, i) {
    if (heading) return row(el("b", "clip", heading))
    const reason = disabled ? t(key === "left" ? "Kein sendendes Objekt" : "Kein empfangendes Objekt") : ""
    const address = n.address && !name.startsWith(n.address) ? n.address : ""
    const text = [address, name].filter(Boolean).join(" · ")
    const b = button([text, reason].filter(Boolean).join(" · "), null, disabled ? null : () => take(n.id), "option", true)
    if (n.id) showDevice(b, n.device_class)
    b.append(el("span", "grow", el("b", "", text), reason && el("small", "", reason)))
    if (n.is_rail_mounted) b.append(el("small", "railmark", t("REG")))
    if (n.id === r[key]) b.append(pic("check"))
    b.classList.toggle("cur", i === at)
    return b
  }
  function fill(keep = false) {
    for (const b of filters.children) b.ariaPressed = String(b.kind === state.kind)
    const words = plain(q.value).split(/\s+/).filter(Boolean)
    const selected = keep ? rows[at]?.n.id : null
    rows = words.length || state.kind ? [] : [{ n: { id: 0 }, name: t("Alle") }]
    const matches = devices.filter(({ n, text }) =>
      (!state.kind || n.device_class === state.kind) && (extra.has(n.id) || distance(text, words) != null))
    for (const disabled of [false, true]) {
      let last
      for (const d of matches) {
        if (d.disabled !== disabled) continue
        if (last !== d.room) rows.push({ heading: d.room })
        last = d.room
        rows.push(d)
      }
    }
    at = rows.findIndex((x) => x.n && x.n.id === selected && !x.disabled)
    if (at < 0) at = rows.findIndex((x) => x.n && !x.disabled)
    dispose(list)
    list.replaceChildren(windowed(rows, height, render))
    if (!keep) list.scrollTop = 0
    mount(list)
  }
  q.oninput = () => {
    clearTimeout(timer)
    extra.clear()
    enter = false
    fill()
    const term = q.value.trim()
    if (/\p{L}/u.test(term)) timer = setTimeout(async () => {
      if (!q.isConnected || !dialog.open) return
      const hits = await api("search?q=" + encodeURIComponent(term))
      if (!q.isConnected || !dialog.open || q.value.trim() !== term) return
      extra = new Set(hits.filter((h) => h.kind === "device").map((h) => +h.id))
      fill(true)
      if (enter && at >= 0 && document.activeElement === q) take(rows[at].n.id)
    }, 140)
  }
  q.onkeydown = (e) => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[e.key]
    if (step) {
      let next = at + step
      while (rows[next]?.heading) next += step
      if (rows[next]?.n && !rows[next].disabled) {
        at = next
        if (at * height < list.scrollTop) list.scrollTop = at * height
        else if ((at + 1) * height > list.scrollTop + list.clientHeight)
          list.scrollTop = (at + 1) * height - list.clientHeight
        for (const line of list.querySelectorAll(".line"))
          line.querySelector("button")?.classList.toggle("cur", +line.dataset.index === at)
      }
    } else if (e.key === "Escape") close()
    else if (e.key === "Enter" && !e.isComposing) {
      if (at >= 0) take(rows[at].n.id)
      else enter = true
    } else return
    e.preventDefault()
  }
  pop(t(label), q, filters, list)
  q.oninput()
  if (old) q.setSelectionRange(old.q.selectionStart, old.q.selectionEnd)
}

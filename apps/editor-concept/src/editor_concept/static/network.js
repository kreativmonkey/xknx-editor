import { addresses, centralLast, preference, speaks, unfit } from "./objects.js"
import { api } from "./ui.js"
import { t } from "./words.js"

// Who is on which address, from the lists the page has anyway: showing the
// connections of a tile must not ask the server.
const networks = new WeakMap()
export async function network(ctx) {
  const points = await ctx.points()
  if (!networks.has(points)) {
    const loading = api("group-addresses").then((list) => build(points, list))
    networks.set(points, loading)
    loading.catch(() => networks.delete(points))
  }
  return networks.get(points)
}
function build(points, list) {
  const net = { points, groups: new Map(), members: new Map(), objects: new Map() }
  for (const g of list) {
    net.groups.set(g.id, g)
    net.members.set(
      g.id,
      g.unlisted.map((x) => ({ ...x, role: null })),
    )
  }
  for (const point of points)
    for (const object of point.objects) {
      net.objects.set(object.id, { point, object })
      for (const link of object.links)
        net.members.get(link.group_address_id)?.push({
          point,
          device: point.device_name,
          space: point.space,
          dpt: object.dpt,
          label: [...new Set([point.label, object.function || object.name])].filter(Boolean).join(" · "),
          sends: speaks(object, link),
          receives: object.can_receive,
        })
    }
  return net
}
// The address may have no data type of its own; then its members tell it.
export const dptOf = (net, id) =>
  net.groups.get(id).dpt ?? net.members.get(id).find((x) => x.dpt)?.dpt
export function objectName(net, id) {
  const { point, object } = net.objects.get(id) ?? {}
  return point ? [point.device_name, point.label, object.name].join(" · ") : id
}
export const central = (net, id) => {
  const point = net.objects.get(id)?.point
  return point?.kind === "central" && point.device_name + " · " + point.label
}
// The addresses of a tile on one side of the diagram, or all of its point.
export const groups = (point, source) => [
  ...new Set(
    (source == null ? point.objects.flatMap((o) => o.links) : addresses(point, source)).map(
      (l) => l.group_address_id,
    ),
  ),
]
export const shortened = (texts) =>
  texts[0] + (texts.length > 1 ? " · " + (texts.length - 1) + " " + t("weitere") : "")

export function roomReason(point, room) {
  if (room == null) return ""
  const evidence = point.serves?.find((x) => x.room === room) ?? point.serves?.[0]
  if (!evidence) return ""
  if (evidence.via === "name") return t("Vermutung · Name enthält „…“").replace("…", () => evidence.text)
  return t(evidence.via === "link" ? "Schon verbunden" : "Projektfunktion") + " · " + evidence.text
}

// Partition the already ranked, linkable part only. Keep the order within each section.
export function roomGroups(items, room, open) {
  if (room == null || !items.some((x) => (x.p ?? x).serves?.length)) return items
  const here = [], free = [], other = []
  for (const x of items) {
    const p = x.p ?? x
    if (p.serves?.some((e) => e.room === room)) here.push(x)
    else if (!p.serves?.length && !p.objects.some((o) => o.links.length)) free.push(x)
    else other.push(x)
  }
  return [
    ...(here.length ? [{ section: t("Für diesen Bereich") }, ...here] : []),
    ...(free.length ? [{ section: t("Noch frei") }, ...free] : []),
    ...(other.length ? [{ section: t("Alle anderen") + " (" + other.length + ")", toggleOthers: true }, ...(open ? other : [])] : []),
  ]
}

// Rows of the diagram: every address once, its sources to the left and its
// targets to the right. A tile stays at the address that few others share, so
// a central function doesn't pull everything together. Wires lead to the rest.
// With "chosen" targets only their addresses count, or the sources of the whole
// project would stand above the free tiles of one device.
// Once one side is picked, "order" sorts the free part of the other one.
export function arrange(left, right, chosen, order, expanded = [], showTargets, foldAfter, room, others) {
  const wanted = new Set(chosen ? right.flatMap((p) => groups(p, false)) : [])
  const out = new Map(
    left.map((p) => {
      const ids = groups(p, true)
      return [p, chosen && !ids.some((id) => wanted.has(id)) ? [] : ids]
    }),
  )
  const senders = new Map()
  for (const [p, ids] of out)
    for (const id of ids) senders.has(id) ? senders.get(id).push(p) : senders.set(id, [p])
  const into = new Map(
    right.map((p) => [p, groups(p, false).filter((id) => senders.get(id)?.some((x) => x !== p))]),
  )
  const size = new Map([...senders].map(([id, list]) => [id, list.length]))
  for (const ids of into.values()) for (const id of ids) size.set(id, size.get(id) + 1)
  const listeners = (id) => size.get(id) - senders.get(id).length
  const folded = new Set([...senders.keys()].filter((id) => listeners(id) > foldAfter && !expanded.includes(id)))
  const blocks = new Map([...senders.keys()].map((id) => [id, { id, sources: [], targets: [] }]))
  const home = (ids) => ids.reduce((a, b) => (size.get(b) < size.get(a) ? b : a))
  const heard = new Set([...into.values()].flat())
  // A source stays where somebody listens, if anybody does.
  const base = (ids) => home(ids.some((id) => heard.has(id)) ? ids.filter((id) => heard.has(id)) : ids)
  for (const [p, ids] of out) if (ids.length) blocks.get(base(ids)).sources.push(p)
  for (const [p, ids] of into) {
    const visible = ids.filter((id) => !folded.has(id))
    if (visible.length) blocks.get(home(visible)).targets.push(p)
  }

  const rows = []
  const at = { source: new Map(), target: new Map(), group: new Map() }
  const put = (row) => {
    if (row.source) at.source.set(row.source, rows.length)
    if (row.target) at.target.set(row.target, rows.length)
    if (row.group != null) at.group.set(row.group, rows.length)
    rows.push(row)
  }
  const central = new Set()
  function emit(id, last = false) {
    const block = blocks.get(id)
    if (!block) return
    const many = listeners(id) > foldAfter
    if (!last && (many || senders.get(id).every((p) => p.kind === "central"))) {
      central.add(id)
      return
    }
    blocks.delete(id)
    if (many) {
      block.targets.unshift({ toggle: id, count: listeners(id), open: !folded.has(id) })
    }
    for (let i = 0; i < Math.max(1, block.sources.length, block.targets.length); i++)
      put({ source: block.sources[i], group: i ? null : id, target: block.targets[i] })
  }
  // Addresses nobody in view listens to come after the real connections.
  const ordered = [...out].filter(([, ids]) => ids.length)
  const listened = ([, ids]) => Number(!ids.some((id) => heard.has(id)))
  for (const [point, ids] of ordered.sort((a, b) => listened(a) - listened(b))) {
    const first = base(ids)
    // Everybody at this address first, then what else they send on.
    const together = blocks.get(first)?.sources ?? [point]
    emit(first)
    for (const x of together) out.get(x).forEach((id) => emit(id))
  }
  if (central.size) {
    put({ central: true })
    for (const id of central) emit(id, true)
  }
  // Free ones first: they are what still has to be connected.
  const taken = (p) => Number(p.objects.some((o) => o.links.length))
  const byFree = (a, b) => centralLast(a, b) || taken(a) - taken(b)
  const sources = left.filter((p) => !out.get(p).length).sort(byFree)
  let targets = showTargets ? right.filter((p) => !into.get(p).length &&
    !p.objects.some((o) => order?.side === "targets" && order.ids.includes(o.id))).sort(byFree) : []
  const rest = sources.length || targets.length ? rows.length : null
  const count = (list) => list.filter((p) => !taken(p)).length
  const free = { sources: count(sources), targets: count(targets) }
  if (order) {
    const [list, other] = order.side === "sources" ? [sources, targets] : [targets, sources]
    const src = order.side === "sources"
    list.sort((a, b) => order.rank.get(a) - order.rank.get(b) ||
      preference(a, src) - preference(b, src) || byFree(a, b))
    if (!src) {
      const possible = list.filter((p) => order.rank.get(p) !== unfit)
      targets = [...roomGroups(possible, room, others), ...list.slice(possible.length)]
    }
    const sorted = src ? sources : targets
    const from = sorted.findIndex((p) => order.rank.get(p) === unfit)
    if (from >= 0) {
      const hidden = sorted.splice(from)
      sorted.push({ fold: hidden.length }, ...(order.all ? hidden : []))
    }
    // They begin beside the rows in view, so what was clicked stays where it is.
    sorted.unshift(...Array(Math.min(order.start, other.length)))
  }
  if (order?.side !== "targets") targets = roomGroups(targets, room, others)
  if (rest != null) rows.push({ heading: true })
  for (let i = 0; i < Math.max(sources.length, targets.length); i++)
    put({ source: sources[i], target: targets[i], loose: true })

  // Wires by the rows they start and end in, so scrolling draws only its own.
  const wires = new Map()
  const far = new Map()
  const wire = (from, to, id, side) => {
    const edge = { from, to, id, side, far: Math.abs(from - to) > 6 }
    if (edge.far) far.set(id, (far.get(id) ?? 0) + 1)
    for (const i of new Set([from, to])) wires.has(i) ? wires.get(i).push(edge) : wires.set(i, [edge])
  }
  for (const [p, ids] of out)
    for (const id of ids) wire(at.source.get(p), at.group.get(id), id, "source")
  for (const [p, ids] of into)
    for (const id of ids) {
      if (!folded.has(id)) wire(at.group.get(id), at.target.get(p), id, "target")
    }
  for (const [toggle, i] of at.target)
    if (toggle.toggle != null) wire(at.group.get(toggle.toggle), i, toggle.toggle, "target")
  return { rows, wires, far, rest, ...free }
}

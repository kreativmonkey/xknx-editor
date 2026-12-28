import {
  el,
  row,
  hint,
  title,
  button,
  tool,
  item,
  input,
  select,
  field,
  pop,
  api,
  windowed,
  image,
  pic,
} from "./ui.js"
import { art, buildingArt, hardware } from "./art.js"
import { t, count } from "./words.js"
import { board, removal, details } from "./links.js"

const groupPath = "group-addresses"
function rename(ctx, kind, id, current) {
  const name = input("text", t("Name"), current)
  name.required = true
  const form = el("form", "", field(t("Name"), name), el("button", "primary", t("Übernehmen")))
  form.onsubmit = (e) => {
    e.preventDefault()
    ctx.edit("rename", { kind, id, name: name.value })
  }
  pop(t("Umbenennen"), form)
  name.select()
}
export function hero(ctx, n, meta, path = [], kind = "device") {
  const label = n.name || n.address || t("Ohne Namen")
  if (kind === "space" && path.at(-1) === n.name) path = path.slice(0, -1)
  const crumb = path.slice(-2).join("  ›  ") || ctx.state.project
  return el(
    "div",
    "hero",
    el(
      "div",
      "herotext",
      el("div", "crumb", crumb),
      row(
        el("h1", "", label),
        tool(t("Umbenennen"), "edit", () => rename(ctx, kind, n.id, n.name)),
      ),
      row(
        n.address && el("span", "address", n.address),
        el("span", "summary", meta),
        ctx.p.pin && el("b", "", t("Fixiert")),
      ),
    ),
    image(kind === "group_address" || (kind === "space" && n.type !== "Room") ? buildingArt : art),
  )
}
function card(ctx, d) {
  const open = (kind) => () => ctx.go({ kind, id: d.id })
  const face = button(
    d.name || d.address || t("Ohne Namen"),
    null,
    open("device"),
    "face" + (d.side === "load" ? " sand" : ""),
    true,
  )
  face.append(
    ["load", "control"].includes(d.side) ? image(hardware({ kind: d.side === "load" })) : pic("chip"),
    el("span", "code", d.address),
  )
  const status = d.loaded ? [d.linked_points, t("von"), d.points, t("belegt")].join(" ") : t("Nicht geladen")
  const info = button(d.name || d.address || t("Ohne Namen"), null, open("device"), "description grow", true)
  info.append(el("b", "clip", info.title), el("small", "clip", status))
  return el(
    "article",
    "product" + (ctx.r.compact ? " condensed" : ""),
    face,
    info,
    el(
      "div",
      "producttools",
      button(t("Parameter"), "sl", open("parameters")),
      button(t("Verbinden"), "wire", open("links")),
    ),
  )
}
async function space(ctx) {
  const { p, tree, r, go, redraw } = ctx
  if (r.id == null) return [title(ctx.state.project), hint(t("Keine Einträge"))]
  const s = await api("spaces/" + r.id)
  p.room = s.id
  p.device = s.devices[0]?.id
  const find = (nodes) =>
    nodes.find((n) => n.id === s.id && n.kind === "space") || nodes.map((n) => find(n.children)).find(Boolean)
  const children = find(tree.spaces)?.children.filter((n) => n.kind === "space") || []
  const toggle = (compact) => {
    r.compact = compact
    redraw()
  }
  const content = [hero(ctx, s, count(s.devices.length, "Gerät", "Geräte"), s.path, "space")]
  if (children.length)
    content.push(
      title(t("Gebäudestruktur")),
      windowed(children, 76, (n) => item(n.name, "", "home", () => go({ kind: "space", id: n.id }))),
    )
  if (s.devices.length || !children.length)
    content.push(
      title(
        t("Geräte"),
        tool(t("Karten"), "box", () => toggle(false), !r.compact ? "sel" : ""),
        tool(t("Liste"), "list", () => toggle(true), r.compact ? "sel" : ""),
      ),
    )
  if (s.devices.length < 10) {
    content.push(el("div", "products" + (r.compact ? " dense" : ""), ...s.devices.map((d) => card(ctx, d))))
  } else {
    const small = ctx.width <= 850
    content.push(
      windowed(
        s.devices,
        r.compact || small ? 132 : 260,
        (d) => card(ctx, d),
        "cards",
        () => (r.compact || small ? 1 : 3),
      ),
    )
  }
  if (!children.length && !s.devices.length) content.push(hint(t("Keine Einträge")))
  if (s.devices.some((d) => d.loaded && ["control", "both"].includes(d.side))) {
    const points = await api("points?side=control&space=" + s.id)
    if (points.length)
      content.push(
        title(
          t("Was dieser Taster erreicht"),
          button(t("Projekt prüfen"), "audit", () => go({ kind: "check" }), "outline"),
        ),
        windowed(points, 76, (point) => {
          const links = point.objects.flatMap((o) => o.links)
          const source = button(
            point.label,
            null,
            () => go({ kind: "device", id: point.device_id, point: point.id }),
            "outline",
          )
          const target = links.length
            ? item(
                links.map((l) => l.name || l.address).join(", "),
                links.map((l) => l.address).join(" · "),
                "link",
                () =>
                  links.length === 1
                    ? go({ kind: "groups", id: links[0].group_address_id })
                    : details(ctx, point),
              )
            : button(
                t("Verbinden"),
                "wire",
                () => go({ kind: "links", id: point.device_id, point: point.id }),
                "outline",
              )
          return el(
            "div",
            "reach row",
            source,
            el("span", "grow clip", point.device_name),
            pic("arrow"),
            target,
          )
        }),
      )
  }
  return content
}
function parameter(ctx, x) {
  if (x.kind === "heading") return el("h3", "", x.label)
  const update = (value) =>
    ctx.edit("devices/" + ctx.r.id + "/parameters", { ref_id: x.ref_id, value, confirm_lost_links: false })
  let control = el("span", "", x.shown)
  if (x.editable) {
    if (x.kind === "choice")
      control = select(
        x.label,
        x.choices.map((c) => [c.value, c.label]),
        x.value,
        update,
      )
    if (["number", "text", "check"].includes(x.kind)) {
      const check = x.kind === "check"
      control = input(check ? "checkbox" : x.kind, x.label, x.value)
      control.checked = ["1", "true"].includes(x.value)
      if (x.minimum != null) control.min = x.minimum
      if (x.maximum != null) control.max = x.maximum
      control.step = "any"
      if (x.kind === "text" && x.maximum != null) control.maxLength = x.maximum
      control.onchange = () => {
        if (control.reportValidity()) update(check ? (control.checked ? "1" : "0") : control.value)
      }
    }
  }
  const label = x.label + (x.changed ? " •" : "") + (x.unit ? " (" + x.unit + ")" : "")
  return el("div", "param", field(label, control), x.help && hint(x.help))
}
async function parameters(ctx, d) {
  const { r, go } = ctx
  const flatten = (pages) => pages.flatMap((page) => [[page.id, page.label], ...flatten(page.children)])
  const pages = flatten(d.pages)
  if (!pages.length) return [hint(t("Keine Einträge"))]
  if (!pages.some(([id]) => id === r.page)) r.page = pages[0][0]
  const page = await api("devices/" + r.id + "/parameters?page=" + encodeURIComponent(r.page))
  return [
    title(t("Parameter")),
    field(
      t("Seite"),
      select(t("Seite"), pages, r.page, (id) => go({ ...r, page: id, scroll: 0 })),
    ),
    ...page.parameters.map((x) => parameter(ctx, x)),
  ]
}
async function device(ctx) {
  const { r, p, go } = ctx
  if (r.id == null) return [title(t("Gerät auswählen")), hint(t("Wähle ein Gerät im Gebäude."))]
  const d = await api("devices/" + r.id)
  p.device = r.id
  const card = d.card
  const head = hero(ctx, card, card.product, d.path)
  if (!card.loaded)
    return [
      head,
      title(t("Nicht geladen")),
      hint(card.problem),
      button(t("Erneut laden"), "undo", ctx.redraw, "outline"),
    ]
  if (r.kind === "parameters") return [head, ...(await parameters(ctx, d))]
  const action = (kind) => () => go({ kind, id: r.id })
  const contents = [
    head,
    title(
      t("Gerät"),
      button(t("Parameter"), "sl", action("parameters"), "outline"),
      button(t("Verbinden"), "wire", action("links"), "primary"),
    ),
    hint([card.manufacturer, card.product, card.order_number].filter(Boolean).join(" · ")),
    hint(d.description),
    title(card.side === "control" ? t("Was dieser Taster erreicht") : t("Verbindungen")),
  ]
  const points = r.point
    ? [...d.points].sort((a, b) => Number(b.id === r.point) - Number(a.id === r.point))
    : d.points
  const participants = new Map()
  async function describeLinks(b, links) {
    const text = await Promise.all(
      links.map(async (link) => {
        const id = link.group_address_id
        if (!participants.has(id)) participants.set(id, api(groupPath + "/" + id))
        const group = await participants.get(id)
        const loads = group.participants.filter((x) => !x.sends && x.device_id !== card.id)
        return link.address + " · " + (loads.map((x) => x.device + " · " + x.label).join(", ") || link.name)
      }),
    )
    b.querySelector("small").textContent = text.join(" / ")
    b.title = b.ariaLabel = b.querySelector("b").textContent + " · " + text.join(" / ")
  }
  contents.push(
    windowed(points, 88, (point) => {
      const links = point.objects.flatMap((o) => o.links)
      const link = links[0]
      const b = item(
        point.label,
        links.map((l) => [l.address, l.name].join(" ")).join(" · ") || t("Frei"),
        "box",
        link
          ? () => go({ kind: "groups", id: link.group_address_id })
          : () => go({ kind: "links", id: r.id, point: point.id }),
      )
      if (link && card.side === "control") describeLinks(b, links)
      return row(
        b,
        tool(t("Details"), "info", () => details(ctx, point)),
      )
    }),
  )
  return contents
}
async function groups(ctx) {
  const { r, go } = ctx
  if (r.id == null) {
    const groups = await api(groupPath)
    return [
      title(t("Gruppenadressen")),
      windowed(groups, 76, (g) =>
        item(
          g.address + " · " + (g.name || t("Ohne Namen")),
          [...g.range, count(g.links, "Teilnehmer", "Teilnehmer")].join(" · "),
          "layers",
          () => go({ kind: "groups", id: g.id }),
        ),
      ),
    ]
  }
  const { address: g, participants } = await api(groupPath + "/" + r.id)
  return [
    hero(ctx, g, g.dpt ? "DPT " + g.dpt : "", g.range, "group_address"),
    title(t("Teilnehmer")),
    windowed(participants, 88, (x) =>
      row(
        item(
          x.device,
          [x.space, x.label, x.sends ? t("Sendet") : t("Empfängt")].filter(Boolean).join(" · "),
          x.sends ? "box" : "chip",
          x.device_id == null ? null : () => go({ kind: "device", id: x.device_id }),
        ),
        x.object_id != null && tool(t("Trennen"), "off", () => removal(ctx, x.object_id, g.id)),
      ),
    ),
  ]
}
export async function view(ctx) {
  switch (ctx.r.kind) {
    case "space":
      return space(ctx)
    case "groups":
      return groups(ctx)
    case "links":
      return board(ctx, hero)
    case "check": {
      const findings = await api("check")
      return [
        title(t("Projekt prüfen")),
        windowed(findings, 88, (x) =>
          item(x.text, t(x.severity), "audit", () => {
            if (x.device_id != null) ctx.go({ kind: "device", id: x.device_id })
            else if (x.group_address_id != null) ctx.go({ kind: "groups", id: x.group_address_id })
            else pop(t(x.severity), hint(x.text))
          }),
        ),
      ]
    }
    default:
      return device(ctx)
  }
}

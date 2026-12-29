import { parameter, loadedParameters } from "./parameters.js"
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
import { addresses, functionSummary, scope } from "./objects.js"

const emptyDevice = (card) => card.loaded && !card.problem && !card.points
const noObjects = "Dieses Gerät hat zurzeit keine Kommunikationsobjekte"

const groupPath = "group-addresses"
function rename(ctx, kind, id, current) {
  const name = input("text", t("Name"), current)
  name.required = true
  let revision = ctx.state.revision
  const submit = el("button", "primary", t("Übernehmen"))
  const warning = el("div", "")
  const form = el("form", "", field(t("Name"), name), warning, submit)
  const path = { device: "devices", space: "spaces", group_address: groupPath }[kind]
  let checking = 0
  form.refreshName = async (next) => {
    if (revision === next && !submit.disabled) return
    const request = ++checking
    submit.disabled = true
    const result = await api(path + "/" + id)
    if (request !== checking || !form.isConnected) return
    const latest = (kind === "space" ? result : kind === "device" ? result.card : result.address).name
    warning.replaceChildren()
    if (latest !== current) {
      const agree = input("checkbox", t("Aktuellen Namen ersetzen"))
      agree.required = true
      warning.append(
        hint(t("Inzwischen umbenannt") + " · " + (latest || t("Ohne Namen"))),
        el("label", "row", agree, t("Aktuellen Namen ersetzen")),
      )
    }
    revision = next
    submit.disabled = false
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    if (!submit.disabled) ctx.edit("rename", { kind, id, name: name.value, revision })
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
  const status = emptyDevice(d)
    ? t(noObjects)
    : d.loaded
      ? [d.linked_points, t("von"), d.points, t("belegt")].join(" ")
      : t("Nicht geladen")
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
      !emptyDevice(d) && button(t("Verbinden"), "wire", open("links")),
    ),
  )
}
async function space(ctx) {
  const { p, tree, r, go, redraw } = ctx
  if (r.id == null) return [title(ctx.state.project), hint(t("Keine Einträge"))]
  const s = await api("spaces/" + r.id)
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
          t("Was dieser Raum steuert"),
          button(t("Projekt prüfen"), "audit", () => go({ kind: "check" }), "outline"),
        ),
        windowed(points, 76, (point) => {
          const links = addresses(point, true)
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
const pagePath = (parents, label) =>
  [...parents.map((x) => x.replace(/:\s*$/, "")), label].join(" · ")
// Navigation between pages must not look like one more parameter.
function pageList(ctx, pages) {
  const { r, go } = ctx
  const nav = el("nav", "pages")
  nav.ariaLabel = t("Seiten")
  for (const { id, label, parents } of pages) {
    const entry = button(label, null, () => id !== r.page && go({ ...r, page: id, scroll: 0 }))
    entry.dataset.page = id
    entry.ariaLabel = entry.title = pagePath(parents, label)
    if (parents.length) {
      entry.classList.add("nested", "level" + Math.min(parents.length, 3))
      entry.prepend(el("small", "", parents.at(-1)))
    }
    if (id === r.page) {
      entry.classList.add("sel")
      entry.setAttribute("aria-current", "page")
    }
    nav.append(entry)
  }
  nav.mount = () => {
    const current = nav.querySelector(".sel")
    const [left, top] = r.pageScroll || [nav.scrollLeft, nav.scrollTop]
    nav.scrollTo(left, top)
    const box = nav.getBoundingClientRect()
    const at = current.getBoundingClientRect()
    // Scroll only the list, never the form around it.
    if (at.top < box.top || at.bottom > box.bottom)
      nav.scrollTop += at.top - box.top - (box.height - at.height) / 2
    if (at.left < box.left || at.right > box.right)
      nav.scrollLeft += at.left - box.left - (box.width - at.width) / 2
    nav.onscroll = () => (r.pageScroll = [nav.scrollLeft, nav.scrollTop])
  }
  return nav
}
async function parameters(ctx, d) {
  const { r } = ctx
  const flatten = (pages, parents = []) =>
    pages.flatMap((page) => [
      { id: page.id, label: page.label, parents },
      ...flatten(page.children, [...parents, page.label]),
    ])
  const pages = flatten(d.pages)
  if (!pages.length) return [hint(t("Keine Einträge"))]
  if (!pages.some(({ id }) => id === r.page)) r.page = pages[0].id
  const page = await loadedParameters(
    () => api("devices/" + r.id + "/parameters?page=" + encodeURIComponent(r.page)),
    ctx.current,
  )
  if (!ctx.current()) return null
  ctx.parameterRevision = page.revision
  if (ctx.sameParameters?.(page)) return null
  const shown = pages.find(({ id }) => id === r.page)
  return [
    pages.length > 1 ? pageList(ctx, pages) : "",
    title(pagePath(shown.parents, shown.label)),
    ...page.parameters.map((x) => parameter(ctx, x)),
  ]
}
async function device(ctx) {
  const { r, p, go } = ctx
  if (r.id == null) return [title(t("Gerät auswählen")), hint(t("Wähle ein Gerät im Gebäude."))]
  const fetchDevice = () => api("devices/" + r.id)
  const d = r.kind === "parameters" ? await loadedParameters(fetchDevice, ctx.current) : await fetchDevice()
  if (!ctx.current()) return null
  if (ctx.refresh && r.kind === "parameters" && (!d.card.loaded || !d.pages.length)) {
    ctx.unavailable(d.card.problem || t("Nicht geladen"))
    return null
  }
  const card = d.card
  p.noLinks = emptyDevice(card)
  p.noPages = card.loaded && !card.problem && !d.pages.length
  if (p.noLinks) ctx.hideTab("links")
  if (p.noPages) ctx.hideTab("parameters")
  const head = hero(ctx, card, card.product, d.path)
  if (!card.loaded)
    return [
      head,
      title(t("Nicht geladen", true)),
      hint(card.problem),
      button(t("Erneut laden"), "undo", ctx.redraw, "outline"),
    ]
  if (r.kind === "parameters" && d.pages.length) {
    const rows = await parameters(ctx, d)
    return rows && [head, ...rows]
  }
  const action = (kind) => () => go({ kind, id: r.id })
  const contents = [
    head,
    title(
      t("Gerät"),
      !p.noPages && button(t("Parameter"), "sl", action("parameters"), "outline"),
      !p.noLinks && button(t("Verbinden"), "wire", action("links"), "primary"),
    ),
    hint([card.manufacturer, card.product, card.order_number].filter(Boolean).join(" · ")),
    hint(d.description),
  ]
  if (p.noLinks) return [...contents, hint(t(noObjects))]
  function section(points, label) {
    if (!points.length) return
    contents.push(
      title(t(label, true)),
      windowed(points, 88, (point) => {
        const b = item(point.label, functionSummary(point), point.kind === "unit" ? "home" : "chip", () =>
          details(ctx, point),
        )
        if (point.id === r.point) b.classList.add("sel")
        return b
      }),
    )
  }
  section(
    d.points
      .filter((x) => x.kind !== "central")
      .sort((a, b) => Number(b.id === r.point) - Number(a.id === r.point)),
    card.side === "control" ? "Was dieses Gerät steuert" : "Funktionen",
  )
  section(
    d.points.filter((x) => x.kind === "central"),
    scope,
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
          [x.sends ? t("Sendet") : t("Empfängt"), x.space, x.label].filter(Boolean).join(" · "),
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
        windowed(
          findings,
          132,
          (x) => {
            // The service supplies a single localized "subject: problem" string.
            const parts = x.text.match(/^(.+?)(?:: | · )(.+)$/s)
            const target =
              x.device_id != null
                ? { kind: "device", id: x.device_id }
                : x.group_address_id != null
                  ? { kind: "groups", id: x.group_address_id }
                  : null
            const issue = item(
              parts?.[2] ?? x.text,
              [t(x.severity), parts?.[1]].filter(Boolean).join(" · "),
              x.severity === "warning" ? "warning" : "audit",
              () => {
                const text = issue.querySelector("b")
                if (target && text.scrollHeight <= text.clientHeight) return ctx.go(target)
                pop(
                  t(x.severity),
                  hint(x.text),
                  target &&
                    button(t(target.kind === "device" ? "Gerät" : "Gruppenadresse"), "right", () =>
                      ctx.go(target),
                    ),
                )
              },
            )
            return issue
          },
          "findings",
        ),
      ]
    }
    default:
      return device(ctx)
  }
}

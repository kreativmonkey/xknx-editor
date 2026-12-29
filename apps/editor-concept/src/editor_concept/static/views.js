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
  close,
  dialog,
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
          t("Was dieses Gerät steuert"),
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
function parameter(ctx, x) {
  if (x.kind === "heading") return el("h3", "", x.label)
  const draft = el("div", "row draft")
  draft.hidden = true
  let saved = x.value
  const update = (value) => {
    // Drop-downs and checkboxes show the committed value until the server accepts.
    if (x.kind === "choice") control.value = saved
    if (x.kind === "check") control.checked = ["1", "true"].includes(saved)
    return ctx.edit(
      "devices/" + ctx.r.id + "/parameters",
      { revision: ctx.parameterRevision, ref_id: x.ref_id, value, confirm_lost_links: false },
      () => {
        saved = value
        if (x.kind === "choice" || draft.hidden) control.value = value
        if (x.kind === "check") control.checked = value === "1"
        if (control.value === value) draft.hidden = true
      },
      () => {
        if (!draft.hidden && control.value === value) {
          control.value = saved
          draft.hidden = true
        }
      },
      x.label || x.ref_id,
    )
  }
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
      if (check) control.onchange = () => update(control.checked ? "1" : "0")
      else {
        control.base = saved
        const status = el("span", "grow")
        const current = () => t("Im Projekt") + " · " + saved
        let waiting = null
        async function advance(step) {
          const work = control.closest(".work")
          const controls = () => [...work.querySelectorAll("[data-ref-id]")]
          const before = controls().indexOf(control)
          waiting = []
          try {
            if (!(await update(control.value)) || !work.isConnected) return
            const active = document.activeElement
            if (active !== work && (active.closest(".work") !== work || active.dataset.refId !== x.ref_id))
              return
            const after = controls()
            const index = after.findIndex((field) => field.dataset.refId === x.ref_id)
            const next = after[index < 0 ? before + (step < 0 ? -1 : 0) : index + step]
            if (!next) return work.focus()
            next.focus()
            if (next.type === "number" || next.type === "text") {
              next.select()
              next.resumeTyping?.(waiting)
            }
          } finally {
            waiting = null
          }
        }
        // The next ref can change after the server evaluates dependencies.
        // Consume type-ahead only on the resolved text or numeric parameter.
        control.resumeTyping = (keys) => {
          let value = ""
          for (const key of keys) {
            if (waiting) waiting.push(key)
            else if (key === "Tab" || key === "Shift+Tab" || key === "Enter") {
              if (!value) return
              save(key === "Tab" ? 1 : key === "Shift+Tab" ? -1 : 0)
            } else {
              value = key === "Backspace" ? value.slice(0, -1) : value + key
              control.value = value
              control.dispatchEvent(new Event("input"))
            }
          }
        }
        function save(step = 0) {
          if (draft.hidden || !control.reportValidity()) return
          const commit = () => (step ? advance(step) : update(control.value))
          if (control.base === saved) return commit()
          pop(
            t("Projektwert ersetzen?"),
            hint(x.label),
            hint(current()),
            hint(t("Entwurf") + " · " + control.value),
            row(
              button(t("Abbrechen"), null, close, "outline"),
              button(t("Ersetzen"), "check", commit, "primary"),
            ),
          )
          dialog.revisionBound = true
        }
        function undo() {
          control.base = saved
          control.value = saved
          draft.hidden = true
        }
        draft.append(
          status,
          button(t("Übernehmen"), "check", () => save(), "outline"),
          tool(t("Verwerfen"), "undo", undo),
        )
        control.oninput = () => {
          draft.hidden = control.value === saved
          if (draft.hidden) control.base = saved
          status.textContent = t("Nicht gespeichert") + " · " + current()
        }
        // Removing focused nodes can dispatch change and blur, even on an
        // unsolicited refresh. Commit only from a deliberate user action.
        control.onkeydown = (e) => {
          if (e.isComposing || e.repeat) return
          if (waiting !== null) {
            if (
              !e.ctrlKey &&
              !e.metaKey &&
              !e.altKey &&
              (e.key.length === 1 || ["Tab", "Enter", "Backspace"].includes(e.key))
            ) {
              waiting.push(e.shiftKey && e.key === "Tab" ? "Shift+Tab" : e.key)
              e.preventDefault()
            }
            return
          }
          if (e.key === "Enter" || (e.key === "Tab" && !draft.hidden)) {
            e.preventDefault()
            save(e.key === "Tab" ? (e.shiftKey ? -1 : 1) : 0)
          }
          if (e.key === "Escape") undo()
        }
      }
    }
    control.dataset.refId = x.ref_id
  }
  const label = x.label + (x.changed ? " •" : "") + (x.unit ? " (" + x.unit + ")" : "")
  return el("div", "param", field(label, control), draft, x.help && hint(x.help))
}
async function parameters(ctx, d) {
  const { r, go } = ctx
  const flatten = (pages) => pages.flatMap((page) => [[page.id, page.label], ...flatten(page.children)])
  const pages = flatten(d.pages)
  if (!pages.length) return [hint(t("Keine Einträge"))]
  if (!pages.some(([id]) => id === r.page)) r.page = pages[0][0]
  const page = await api("devices/" + r.id + "/parameters?page=" + encodeURIComponent(r.page))
  ctx.parameterRevision = page.revision
  if (ctx.sameParameters?.(page)) return null
  const selector = select(t("Seite"), pages, r.page, (id) => {
    selector.value = r.page
    go({ ...r, page: id, scroll: 0 })
  })
  return [
    title(t("Parameter")),
    field(t("Seite"), selector),
    ...page.parameters.map((x) => parameter(ctx, x)),
  ]
}
async function device(ctx) {
  const { r, p, go } = ctx
  if (r.id == null) return [title(t("Gerät auswählen")), hint(t("Wähle ein Gerät im Gebäude."))]
  const d = await api("devices/" + r.id)
  if (ctx.refresh && r.kind === "parameters" && (!d.card.loaded || !d.pages.length)) return null
  const card = d.card
  p.noLinks = emptyDevice(card)
  p.noPages = card.loaded && !card.problem && !d.pages.length
  if (p.noLinks) ctx.hideTab("links")
  if (p.noPages) ctx.hideTab("parameters")
  const head = hero(ctx, card, card.product, d.path)
  if (!card.loaded)
    return [
      head,
      title(t("Nicht geladen")),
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
      title(t(label)),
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

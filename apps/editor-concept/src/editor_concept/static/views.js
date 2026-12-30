import { addSpace, copyDevice, removeDevice } from "./building.js"
import { catalog } from "./catalog.js"
import { loadedParameters, parameterRows } from "./parameters.js"
import { parameterHead, restoreHelp } from "./help.js"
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
  close,
  pop,
  api,
  windowed,
  dispose,
  mount,
  image,
  pic,
  showDevice,
} from "./ui.js"
import { art, buildingArt } from "./art.js"
import { t, count } from "./words.js"
import { addObject, board, connect, removal, details } from "./links.js"
import { addressTree } from "./addresses.js"
import { addresses, flow, functionSummary, scope, usable } from "./objects.js"

const emptyDevice = (card) => card.loaded && !card.problem && !card.points
const noObjects = "Dieses Gerät hat zurzeit keine Kommunikationsobjekte"

const groupPath = "group-addresses"
const paths = { device: "devices/", space: "spaces/", group_address: groupPath + "/" }
const nameOf = (kind, view) => (kind === "space" ? view : kind === "device" ? view.card : view.address).name
// The rooms a device can be put into, and the one it is in, with their paths. The
// name comes first: a narrow drop-down cuts off the end.
export function rooms(nodes, current, parents = []) {
  return nodes
    .filter((n) => n.kind === "space")
    .flatMap((n) => {
      const name = n.name || t("Ohne Namen")
      const label = name + (parents.length ? " (" + parents.join(" › ") + ")" : "")
      const here = n.holds_devices || n.id === current ? [[n.id, label]] : []
      return [...here, ...rooms(n.children, current, [...parents, name])]
    })
}
// Each control keeps in "initial" the value its change started from, "now" holds
// that of the project. They differ when somebody else changed the same field.
function edit(ctx, kind, id, view) {
  let revision = ctx.state.revision
  let checking = 0
  const now = {}
  const area = (rows) => {
    const node = Object.assign(el("textarea", ""), { rows })
    node.initial = ""
    return node
  }
  const controls = { name: input("text", t("Name")), description: area(2), comment: area(5) }
  const labels = { name: "Name", description: "Beschreibung", comment: "Kommentar", space_id: "Raum" }
  if (kind === "device") controls.space_id = select(t("Raum"), [], "", () => {})
  const room = controls.space_id
  const warnings = {}
  for (const key in controls) warnings[key] = el("div", "")
  const formatted = hint(t("Beim Ändern des Kommentars geht seine Formatierung verloren."))
  const submit = el("button", "primary", t("Übernehmen"))
  const form = el(
    "form",
    "",
    ...Object.entries(controls).flatMap(([key, control]) => [
      field(t(labels[key]), control),
      key === "comment" && formatted,
      warnings[key],
    ]),
    submit,
  )
  function check(key) {
    const control = controls[key]
    const warning = warnings[key]
    if (control.value === now[key]) control.initial = now[key]
    const other = control.initial === now[key] ? null : now[key]
    if (warning.other === other) return
    warning.other = other
    warning.replaceChildren()
    if (other == null) return
    const agree = input("checkbox", t("Aktuellen Wert ersetzen"))
    agree.required = true
    const text = key === "space_id" ? [...room.options].find((x) => x.value === other).text : other
    warning.append(
      note(t("Inzwischen geändert") + " · " + (text || t("Leer"))),
      el("label", "row", agree, t("Aktuellen Wert ersetzen")),
    )
  }
  function show(view, spaces) {
    if (room) {
      const chosen = room.value
      const options = [[null, t("Ohne Raum")], ...rooms(spaces, view.space_id)]
      room.replaceChildren(...options.map(([id, text]) => new Option(text, String(id))))
      room.value = chosen
    }
    const stored = { ...view, name: nameOf(kind, view), space_id: String(view.space_id) }
    for (const [key, control] of Object.entries(controls)) {
      // The same line breaks as the control itself makes of the text.
      now[key] = stored[key].replace(/\r\n?/g, "\n")
      if (key === "name") now[key] = now[key].replaceAll("\n", "")
      // A chosen room may be gone meanwhile; nothing is selected then.
      if (control.value === control.initial || control.selectedIndex === -1)
        control.value = control.initial = now[key]
      check(key)
    }
    controls.name.required = !!now.name
    formatted.hidden = !view.comment_formatted
  }
  show(view, ctx.tree.spaces)
  form.oninput = () => Object.keys(controls).forEach(check)
  form.refresh = async (next, spaces) => {
    if (revision === next && !submit.disabled) return
    const request = ++checking
    submit.disabled = true
    let latest
    try {
      latest = await api(paths[kind] + id)
    } catch (error) {
      if (request !== checking || !form.isConnected) return
      if (error.code === "not_found") return close()
      // Nothing else asks again until the project changes once more.
      setTimeout(() => request === checking && form.isConnected && form.refresh(next, spaces), 1500)
      return
    }
    if (request !== checking || !form.isConnected) return
    show(latest, spaces)
    revision = next
    submit.disabled = false
  }
  // What was typed, for the page that replaces this one after signing in again.
  form.draft = () =>
    Object.entries(controls)
      .filter(([, x]) => x.value !== x.initial)
      .map(([key, { initial, value }]) => ({ key, initial, value }))
  form.restore = (draft) => {
    for (const { key, initial, value } of draft) {
      Object.assign(controls[key], { initial, value })
      if (controls[key].selectedIndex === -1) controls[key].value = controls[key].initial = now[key]
      check(key)
    }
  }
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (submit.disabled) return
    const changes = {}
    for (const [key, { value }] of Object.entries(controls)) {
      // The project stores a name without the blanks around it.
      if (value === now[key] || (key === "name" && value.trim() === now.name)) continue
      changes[key] = key === "space_id" ? JSON.parse(value) : value
    }
    if (!Object.keys(changes).length) return close()
    // What is typed while it is being saved would be lost.
    const focused = document.activeElement
    form.inert = true
    try {
      await ctx.edit("details", { kind, id, revision, ...changes })
    } finally {
      form.inert = false
      if (form.isConnected) focused.focus()
    }
  }
  pop(t("Bearbeiten"), form)
  controls.name.select()
}
// A long text scrolls in its own box and leaves the rest of the page in reach.
function note(text) {
  const box = el("p", "hint note", text)
  box.tabIndex = 0
  return box
}
const notes = (view) => [view.description, view.comment].filter((x) => x.trim()).map(note)
export function hero(ctx, n, meta, path, kind, view) {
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
        tool(t("Bearbeiten …"), "edit", () => edit(ctx, kind, n.id, view)),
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
  const open = (kind) => () => ctx.go({ kind, id: d.id, firstFree: kind === "links" })
  const face = button(
    d.name || d.address || t("Ohne Namen"),
    null,
    open("device"),
    "face" + (d.side === "load" ? " sand" : ""),
    true,
  )
  showDevice(face, d.device_class)
  face.append(el("span", "code", d.address))
  const status = emptyDevice(d)
    ? t(noObjects)
    : d.loaded
      ? [d.linked_points, t("von"), d.points, t("belegt")].join(" ")
      : t("Nicht geladen")
  const info = button(d.name || d.address || t("Ohne Namen"), null, open("device"), "description grow", true)
  info.append(el("b", "clip", info.title), el("small", "clip", status))
  const article = el(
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
  return ctx.draggable(article, d.id, info.title)
}
async function space(ctx) {
  const { p, tree, r, go, redraw } = ctx
  if (r.id == null)
    return [
      title(ctx.state.project),
      button(t("Gebäude hinzufügen …"), "plus", () => addSpace(ctx), "primary"),
    ]
  const s = await api("spaces/" + r.id)
  ctx.deviceClasses(s.devices)
  const find = (nodes) =>
    nodes.find((n) => n.id === s.id && n.kind === "space") || nodes.map((n) => find(n.children)).find(Boolean)
  const children = find(tree.spaces)?.children.filter((n) => n.kind === "space") || []
  const toggle = (compact) => {
    r.compact = compact
    redraw()
  }
  const summary = s.holds_devices ? count(s.devices.length, "Gerät", "Geräte") : ""
  const content = [hero(ctx, s, summary, s.path, "space", s), ...notes(s)]
  if (children.length || s.child_types.length)
    content.push(
      title(
        t("Gebäudestruktur"),
        s.child_types.length > 0 && button(t("Hinzufügen …"), "plus", () => addSpace(ctx, s), "outline"),
      ),
    )
  if (children.length)
    content.push(
      windowed(children, 76, (n) => item(n.name, "", "home", () => go({ kind: "space", id: n.id }))),
    )
  if (!s.holds_devices) return content
  const add = () => button(t("Gerät hinzufügen …"), "plus", () => go({ kind: "catalog", space: s.id }), "outline")
  content.push(
    title(
      t("Geräte"),
      add(),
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
  if (!s.devices.length) content.push(hint(t("Keine Einträge")), add())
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
  const flatten = (pages, parents = [], additional) =>
    pages.flatMap((page) => [
      { id: page.id, label: page.label, parents, additional: page.additional_text || additional },
      ...flatten(page.children, [...parents, page.label], page.additional_text || additional),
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
    el(
      "div",
      "form",
      ...restoreHelp(ctx, [
        ...parameterHead(ctx, page, pagePath(shown.parents, shown.label), shown.additional),
        ...parameterRows(ctx, page),
      ]),
    ),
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
  ctx.deviceClasses([card])
  p.noLinks = emptyDevice(card)
  p.noPages = card.loaded && !card.problem && !d.pages.length
  if (p.noLinks) ctx.hideTab("links")
  if (p.noPages) ctx.hideTab("parameters")
  const head = hero(ctx, card, card.product, d.path, "device", d)
  const remove = button(t("Entfernen …"), "trash", () => removeDevice(ctx, d), "outline")
  if (!card.loaded)
    return [
      head,
      remove,
      title(t("Nicht geladen", true)),
      hint(card.problem),
      ...notes(d),
      button(t("Erneut laden"), "undo", ctx.redraw, "outline"),
    ]
  if (r.kind === "parameters" && d.pages.length) {
    const rows = await parameters(ctx, d)
    return rows && [head, ...rows]
  }
  const action = (kind) => () => go({ kind, id: r.id, firstFree: kind === "links" })
  const contents = [
    head,
    title(
      t("Gerät"),
      button(t("Kopieren …"), "copy", () => copyDevice(ctx, d), "outline"),
      remove,
      !p.noPages && button(t("Parameter"), "sl", action("parameters"), "outline"),
      !p.noLinks && button(t("Verbinden"), "wire", action("links"), "primary"),
    ),
    hint([card.manufacturer, card.product, card.order_number].filter(Boolean).join(" · ")),
    ...notes(d),
  ]
  if (p.noLinks) return [...contents, hint(t(noObjects))]
  function section(points, label) {
    if (!points.length) return
    contents.push(
      title(t(label, true)),
      windowed(points, 88, (point) => {
        const b = item(
          point.label, functionSummary(point), point.kind === "unit" ? "home" : "chip",
          () => details(ctx, point), point.additional_text,
        )
        if (point.id === r.point) b.classList.add("sel")
        if (!usable(point).length) return b
        const label = t("Mit Gruppenadresse verbinden …") + " · " + point.label
        const open = button(t("Verbinden"), "wire", () =>
          go({ kind: "links", id: r.id, point: point.id }), "outline channelLink",
        )
        open.ariaLabel = open.title = t("Verbinden") + " · " + point.label
        return row(
          b,
          open,
          tool(label, "link", () => connect(ctx, point)),
        )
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
  if (r.id == null) return addressTree(ctx)
  const view = await api(paths.group_address + r.id)
  const { address: g, participants } = view
  return [
    hero(ctx, g, g.dpt ? "DPT " + g.dpt : "", g.range, "group_address", view),
    ...notes(view),
    title(
      t("Teilnehmer"),
      button(t("Objekt hinzufügen …"), "plus", () => addObject(ctx, g), "outline"),
    ),
    windowed(participants, 88, (x) =>
      row(
        item(
          x.device,
          [flow(x), x.space, x.label].filter(Boolean).join(" · "),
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
    case "start":
      return ctx.start()
    case "space":
      return space(ctx)
    case "groups":
      return groups(ctx)
    case "links":
      return board(ctx, hero)
    case "catalog": {
      const content = await catalog(ctx)
      const target = rooms(ctx.tree.spaces).find(([id]) => id === ctx.r.space)
      if (target) content[0].querySelector(".heading").after(hint(t("Raum") + " · " + target[1]))
      return content
    }
    case "check": {
      const findings = await api("check")
      ctx.checked(findings)
      return [title(t("Projekt prüfen")), checkList(ctx, findings)]
    }
    default:
      return device(ctx)
  }
}

// Keep the summary and each expanded detail one virtual row high.
function checkList(ctx, findings) {
  const rank = { error: 0, warning: 1, info: 2 }
  const groups = new Map()
  const expanded = new Set(ctx.r.expanded)
  for (const x of findings.sort((a, b) => rank[a.severity] - rank[b.severity])) {
    const parts = x.text.match(/^(.+?)(?:: | · )(.+)$/s)
    const problem = parts?.[2] ?? x.text
    const key = JSON.stringify([x.severity, x.pending ? null : problem])
    if (!groups.has(key)) groups.set(key, { key, problem, items: [], open: expanded.has(key) })
    groups.get(key).items.push({ x, subject: parts?.[1], text: problem })
  }
  const list = el("div", "")
  const rowHeight = (width) => (width < 560 ? 132 : 64)
  function draw() {
    const rows = []
    for (const group of groups.values()) {
      if (group.items.length === 1 && !group.items[0].x.pending) rows.push(group.items[0])
      else {
        rows.push(group)
        if (group.open) rows.push(...group.items)
      }
    }
    dispose(list)
    list.replaceChildren(windowed(rows, rowHeight, render, "findings"))
  }
  function render(entry) {
    if (entry.items) {
      const first = entry.items[0].x
      const n = entry.items.length
      const text = first.pending
        ? count(n, "Gerät noch nicht programmiert", "Geräte noch nicht programmiert")
        : n + " × " + entry.problem
      const summary = item(text, t(first.severity), entry.open ? "down" : "right", () => {
        const scroll = list.closest(".work")
        const top = scroll.scrollTop
        entry.open = !entry.open
        if (entry.open) expanded.add(entry.key)
        else expanded.delete(entry.key)
        ctx.r.expanded = [...expanded]
        draw()
        mount(list)
        scroll.scrollTop = top
        // Materialize the restored rows before returning keyboard focus.
        scroll.dispatchEvent(new Event("scroll"))
        entry.button.focus({ preventScroll: true })
      })
      summary.lastElementChild.remove()
      summary.ariaExpanded = String(!!entry.open)
      entry.button = summary
      return summary
    }
    const { x, text, subject } = entry
    const target =
      x.device_id != null
        ? { kind: "device", id: x.device_id }
        : x.group_address_id != null
          ? { kind: "groups", id: x.group_address_id }
          : null
    const issue = item(
      text,
      [t(x.severity), subject].filter(Boolean).join(" · "),
      x.severity === "warning" ? "warning" : "audit",
      () => {
        const text = issue.querySelector("b")
        if (target && text.scrollHeight <= text.clientHeight && text.scrollWidth <= text.clientWidth)
          return ctx.go(target)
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
  }
  draw()
  return list
}

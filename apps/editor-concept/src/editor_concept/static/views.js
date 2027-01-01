import { historyPage } from "./history.js"
import { sameDevices } from "./same.js"
import { addSpace, copyDevice, parentOptions, removeDevice, removeSpace, spaceIn } from "./building.js"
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
  actionMenu,
  item,
  input,
  select,
  field,
  close,
  dialog,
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
import { addressTree, removeAddresses } from "./addresses.js"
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
      const label = name + (n.type === "DistributionBoard" ? " · " + t("Schaltschrank", true) : "") + (parents.length ? " (" + parents.join(" › ") + ")" : "")
      const here = n.holds_devices || n.id === current ? [[n.id, label]] : []
      return [...here, ...rooms(n.children, current, [...parents, name])]
    })
}
// Each control keeps in "initial" the value its change started from, "now" holds
// that of the project. They differ when somebody else changed the same field.
function edit(ctx, kind, id, view) {
  const editTitle = t(kind !== "space" ? "Bearbeiten" : view.type === "DistributionBoard" ? "Schaltschrank bearbeiten" :
    view.type === "Building" ? "Gebäude bearbeiten" : "Bereich bearbeiten")
  let revision = ctx.state.revision
  let checking = 0
  const now = {}
  const area = (rows) => {
    const node = Object.assign(el("textarea", ""), { rows })
    node.initial = ""
    return node
  }
  const controls = { name: input("text", t("Name")), description: area(2), comment: area(5) }
  const labels = { space_type: "Typ", parent_id: "Standort", name: "Name", description: "Beschreibung", comment: "Kommentar", space_id: "Standort" }
  if (kind === "device") controls.space_id = select(t("Standort"), [], "", () => {})
  let latest = view
  let available = ctx.tree.spaces
  const reason = hint("")
  const type = select(t("Typ"), [], "", locations)
  const parent = select(t("Standort"), [], "", () => {})
  if (kind === "space") {
    if (view.type !== "DistributionBoard") controls.space_type = type
    if (view.type !== "Building") controls.parent_id = parent
  }
  function locations() {
    const selected = parent.value
    const accepts = (n) => ctx.tree.child_types[n.type]?.some((c) => c.value === type.value)
    parent.replaceChildren(...parentOptions(available, accepts, id))
    parent.value = selected
    if (parent.selectedIndex === -1) parent.value = now.parent_id
    parent.required = true
  }
  function types(view, spaces) {
    const node = spaceIn(spaces, id)
    const container = (nodes) => {
      for (const n of nodes) {
        if (n.kind !== "space") continue
        if (n.children.includes(node)) return n
        const found = container(n.children)
        if (found) return found
      }
    }
    const above = container(spaces)
    const rules = ctx.tree.child_types
    const options = above ? rules[above.type] : []
    const selected = type.value
    const devices = node.children.some((n) => n.kind === "device")
    const children = node.children.filter((n) => n.kind === "space")
    type.replaceChildren()
    for (const { value, label } of options || []) {
      if (devices && !ctx.tree.device_types.includes(value)) continue
      if (children.every((n) => rules[value].some((c) => c.value === n.type)))
        type.add(new Option(label, value))
    }
    if (![...type.options].some((c) => c.value === view.type))
      type.add(new Option(view.type_label, view.type))
    type.value = view.type === "DistributionBoard" ? view.type : selected
    type.disabled = type.options.length === 1
    reason.textContent = t(devices ? "Nur Typen, die Geräte aufnehmen können." :
      children.length ? "Der Typ muss zu den Unterbereichen passen." :
      above ? "Der Standort bestimmt die möglichen Typen." : "Auf dieser Ebene sind nur Gebäude möglich.")
    return { space_type: view.type, parent_id: String(above?.id) }
  }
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
      key === "space_type" && reason,
      warnings[key],
    ]),
    row(
      button(t(kind === "group_address" ? "Löschen …" : "Entfernen …"), "trash", () => {
        function back() {
          pop(editTitle, form)
          form.refresh(ctx.state.revision, ctx.currentSpaces())
          controls.name.focus()
        }
        if (kind === "group_address") removeAddresses(ctx, [id], back)
        else if (kind === "device") removeDevice(ctx, latest, back)
        else removeSpace(ctx, spaceIn(available, id), back)
      }),
      el("span", "grow"),
      submit,
    ),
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
    const text = control instanceof HTMLSelectElement
      ? [...control.options].find((x) => x.value === other)?.text ?? other
      : other
    warning.append(
      note(t("Inzwischen geändert") + " · " + (text || t("Leer"))),
      el("label", "row", agree, t("Aktuellen Wert ersetzen")),
    )
  }
  function show(view, spaces) {
    latest = view
    available = spaces
    if (room) {
      const chosen = room.value
      const options = [[null, t("Ohne Standort")], ...rooms(spaces, view.space_id)]
      room.replaceChildren(...options.map(([id, text]) => new Option(text, String(id))))
      room.value = chosen
    }
    const stored = { ...view, name: nameOf(kind, view), space_id: String(view.space_id) }
    if (kind === "space") Object.assign(stored, types(view, spaces))
    for (const [key, control] of Object.entries(controls)) {
      if (key === "parent_id") locations()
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
      if (!controls[key]) continue
      Object.assign(controls[key], { initial, value })
      if (key === "space_type") locations()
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
      changes[key] = key === "space_id" || key === "parent_id" ? JSON.parse(value) : value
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
  pop(editTitle, form)
  controls.name.select()
}
// A long text scrolls in its own box and leaves the rest of the page in reach.
function note(text) {
  const box = el("p", "hint note", text)
  box.tabIndex = 0
  return box
}
const notes = (view) => [view.description, view.comment].filter((x) => x.trim()).map(note)
function breadcrumb(ctx, kind, view, path) {
  const groups = kind === "group_address"
  const ids = groups ? view.range_ids : ctx.spacePath(kind === "space" ? view.id : view.space_id)
  if (kind === "space") ids.pop()
  const crumb = el("div", "crumb")
  if (!ids.length) {
    crumb.append(button(ctx.state.project, null, () => ctx.go({ kind: "start" })))
    return crumb
  }
  function show(start) {
    crumb.replaceChildren()
    if (start) {
      const more = tool(t("Ganzen Pfad anzeigen"), "more", () => {
        show(0)
        crumb.querySelector("button").focus()
      })
      more.classList.remove("sq")
      crumb.append(more)
    }
    for (const [i, id] of ids.entries()) {
      if (i < start) continue
      if (i) crumb.append(el("span", "", "›"))
      const route = groups ? { kind: "groups", range: id, revealRange: true } : { kind: "space", id }
      const name = groups ? path[i] : spaceIn(ctx.tree.spaces, id)?.name
      crumb.append(button(name || t("Ohne Namen"), null, () => ctx.go(route, true)))
    }
  }
  show(Math.max(0, ids.length - 2))
  return crumb
}

export function hero(ctx, n, meta, path, kind, view) {
  const label = n.name || n.address || t("Ohne Namen")
  return el(
    "div",
    "hero" + (label.length > 20 ? " long" : ""),
    el(
      "div",
      "herotext",
      breadcrumb(ctx, kind, view, path),
      row(
        el("h1", "", label),
        tool(t(n.type === "DistributionBoard" ? "Schaltschrank bearbeiten …" : "Bearbeiten …"), "edit", () => edit(ctx, kind, n.id, view)),
        kind === "group_address" && moreActions(ctx, "address-" + n.id, [
          [t("Löschen …"), "trash", () => removeAddresses(ctx, [n.id])],
        ]),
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
function deviceItem(ctx, node, initial, compact) {
  const open = (kind) => () => ctx.go({ kind, id: node.id, firstFree: kind === "links" })
  const label = node.name || node.address || t("Ohne Namen")
  const face = button(label, null, open("device"), compact ? "deviceInfo" : "face", true)
  const info = compact ? face : button(label, null, open("device"), "description grow", true)
  const status = el("small", compact ? "linkedCount" : "clip")
  const product = el("span", "clip modelName")
  if (compact) {
    const text = el("b", "clip")
    info.refreshLabel = () => {
      text.textContent = info.ariaLabel = ctx.compactLabel(node, label)
    }
    info.refreshLabel()
    info.append(el("span", "individual", node.address || "—"), text, product)
    if (node.is_rail_mounted) info.append(el("small", "railmark", t("REG")))
    info.append(status)
  } else {
    face.append(el("span", "code", node.address))
    const note = el("small", "deviceNote clip")
    info.refreshLabel = () => {
      const own = ctx.deviceTexts(node.id, label)
      note.textContent = note.title = own.note
      note.hidden = !own.note
      info.ariaLabel = info.title = face.ariaLabel = face.title = own.text
    }
    info.refreshLabel()
    info.append(el("b", "clip", label), note, status)
  }
  const action = compact ? tool : button
  const links = action(t("Verbinden"), "wire", open("links"))
  const tools = el("div", compact ? "rowActions" : "producttools", action(t("Parameter"), "sl", open("parameters")), links)
  const article = el("article", compact ? "deviceRow" : "product", face, !compact && info, tools)
  function update(d) {
    showDevice(face, d.device_class || node.device_class)
    face.classList.toggle("sand", d.side === "load")
    product.textContent = d.product || node.product || ""
    const detail = emptyDevice(d)
      ? t(noObjects)
      : d.loaded
        ? [d.linked_points, t("von"), d.points, t("belegt")].join(" ")
        : t("Nicht geladen")
    status.textContent = compact ? (d.loaded ? d.linked_points + "/" + d.points : "—") : detail
    status.title = detail
    if (compact)
      info.title = [node.address, node.description, label, product.textContent, detail].filter(Boolean).join(" · ")
    if (emptyDevice(d)) links.remove()
  }
  update(initial || node)
  article.deviceId = node.id
  article.updateCard = update
  return ctx.draggable(article, node.id, label)
}

// A building can span hundreds of products. Combine visible rows across room
// boundaries, and discard work scrolled away before the previous batch arrived.
function visibleCards(ctx, cards) {
  const waiting = new Map()
  let busy = false
  async function load() {
    while (waiting.size) {
      const batch = []
      for (const [id, item] of waiting) {
        if (item.isConnected) batch.push(id)
        else waiting.delete(id)
        if (batch.length === 32) break
      }
      if (!batch.length) break
      try {
        const result = await api("cards?ids=" + batch.join(","))
        ctx.deviceClasses(result)
        for (const card of result) {
          cards.set(card.id, card)
          const item = waiting.get(card.id)
          if (item?.isConnected) item.updateCard(card)
        }
      } catch {
        // Keep the address and actions available even without product data.
      } finally {
        for (const id of batch) waiting.delete(id)
      }
    }
    busy = false
  }
  return (rows, low, high) => {
    for (const line of rows.children) {
      if (+line.dataset.index < low || +line.dataset.index >= high) continue
      for (const item of line.children) {
        if (item.deviceId == null || cards.has(item.deviceId)) continue
        waiting.set(item.deviceId, item)
      }
    }
    if (!busy && waiting.size) {
      busy = true
      queueMicrotask(load)
    }
  }
}

function deviceGroups(space, path = [], groups = []) {
  const devices = space.children.filter((n) => n.kind === "device")
  if (path.length || devices.length) groups.push({ space, label: path.join(" › "), devices })
  for (const child of space.children)
    if (child.kind === "space") deviceGroups(child, [...path, child.name || "—"], groups)
  return groups
}

const spaceOptions = { cards: false, controls: false }
for (const key of Object.keys(spaceOptions)) {
  try {
    spaceOptions[key] = localStorage.getItem("concept-space-" + key) === "yes"
  } catch {}
}

function controlRow(ctx, point) {
  const { go } = ctx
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
    el("span", "grow clip", ctx.deviceTexts(point.device_id, point.device_name).text),
    pic("arrow"),
    target,
  )
}

function moreActions(ctx, name, entries) {
  return actionMenu(t("Weitere Aktionen"), entries, {
    subject: () => name,
    current: () => ctx.onRoute() && ctx.tree.revision === ctx.state.revision,
  })
}

async function space(ctx) {
  const { tree, r, go, redraw } = ctx
  if (r.id == null)
    return [
      title(ctx.state.project),
      button(t("Verlauf"), "clock", () => go({ kind: "history" }), "outline"),
      button(t("Gebäude hinzufügen …"), "plus", () => addSpace(ctx), "primary"),
    ]
  const root = spaceIn(tree.spaces, r.id)
  const s = await api("spaces/" + r.id + "?cards=0")
  const groups = root ? deviceGroups(root) : []
  const total = root?.count || 0
  const devices = (n) => count(n, "Gerät", "Geräte")
  const { cards, controls } = spaceOptions
  const set = (key, value) => {
    spaceOptions[key] = value
    try {
      localStorage.setItem("concept-space-" + key, value ? "yes" : "no")
    } catch {}
    redraw()
  }
  const actions = el(
    "div",
    "row spaceActions",
    s.holds_devices &&
      button(t("Gerät hinzufügen …"), "plus", () => go({ kind: "catalog", space: s.id }), "outline"),
    s.child_types.length > 0 &&
      (s.child_types.some((c) => c.value === "DistributionBoard")
        ? button(t("Schaltschrank hinzufügen …"), "plus", () => addSpace(ctx, s, true), "outline")
        : button(t("Bereich hinzufügen …"), "plus", () => addSpace(ctx, root), "outline")),
    total > 0 && row(
      tool(t("Karten"), "box", () => set("cards", true), cards ? "sel" : ""),
      tool(t("Liste"), "list", () => set("cards", false), cards ? "" : "sel"),
    ),
    root && moreActions(ctx, root.name, [[t("Entfernen …"), "trash", () => removeSpace(ctx, root)]]),
  )
  const content = [
    hero(ctx, s, s.type_label + " · " + devices(total), s.path, "space", s),
    ...notes(s),
    actions,
    title(t("Geräte")),
  ]
  if (!groups.length) content.push(hint(t("Noch keine Geräte")))
  if (!total) content.push(button(t("Verlauf"), "clock", () => go({ kind: "history" }), "outline"))
  const cache = new Map()
  const draw = visibleCards(ctx, cache)
  const render = (node) => deviceItem(ctx, node, cache.get(node.id), !cards)
  const heading = ({ label, space }) => {
    const amount = devices(space.count)
    const open = () => go({ kind: "space", id: space.id })
    const b = button(label + " · " + amount, "right", open, "roomHeading", true)
    b.append(el("span", "clip grow", label), el("span", "", amount))
    return b
  }
  if (cards) {
    for (const group of groups) {
      if (group.label) content.push(heading(group))
      if (group.devices.length)
        content.push(
          windowed(group.devices, (w) => w <= 760 ? 132 : 260, render, "cards", (w) => w <= 760 ? 1 : 3, draw),
        )
    }
  } else if (groups.length) {
    const rows = groups.flatMap((group) => group.label ? [group, ...group.devices] : group.devices)
    const line = (x) => x.devices ? heading(x) : render(x)
    content.push(windowed(rows, (w) => w < 650 ? 64 : 44, line, "deviceList", () => 1, draw))
  }
  if (total) {
    const toggle = button(
      t("Steuerung"),
      controls ? "down" : "right",
      () => set("controls", !controls),
    )
    toggle.setAttribute("aria-expanded", String(controls))
    content.push(
      el(
        "div",
        "heading",
        el("h2", "grow", toggle),
        button(t("Verlauf"), "clock", () => go({ kind: "history" }), "outline"),
        button(t("Projekt prüfen"), "audit", () => go({ kind: "check" }), "outline"),
      ),
    )
    if (controls) {
      const points = await api("points?side=control&space=" + s.id)
      content.push(windowed(points, 76, (point) => controlRow(ctx, point)))
    }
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
  for (const { id, label, parents, changed } of pages) {
    const entry = button(label, null, () => id !== r.page && go({ ...r, page: id, scroll: 0 }))
    entry.dataset.page = id
    entry.ariaLabel = entry.title = pagePath(parents, label)
    if (parents.length) {
      entry.classList.add("nested", "level" + Math.min(parents.length, 3))
      entry.prepend(el("small", "", parents.at(-1)))
    }
    if (changed) {
      const differs = count(changed, "Wert weicht vom Standard ab", "Werte weichen vom Standard ab")
      entry.ariaLabel = entry.title += " · " + differs
      entry.append(el("span", "changes", String(changed)))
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
const hasChanges = (page) => !!page.changed || page.children.some(hasChanges)
async function parameters(ctx, d) {
  const { r } = ctx
  const flatten = (pages, parents = [], additional) =>
    pages.flatMap((page) => [
      { id: page.id, label: page.label, changed: page.changed, different: hasChanges(page), parents, additional: page.additional_text || additional },
      ...flatten(page.children, [...parents, page.label], page.additional_text || additional),
    ])
  const pages = flatten(d.pages)
  if (!pages.length) return [hint(t("Keine Einträge"))]
  if (!pages.some(({ id }) => id === r.page)) r.page = pages[0].id
  const different = pages.filter((page) => page.changed)
  const page = await loadedParameters(
    () => api("devices/" + r.id + "/parameters?page=" + encodeURIComponent(r.page)),
    ctx.current,
  )
  if (!ctx.current()) return null
  ctx.parameterRevision = page.revision
  if (ctx.sameView?.(page)) return null
  const shown = pages.find(({ id }) => id === r.page)
  const head = parameterHead(ctx, page, pagePath(shown.parents, shown.label), shown.additional)
  const total = different.reduce((sum, { changed }) => sum + changed, 0)
  const only = button(t("Nur geänderte") + " · " + total, r.onlyChanged ? "check" : null,
    total || r.onlyChanged ? () => {
      const next = { ...r, onlyChanged: !r.onlyChanged, scroll: 0 }
      // Start where there is something to see.
      if (next.onlyChanged && !shown.changed) next.page = different[0].id
      ctx.go(next)
    } : null, "outline")
  only.ariaPressed = String(!!r.onlyChanged)
  head.at(-1).querySelector("button").after(only)
  if (r.onlyChanged) page.parameters = changedParameters(page.parameters)
  const listed = r.onlyChanged ? pages.filter((x) => x.id === r.page || x.different) : pages
  return [
    pages.length > 1 ? pageList(ctx, listed) : "",
    el(
      "div",
      "form",
      ...restoreHelp(ctx, [
        ...head,
        ...(page.parameters.length ? parameterRows(ctx, page) : [hint(t("Hier weicht nichts vom Standard ab."))]),
      ]),
    ),
  ]
}
// Changed values under their headline, and a table as a whole where one of its cells differs.
function changedParameters(parameters) {
  const tables = new Set(parameters.filter((x) => x.changed && x.cell).map((x) => x.cell.table))
  const rows = []
  let headline
  for (const x of parameters) {
    if (x.kind === "heading" && !x.cell) headline = x
    else if (x.cell ? tables.has(x.cell.table) : x.changed) {
      if (headline) rows.push(headline)
      headline = null
      rows.push(x)
    }
  }
  return rows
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
  if (card.loaded && r.kind === "parameters" && d.pages.length) {
    const rows = await parameters(ctx, d)
    return rows && [head, ...rows]
  }
  const action = (kind) => () => go({ kind, id: r.id, firstFree: kind === "links" })
  if (ctx.sameView?.([d, p.pin, ctx.state.language])) return null
  const actions = [[t("Entfernen …"), "trash", () => removeDevice(ctx, d)]]
  if (card.loaded) actions.unshift([t("Kopieren …"), "copy", () => copyDevice(ctx, d)])
  const heading = title(
    t("Gerät"),
    card.loaded && !p.noPages && button(t("Parameter"), "sl", action("parameters"), "outline"),
    card.loaded && !p.noLinks && button(t("Verbinden"), "wire", action("links"), "primary"),
    moreActions(ctx, card.name, actions),
  )
  heading.classList.add("deviceActions")
  const product = hint([card.manufacturer, card.product, card.order_number].filter(Boolean).join(" · "))
  const contents = [head, heading, product]
  if (d.same_count > 1) {
    const same = item(
      d.same_count + " " + t("gleiche Geräte"),
      t("Einstellungen vergleichen und gemeinsam ändern"),
      "layers",
      action("same"),
    )
    same.classList.add("compareDevices")
    contents.push(same)
  }
  if (!card.loaded)
    return [
      ...contents,
      title(t("Nicht geladen", true)),
      hint(card.problem),
      ...notes(d),
      button(t("Erneut laden"), "undo", ctx.redraw, "outline"),
    ]
  contents.push(...notes(d))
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
    "Funktionen",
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
  let view
  try {
    view = await api(paths.group_address + r.id)
  } catch (error) {
    if (error.code !== "not_found") throw error
    delete r.id
    r.revealRange = true
    r.scroll = 0
    return addressTree(ctx)
  }
  r.range = view.range_ids?.at(-1)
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
    case "same":
      return sameDevices(ctx)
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
      if (target) content[0].querySelector(".heading").after(hint(t("Standort") + " · " + target[1]))
      return content
    }
    case "history":
      return historyPage(ctx)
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

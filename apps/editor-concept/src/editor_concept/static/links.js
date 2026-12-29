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
  dialog,
  pop,
  api,
  windowed,
  image,
  pic,
  notify,
} from "./ui.js"
import { keyIcon } from "./art.js"
import { t } from "./words.js"

import {
  addresses as pointAddresses,
  centralLast,
  main,
  picker,
  pointDetails,
  scope,
  score,
  usable,
} from "./objects.js"
export function details(ctx, point, choose) {
  pointDetails(ctx, point, (id, ga) => removal(ctx, id, ga), choose)
}
function notes(list) {
  return list.map((x) =>
    x.severity === "warning"
      ? el("p", "notice warning", pic("warning"), el("strong", "", t("warning") + " · "), x.text)
      : el("p", x.severity === "error" ? "error" : "notice", t(x.severity) + " · " + x.text),
  )
}
function summary(ctx, result, again, chosen = new Set()) {
  const body = []
  for (const change of result.rows) {
    body.push(el("h3", "", change.address + " · " + (change.name || t("Ohne Namen"))))
    for (const participant of [...change.added, ...change.removed, ...change.others]) {
      const central = ctx.central?.get(participant.object_id)
      if (central) body.push(el("p", "notice", pic("info"), " " + central + " · " + t(scope)))
    }
    if (change.dpt) body.push(hint("DPT " + change.dpt))
    const selected = change.others.filter((x) => chosen.has(x.object_id))
    const affected = change.others.filter((x) => !chosen.has(x.object_id))
    for (const [people, label] of [
      [change.added, "Hinzufügen"],
      [change.removed, "Trennen"],
      [selected, "Ausgewählt, bereits verbunden"],
      [affected, "Auch betroffen"],
    ]) {
      if (!people.length) continue
      const extra = people === affected
      const group = el(
        "section",
        extra ? "affected" : "participants",
        el("h4", "row", extra && pic("info"), t(label)),
      )
      for (const x of people)
        group.append(
          row(
            pic(x.sends ? "box" : "chip"),
            el(
              "span",
              "grow",
              el("b", "", x.device),
              " · " + x.label,
              el("small", "", [x.space, t(x.sends ? "Sendet" : "Empfängt")].filter(Boolean).join(" · ")),
            ),
          ),
        )
      body.push(group)
    }
    body.push(...notes(change.notes), el("div", "divider"))
  }
  if (result.unpaired.length)
    body.push(hint(t("Ohne Paar") + " · " + result.unpaired.map((id) => ctx.names?.get(id) || id).join(", ")))
  const apply = () =>
    ctx.edit("links/apply", { token: result.token }, () => {
      Object.assign(ctx.r, { sources: [], targets: [], addresses: null })
    })
  const change = again && button(t("Ändern"), "edit", again)
  const blocked = !result.token && result.notes.some((note) => note.severity === "error")
  const actions = el(
    "div",
    "actions",
    button(t("Abbrechen"), null, close, "outline"),
    !blocked && change,
    button(t("Übernehmen"), "check", result.token ? apply : null, "primary"),
  )
  if (blocked) body.unshift(...notes(result.notes), change)
  else body.push(...notes(result.notes))
  pop(t("Vorschau"), ...body, actions)
  dialog.revisionBound = true
}
async function requestPreview(path, body) {
  const label = t("Vorschau wird erstellt …")
  const timer = setTimeout(() => notify(label, true), 300)
  try {
    return await api(path, body)
  } finally {
    clearTimeout(timer)
    if (document.querySelector(".message")?.textContent === label) notify("")
  }
}
export async function removal(ctx, object_id, group_address_id) {
  const result = await requestPreview("links/preview-removal", {
    revision: ctx.state.revision,
    links: [{ object_id, group_address_id }],
  })
  summary(ctx, result)
}
async function preview(ctx) {
  const { r, state } = ctx
  if (!r.sources.length || !r.targets.length) return notify(t("Wähle Quelle und Ziel."))
  const mode = r.mode === "pairs" ? "pairs" : "shared"
  const size = mode === "pairs" ? Math.min(r.sources.length, r.targets.length) : 1
  r.addresses = Array.from({ length: size }, (_, i) =>
    r.addresses?.[i]?.kind ? r.addresses[i] : { kind: "suggest" },
  )
  const request = {
    revision: state.revision,
    mode,
    sources: r.sources,
    targets: r.targets,
    addresses: r.addresses,
  }
  let result
  try {
    result = await requestPreview("links/preview", request)
  } catch (error) {
    if (error.reason === "expired")
      pop(t("Vorschau"), el("p", "error", t("Anmeldung abgelaufen. Änderung nicht gespeichert.")))
    if (!error.code) throw error
    if (error.code === "stale" || error.code === "no_project") {
      pop(t("Vorschau"), el("p", "error", error.text))
      throw error
    }
    return addresses(ctx, [{ severity: "error", text: error.text }])
  }
  if (!result.token && !result.rows.length && result.notes.some((n) => n.severity === "error"))
    return addresses(ctx, result.notes)
  // Conflict IDs aren't a separate contract field. The model enumerates the
  // printed addresses after the separator. Match only existing preview rows.
  const mentioned = new Set(
    result.notes
      .filter((n) => n.severity === "error")
      .flatMap((n) =>
        n.text
          .split(" · ")
          .slice(1)
          .flatMap((part) => part.split(", ")),
      ),
  )
  const conflicts = new Set(
    result.rows
      .filter((row) => row.group_address_id != null && mentioned.has(row.address))
      .map((row) => row.group_address_id),
  )
  summary(ctx, result, () => addresses(ctx, [], conflicts), new Set([...request.sources, ...request.targets]))
}
async function addresses(ctx, issues = [], conflicts = new Set()) {
  const { r, names } = ctx
  const list = await api("group-addresses")
  const body = notes(issues)
  const choices = structuredClone(r.addresses)
  const optionsById = list
    .sort((a, b) => Number(conflicts.has(b.id)) - Number(conflicts.has(a.id)))
    .map((g) => [
      g.id,
      [g.address, g.name, conflicts.has(g.id) && "· " + t("Konflikt")].filter(Boolean).join(" "),
    ])
  const review = button(
    t("Vorschau"),
    "right",
    () => {
      r.addresses = choices
      return preview(ctx)
    },
    "primary",
  )
  const missingAddress = (a) => a.kind === "new" && !a.address?.trim()
  const validate = () => {
    review.disabled = choices.some(
      (a) => !a.kind || (a.kind === "existing" && !a.group_address_id) || missingAddress(a),
    )
  }
  choices.forEach((a, i) => {
    const ids = r.mode === "pairs" ? [r.sources[i], r.targets[i]] : [...r.sources, ...r.targets]
    body.push(hint(ids.map((id) => names.get(id) || id).join(" · ")))
    const fields = el("div", "")
    function change(kind) {
      if (a.kind !== kind) a = choices[i] = { kind }
      validate()
      fields.replaceChildren()
      if (kind === "existing") {
        a.group_address_id ??= ""
        fields.append(
          field(
            t("Gruppenadresse"),
            select(
              t("Gruppenadresse"),
              [["", t("Adresse auswählen")], ...optionsById],
              a.group_address_id,
              (id) => {
                a.group_address_id = +id
                validate()
              },
            ),
          ),
        )
      }
      if (kind === "new") {
        for (const key of ["address", "name"]) {
          const label = t(key === "address" ? "Gruppenadresse" : "Name")
          const control = input("text", label, a[key])
          const entry = field(label, control)
          fields.append(entry)
          if (key === "address") {
            const prompt = hint(t("Bitte gib eine Gruppenadresse ein."))
            prompt.hidden = !missingAddress(a)
            control.required = true
            entry.append(prompt)
            control.oninput = () => {
              a.address = control.value
              prompt.hidden = !missingAddress(a)
              validate()
            }
          } else control.oninput = () => (a.name = control.value)
        }
      }
    }
    const options = [
      ["suggest", t("Assistiert")],
      ["new", t("Neu")],
    ]
    if (conflicts.size >= 2 && a.kind === "suggest") a = choices[i] = { kind: "existing" }
    if (issues.length && a.kind === "suggest") {
      options.unshift(["", t("Bitte auswählen")])
      change("")
    }
    if (list.length) options.push(["existing", t("Vorhanden")])
    body.push(field(t("Adressvergabe"), select(t("Adressvergabe"), options, a.kind, change)), fields)
    change(a.kind)
  })
  pop(t("Gruppenadressen"), ...body, review)
  dialog.revisionBound = true
}
const groups = (point, source) => new Set(pointAddresses(point, source).map((l) => l.group_address_id))
function draw(rows, low, high) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg")
  svg.classList.add("wires")
  svg.setAttribute("aria-hidden", "true")
  const container = rows.parentElement
  container.querySelector(".wires")?.remove()
  rows.append(svg)
  const visible = [...rows.querySelectorAll(".line")].map((line) =>
    +line.dataset.index >= low && +line.dataset.index < high ? line : null,
  )
  // The middle column is the only geometry needed, regardless of project size.
  svg.setAttribute("viewBox", "0 0 100 " + visible.length * 100)
  svg.setAttribute("preserveAspectRatio", "none")
  visible.forEach((line, i) => {
    const source = line?.querySelector("[data-source]")
    if (!source) return
    visible.forEach((other, j) => {
      const target = other?.querySelector("[data-target]")
      if (!target || source.point === target.point || ![...source.groups].some((g) => target.groups.has(g)))
        return
      const path = document.createElementNS(svg.namespaceURI, "path")
      const y = 100 * i + 50,
        z = 100 * j + 50
      path.setAttribute("d", "M0 " + y + " C55 " + y + " 45 " + z + " 100 " + z)
      svg.append(path)
    })
  })
}
export async function board(ctx, hero) {
  const { r, go, redraw } = ctx
  const [all, device] = await Promise.all([ctx.points(), r.id == null ? null : api("devices/" + r.id)])
  if (
    ctx.refresh &&
    (!all.length ||
      (device && !device.card.loaded) ||
      [r.left, r.right].some((id) => id && !all.some((p) => p.device_id === id)))
  )
    return null
  if (device && !device.card.loaded)
    return [
      title(t("Nicht geladen", true)),
      hint(device.card.problem),
      button(t("Erneut laden"), "undo", redraw),
    ]
  const head = device ? hero(ctx, device.card, device.card.product, device.path, "device", device) : title(ctx.state.project)
  if (!all.length) return [head, hint(t("Keine Einträge"))]
  const byId = new Map()
  ctx.names = new Map()
  ctx.central = new Map()
  for (const point of all)
    for (const o of point.objects) {
      byId.set(o.id, point)
      if (point.kind === "central") ctx.central.set(o.id, point.device_name + " · " + point.label)
      ctx.names.set(o.id, point.device_name + " · " + point.label + " · " + o.name)
    }
  const source = all.filter((p) => usable(p, true).length).sort(centralLast)
  const target = all.filter((p) => usable(p, false).length).sort(centralLast)
  if (!r.sources) {
    r.sources = []
    r.targets = []
    r.mode = "single"
    r.left = device?.card.side === "control" ? r.id : 0
    r.right = device?.card.side === "load" ? r.id : 0
    if (r.chosen) {
      r.left = r.chosen.source ? r.id : 0
      r.right = r.chosen.source ? 0 : r.id
      r[r.chosen.source ? "sources" : "targets"] = [r.chosen.id]
    }
    const point = source.find((p) => p.id === r.point)
    if (point && main(point, true) != null) r.sources.push(main(point, true))
  }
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
  const area = el("div", "")
  async function highlight() {
    if (!r.sources.length) return
    const ids = [...r.sources]
    if (r.mode === "pairs" && r.sources.length > r.targets.length)
      ids.splice(0, ids.length, r.sources[r.targets.length])
    const data = await fits(ids)
    if (!area.isConnected && !r.sources.length) return
    candidates = data
    area.querySelectorAll("[data-target]").forEach((b) => b.update())
  }
  async function choose(point, key, force = false, drop = null) {
    review.disabled = true
    const source = key === "sources"
    const opposite = source && r.mode === "single" && r.sources.length ? [] : source ? r.targets : r.sources
    const matches = new Map()
    if (!source && opposite.length) {
      const ids = r.mode === "pairs" ? opposite.slice(r.targets.length, r.targets.length + 1) : opposite
      if (ids.length) for (const [id, c] of await fits(ids)) matches.set(id, c)
    } else if (source && opposite.length && !drop) {
      const ids = r.mode === "pairs" ? opposite.slice(r.sources.length, r.sources.length + 1) : opposite
      // The endpoint is indexed by sources. Only query objects of the selected point.
      if (ids.length)
        for (const o of usable(point, true)) {
          const map = await fits([o.id])
          matches.set(o.id, ids.map((id) => map.get(id)).sort((a, b) => score(b) - score(a))[0])
        }
    }
    const accept = (id) => {
      const current = r[key]
      if (source && current.length && r.mode === "single") r.targets = []
      if (r.mode === "single") r[key] = [id]
      else r[key] = current.includes(id) ? current.filter((x) => x !== id) : [...current, id]
      r.addresses = null
      if (drop) return choose(drop, "targets")
      if (r.targets.length && r.sources.length && r.mode === "single")
        return redraw().then(() => preview(ctx))
      redraw()
    }
    review.disabled = !(r.sources.length && r.targets.length)
    const id = main(point, source)
    if (force || id == null || (matches.size && matches.get(id)?.fit !== "fits"))
      picker(point, source, accept, matches)
    else accept(id)
  }
  let dragPoint
  // Reserve space for stacked cards without measuring individual points.
  const rowHeight = (width) => (width < 850 ? 132 : 100)
  function port(point, isSource, index) {
    if (!point) return el("span", "")
    const key = isSource ? "sources" : "targets"
    const selected = r[key].findIndex((id) => byId.get(id) === point)
    const label = [point.label, point.device_name, point.device_address].join(" · ")
    const b = button(
      label,
      null,
      () => choose(point, key),
      "port " + (isSource ? "" : "target ") + (selected >= 0 ? " ison" : ""),
      true,
    )
    b.point = point
    b.groups = groups(point, isSource)
    b.ariaPressed = String(selected >= 0)
    const tile =
      selected >= 0
        ? r.mode === "pairs"
          ? String(selected + 1)
          : pic("check")
        : point.side === "control"
          ? image(keyIcon(index % 4))
          : pic("chip")
    b.append(
      el("span", "tile" + (isSource ? "" : " lamp"), tile),
      el(
        "span",
        "grow",
        point.kind === "central" && el("strong", "scope", t(scope)),
        el("b", "clamp", point.label),
        el("small", "clip", point.device_name + " · " + (point.device_address || point.space)),
      ),
      ...(!r.table ? [el("span", "socket" + (b.groups.size ? " used" : ""))] : []),
    )
    if (isSource) {
      b.dataset.source = ""
      b.draggable = true
      b.ondragstart = (e) => {
        dragPoint = point
        e.dataTransfer.setData("text/plain", point.label)
        const id = main(point, true)
        if (id != null)
          fits([id]).then((data) => {
            if (dragPoint === point) {
              candidates = data
              area.querySelectorAll("[data-target]").forEach((b) => b.update())
            }
          })
      }
      b.ondragend = () => {
        dragPoint = null
      }
    } else {
      b.dataset.target = ""
      b.update = () => {
        const c = usable(point, false)
          .map((o) => candidates.get(o.id))
          .sort((a, b) => score(a) - score(b))[0]
        b.classList.toggle("fits", c?.fit === "fits")
        if (c?.reason) b.title = label + " · " + c.reason
      }
      b.update()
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
        if (!dragPoint) return
        if (r.sources.some((id) => byId.get(id) === dragPoint)) choose(point, "targets")
        else choose(dragPoint, "sources", false, point)
      }
    }
    return b
  }
  function side(point, src, i) {
    return point
      ? el(
          "div",
          "end",
          port(point, src, i),
          tool(t("Details") + " · " + point.label, "info", () =>
            details(ctx, point, (source) => choose(point, source ? "sources" : "targets", true)),
          ),
        )
      : el("span", "")
  }
  function line(_, i) {
    const a = left[i],
      b = right[i]
    const links = a ? pointAddresses(a, true) : []
    const link = links[0]
    const middle = link
      ? button(
          link.address + (links.length > 1 ? " +" : ""),
          null,
          () => go({ kind: "groups", id: link.group_address_id }),
          "ga",
        )
      : a
        ? tool(t("Verbinden"), "plus", () => choose(a, "sources"), "ga empty")
        : el("span", "")
    return el("div", "diagram", side(a, true, i), middle, side(b, false, i))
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
    function entry(point, i) {
      const ids = groups(point, true)
      const links = pointAddresses(point, true)
      const names = [...ids]
        .flatMap((id) => destinations.get(id) || [])
        .filter((p) => p !== point)
        .map((p) => p.device_name + " · " + p.label)
      const address = links.length
        ? button(
            links[0].address + (links.length > 1 ? " +" : ""),
            null,
            () => go({ kind: "groups", id: links[0].group_address_id }),
            "ga",
          )
        : "—"
      return columns(false, side(point, true, i), address, el("span", "clamp", names.join(", ") || "—"))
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
            if (r.targets.some((id) => byId.get(id) === point)) b.classList.add("sel")
            return row(
              b,
              tool(t("Anderes Objekt wählen") + " · " + point.label, "sl", () =>
                choose(point, "targets", true),
              ),
            )
          }),
        ),
      )
    area.append(button(t("Ziel auswählen"), "plus", r.sources.length ? pick : null, "outline"), table)
  }
  if (r.table) table()
  else {
    const range = Array.from({ length: Math.max(left.length, right.length) })
    area.append(windowed(range, rowHeight, line, "diagramRows", () => 1, draw))
  }
  const mode = (key, label) =>
    button(
      t(label),
      null,
      () => {
        Object.assign(r, { mode: key, sources: [], targets: [], addresses: null })
        redraw()
      },
      key === r.mode ? "sel" : "",
    )
  const change = (table) => {
    r.table = table
    redraw()
  }
  const tools = el(
    "div",
    "boardTools row",
    mode("single", "Einzeln"),
    mode("shared", "Gemeinsam"),
    mode("pairs", "Paarweise"),
    el("div", "grow"),
    tool(t("Diagramm"), "wire", () => change(false), !r.table ? "sel" : ""),
    tool(t("Tabelle"), "table", () => change(true), r.table ? "sel" : ""),
  )
  const controls = el(
    "div",
    "banks",
    bank(source, "left", "Quellen"),
    pic("arrow"),
    bank(target, "right", "Ziele"),
  )
  const review = button(
    t("Vorschau"),
    "check",
    r.sources.length && r.targets.length ? () => preview(ctx) : null,
    "primary",
  )
  highlight()
  return [
    head,
    title(t("Verbindungen"), review),
    prompt,
    hint(t(r.table ? "Wähle Quelle und Ziel." : "Wähle Quelle und Ziel oder ziehe sie zueinander.")),
    controls,
    tools,
    r.mode !== "single" && hint(t("Auswahl") + " · " + r.sources.length + " → " + r.targets.length),
    area,
  ]
}

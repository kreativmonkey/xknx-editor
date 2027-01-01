import { api, el, button, title, hint, input, windowed, dispose, mount, pop, dialog } from "./ui.js"
import { parameter, loadedParameters } from "./parameters.js"
import { t, count } from "./words.js"

function tick(label, checked, change, type = "checkbox") {
  const box = input(type, label)
  box.checked = checked
  box.onchange = () => change(box.checked)
  return el("label", "sameTick", box, label)
}
const identity = (d) => [d.address, d.name].filter(Boolean).join(" · ")
const name = (d) => [d.room, identity(d)].filter(Boolean).join(" · ")
const applies = (n) => t("Gilt für") + " " + count(n, "Gerät", "Geräte")

function preview(ctx, data, source, targets) {
  const { devices, rows, revision } = data
  const destination = devices.filter((d) => targets.includes(d.id) && d !== source)
  const index = devices.indexOf(source)
  const candidates = rows.filter((x) => x.editable[index] &&
    destination.some((d) => x.values[devices.indexOf(d)] !== x.values[index]))
  const ids = new Set(destination.map((d) => d.id))
  const refs = new Set(candidates.filter((x) => x.field.kind !== "text").map((x) => x.field.ref_id))
  const output = el("div", "sameChanges")
  const submit = button(t("Einstellungen übernehmen"), "check", null, "primary")
  const controller = new AbortController()
  let serial = 0, running = false, timer
  const open = () => dialog.open && output.isConnected && !controller.signal.aborted
  function schedule(delay) {
    ++serial
    clearTimeout(timer)
    submit.disabled = true
    submit.onclick = null
    if (!ids.size || !refs.size) return output.replaceChildren(hint(t("Keine Änderungen")))
    output.replaceChildren(hint(t("Wird geladen …")))
    timer = setTimeout(() => {
      timer = null
      update()
    }, delay)
  }
  async function update() {
    if (running || !open() || !ids.size || !refs.size) return
    const current = serial
    running = true
    try {
      const result = await api("devices/" + source.id + "/preview",
        { revision, targets: [...ids], refs: [...refs] }, "POST", controller.signal)
      if (current !== serial || !open()) return
      output.replaceChildren()
      for (const item of result.devices) {
        output.append(el("h3", "", name(devices.find((d) => d.id === item.id))))
        for (const [label, old, value] of item.changes)
          output.append(el("div", "sameDelta", el("span", "", label), el("b", "", (old || "—") + " → " + (value || "—"))))
        for (const link of item.lost)
          output.append(el("p", "sameLoss", t("Verbindungen entfallen") + " · " + link))
        for (const ref of item.refused)
          output.append(el("p", "sameLoss", t("Nicht übertragbar") + " · " + candidates.find((x) => x.field.ref_id === ref)?.field.label))
      }
      if (!result.devices.length) output.append(hint(t("Keine Änderungen")))
      submit.disabled = !result.token
      submit.onclick = () => ctx.edit("same/apply", { token: result.token })
    } catch (error) {
      if (current === serial && open()) output.replaceChildren(hint(error.text || t("Fehler")))
    } finally {
      running = false
      // If the last tick settled while we were waiting, run just that selection.
      if (current !== serial && !timer) update()
    }
  }
  const toggle = (set, key) => (on) => {
    if (on) set.add(key)
    else set.delete(key)
    schedule(200)
  }
  pop(t("Einstellungen übernehmen"),
    hint(t("Nur sichtbare, bearbeitbare Parameter werden übertragen.")),
    hint(t("Vorlage") + " · " + name(source)),
    hint(t("Gruppenadressen werden nicht kopiert. Abweichende Texte bleiben zunächst abgewählt.")),
    el("h3", "", t("Zielgeräte")),
    ...destination.map((d) => tick(name(d), true, toggle(ids, d.id))),
    el("h3", "", t("Parameter")),
    ...candidates.map(({ page, field: x, shown }) =>
      tick([page, x.label, shown[index] || "—"].join(" · "), refs.has(x.ref_id), toggle(refs, x.ref_id))),
    output, submit)
  dialog.revisionBound = true
  dialog.addEventListener("close", () => {
    clearTimeout(timer)
    controller.abort()
  }, { once: true })
  schedule(0)
}

export async function sameDevices(ctx) {
  const { r } = ctx
  const data = await loadedParameters(() => api("devices/" + r.id + "/same"), ctx.current)
  if (!ctx.current()) return null
  const { devices, rows, revision } = data
  for (const d of devices) {
    const { text, note, line } = ctx.deviceTexts(d.id, d.name)
    Object.assign(d, { title: d.name, name: text, note, line })
  }
  r.template ??= r.id
  r.targets ??= devices.filter((d) => !d.problem).map((d) => d.id)
  const source = devices.find((d) => d.id === r.template && !d.problem) || devices.find((d) => !d.problem)
  const selected = devices.filter((d) => !d.problem && r.targets.includes(d.id))
  const targets = selected.map((d) => d.id)
  const indices = selected.map((d) => devices.indexOf(d))
  const differs = (x) => indices.some((i) => x.values[i] !== x.values[indices[0]])
  const allowed = (x) => targets.length && indices.every((i) => x.editable[i])
  const copy = button(t("Einstellungen übernehmen …"), "copy", () => preview(ctx, data, source, targets), "primary")
  copy.disabled = !source || !!source.problem || !selected.some((d) => d !== source)
  const list = el("div", "sameList scroll")
  const editor = el("div", "sameEditor form")
  const controls = el("div", "sameDevices")
  // Reconciliation can keep the previous editor around a focused control.
  const currentEditor = () => controls.closest(".inner")?.querySelector(".sameEditor") || editor
  function hasDraft() {
    const form = currentEditor()
    if (!form.querySelector(".draft:not([hidden])")) return false
    const message = form.querySelector(".sameDraft")
    message.hidden = false
    message.scrollIntoView({ block: "nearest" })
    return true
  }
  for (const d of devices) {
    const box = tick([d.address, d.title].filter(Boolean).join(" · "), targets.includes(d.id), (on) => {
      if (hasDraft()) return box.firstChild.checked = !on
      r.targets = on ? [...targets, d.id] : targets.filter((id) => id !== d.id)
      ctx.redraw()
    })
    const radio = tick(t("Vorlage"), d === source, () => {
      r.template = d.id
      ctx.redraw()
    }, "radio")
    box.firstChild.disabled = radio.firstChild.disabled = !!d.problem
    controls.append(el("div", "sameDevice", el("div", "grow", box, d.note && el("small", "deviceNote", d.note), el("small", "", d.problem || d.room || "—")), radio))
  }

  // Keep the active control outside the virtual rows so scrolling never detaches a draft.
  const active = rows.find((x) => x.field.ref_id === r.field)
  if (active && allowed(active)) {
    const i = indices[0]
    const x = { ...active.field, value: active.values[i], shown: active.shown[i], editable: true, help: "", cell: null }
    const group = {
      ...ctx,
      parameterRevision: revision,
      groupBase: JSON.stringify(indices.map((j) => [devices[j].id, active.values[j]])),
      groupValues: indices.map((j) => name(devices[j]) + " · " + (active.shown[j] || "—")).join("  •  "),
      enqueue(entry) {
        ctx.enqueue({ ...entry, path: "devices/" + r.id + "/same", targets })
      },
    }
    const message = el("p", "sameDraft", t("Erst den Entwurf übernehmen oder verwerfen"))
    message.setAttribute("role", "status")
    message.hidden = true
    editor.append(message, hint(active.page + " · " + applies(targets.length)), parameter(group, x))
    if (indices.some((j) => active.values[j] !== x.value)) {
      editor.append(button(t("Wert übernehmen") + " · " + (x.shown || "—"), "check", () => {
        if (!hasDraft()) currentEditor().querySelector("[data-ref-id]").applyCurrent()
      }, "outline"))
    }
  }

  const search = input("search", t("Parameter suchen"), r.query || "")
  const only = tick(t("Nur Unterschiede"), !r.all, (on) => {
    r.all = !on
    draw()
  })
  search.oninput = () => {
    r.query = search.value
    draw()
  }
  function draw() {
    const words = search.value.toLowerCase().split(/\s+/)
    const groups = new Map()
    for (const x of rows) {
      if (!r.all && !differs(x)) continue
      const text = [x.page, x.field.label, ...x.shown].join(" ").toLowerCase()
      if (!words.every((word) => text.includes(word))) continue
      if (!groups.has(x.page)) groups.set(x.page, [])
      groups.get(x.page).push(x)
    }
    dispose(list)
    list.replaceChildren()
    if (!groups.size) {
      list.append(hint(t(!r.all && !rows.some(differs) ? "Alle Einstellungen sind gleich." : "Keine Einträge")))
      return
    }
    const headings = el("div", "sameGrid sameHead", el("b", "", t("Parameter")), devices.map((d) => {
      const head = el("b", "", d.room || "—", el("small", "", [d.address, d.line].filter(Boolean).join(" · ")))
      head.title = name(d)
      return head
    }))
    const desktop = [...groups].flatMap(([page, fields]) => [{ page }, ...fields.map((x) => ({ x }))])
    const phone = [...groups].flatMap(([page, fields]) => fields.map((x) => ({ x, page })))
    const items = (width) => width < 600 ? phone : desktop
    const height = (width) => width < 600 ? 96 + devices.length * 38 : 56
    list.append(headings, windowed(items, height, ({ x, page }) => {
      if (!x) return el("strong", "samePage", el("span", "", page))
      const edit = button(x.field.label, null, allowed(x) ? () => {
        if (hasDraft()) return
        r.field = x.field.ref_id
        const work = list.closest(".work")
        ctx.redraw().then(() => work.querySelector(".sameEditor [data-ref-id]")?.focus())
      } : null, "sameLabel")
      const scope = allowed(x) ? applies(targets.length) : t("Nicht für alle ausgewählten Geräte verfügbar")
      edit.append(el("small", "", scope))
      edit.title = x.field.label + " · " + scope
      const cells = devices.map((d, i) => {
        const value = x.shown[i] == null ? "—" : [x.shown[i] || t("leer"), x.field.unit].filter(Boolean).join(" ")
        const unequal = source && x.values[i] !== x.values[devices.indexOf(source)]
        const cell = el("span", unequal ? "sameDifferent" : "", el("small", "", name(d)), value)
        cell.title = value
        return cell
      })
      return el("div", "sameLine", page && el("strong", "", page), el("div", "sameGrid", edit, cells))
    }, "sameRows"))
    if (list.isConnected) mount(list)
  }
  draw()
  return [title(t("Gleiche Geräte"), copy), controls, data.other_versions?.length > 0 && hint(t("Andere Version") + " · " + data.other_versions.join(", ")), editor, el("div", "sameTools", search, only), list]
}

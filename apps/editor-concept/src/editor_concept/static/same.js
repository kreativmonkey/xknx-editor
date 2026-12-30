import { api, el, button, title, hint, input, windowed, dispose, mount, pop, dialog } from "./ui.js"
import { parameter, loadedParameters } from "./parameters.js"
import { t, count } from "./words.js"

function tick(label, checked, change, type = "checkbox") {
  const box = input(type, label)
  box.checked = checked
  box.onchange = () => change(box.checked)
  return el("label", "sameTick", box, label)
}
const name = (d) => [d.address, d.name].filter(Boolean).join(" · ")
const differs = (x) => new Set(x.values).size > 1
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
  let serial = 0
  async function update() {
    const current = ++serial
    submit.disabled = true
    if (!ids.size || !refs.size) return output.replaceChildren(hint(t("Keine Änderungen")))
    output.replaceChildren(hint(t("Wird geladen …")))
    try {
      const result = await api("devices/" + source.id + "/preview", { revision, targets: [...ids], refs: [...refs] })
      if (current !== serial || !output.isConnected) return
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
      if (current === serial) output.replaceChildren(hint(error.text || t("Fehler")))
    }
  }
  const toggle = (set, key) => (on) => {
    if (on) set.add(key)
    else set.delete(key)
    update()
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
  update()
}

export async function sameDevices(ctx) {
  const { r } = ctx
  const data = await loadedParameters(() => api("devices/" + r.id + "/same"), ctx.current)
  if (!ctx.current()) return null
  const { devices, rows, revision } = data
  r.template ??= r.id
  r.targets ??= devices.filter((d) => !d.problem).map((d) => d.id)
  const source = devices.find((d) => d.id === r.template && !d.problem) || devices.find((d) => !d.problem)
  const selected = devices.filter((d) => !d.problem && r.targets.includes(d.id))
  const targets = selected.map((d) => d.id)
  const indices = selected.map((d) => devices.indexOf(d))
  const allowed = (x) => targets.length && indices.every((i) => x.editable[i])
  const copy = button(t("Einstellungen übernehmen …"), "copy", () => preview(ctx, data, source, targets), "primary")
  copy.disabled = !source || !!source.problem || !selected.some((d) => d !== source)
  const list = el("div", "sameList")
  const editor = el("div", "sameEditor form")
  const controls = el("div", "sameDevices")
  // Reconciliation can keep the previous editor around a focused control.
  const currentEditor = () => controls.closest(".inner")?.querySelector(".sameEditor") || editor
  const hasDraft = () => !!currentEditor().querySelector(".draft:not([hidden])")
  for (const d of devices) {
    const box = tick(name(d), targets.includes(d.id), (on) => {
      if (hasDraft()) return box.firstChild.checked = !on
      r.targets = on ? [...targets, d.id] : targets.filter((id) => id !== d.id)
      ctx.redraw()
    })
    const radio = tick(t("Vorlage"), d === source, () => {
      r.template = d.id
      ctx.redraw()
    }, "radio")
    box.firstChild.disabled = radio.firstChild.disabled = !!d.problem
    controls.append(el("div", "sameDevice", el("div", "grow", box, el("small", "", d.problem || d.room || "—")), radio))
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
    editor.append(hint(active.page + " · " + applies(targets.length)), parameter(group, x))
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
    const headings = el("div", "sameGrid sameHead", el("b", "", t("Parameter")), devices.map((d) => el("b", "", name(d))))
    const items = [...groups].flatMap(([page, fields]) => fields.map((x, i) => ({ x, page: i ? "" : page })))
    const height = (width) => width < 600 ? 96 + devices.length * 34 : 96
    list.append(headings, windowed(items, height, ({ x, page }) => {
      const edit = button(x.field.label, null, allowed(x) ? () => {
        if (hasDraft()) return currentEditor().scrollIntoView({ block: "nearest" })
        r.field = x.field.ref_id
        const work = list.closest(".work")
        ctx.redraw().then(() => work.querySelector(".sameEditor [data-ref-id]")?.focus())
      } : null, "sameLabel")
      edit.append(el("small", "", allowed(x) ? applies(targets.length) : t("Nicht für alle ausgewählten Geräte verfügbar")))
      const cells = devices.map((d, i) => {
        const value = x.shown[i] == null ? "—" : [x.shown[i] || t("leer"), x.field.unit].filter(Boolean).join(" ")
        const unequal = source && x.values[i] !== x.values[devices.indexOf(source)]
        const cell = el("span", unequal ? "sameDifferent" : "", el("small", "", name(d)), value)
        cell.title = value
        return cell
      })
      return el("div", "sameLine", el("strong", "", page), el("div", "sameGrid", edit, cells))
    }, "sameRows"))
    if (list.isConnected) mount(list)
  }
  draw()
  return [title(t("Gleiche Geräte"), copy), controls, data.other_versions?.length > 0 && hint(t("Andere Version") + " · " + data.other_versions.join(", ")), editor, el("div", "sameTools", search, only), list]
}

import {
  actionMenu,
  closeMenu,
  menuOpen,
  refreshMenu,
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
  dialog,
  close,
  pop,
  typed,
  keepsTyped,
  notify,
  api,
  TransportError,
  windowed,
  mount,
  dispose,
  pic,
  showDevice,
  deviceLabel,
} from "./ui.js"
import { t, language, count } from "./words.js"
import { acceptsType, addSpace, cabinetLocation, removeSpace, restoreBuilding, spaceIn } from "./building.js"
import { view } from "./views.js"
import { carryDrafts, finishEntry, loadedParameters, parameterRef, reconcile, reveal } from "./parameters.js"
import { beginSave, endSave, raise, saveStatus } from "./pending.js"

const root = document.querySelector("#app")
const narrow = matchMedia("(max-width:960px)")
const system = matchMedia("(prefers-color-scheme:dark)")
let theme = "system"
try {
  theme = localStorage.getItem("concept-theme") || theme
} catch {}
function paint() {
  document.body.classList.toggle("dark", theme === "dark" || (theme === "system" && system.matches))
}
system.onchange = paint
paint()
const fields = ["address", "description", "device_name", "product"]
let shown = fields
try {
  const saved = JSON.parse(localStorage.getItem("concept-device-text"))
  const valid = fields.filter((key) => Array.isArray(saved) && saved.includes(key))
  if (valid.length) shown = valid
} catch {}
function labelOptions() {
  const checks = fields.map((key, i) => {
    const box = input("checkbox", t(["Adresse", "Beschreibung", "Name", "Produkt"][i]))
    box.checked = shown.includes(key)
    box.onchange = () => {
      shown = fields.filter((_, j) => checks[j].checked)
      update()
      try {
        localStorage.setItem("concept-device-text", JSON.stringify(shown))
      } catch {}
      refreshTree()
      for (const info of root.querySelectorAll(".deviceInfo, .product .description")) info.refreshLabel()
      if (panes.some((p) => ["links", "same"].includes(p.current.kind))) reload()
    }
    return box
  })
  function update() {
    for (const box of checks) box.disabled = box.checked && shown.length === 1
  }
  update()
  return [el("h3", "", t("Gerätetext")), ...checks.map((box) => el("label", "radio", box, box.ariaLabel))]
}
function appearance() {
  pop(
    t("Darstellung"),
    row(...["system", "light", "dark"].map((id, i) =>
      button(
        t(["System", "Hell", "Dunkel"][i]),
        theme === id ? "check" : null,
        () => {
          theme = id
          try {
            localStorage.setItem("concept-theme", id)
          } catch {}
          paint()
          close()
        },
        "outline",
      ),
    )),
    ...labelOptions(),
  )
}
const themeButton = () => tool(t("Darstellung"), "moon", appearance)
let pointData
function points() {
  return (pointData ??= api("points").then(
    (list) => list.map((point) => {
      const { text, line } = deviceTexts(point.device_id, point.device_name)
      return { ...point, device_name: text, device_line: line }
    }),
    (error) => {
      pointData = null
      throw error
    },
  ))
}
// Devices of the same product are only told apart by the person's own text. Outside the
// tree it is a subtitle below the name, "line" where there is room for one line only, and
// "text" wherever a device is mentioned in a sentence or list.
function deviceTexts(id, name) {
  const n = treeDevices.get(id)
  const own = (shown.includes("description") && n?.description?.trim()) || ""
  const text = own ? deviceLabel({ description: own, name }, ["description", "name"]) : name
  const note = text === name ? "" : own
  // Without a name of its own, the device is called like its product.
  return { text, note, line: note && !n.device_name ? note : text }
}
let state,
  tree,
  panes = [],
  active = 0,
  side = !narrow.matches,
  folded = new Set(),
  generation = 0
let stacked = false
try {
  stacked = localStorage.getItem("concept-split") === "stacked"
} catch {}
let editDone
let filesOpen = false,
  writing = false,
  pending = false,
  own = 0 // the newest revision this page made itself
const styles = {
  space: ["Übersicht", "home"],
  device: ["Gerät", "chip"],
  parameters: ["Parameter", "sl"],
  links: ["Verbindungen", "wire"],
  groups: ["Gruppenadressen", "layers"],
  check: ["Projekt prüfen", "audit"],
  history: ["Verlauf", "clock"],
  catalog: ["Produktkatalog", "book"],
}
function replace(...nodes) {
  closeMenu()
  dispose(root)
  root.replaceChildren(...nodes)
  mount(root)
}
function menu() {
  pop(
    t("Menü"),
    item(t("Klassische Oberfläche"), t("Ab dem nächsten Start"), "undo", async () => {
      const result = await api("interface/classic", {})
      close()
      notify(result.text)
    }),
    hint("XKNX Editor · " + state.version),
  )
}
function create() {
  const name = input("text", t("Name"))
  name.required = true
  const form = el("form", "", field(t("Name"), name), el("button", "primary", t("Erstellen")))
  form.onsubmit = (e) => {
    e.preventDefault()
    leave(panes, () => openProject("new", { name: name.value }))
  }
  pop(t("Neues Projekt"), form)
}
let opening
function showProgress({ step, done, total }) {
  const label = t({
    open: "Projekt wird geöffnet …",
    copy: "Projekt wird kopiert …",
    import: "Projekt wird importiert …",
    devices: "Geräte werden aufgebaut …",
    view: "Ansicht wird geladen …",
  }[step])
  const [status, bar, number] = opening.children
  if (status.textContent !== label) status.textContent = label
  if (bar.ariaLabel !== label) bar.ariaLabel = label
  if (total > 0) {
    bar.max = total
    bar.value = done
    const unit = step === "devices" ? " " + t(total === 1 ? "Gerät" : "Geräten") : ""
    number.textContent = done + " " + t("von") + " " + total + unit
  } else {
    bar.removeAttribute("value")
    number.textContent = ""
  }
}
async function openProject(path, body) {
  if (writing) return notify(t("Bitte warten …"))
  writing = true
  const status = el("h2", "")
  status.id = "openingStep"
  status.setAttribute("role", "status")
  opening = el("dialog", "opening", status, el("progress", ""), el("div", ""))
  opening.setAttribute("aria-labelledby", status.id)
  opening.oncancel = (e) => e.preventDefault()
  document.body.append(opening)
  opening.showModal()
  showProgress({ step: "open" })
  try {
    await api("project/" + path, body)
    showProgress({ step: "view" })
    pending = null // The following fresh state includes events received during the request.
    close()
    filesOpen = false
    panes = []
    tree = null
    await reload()
    notify("")
  } finally {
    opening.close()
    opening.remove()
    opening = null
    writing = false
    skippedEdits(t("Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut."))
    flush()
  }
}
let checkSummary
function home() {
  const pane = followPane()
  if (pane.current.kind !== "start") go(pane, { kind: "start" })
  else if (narrow.matches && side) {
    side = false
    redraw()
  }
}
async function start() {
  filesOpen = true
  const id = ++generation
  const contents = await startPage()
  if (id !== generation) return
  replace(el("main", "pane", el("div", "work", el("div", "inner", ...contents))))
}
function fileDetails(file) {
  const locale = document.documentElement.lang
  const size = file.size < 1024 ** 2
    ? Math.ceil(file.size / 1024) + " KB"
    : (file.size / 1024 ** 2).toLocaleString(locale, { maximumFractionDigits: 1 }) + " MB"
  return new Date(file.modified).toLocaleDateString(locale) + " · " + size
}
async function refreshFiles() {
  const forms = root.querySelectorAll("form.open")
  if (!forms.length) return
  const files = await api("files")
  for (const form of forms) if (form.isConnected) form.refresh(files)
}
async function startPage(pane, live, current) {
  let files = await api("files")
  if (current && !current()) return null
  if (live) {
    // Keep the actual inputs, error and pending upload in this pane only.
    live.previousElementSibling.replaceWith(...startHeading(pane))
    live.querySelector("form").refresh(files)
    return null
  }
  const upload = input("file", t("Hochladen"))
  upload.accept = ".xknx,.knxproj"
  upload.onchange = async () => {
    if (!upload.files.length) return
    const data = new FormData()
    data.append("file", upload.files[0])
    upload.value = ""
    const file = await api("files", data)
    await refreshFiles()
    // Undo may still be redrawing this pane when the upload finishes.
    await editDone?.promise
    if (form.isConnected) choose(file)
  }
  upload.hidden = true
  const form = el("form", "open")
  const list = el("div", "scroll files")
  const prompt = el("div", "unlock")
  const failure = el("p", "notice warning")
  failure.setAttribute("role", "alert")
  failure.id = "openError" + panes.indexOf(pane)
  failure.hidden = true
  let challenge
  function reset() {
    prompt.replaceChildren()
    failure.hidden = true
    challenge = null
  }
  function choose(file, copy = false) {
    if (writing || state.busy) return notify(t("Bitte warten …"))
    reset()
    if (file.open && !copy && pane) return resumeProject(pane)
    request({ name: file.name, copy })
  }
  function request(target, password) {
    leave(panes, async () => {
      if (writing || !form.isConnected) return
      failure.hidden = true
      try {
        await openProject("open", { ...target, ...(password ? { password: password.value } : {}) })
      } catch (error) {
        if (!form.isConnected) throw error
        if (error.code === "password_required") {
          challenge = target
          password = input("password", t("Projektpasswort"))
          password.required = true
          password.autocomplete = "off"
          password.setAttribute("aria-describedby", failure.id)
          prompt.replaceChildren(
            el("b", "", target.name),
            field(t("Projektpasswort"), password),
            el("button", "primary", t(target.copy ? "Als Kopie öffnen" : "Öffnen")),
          )
        } else if (error.code === "refused") {
          failure.textContent = error.text
          failure.hidden = false
        } else throw error
        if (password) {
          password.focus()
          password.select()
        } else failure.scrollIntoView({ block: "nearest" })
      }
    })
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    if (challenge) request(challenge, prompt.querySelector("input"))
  }
  function removeFile(file, index) {
    const cancel = button(t("Abbrechen"), null, close, "outline cancel")
    const confirm = button(t("Endgültig löschen"), "trash", async () => {
      confirm.disabled = true
      try {
        const { name, size, modified } = file
        await api("files", { name, size, modified }, "DELETE")
        if (confirm.isConnected) close()
        const next = await api("files")
        if (!form.isConnected) return
        form.refresh(next)
        const i = Math.min(index, next.length - 1)
        const target = list.querySelector(`[data-index="${i}"] .option`)
        ;(target ?? form.querySelector(".row button")).focus()
      } catch (error) {
        if (confirm.isConnected) close()
        // The file may have changed since confirmation. Ask again from a fresh list.
        await refreshFiles()
        throw error
      }
    }, "outline removeConfirm")
    // Ignore the second pointer press of a double click, even when the
    // confirmation appears directly under the original button.
    confirm.classList.add("fresh")
    setTimeout(() => confirm.classList.remove("fresh"), 450)
    confirm.onkeydown = (event) => {
      if (event.repeat) event.preventDefault()
    }
    pop(
      t("Projektdatei löschen?"),
      el("b", "", file.name),
      hint([t(file.trial ? "Probekopie" : "Original"), fileDetails(file)].join(" · ")),
      file.open
        ? hint(t("Das Projekt ist geöffnet. Öffne zuerst ein anderes Projekt."))
        : hint(t(file.trial
          ? "Die Probekopie wird gelöscht. Das Original bleibt unverändert."
          : "Die Originaldatei wird endgültig gelöscht. Das lässt sich nicht rückgängig machen.")),
      row(cancel, !file.open && confirm),
    )
    cancel.focus()
  }
  function renderFiles() {
    dispose(list)
    list.replaceChildren(
      windowed(files, 76, (f, index) => {
        const archive = /[.]knxproj$/i.test(f.name)
        const details = [
          f.open && t("Geöffnet"),
          f.trial && t("Probekopie"),
          archive && t("Import als neue .xknx-Datei"),
          fileDetails(f),
        ]
        const b = item(f.name, details.filter(Boolean).join(" · "), f.open ? "check" : "layers",
          (event) => {
            if (event.detail < 2) choose(f)
          })
        if (f.open) {
          b.classList.add("sel")
          b.ariaCurrent = "true"
        }
        const actions = actionMenu(t("Weitere Aktionen") + " · " + f.name, [
          [t("Als Kopie öffnen"), "copy", () => choose(f, true)],
          [t("Löschen …"), "trash", () => removeFile(f, index)],
        ], { subject: () => f.name, current: () => files.includes(f) })
        return row(b, actions)
      }),
    )
    if (list.isConnected) mount(list)
  }
  form.refresh = (next) => {
    if (JSON.stringify(files) === JSON.stringify(next)) return
    files = next
    if (challenge && !files.some((f) => f.name === challenge.name)) reset()
    renderFiles()
  }
  renderFiles()
  form.append(
    ...(pane ? [title(t("Projektdateien"))] : []),
    list,
    prompt,
    failure,
    row(
      button(t("Neues Projekt"), "plus", create, "outline"),
      button(t("Hochladen"), "upload", () => upload.click(), "outline"),
      upload,
    ),
    hint(t("Änderungen werden automatisch gespeichert.")),
    hint(t("Beim Hochladen einer .knxproj-Datei entsteht eine neue .xknx-Datei.")),
  )
  return [...startHeading(pane), el("div", "start", form)]
}
function resumeProject(pane) {
  if (pane.history.length) back(pane)
  else go(pane, { kind: "space", id: pane.room ?? tree.spaces[0]?.id })
}
function startHeading(pane) {
  const contents = []
  if (pane) {
    const rooms = (nodes) => nodes.reduce(
      (n, x) => n + (x.type === "Room" ? 1 : 0) + (x.kind === "space" ? rooms(x.children) : 0), 0,
    )
    const summary = [
      state.is_copy ? t("Probekopie") : t("Original"),
      count(treeDevices.size, "Gerät", "Geräte"),
      count(rooms(tree.spaces), "Raum", "Räume"),
    ]
    const jump = (kind) => go(pane, { kind, id: kind === "space" ? pane.room ?? tree.spaces[0]?.id : undefined })
    const check = checkSummary?.revision === state.revision ? checkSummary.text : ""
    contents.push(
      el("h1", "", state.project),
      saveStatus(state),
      state.is_copy && hint(t("Das Original bleibt unverändert.")),
      state.mirrored && hint(t("Beim Schließen wird die Arbeitskopie auf das Netzlaufwerk übertragen.")),
      hint(summary.join(" · ")),
      button(t("Fortsetzen"), "right", () => resumeProject(pane), "primary"),
      el("div", "shortcuts",
        button(t("Gebäude"), "home", () => jump("space"), "outline"),
        ...["links", "groups", "catalog", "history", "check"].map((kind) => {
          const [name, icon] = styles[kind]
          const label = t(name) + (kind === "check" && check ? " · " + check : "")
          return button(label, icon, () => jump(kind), "outline")
        }),
      ),
    )
  } else {
    contents.push(
      row(el("div", "grow", "XKNX Editor"), themeButton(), tool(t("Menü"), "menu", menu)),
      el("h1", "", t("Projekte")),
    )
  }
  if (state.busy) contents.push(el("p", "hint startBusy", state.busy))
  return pane ? [el("div", "startHeading", ...contents)] : contents
}
function remember() {
  for (const [i, node] of root.querySelectorAll(".work[data-pane]").entries()) {
    const p = panes[i]
    const panel = node.closest(".pane")
    // A hidden pane reports no position, a replaced one that of another view.
    if (p?.current !== panel.route || panel.hidden) continue
    if (node.querySelector(".inner")) p.current.scroll = node.scrollTop
    node.querySelector(".historyList")?.remember(node)
  }
}
const draftSelector = ".draft:not([hidden])"
let deferredLeave
function leave(affected, action) {
  finishEntry()
  if (saving) {
    deferredLeave = () => leave(affected, action)
    return
  }
  const dirty = [...root.querySelectorAll(".pane")].some(
    (panel) => affected.some((p) => p.current === panel.route) && panel.querySelector(draftSelector),
  )
  if (!dirty) return action()
  pop(
    t("Entwurf verwerfen?"),
    hint(t("Ungespeicherte Eingaben gehen verloren.")),
    row(
      button(t("Abbrechen"), null, close, "outline"),
      button(
        t("Verwerfen"),
        "undo",
        () => {
          close()
          action()
        },
        "primary",
      ),
    ),
  )
}
function go(p, route, heading = false) {
  leave([p], () => {
    remember()
    close()
    if (narrow.matches) side = false
    guardBack(true)
    p.future = []
    const source = document.activeElement
    if (["space", "history"].includes(p.current.kind) && source.closest(".pane")?.route === p.current)
      p.current.focus = source.ariaLabel
    p.history.push(p.current)
    if (p.history.length > 50) p.history.shift()
    p.current = { ...route }
    active = panes.indexOf(p)
    render(false, false, heading)
  })
}
// Tree, rail and search use the active pane, or the other one if it is pinned.
function followPane() {
  const p = panes[active]
  return (p.pin && panes.find((x) => !x.pin)) || p
}
function follow(route, heading = false) {
  go(followPane(), route, heading)
}
// Dialogs outlive their view. A reload can redraw the same route, or the
// person may have navigated elsewhere before the result arrives.
function editContext(p) {
  const origin = p.current
  return {
    edit,
    go: (route, heading) => go(p, route, heading),
    onRoute: () => panes.includes(p) && p.current === origin,
  }
}
function activate(p) {
  if (panes[active] === p || !panes.includes(p)) return
  active = panes.indexOf(p)
  unfoldDevice()
  if (revealDevice != null && side) refreshTree()
  if (p.history.length) guardBack()
  mark()
}
// Show which pane is active without rendering, so that no input is disturbed.
function mark() {
  root.querySelectorAll(".desktop>.pane").forEach((node, i) => {
    const split = panes.length > 1
    node.classList.toggle("current", split && i === active)
    node.ariaCurrent = split && i === active ? "true" : null
    node.ariaLabel = split ? t("Ansicht") + " " + (i + 1) : null
  })
  root.querySelectorAll(".tree .node").forEach(markNode)
}
function markNode(b) {
  // While a project opens, the old tree is still there without any pane.
  const { kind, id } = panes[active]?.current ?? {}
  const kinds = b.target.kind === "device" ? ["device", "parameters", "same", "links"] : ["space"]
  const on = id === b.target.id && kinds.includes(kind)
  b.parentElement.classList.toggle("highlight", on)
  b.ariaCurrent = on ? "page" : null
}
function arrange(p) {
  const split = panes.length > 1
  const options = ["Nebeneinander", "Übereinander"].map((text, i) => {
    const chosen = stacked === !!i
    const b = button(
      t(text),
      i ? "stack" : "split",
      () => {
        stacked = !!i
        try {
          localStorage.setItem("concept-split", i ? "stacked" : "columns")
        } catch {}
        remember()
        close()
        if (panes.length === 1) {
          panes.push({ ...p, current: structuredClone(p.current), history: [], future: [], pin: false })
          active = 1
        }
        render()
      },
      "outline" + (split && chosen ? " sel" : ""),
    )
    if (split) b.ariaPressed = String(chosen)
    return b
  })
  pop(t("Anordnung"), row(...options))
  options[+stacked].focus()
}
// A click adds one entry. Back consumes it without pushing from popstate,
// which browsers may skip without a user gesture. In a frame reuse just one
// slot in the shared history. No routes or project data leave the document.
let step = history.state?.conceptPane || 0
function guardBack(advance = false) {
  if (step && (!advance || window !== parent)) return
  history.pushState({ conceptPane: ++step }, "")
}
window.addEventListener("popstate", (event) => {
  const previous = step
  step = event.state?.conceptPane || 0
  if (step >= previous) return
  if (dialog.open || opening) return history.forward()
  const p = panes[active]?.history.length ? panes[active] : panes.find((x) => x.history.length)
  // Closing a pane or going back locally may have exhausted all routes.
  if (!p || filesOpen) return history.go(-step - 1)
  const before = p.current
  back(p)
  // A draft decision is pending, or the iframe needs its guard again.
  if (p.current === before || (!step && panes.some((x) => x.history.length))) history.forward()
})
function back(p, forward = false) {
  const from = forward ? p.future : p.history
  if (!from.length) return
  leave([p], () => {
    remember()
    close()
    if (forward) guardBack(true)
    const to = forward ? p.history : p.future
    to.push(p.current)
    p.current = from.pop()
    active = panes.indexOf(p)
    render()
  })
}
for (const name of ["mousedown", "mouseup", "auxclick"]) {
  document.addEventListener(name, (e) => {
    if (e.button !== 3 && e.button !== 4) return
    if (filesOpen || !panes.length) return
    e.preventDefault()
    if (name !== "mousedown" || dialog.open || opening) return
    const panel = e.target.closest(".pane")
    const p = panes.find((pane) => pane.current === panel?.route) || panes[active]
    back(p, e.button === 4)
  })
}
function search() {
  const q = input("search", t("Suchen …"))
  q.id = "query"
  const results = el("div", "scroll results")
  let timer,
    request = 0,
    hits = [],
    at = 0,
    enter = false
  async function take(hit) {
    const current = request
    let { kind, id } = hit
    if (kind === "point") {
      const point = (await points()).find((x) => x.id === id)
      if (current !== request || !q.isConnected) return
      if (!point) return notify(t("Nicht geladen"))
      return follow({ kind: "device", id: point.device_id, point: id }, true)
    }
    if (kind === "parameter") {
      const [device, ...page] = id.split(":")
      return follow({ kind: "parameters", id: +device, page: page.join(":") })
    }
    follow({ kind: kind === "group_address" ? "groups" : kind, id: +id }, kind === "device")
  }
  function markHit(b, i) {
    b.classList.toggle("cur", i === at)
    b.ariaCurrent = i === at ? "true" : null
    return b
  }
  q.onkeydown = (e) => {
    if (e.isComposing) return
    if (e.key === "Enter") {
      if (hits[at]) take(hits[at])
      else enter = true
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      at = Math.max(0, Math.min(hits.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))
      for (const b of results.querySelectorAll("button")) markHit(b, +b.closest(".line").dataset.index)
      const selected = results.querySelector(".cur")
      if (selected) selected.scrollIntoView({ block: "nearest" })
      else results.scrollTop = at * 76
    } else return
    e.preventDefault()
  }
  q.oninput = () => {
    clearTimeout(timer)
    const current = ++request
    const term = q.value
    at = 0
    hits = []
    enter = false
    dispose(results)
    results.replaceChildren()
    timer = setTimeout(async () => {
      const found = await api("search?q=" + encodeURIComponent(term))
      if (current !== request || !q.isConnected || !dialog.open) return
      hits = found
      if (enter && hits[at]) return take(hits[at])
      results.replaceChildren(
        windowed(hits, 76, (h, i) => markHit(item(h.title, h.context, "find", () => take(h)), i)),
      )
      results.scrollTop = 0
      mount(results)
    }, 140)
  }
  pop(t("Suche"), q, results)
  q.focus()
}
document.addEventListener("keydown", (e) => {
  if (opening && e.key === "Escape") e.preventDefault()
  if (opening || e.isComposing || e.defaultPrevented) return
  const key = e.key.toLowerCase()
  const historyKey = (key === "z" && (e.ctrlKey || e.metaKey)) || (key === "y" && e.ctrlKey)
  if (historyKey && !e.altKey) {
    const field = e.target
    if (field.isContentEditable || field instanceof HTMLTextAreaElement) return
    if (
      field instanceof HTMLInputElement &&
      ["text", "search", "number", "password", "email", "tel", "url"].includes(field.type)
    )
      return
    e.preventDefault()
    if (writing || dialog.open || filesOpen || !panes.length || root.querySelector(draftSelector)) return
    const action = key === "y" || e.shiftKey ? "redo" : "undo"
    if (!state[action]) return
    const control = field.closest(".param")?.querySelector("[data-ref-id]")
    edit(action, {}, () => {
      if (control) control.historyRevision = state.revision
    })
    return
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && panes.length && !filesOpen) {
    e.preventDefault()
    if (keepsTyped()) return
    // With something picked to link, the search is for its partner.
    const board = !dialog.open && root.querySelectorAll(".desktop>.pane")[active]?.querySelector(".board")
    if (!board || board.dispatchEvent(new Event("find", { cancelable: true }))) search()
  }
  if (!dialog.open && side && narrow.matches && e.key === "Escape") {
    side = false
    redraw()
  }
  if (!dialog.open && e.altKey && e.key === "ArrowLeft" && panes.length && !filesOpen) {
    e.preventDefault()
    back(panes[active])
  }
})
// Keep the first visible row and its fractional offset across density changes.
let treeOffset = 0
const denseTree = matchMedia("(pointer: fine) and (min-width: 961px)")
const rowHeight = () => (denseTree.matches ? 34 : 44)
denseTree.onchange = refreshTree
// Dragging a device to a room. Rows of the tree come and go meanwhile, so what is
// dragged is kept here, and each row says by itself what it takes.
let drag = null,
  over = null,
  unfolding,
  rolling,
  roll = 0
function draggable(node, id, name) {
  node.draggable = true
  node.ondragstart = (e) => {
    drag = { id, name, from: deviceRoom.get(id) ?? null, revision: tree.revision, at: e.timeStamp }
    e.dataTransfer.effectAllowed = "move"
    // Not as text, which any input would take.
    e.dataTransfer.setData("application/x-xknx-device", String(id))
    root.classList.add("dragging")
  }
  node.ondragend = endDrag
  return node
}
function endDrag() {
  drag = null
  root.classList.remove("dragging")
  hover(null)
}
// Without its row, the end of a drag may go unnoticed. The pointer moves only after it.
document.addEventListener("pointermove", (e) => {
  if (drag && e.timeStamp - drag.at > 1000) endDrag()
})
const accepts = (row) => row?.classList.contains("accepts") && row.space !== drag.from
function hover(row, speed = 0) {
  roll = speed
  if (!roll) rolling = clearInterval(rolling)
  else
    rolling ??= setInterval(() => {
      const list = root.querySelector(".tree.scroll")
      if (list) list.scrollTop += roll / 2
    }, 16)
  if (over === row) return
  over?.classList.remove("hover")
  clearTimeout(unfolding)
  over = row
  if (!row) return
  row.classList.toggle("hover", accepts(row))
  if (folded.has(row.space))
    unfolding = setTimeout(() => {
      folded.delete(row.space)
      refreshTree()
    }, 700)
}
function dropArea(aside, list) {
  aside.ondragover = (e) => {
    if (!drag) return
    const row = e.target.closest(".branch, .unplaced")
    const { top, bottom } = list.getBoundingClientRect()
    // Near an edge the list scrolls, the faster the closer.
    const edge = rowHeight()
    const [up, down] = [top + edge - e.clientY, e.clientY - bottom + edge]
    hover(row, up > 0 && up <= edge ? -up : down > 0 && down <= edge ? down : 0)
    if (!accepts(row)) return
    e.preventDefault()
    e.dataTransfer.dropEffect = "move"
  }
  aside.ondragleave = (e) => {
    if (!aside.contains(e.relatedTarget)) hover(null)
  }
  aside.ondrop = (e) => {
    const row = e.target.closest(".branch, .unplaced")
    if (!drag || !accepts(row)) return
    e.preventDefault()
    const { id, name, revision } = drag
    endDrag()
    edit("details", { kind: "device", id, space_id: row.space, revision }, null, name + " → " + row.label)
  }
}
function unplaced(cls) {
  const row = el("div", "sub unplaced accepts " + cls, t("Ohne Standort"))
  row.space = null
  row.label = t("Ohne Standort")
  return row
}
const symbols = {
  Building: "home", BuildingPart: "wing", Floor: "layers", Room: "couch",
  Corridor: "corridor", Stairway: "stairs", DistributionBoard: "cabinet",
}
let selectedDevice, revealDevice
let mounting = "all", hasMounting = false
function mountingFilter() {
  if (!hasMounting) return []
  const hint = t("Geräte ohne Montageangabe bleiben sichtbar.")
  const note = el("small", "", hint)
  note.hidden = mounting === "all"
  const filter = select(
    t("Montage"),
    [["all", t("Alle Geräte")], ["rail", t("Nur REG")], ["room", t("Nur Raumgeräte")]],
    mounting,
    (value) => {
      mounting = filter.initial = value
      note.hidden = value === "all"
      refreshTree()
    },
  )
  filter.title = hint
  return [filter, note]
}
function matchesMounting(node) {
  return mounting === "all" || node.is_rail_mounted == null || node.is_rail_mounted === (mounting === "rail")
}
function refreshTree() {
  const list = root.querySelector(".tree.scroll")
  if (!list) return
  dispose(list)
  list.replaceChildren(treeRows(list))
  mount(list)
  restoreTreePosition(list)
}
function restoreTreePosition(list) {
  const height = rowHeight()
  const row = list.revealRow
  // A click can hit even a partly visible row. Keep that row under the pointer.
  if (row != null && (row + 1 <= treeOffset || row >= treeOffset + list.clientHeight / height))
    treeOffset = Math.max(0, row - 2)
  list.revealRow = null
  list.scrollTop = treeOffset * height
  treeOffset = list.scrollTop / height
}
function unfoldDevice() {
  const route = panes[active]?.current
  const id = ["device", "parameters", "same", "links"].includes(route?.kind) ? route.id : null
  if (selectedDevice === id) return
  selectedDevice = id
  revealDevice = id
  if (id == null) return
  for (let space = deviceRoom.get(id); space != null; space = parents.get(space)) folded.delete(space)
}
function treeRows(list) {
  const rows = []
  function walk(node, depth) {
    if (!matchesMounting(node)) return
    if (node.kind === "device" && node.id === revealDevice) {
      list.revealRow = rows.length
      revealDevice = null
    }
    rows.push({ node, depth })
    if (!folded.has(node.id)) node.children.forEach((n) => walk(n, depth + 1))
  }
  tree.spaces.forEach((n) => walk(n, 0))
  if (tree.unplaced.some(matchesMounting)) {
    rows.push({})
    tree.unplaced.forEach((n) => walk(n, 0))
  }
  return windowed(rows, rowHeight(), ({ node: n, depth }) => {
    if (!n) return unplaced("")
    const unit = n.kind === "device"
    const b = button(
      unit ? deviceLabel(n, shown) : n.name || "—",
      unit ? null : symbols[n.type] || "box",
      () => follow({ kind: n.kind, id: n.id }),
      "node grow",
      true,
    )
    b.append(el("span", "clip", b.title))
    if (!unit && (n.type === "Floor" || n.holds_devices)) {
      b.append(el("small", "count", n.count))
      b.ariaLabel += " · " + count(n.count, "Gerät", "Geräte")
    }
    if (unit) showDevice(b, n.device_class)
    if (n.is_rail_mounted === true) {
      b.append(el("small", "railmark", t("REG")))
      b.ariaLabel += " · " + t("REG")
    }
    b.target = n
    const fold = tool(
      t(folded.has(n.id) ? "Aufklappen" : "Zuklappen"),
      folded.has(n.id) ? "right" : "down",
      () => {
        folded.has(n.id) ? folded.delete(n.id) : folded.add(n.id)
        redraw()
      },
    )
    fold.ariaExpanded = String(!folded.has(n.id))
    const branch = el(
      "div",
      "branch depth" + Math.min(depth, 3) + (unit ? " leaf" : n.holds_devices ? " room" : " level"),
      !unit && n.children.length ? fold : el("span", "indent"),
      b,
    )
    if (unit) draggable(b, n.id, n.name || b.title)
    else {
      b.onkeydown = (event) => {
        if (event.key !== "Delete" || event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
        event.preventDefault()
        removeSpace({ state, ...editContext(followPane()) }, n)
      }
      branch.space = n.id
      branch.label = b.title
      branch.classList.toggle("accepts", n.holds_devices)
    }
    markNode(b)
    return branch
  })
}
// The page disallows inline styles. Share one numeric override across redraws.
const widths = new CSSStyleSheet()
const shares = new CSSStyleSheet()
document.adoptedStyleSheets.push(widths, shares)

function separator(desktop = null) {
  const horizontal = desktop && stacked
  const orientation = horizontal ? "horizontal" : "vertical"
  const parent = desktop || root
  const current = parent.querySelector(":scope > .resize")
  if (current?.ariaOrientation === orientation) return current
  current?.remove()
  const edge = el("div", "resize")
  edge.ariaLabel = desktop ? t("Anordnung") : t("Gebäudestruktur")
  edge.title = desktop ? t("Ansichten vergrößern oder verkleinern") : t("Spaltenbreite ändern")
  edge.tabIndex = 0
  edge.role = "separator"
  edge.ariaOrientation = orientation
  const key = desktop ? "concept-share-" + orientation : "concept-width"
  let preferred
  try {
    preferred = Number(localStorage.getItem(key))
  } catch {}
  const extent = () => horizontal ? desktop.clientHeight : desktop.clientWidth - edge.offsetWidth
  const units = (pixels) => desktop ? pixels * 100 / extent() : pixels
  function resize(value) {
    const min = desktop ? Math.min(50, Math.ceil(units(horizontal ? 220 : 320))) : 237
    const max = desktop ? 100 - min : Math.min(720, innerWidth - 660)
    const fallback = desktop ? 50 : Math.min(298, innerWidth * 0.2)
    const size = Math.round(Math.max(min, Math.min(max, value ?? fallback)))
    if (desktop)
      shares.replaceSync(`
        #knx27 .desktop:has(> .resize) > .pane:first-child { flex: ${size} }
        #knx27 .desktop:has(> .resize) > .pane:last-child { flex: ${100 - size} }
      `)
    else widths.replaceSync(`@media (min-width:961px) { #knx27 .side { width: ${size}px } }`)
    edge.ariaValueMin = String(min)
    edge.ariaValueMax = String(max)
    edge.ariaValueNow = String(size)
  }
  function save() {
    preferred = Number(edge.ariaValueNow)
    try {
      localStorage.setItem(key, preferred)
    } catch {}
  }
  const keys = horizontal ? ["ArrowUp", "ArrowDown"] : ["ArrowLeft", "ArrowRight"]
  edge.onkeydown = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || !keys.includes(e.key)) return
    e.preventDefault()
    resize(Number(edge.ariaValueNow) + (e.key === keys[1] ? 1 : -1) * (desktop ? 2 : 16))
    save()
  }
  edge.ondblclick = () => {
    preferred = null
    resize()
    try {
      localStorage.removeItem(key)
    } catch {}
  }
  const coordinate = (event) => horizontal ? event.clientY : event.clientX
  let dragging = false
  edge.onpointerdown = (e) => {
    if (e.button !== 0 || dragging) return
    e.preventDefault()
    edge.focus({ preventScroll: true })
    const start = Number(edge.ariaValueNow), origin = coordinate(e)
    dragging = true
    edge.setPointerCapture(e.pointerId)
    const controller = new AbortController()
    // Keep tracking the same pointer even if capture is lost during a redraw.
    function track(event) {
      if (event.pointerId !== e.pointerId) return
      if (event.type !== "pointercancel") resize(start + units(coordinate(event) - origin))
      if (event.type !== "pointermove" || !event.buttons) finish()
    }
    function finish() {
      controller.abort()
      dragging = false
      save()
    }
    for (const type of ["pointermove", "pointerup", "pointercancel"])
      window.addEventListener(type, track, { signal: controller.signal, capture: true })
    window.addEventListener("blur", finish, { signal: controller.signal })
  }
  edge.adjust = () => {
    if (!dragging) resize(preferred || null)
  }
  edge.adjust()
  return edge
}
window.addEventListener("resize", () => root.querySelector(":scope > .resize")?.adjust())
const fitPanes = new ResizeObserver(([entry]) => entry.target.querySelector(".resize")?.adjust())
function navigation() {
  unfoldDevice()
  const jump = (kind) => follow({ kind })
  const toggle = () => {
    side = !side
    redraw()
  }
  const undo = (key) =>
    tool(
      t(key === "undo" ? "Rückgängig" : "Wiederholen") + (state[key] ? " · " + state[key] : ""),
      "undo",
      state[key] && (() => edit(key, {})),
      key,
    )
  const rail = el(
    "nav",
    "rail",
    tool(t("Startseite"), "logo", home, "logo"),
    tool(t("Gebäude"), "home", toggle, side ? "chosen" : ""),
    tool(t("Suche"), "find", search),
    ...["links", "groups", "catalog", "history", "check"].map((key) => tool(t(styles[key][0]), styles[key][1], () => jump(key))),
    el("div", "grow"),
    undo("undo"),
    undo("redo"),
    el("div", "divider"),
    themeButton(),
    tool(t("Menü"), "info", menu),
  )
  if (!side) return [rail]
  const list = el("div", "tree scroll grow")
  list.append(treeRows(list))
  list.onscroll = () => {
    if (list.isConnected) treeOffset = list.scrollTop / rowHeight()
  }
  const project = item(state.project, state.is_copy ? t("Probekopie") : state.file, "home", home)
  project.classList.add("project")
  const context = () => ({ state, tree, ...editContext(followPane()) })
  const place = () => spaceIn(tree.spaces, followPane().room)
  const aside = el(
    "aside",
    "side",
    project,
    saveStatus(state),
    state.is_copy && el("small", "saveNote", t("Das Original bleibt unverändert.")),
    state.mirrored && el("small", "saveNote", t("Beim Schließen wird die Arbeitskopie auf das Netzlaufwerk übertragen.")),
    button(t("Suchen …"), "find", search, "search"),
    row(el("div", "sub grow", t("Gebäudestruktur")), tool(t("Schließen"), "close", toggle, "mobile")),
    ...mountingFilter(),
    list,
    unplaced("dropzone"),
    actionMenu(t("Element hinzufügen"), [
      [t("Gebäude …"), "home", () => addSpace(context())],
      [t("Bereich …"), "tree", () => {
        let parent = place()
        while (parent && !acceptsType(tree, parent, "Room"))
          parent = spaceIn(tree.spaces, parents.get(parent.id))
        addSpace(context(), parent || tree.spaces[0])
      }, !tree.spaces.length && t("Zuerst Gebäude anlegen")],
      [t("Schaltschrank …"), "box", () => {
        let parent = place()
        if (parent?.type === "DistributionBoard") parent = spaceIn(tree.spaces, parents.get(parent.id))
        addSpace(context(), parent && acceptsType(tree, parent, "DistributionBoard")
          ? parent : cabinetLocation(tree), true)
      }, !cabinetLocation(tree) && t("Zuerst Raum, Flur oder Treppenhaus anlegen")],
      [t("Gerät …"), "chip", () => {
        const node = place()
        follow({ kind: "catalog", space: node?.holds_devices ? node.id : null })
      }],
    ], {
      icon: "plus",
      subject: () => followPane().room,
      current: () => tree?.revision === state.revision,
    }),
    el("div", "divider"),
    el(
      "div",
      "tree",
      button(t("Produktkatalog"), styles.catalog[1], () => jump("catalog")),
      button(t("Projekt prüfen"), "audit", () => jump("check")),
    ),
    row(undo("undo"), undo("redo"), themeButton()),
    hint(state.busy || "XKNX Editor · " + state.version),
  )
  dropArea(aside, list)
  aside.querySelector(".search").append(el("kbd", "", "Ctrl K"))
  const scrim = el("div", "scrim")
  scrim.onclick = toggle
  return [rail, scrim, aside]
}
function redraw() {
  remember()
  return render()
}
function setContext(p) {
  const r = p.current
  if (r.kind === "space") {
    p.room = r.id
    p.device = firstDevice.get(r.id)
  } else if (deviceRoute(r) && r.id != null) {
    p.device = r.id
    p.room = deviceRoom.get(r.id)
  }
}
const firstDevice = new Map(),
  treeDevices = new Map(),
  parents = new Map(),
  deviceRoom = new Map()
function indexTree(spaces, rooms) {
  for (const space of spaces) {
    if (space.holds_devices && space.children.length) rooms.push(space.id)
    space.count = 0
    for (const n of space.children) {
      if (n.kind === "space") {
        parents.set(n.id, space.id)
        indexTree([n], rooms)
        space.count += n.count
      } else {
        space.count++
        treeDevices.set(n.id, n)
        deviceRoom.set(n.id, space.id)
        if (!firstDevice.has(space.id)) firstDevice.set(space.id, n.id)
      }
    }
  }
}
// What goes wrong in one view must not stop the others.
function broken(error) {
  console.error(error)
  return [
    hint(t("Diese Ansicht kann gerade nicht angezeigt werden.")),
    button(t("Erneut laden"), "undo", () => reload(), "outline"),
  ]
}
async function render(background = false, loadOnly = false, heading = false) {
  const id = ++generation
  if (saving && !background) {
    // Splitting or pinning may invalidate a read in flight. Let the queue
    // refresh the latest pane layout and its revision together.
    layoutChanged = true
    return
  }
  const route = panes[active]?.current
  if (!filesOpen && route?.kind === "same" && state)
    history.replaceState({ conceptPane: step, sameDevice: route.id, sameRevision: state.revision }, "")
  else if (history.state?.sameDevice) history.replaceState({ conceptPane: step }, "")
  const previous = [...root.querySelectorAll(".desktop>.pane")]
  const signatures = []
  const unavailable = []
  const current = (i) => !!panes[i] && previous[i]?.route === panes[i].current
  let focused = document.activeElement
  let focusedPane = previous.indexOf(focused?.closest(".pane"))
  const split = panes.length > 1
  let ref = parameterRef(focused)
  let focus = focused?.matches("button") ? focused.ariaLabel : null
  const panels = panes.map((p, i) => {
    setContext(p)
    const r = p.current
    const work = el("div", "work", hint(t("Wird geladen …")))
    work.dataset.pane = i
    work.tabIndex = -1
    const keys = ["space", "parameters", "links", "groups"]
    if (r.kind === "history" || r.kind === "check" || r.kind === "catalog") keys.push(r.kind)
    const tabs = keys.map((k) => {
      const [text, symbol] = styles[k]
      const selected = r.kind === k || (k === "space" && r.kind === "device")
      const b = button(
        t(text),
        symbol,
        () =>
          go(p, {
            kind: k,
            id: k === "space" ? p.room : ["groups", "history", "check", "catalog"].includes(k) ? undefined : p.device,
          }),
        "tab" + (selected ? " active" : ""),
        true,
      )
      b.append(el("span", "", t(text)))
      b.dataset.tab = k
      b.ariaPressed = String(selected)
      return b
    })
    const pin = tool(
      t(p.pin ? "Fixierung lösen" : "Ansicht fixieren"),
      "pin",
      () => {
        // Only one pane can be pinned: the tree needs the other one.
        for (const x of panes) x.pin = x === p && !p.pin
        redraw()
      },
      p.pin ? "sel" : "",
    )
    pin.ariaPressed = String(p.pin)
    const bar = el(
      "div",
      "tabs",
      tool(
        t("Gebäude"),
        "menu",
        () => {
          side = true
          redraw()
        },
        "mobile",
      ),
      tool(t("Zurück"), "left", p.history.length ? () => back(p) : null),
      el("div", "tabstrip", ...tabs),
      split && !narrow.matches && pin,
      tool(
        t(split ? "Anordnung ändern …" : "Arbeitsfläche teilen …"),
        stacked ? "stack" : "split",
        () => arrange(p),
        "wide",
      ),
      split &&
        tool(
          t("Teilansicht schließen"),
          "close",
          () =>
            leave([p], () => {
              remember()
              const removed = root.querySelectorAll(".desktop>.pane")[i]
              dispose(removed)
              removed.remove()
              panes.splice(i, 1)
              panes[0].pin = false
              active = 0
              render()
            }),
          "wide",
        ),
      split &&
        narrow.matches &&
        tool(t("Andere Ansicht zeigen"), "split", () => {
          remember()
          active = 1 - i
          render()
        }),
      tool(t("Suche"), "find", search, "mobile"),
    )
    const pane = el("section", "pane", bar, work)
    pane.route = r
    pane.onpointerdown = () => activate(p)
    pane.addEventListener("focusin", pane.onpointerdown)
    if (narrow.matches && i !== active) pane.hidden = true
    return pane
  })
  function show() {
    let desktop = root.querySelector(".desktop")
    if (!desktop) {
      desktop = el("main", "desktop")
      replace(desktop)
      fitPanes.disconnect()
      fitPanes.observe(desktop)
    }
    // Keep pointer capture on the separator while a background update replaces the tree.
    const boundary = side && !narrow.matches ? separator() : desktop
    if (!boundary.isConnected) desktop.before(boundary)
    for (const node of [...root.children])
      if (node !== desktop && node !== boundary) {
        dispose(node)
        node.remove()
      }
    desktop.classList.toggle("stacked", split && stacked)
    for (const node of navigation()) {
      boundary.before(node)
      mount(node)
    }
    const shortcut = root.querySelector(".search kbd")
    if (shortcut && /Mac|iPhone|iPad/.test(navigator.platform)) shortcut.textContent = "⌘K"
    desktop.inert = side && narrow.matches
    previous.forEach((old, i) => {
      // Work in one pane must not make the other flicker. In the active one,
      // outdated rows must not stay clickable; only forms keep their drafts.
      const keep = i !== active || ["parameters", "same", "start"].includes(panes[i].current.kind) || (background && views[i] == null)
      if (current(i) && keep) {
        old.querySelector(".tabs").replaceWith(panels[i].querySelector(".tabs"))
        old.querySelector(".work").dataset.pane = i
        old.hidden = panels[i].hidden
        panels[i] = old
      } else {
        if ((background || current(i)) && panels[i] && old.querySelector(draftSelector)) carryDrafts(old, panels[i])
        dispose(old)
        if (panels[i]) old.replaceWith(panels[i])
        else old.remove()
      }
    })
    for (const panel of panels) if (!panel.isConnected) desktop.append(panel)
    if (split && !narrow.matches) {
      const divider = separator(desktop)
      if (!divider.isConnected) panels[1].before(divider)
    } else desktop.querySelector(".resize")?.remove()
    mark()
    const list = root.querySelector(".tree.scroll")
    if (list) restoreTreePosition(list)
    if (side && narrow.matches) {
      root.querySelector(".desktop").inert = true
      if (!menuOpen()) root.querySelector(".side button").focus({ preventScroll: true })
    }
  }
  if (!background) {
    closeMenu()
    show()
  }
  const views = await Promise.all(
    panes.map((p, i) => {
      const width = root.querySelectorAll(".work")[i]?.clientWidth || innerWidth
      const refresh = current(i) && previous[i].querySelector(".inner")

      return view({
        start: () => startPage(p, refresh && refresh.querySelector(".start"), () => generation === id),
        checked(findings) {
          if (generation !== id) return
          const errors = findings.filter((x) => x.severity === "error").length
          const warnings = findings.filter((x) => x.severity === "warning").length
          checkSummary = {
            revision: state.revision,
            text: count(errors, "Fehler", "Fehleranzahl") + " · " + count(warnings, "Warnung", "Warnungen"),
          }
        },
        refresh,
        current: () => generation === id,
        // A loaded card can identify a previously generic actuator by its commands.
        deviceLabel: (n) => deviceLabel(n, shown),
        // Address and product have dedicated columns in the compact list.
        compactLabel: (n, fallback) =>
          deviceLabel(n, shown.filter((key) => key === "description" || key === "device_name"), fallback),
        deviceTexts,
        deviceClass: (id) => treeDevices.get(id)?.device_class,
        deviceClasses(cards) {
          if (generation !== id) return
          let changed = false
          for (const card of cards) {
            const node = treeDevices.get(card.id)
            if (node && card.device_class && card.device_class !== node.device_class) {
              node.device_class = card.device_class
              changed = true
            }
          }
          if (changed)
            for (const b of root.querySelectorAll(".leaf .node")) showDevice(b, b.target.device_class)
        },
        enqueue,
        unavailable: (reason) => {
          unavailable[i] = reason
        },
        sameView: (page) => {
          signatures[i] = JSON.stringify(page)
          return loadOnly && refresh && previous[i].signature === signatures[i]
        },
        width,
        points,
        r: p.current,
        tree,
        currentSpaces: () => tree.spaces,
        spacePath(id) {
          const path = []
          for (; id != null; id = parents.get(id)) path.unshift(id)
          return path
        },
        get state() {
          return state
        },
        ...editContext(p),
        reload,
        leaving: (id, action) =>
          leave(panes.filter(({ current }) => deviceRoute(current) && current.id === id), action),
        draggable,
        redraw,
        // For answers that open a dialog: tells later whether they are still wanted.
        waiting: () => {
          const content = () => dialog.open && dialog.firstElementChild
          const before = content(),
            route = p.current
          return () => content() === before && panes.includes(p) && p.current === route
        },
        p: { ...p },
        hideTab: (key) => panels[i].querySelector('[data-tab="' + key + '"]')?.remove(),
      }).catch((error) => {
        if (error instanceof TransportError) throw error
        if (!error.code) return broken(error)
        if (error.code === "no_project") reload()
        // A file-list refresh can hit the open request’s lock. Keep the active
        // form so that a password error still reaches the field that submitted it.
        if (refresh && p.current.kind === "start" && error.code === "busy") return null
        if (refresh && error.code === "refused") {
          if (["parameters", "same"].includes(p.current.kind)) unavailable[i] = error.text
          return null
        }
        return [hint(error.text), button(t("Erneut laden"), "undo", () => reload(), "outline")]
      })
    }),
  )
  if (generation !== id) return
  // The person may have moved on while the views were loading.
  const now = document.activeElement
  if (background || now?.closest(".pane")) {
    focused = now
    const pane = focused.closest(".pane")
    focusedPane = Math.max(previous.indexOf(pane), panels.indexOf(pane))
    ref = parameterRef(focused)
    focus = focused.matches("button") ? focused.ariaLabel : null
  }
  remember()
  if (background) show()
  panes.forEach((p, i) => {
    const r = p.current,
      work = panels[i].querySelector(".work")
    if (unavailable[i]) {
      // Keep drafts visible, but don't submit against an obsolete snapshot.
      panels[i].signature = null
      panels[i].querySelector(".unavailable")?.remove()
      raise(
        work,
        el(
          "div",
          "row unavailable",
          hint(unavailable[i]),
          button(t("Erneut laden"), "undo", () => reload(), "outline"),
        ),
      )
      return
    }
    if (views[i] == null) return
    panels[i].querySelector(".unavailable")?.remove()
    const next = el("div", "inner", ...views[i])
    // The connections footer belongs to the pane, outside its scroll range.
    panels[i].querySelector(":scope > .dock")?.remove()
    const dock = next.querySelector(":scope > .dock")
    if (dock) panels[i].append(dock)
    panels[i].signature = signatures[i]
    let successor
    if (panels[i] === previous[i]) {
      dispose(work)
      successor = reconcile(work, next)
    } else work.replaceChildren(next)
    try {
      mount(work)
    } catch (error) {
      dispose(work)
      work.replaceChildren(el("div", "inner", ...broken(error)))
    }
    const board = work.querySelector(".board")
    const tile = background && focusedPane === i && focused?.matches(".port") && focused
    work.scrollTop = (r.scroll || 0) + (tile && board?.rowShift?.(tile) || 0)
    work.querySelector(".historyList")?.restore(work)
    // Mount the restored virtual rows before looking up the latest focus.
    if ((board || ["space", "groups", "history"].includes(r.kind)) && work.scrollTop) work.dispatchEvent(new Event("scroll"))
    if (i === active && !dialog.open && !menuOpen() && !work.closest("[inert]") && !document.activeElement?.closest(".side")) {
      const restored = !current(i) && ["space", "history"].includes(r.kind) && r.focus
      const target = restored
        ? [...work.querySelectorAll("button")].find((b) => b.ariaLabel === restored)
        : focusedPane === i && focused.matches(".historySearch") ? work.querySelector(".historySearch")
        : focusedPane === i &&
        (ref != null
          ? [...work.querySelectorAll("[data-ref-id]")].find((x) => x.dataset.refId === ref)
          : focus && [...panels[i].querySelectorAll("button")].find((b) => b.ariaLabel === focus))
      if (successor) {
        successor.focus()
        if (["number", "text"].includes(successor.type)) successor.select()
      } else if (
        document.activeElement !== target &&
        (ref == null || parameterRef(document.activeElement) !== ref)
      )
        (target || work).focus({ preventScroll: true })
      if (heading) {
        const title = work.querySelector("h1")
        if (title) {
          title.tabIndex = -1
          title.onkeydown = (e) => {
            if (e.key !== "Tab" || e.shiftKey) return
            e.preventDefault()
            panels[i].querySelector(".tab").focus()
          }
          title.focus({ preventScroll: true })
        }
      }
      if (r.find) reveal(work, r)
      board?.reveal?.()
      work.querySelector(".folders")?.reveal?.()
    }
  })
  refreshMenu()
}
narrow.onchange = () => {
  side = !narrow.matches
  if (!filesOpen && panes.length) redraw()
}
let reloadTail = Promise.resolve()
// Return a distinct promise so fire-and-forget failures reach unhandledrejection.
// The result is false if something newer took over before the state was shown.
async function reload(changed = false) {
  const run = reloadTail.then(() => refreshProject(changed))
  reloadTail = run.catch(() => {})
  return run
}
const deviceRoute = (r) => ["device", "parameters", "same", "links"].includes(r.kind)
function repairPane(p, first, previousParents) {
  const hasSpace = (id) => parents.has(id) || tree.spaces.some((space) => space.id === id)
  if (!treeDevices.has(p.device)) delete p.device
  if (!hasSpace(p.room)) delete p.room
  function repair(route) {
    if (deviceRoute(route) && route.id != null && !treeDevices.has(route.id))
      return p.room == null ? { ...first } : { kind: "space", id: p.room }
    if (route.kind === "space" && route.id != null && !hasSpace(route.id)) {
      let id = route.id
      while (previousParents.has(id) && !hasSpace(id)) id = previousParents.get(id)
      return { kind: "space", id: hasSpace(id) ? id : null }
    }
    if (route.kind === "catalog" && route.space && !hasSpace(route.space)) delete route.space
    return route
  }
  // Keep the last back entry even when it now points to the current room.
  function repaired(routes) {
    const result = []
    for (const route of routes) {
      const next = repair(route)
      const last = result.at(-1)
      if (last?.kind === next.kind && last.id === next.id && ["space", "device"].includes(next.kind))
        result.pop()
      result.push(next)
    }
    return result
  }
  p.current = repair(p.current)
  p.history = repaired(p.history)
  p.future = repaired(p.future)
}
async function refreshProject(changed) {
  const id = ++generation
  const s = await api("state")
  if (signedOut) {
    clearTimeout(retry)
    retry = null
    signedOut = false
  }
  if (id !== generation) return false
  language(s.language)
  const loadOnly = state?.revision === s.revision && !changed
  const closed = state?.project && !s.project
  const reset = !state || state.file !== s.file || state.project !== s.project
  pointData = null
  state = s
  own = Math.min(own, s.revision) // another file or a restart counts anew
  if (resume && resume.file !== state.file) resume = null
  if (reset) {
    closeMenu()
    checkSummary = null
    filesOpen = false
    close()
    panes = []
    endDrag()
    active = treeOffset = 0
    tree = null
  }
  if (!s.project) {
    if (closed) notify(t("Projekt geschlossen"))
    if (!reset && filesOpen && root.querySelector("form.open") && !s.busy && !root.querySelector(".startBusy"))
      await refreshFiles()
    else await start()
    restoreDraft()
    return
  }
  const next = await api("tree")
  if (id !== generation) return false
  const opening = !tree
  tree = next
  if (dialog.open) await dialog.querySelector("form")?.refresh?.(s.revision, tree.spaces, tree.unplaced)
  if (id !== generation) return false
  firstDevice.clear()
  deviceRoom.clear()
  treeDevices.clear()
  for (const n of tree.unplaced) treeDevices.set(n.id, n)
  const previousParents = new Map(parents)
  parents.clear()
  const rooms = []
  indexTree(tree.spaces, rooms)
  hasMounting = [...treeDevices.values()].some((n) => n.is_rail_mounted != null)
  if (opening || !hasMounting) mounting = "all"
  if (opening) {
    treeOffset = 0
    selectedDevice = revealDevice = null
    const rows = parents.size + tree.spaces.length + treeDevices.size
    folded = new Set(rows > 50 ? rooms : [])
  }
  if (opening && !resume && history.state?.sameRevision === s.revision && treeDevices.has(history.state.sameDevice)) {
    const id = history.state.sameDevice
    panes = [{ current: {kind: "same", id}, history: [{kind: "device", id}], future: [], pin: false }]
  }
  if (resume?.panes.length) {
    panes = resume.panes
    active = resume.active
    if (panes.some((p) => p.history.length)) guardBack()
  }
  const firstRoom = (nodes) =>
    nodes.find((n) => n.type === "Room") || nodes.map((n) => firstRoom(n.children)).find(Boolean)
  const room = firstRoom(tree.spaces) || tree.spaces[0] || tree.unplaced[0]
  const first = { kind: room?.kind || "space", id: room?.id }
  for (const p of panes) repairPane(p, first, previousParents)
  if (!panes.length) {
    panes = [{ current: first, history: [], future: [], pin: false }]
    active = 0
  }
  if (changed) {
    if (dialog.revisionBound) close()
  }
  remember()
  await render(!reset && !!root.querySelector(".desktop"), loadOnly)
  if (changed) notify(t("Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut."))
  restoreDraft()
  if (s.busy) notify(s.busy)
}
const queued = []
let saving = false
let layoutChanged = false
function skippedEdits(reason) {
  if (!queued.length) return
  const lists = new Map()
  for (const entry of queued.splice(0)) {
    entry.refused(reason)
    const form = entry.control.closest(".pane") ?? root.querySelector(".pane:not([hidden])")
    if (!lists.has(form)) {
      const list = el("ul", "")
      const item = el(
        "section",
        "row notice skipped",
        el("div", "grow", el("strong", "", t("Nicht gespeichert")), list),
        tool(t("Schließen"), "close", () => item.remove()),
      )
      item.setAttribute("role", "status")
      raise(form, item)
      lists.set(form, list)
    }
    lists.get(form).append(el("li", "", entry.label + " · " + entry.shown))
  }
}
function confirmLoss(entry, reason) {
  // Never replace what the person has open by now. "Apply" at the draft asks again.
  if (dialog.open) return entry.refused(t("Entfernt Verbindungen"))
  entry.undo()
  pop(
    t("Verbindungen entfernen?"),
    el(
      "ul",
      "",
      ...reason
        .split("\n")
        .filter(Boolean)
        .map((line) => el("li", "", line)),
    ),
    row(
      button(t("Abbrechen"), null, close, "outline"),
      button(
        t("Übernehmen"),
        "check",
        () => {
          close()
          enqueue({ ...entry, confirm: true })
        },
        "primary",
      ),
    ),
  )
  dialog.revisionBound = true
}
function enqueue(entry) {
  if ((writing && !saving) || state.busy) {
    entry.refused(state.busy || t("Bitte warten …"))
    return
  }
  queued.push(entry)
  ++generation // stop a form read already in flight
  if (!saving) drain()
}
async function drain() {
  saving = writing = true
  root.setAttribute("aria-busy", "true")
  notify("") // Retire the last confirmation before the next queue starts.
  beginSave()
  let revision = queued[0].revision
  let result, reason, navigateAfterSave
  const committed = new Map()
  const failed = new Map()
  try {
    do {
      while (queued.length) {
        const entry = queued.shift()
        const key = JSON.stringify([entry.path, entry.ref, entry.targets])
        if (failed.has(key)) {
          entry.refused(failed.get(key))
          continue
        }
        if (committed.get(key) === entry.value) {
          entry.accepted()
          continue
        }
        if (committed.has(key) && committed.get(key) !== entry.base) {
          reason = t("Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut.")
          entry.refused(reason)
          skippedEdits(reason)
          break
        }
        try {
          result = await loadedParameters(() =>
            api(entry.path, {
              revision,
              ref_id: entry.ref,
              value: entry.value,
              confirm_lost_links: !!entry.confirm,
              targets: entry.targets,
            }),
          )
        } catch (error) {
          if (error.code === "loses_links") {
            notify("")
            confirmLoss({ ...entry, revision }, error.text)
            skippedEdits(t("Eine andere Änderung wartet auf eine Antwort"))
            return
          }
          reason = error.text || t("Verbindung unterbrochen")
          entry.refused(reason)
          if (error.code === "refused") {
            failed.set(key, reason)
            continue
          }
          skippedEdits(reason)
          throw error
        }
        revision = own = result.revision
        committed.set(key, entry.value)
        entry.accepted()
      }
      pending = null
      layoutChanged = false
      await reload()
    } while (queued.length || layoutChanged)
    if (!reason && !typed()) navigateAfterSave = deferredLeave
    notify(result ? [result.step, ...result.notes.map((n) => n.text)].join(" · ") : reason)
  } finally {
    root.removeAttribute("aria-busy")
    endSave()
    deferredLeave = null
    saving = writing = false
    if (layoutChanged) redraw()
    skippedEdits(reason || t("Verbindung unterbrochen"))
    flush()
  }
  navigateAfterSave?.()
}
async function edit(path, data, done, text) {
  if (writing || state.busy) {
    notify(state.busy || t("Bitte warten …"))
    return
  }
  writing = true
  editDone = Promise.withResolvers()
  beginSave()
  let saved = false
  const origin = dialog.firstElementChild
  try {
    const result = await api(
      path,
      path === "links/apply" ? { token: data.token } : { revision: state.revision, ...data },
    )
    pending = null
    saved = true
    own = state.revision = result.revision
    done?.()
    // Another dialog may have been opened meanwhile. It stays, unless it is outdated now.
    if (dialog.firstElementChild === origin || dialog.revisionBound) close()
    // Going elsewhere meanwhile must not leave the page with the old state.
    while ((await reload()) === false && !filesOpen);
    notify([text ?? result.step, ...result.notes.map((n) => n.text)].join(" · "))
    return result
  } finally {
    endSave(saved ? null : origin)
    writing = false
    editDone.resolve()
    editDone = null
    flush()
  }
}
function flush() {
  if (pending) {
    const event = pending
    pending = null
    handle(event)
  }
}
let refreshTimer
function handle(event) {
  if (event.kind === "files") return refreshFiles()
  if (opening && event.kind === "busy" && event.step) return showProgress(event)
  if (writing) {
    pending = event
    return
  }
  if (event.kind === "message") return notify(event.text)
  clearTimeout(refreshTimer)
  refreshTimer = setTimeout(() => {
    if (writing) {
      pending = event
      return
    }
    const changed = state?.revision !== event.revision && event.revision > own
    if (!changed && event.kind === "changed" && !state?.busy && filesOpen) return
    reload(changed && event.kind === "changed")
  }, 160)
}
let retry,
  reconnect,
  signedOut = false
// The HA panel replaces the document after renewal. Its same-origin iframe
// survives. Hand off this tab's draft once, in memory only, never via storage,
// URL or postMessage. Never replay a form submission.
const frame = window.frameElement
const handoff = Symbol.for("xknx-editor.concept.renew")
let resume = frame?.[handoff]?.path === location.pathname ? frame[handoff] : null
if (frame) delete frame[handoff]
window.addEventListener("beforeunload", (event) => {
  if ((signedOut && frame) || !(root.querySelector(draftSelector) || typed())) return
  event.preventDefault()
  event.returnValue = true
})
window.addEventListener("pagehide", () => {
  if (!signedOut || !frame || !state) return
  remember()
  const fields = [...root.querySelectorAll(".param [data-ref-id]")]
    .filter((x) => x.closest(".param").querySelector(".draft:not([hidden])"))
    .map((x) => ({
      pane: +x.closest(".work").dataset.pane,
      ref: x.dataset.refId,
      base: x.base,
      value: x.read(),
      text: x.text(),
    }))
  const draft = {
    path: location.pathname,
    file: state.file,
    panes: structuredClone(panes),
    active,
    fields,
    title: dialog.querySelector("h2")?.textContent,
    text: dialog.querySelector("input")?.value,
    building: dialog.querySelector("form")?.buildingDraft?.(),
    details: dialog.querySelector("form")?.draft?.(),
  }
  frame[handoff] = draft
  parent.setTimeout(() => {
    if (frame[handoff] === draft) delete frame[handoff]
  }, 30000)
})
function restoreDraft() {
  if (!resume) return
  const draft = resume
  resume = null
  const work = root.querySelectorAll(".work")
  function restore(input, value) {
    if (!input) return
    input.value = value
    input.dispatchEvent(new Event("input"))
  }
  for (const field of draft.fields) {
    const pane = work[field.pane]
    if (pane)
      [...pane.querySelectorAll("[data-ref-id]")]
        .find((x) => x.dataset.refId === field.ref)
        ?.restore(field.value, field.base, field.text)
  }
  if (draft.building) {
    const pane = panes[active]
    const before = generation
    restoreBuilding(
      { state, tree, ...editContext(pane), current: () => before === generation },
      draft.building,
    )
  } else if (draft.details) {
    work[active]?.querySelector(".hero .sq")?.click()
    dialog.querySelector("form")?.restore?.(draft.details)
  } else if (draft.text != null) {
    if (draft.title === t("Neues Projekt")) create()
    else if (draft.title === t("Suche")) search()
    restore(dialog.querySelector("input"), draft.text)
  }
  notify(t("Verbindung wiederhergestellt"))
}
function reloadInterface() {
  // A stale tab can outlive a switch to Classic. Limit automatic reloads,
  // even when a proxy keeps serving HTML in place of the API.
  const key = "concept-interface:" + location.pathname
  try {
    const attempts = JSON.parse(sessionStorage.getItem(key) || "[]").filter((x) => Date.now() - x < 600000)
    if (attempts.length < 3) {
      sessionStorage.setItem(key, JSON.stringify([...attempts, Date.now()]))
      location.reload()
      return
    }
  } catch {}
  notify(t("Oberfläche nicht erreichbar. Bitte Seite neu laden."), true)
}
function lost(reason) {
  if (reason === "offline" && retry) return
  clearTimeout(retry)
  if (reason === "interface") return reloadInterface()
  if (reason === "expired") {
    notify(t("Anmeldung abgelaufen. Änderung nicht gespeichert."), true)
    if (!signedOut && parent !== window)
      parent.postMessage({ type: "xknx_editor/signed_out" }, location.origin)
    signedOut = true
  } else if (!signedOut) notify(t("Verbindung unterbrochen"), true)
  // Probe only reads. Retrying a POST could repeat a successful edit.
  retry = setTimeout(async () => {
    retry = null
    const s = await api("state")
    signedOut = false
    notify(t("Verbindung wiederhergestellt"))
    if (
      !state ||
      s.file !== state.file ||
      s.busy !== state.busy ||
      s.revision !== state.revision ||
      !root.querySelector(".inner") ||
      root.querySelector(".work:not(:has(.inner))")
    )
      await reload(!!state && state.revision !== s.revision)
  }, 1500)
}
function listen() {
  const socket = new WebSocket(new URL("api/events", document.baseURI))
  socket.onmessage = (e) => handle(JSON.parse(e.data))
  socket.onclose = () => {
    lost("offline")
    clearTimeout(reconnect)
    reconnect = setTimeout(listen, 1000)
  }
}
window.addEventListener("unhandledrejection", (event) => {
  const e = event.reason
  if (e instanceof TransportError) {
    event.preventDefault()
    lost(e.reason)
    return
  }
  if (!e?.code) return
  if (e.code === "stale" || e.code === "no_project") reload(true)
  else if (!panes.length && !filesOpen && !dialog.open) {
    replace(
      hint(e.text),
      button(t("Erneut laden"), "undo", () => reload(), "outline"),
    )
  } else if (e.code === "refused") {
    notify(e.text)
    if (!dialog.open && !filesOpen) redraw()
  } else notify(e.text || t("Verbindung unterbrochen"))
  event.preventDefault()
})
replace(hint("…"))
listen()
reload()

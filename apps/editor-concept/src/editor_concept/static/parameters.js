import { helper, toggleHelp } from "./help.js"
import { button, close, dialog, el, hint, input, notify, pic, pop, row, tool } from "./ui.js"
import { t } from "./words.js"

const productLoading = ["Loading product data…", "Produktdaten werden geladen…"]
// The contract uses "refused" for both transient product loading and invalid values.
// Retry only explicit loading responses. A lost POST response is never replayed.
export async function loadedParameters(send, current = () => true) {
  for (let attempt = 0; ; attempt++) {
    try {
      const result = await send()
      if (!result.card || result.card.loaded || !productLoading.includes(result.card.problem)) return result
      // Partially loaded device cards use a successful response.
      if (attempt >= 30 || !current()) return result
    } catch (error) {
      if (
        error.code !== "refused" ||
        !["Parameters loading.", "Parameter werden geladen.", ...productLoading].includes(error.text) ||
        !current() ||
        attempt >= 30
      )
        throw error
    }
    notify(t("Parameter werden geladen …"))
    await new Promise((resolve) => setTimeout(resolve, Math.min(500, 80 * (attempt + 1))))
    if (!current()) return null
  }
}

const off = new Set(
  "aus|off|nein|no|inaktiv|nicht aktiv|inactive|not active|deaktiviert|nicht aktiviert|deactivated|not activated|disabled".split(
    "|",
  ),
)
const on = new Set("an|ein|on|ja|yes|aktiv|active|aktiviert|activated|enabled".split("|"))
// The values of a choice that only says off and on, in this order.
function pair({ kind, value, choices }) {
  if (kind === "check") return value === "true" || value === "false" ? ["false", "true"] : ["0", "1"]
  if (choices.length !== 2) return null
  const find = (words) => choices.find((c) => words.has(c.label.trim().toLowerCase()))?.value
  const values = [find(off), find(on)]
  return values.includes(undefined) ? null : values
}
// The only place that decides which control a parameter gets.
export function controlStyle(x) {
  if (x.kind === "number") return x.slider && x.minimum != null && x.maximum != null ? "slider" : "number"
  if (x.kind !== "choice") return x.kind
  const { choices } = x
  // A single choice, or a value that is none of them, needs the list to be seen.
  if (choices.length < 2 || !choices.some((c) => c.value === x.value)) return "select"
  if (pair(x)) return "switch"
  const room = choices.reduce((sum, c) => sum + c.label.length + 3, 0)
  if (x.cell) return choices.length < 4 && room <= 16 ? "segments" : "select"
  if (x.radio) return room <= 110 ? "segments" : "select"
  return choices.length < 5 && room <= 50 ? "segments" : "select"
}

let serial = 0
// Several radio buttons that are one parameter: one stop for the Tab key, one value.
function segments() {
  const group = el("div", "segments")
  const name = "choice" + ++serial
  const radios = () => [...group.querySelectorAll("input")]
  const option = (value, label) => {
    const radio = input("radio", label, value)
    radio.name = name
    return el("label", "", radio, el("span", "", label))
  }
  group.type = "radiogroup"
  group.setAttribute("role", "radiogroup")
  group.reportValidity = () => true
  group.focus = (options) =>
    (radios().find((r) => r.checked && !r.disabled) ?? radios().find((r) => !r.disabled))?.focus(options)
  group.fill = (choices) => group.replaceChildren(...choices.map((c) => option(c.value, c.label)))
  group.read = () => radios().find((r) => r.checked)?.value
  group.put = (value, label) => {
    let radio = radios().find((r) => r.value === value)
    if (!radio) {
      group.append(option(value, label))
      radio = radios().at(-1)
      radio.disabled = true
    }
    radio.checked = true
  }
  return group
}
function list() {
  const control = el("select", "")
  control.fill = (choices) => control.replaceChildren(...choices.map((c) => new Option(c.label, c.value)))
  control.read = () => control.value
  control.put = (value, label) => {
    if (control.value !== value) control.value = value
    if (control.selectedIndex >= 0) return
    // Preserve a withdrawn value for display, without offering it as a new choice.
    const unavailable = new Option(label, value)
    unavailable.disabled = true
    control.add(unavailable)
    control.value = value
  }
  return control
}

const texts = {
  heading: (x) => el("h3", "", x.label),
  ruler: () => el("hr", ""),
  info: (x) => el("p", "remark", x.label),
  note: (x) => el("p", "remark note", pic("info"), el("span", "", x.label)),
  error: (x) => el("p", "remark error", pic("warning"), el("span", "", x.label)),
}
// One parameter with its label, control and draft. In a table or a line with
// several fields ("bare") the headings around it name it.
export function parameter(ctx, x, options = {}) {
  const { style = controlStyle(x), bare = false } = options
  // The button that opens its help: its own one, or one shared by a table.
  const active = x.editable && ["check", "choice", "text", "number"].includes(x.kind)
  const text = () => ({ title: x.label, key: x.help })
  let help = options.help ?? (x.help ? helper(x.ref_id, () => ctx, text, active) : null)
  const own = !options.help && help
  if (texts[x.kind]) {
    const node = texts[x.kind](x)
    if (x.indent) node.classList.add("indent" + x.indent)
    if (own) node.append(own)
    return node
  }
  const name = el("span", "")
  const marker = el("span", "marker")
  marker.setAttribute("role", "img")
  const standard = el("small", "standard")
  standard.id = "standard" + ++serial
  const unit = el("span", "unit")
  const label = el(style === "segments" ? "div" : "label", "name", name, !bare && marker, standard)
  const container = el("div", "")
  function describe() {
    container.className = "param as-" + style + (x.indent && !bare ? " indent" + x.indent : "")
    name.textContent = bare ? (x.unit || x.cell.titled ? "" : x.own_label) : x.label
    // A product can have a default that is none of its choices.
    const unknown = x.kind === "choice" && !x.default
    const standardText = unknown ? "" : t("Standard") + ": " + (x.default || t("leer"))
    marker.hidden = !x.changed
    marker.title = marker.ariaLabel = [t("Weicht vom Standard ab"), standardText].filter(Boolean).join(" · ")
    standard.textContent = x.changed && !bare ? standardText : ""
    label.hidden = bare && !name.textContent
    unit.textContent = x.unit
    if (own) own.describe()
  }
  if (!active) {
    describe()
    container.append(
      el("div", "entry", label, el("div", "control", el("span", "shown", x.shown), unit, bare && marker), own),
    )
    return container
  }
  const check = ["check", "switch"].includes(style),
    choice = x.kind === "choice"
  const control =
    style === "segments"
      ? segments()
      : style === "select"
        ? list()
        : input(check ? "checkbox" : x.kind, x.label)
  if (check) {
    control.read = () => pair(x)[+control.checked]
    control.put = (value) => (control.checked = value === pair(x)[1])
    if (style === "switch") control.setAttribute("role", "switch")
  } else if (!choice) {
    control.read = () => control.value
    control.put = (value) => {
      if (control.value !== value) control.value = value
    }
  }
  const range = style === "slider" && input("range", x.label)
  if (range) {
    // The number field beside it says the same to the keyboard and screen readers.
    range.tabIndex = -1
    range.ariaHidden = "true"
    range.oninput = () => {
      control.value = range.value
      control.oninput()
    }
    range.onchange = () => save()
  }
  const word = el("span", "word")
  word.ariaHidden = "true"
  control.id = "field" + ++serial
  if (label.htmlFor != null) label.htmlFor = control.id
  control.setAttribute("aria-describedby", standard.id)
  if (help) control.setAttribute("aria-keyshortcuts", "F1")
  const status = el("span", "grow")
  const apply = button(t("Übernehmen"), "check", () => save(true), "outline")
  const discard = tool(t("Verwerfen"), "undo", undo)
  apply.tabIndex = discard.tabIndex = -1
  const draft = el("div", "row draft", status, apply, discard)
  const incoming = el("p", "hint project-value")
  incoming.hidden = true
  incoming.setAttribute("role", "status")
  container.append(
    el(
      "div",
      "entry",
      label,
      el("div", "control", range, control, style === "switch" && word, unit, bare && marker),
      own,
    ),
    incoming,
    draft,
  )
  control.dataset.refId = x.ref_id
  control.look = style
  control.kind = x.kind
  control.base = x.value
  control.binding = { ctx, x, help }
  let saved = x.value
  let latest
  let filling = false
  // Labels of all choices seen so far, also of those the product withdrew.
  const labels = new Map()
  const { read } = control
  const set = (value, text) => {
    if (text != null && !labels.has(value)) labels.set(value, text)
    control.put(value, shown(value))
  }
  function shown(value) {
    if (x.kind === "check") return t(["1", "true"].includes(value) ? "Aktiviert" : "Deaktiviert")
    return (choice && labels.get(value)) || value
  }
  function refresh() {
    incoming.hidden = true
    draft.hidden = read() === saved && !latest && !control.failure
    if (draft.hidden) control.base = saved
    status.textContent = [t("Nicht gespeichert"), control.failure, t("Im Projekt") + " · " + shown(saved)]
      .filter(Boolean)
      .join(" · ")
    follow()
  }
  function follow() {
    word.textContent = check ? shown(read()) : ""
    if (range && control.value !== "") range.value = control.value
  }
  function undo() {
    control.failure = ""
    set(saved)
    refresh()
  }
  function submit(value) {
    if (control.closest(".work")?.querySelector(".unavailable")) {
      control.failure = t("Erneut laden")
      refresh()
      return
    }
    if (value === (latest?.value ?? saved)) return
    const entry = {
      control,
      path: "devices/" + ctx.r.id + "/parameters",
      revision: ctx.parameterRevision,
      ref: x.ref_id,
      label: x.label || t("Parameter"),
      base: latest?.value ?? saved,
      value,
      shown: shown(value),
      accepted() {
        if (latest === entry) latest = null
        if (draft.hidden) set(value)
        control.base = saved = value
        control.failure = ""
        refresh()
      },
      refused(reason) {
        if (latest === entry) latest = null
        control.failure = reason
        refresh()
      },
      undo() {
        latest = null
        undo()
      },
    }
    latest = entry
    ctx.enqueue(entry)
  }
  function save(explicit = false) {
    if (draft.hidden || !control.reportValidity()) return
    const value = read()
    if (control.base === saved) return submit(value)
    // Keep keyboard entry moving. Only Apply may interrupt it for confirmation.
    if (!explicit) return
    pop(
      t("Projektwert ersetzen?"),
      hint(x.label),
      hint(t("Im Projekt") + " · " + shown(saved)),
      hint(t("Entwurf") + " · " + shown(value)),
      row(
        button(t("Abbrechen"), null, close, "outline"),
        button(
          t("Ersetzen"),
          "check",
          () => {
            close()
            submit(value)
          },
          "primary",
        ),
      ),
    )
    dialog.revisionBound = true
  }
  function fill() {
    for (const c of x.choices) labels.set(c.value, c.label)
    if (!labels.has(x.value)) labels.set(x.value, x.shown)
    if (!control.fill) return
    filling = true
    const focused = control.contains(document.activeElement)
    control.fill(x.choices)
    if (focused) control.refocus = true
    filling = false
  }
  function configure() {
    describe()
    control.ariaLabel = x.label
    if (!choice) control.placeholder = bare && x.kind === "text" && !x.cell.titled ? x.own_label : ""
    if (x.minimum != null) control.min = x.minimum
    if (x.maximum != null) control.max = x.maximum
    if (x.kind === "text" && x.maximum != null) {
      control.maxLength = x.maximum
      container.classList.toggle("short", x.maximum < 16)
    }
    if (x.kind === "number") {
      control.step = "any"
      control.inputMode = x.decimal ? "decimal" : x.minimum >= 0 ? "numeric" : ""
    }
    if (range) {
      range.min = x.minimum
      range.max = x.maximum
      range.step = x.step || (x.decimal ? (x.maximum - x.minimum) / 100 : 1)
    }
  }
  if (choice) fill()
  configure()
  set(saved)
  refresh()
  container.addEventListener("focusout", (e) => {
    if (!filling && !container.contains(e.relatedTarget) && !incoming.hidden) undo()
  })
  control.oninput = () => {
    control.failure = ""
    refresh()
  }
  if (check || choice) control.onchange = () => save()
  control.onkeydown = (e) => {
    if (e.isComposing) return
    if (x.step && ["ArrowUp", "ArrowDown"].includes(e.key) && !e.ctrlKey && !e.altKey && !e.metaKey) {
      // The step only helps to count. Values between two steps stay allowed.
      e.preventDefault()
      const next = Number(control.value) + (e.key === "ArrowUp" ? x.step : -x.step)
      const value = Math.min(x.maximum ?? Infinity, Math.max(x.minimum ?? -Infinity, next))
      control.value = String(Number(value.toPrecision(12)))
      control.oninput()
    }
    if (e.repeat) return
    if (e.key === "F1" && help) {
      e.preventDefault()
      toggleHelp(ctx, help)
    }
    if (e.key === "Escape") undo()
    if (check || choice) return
    if (e.key === "Enter") e.preventDefault()
    // The browser moves focus on Tab, even during a slow or refused save.
    if (e.key === "Enter" || e.key === "Tab") save()
  }
  control.text = () => shown(read())
  control.restyle = (style) => {
    const next = parameter(ctx, x, { ...options, style })
    container.replaceWith(next)
    return next.querySelector("[data-ref-id]")
  }
  control.adopt = (fresh) => {
    const dirty = !draft.hidden
    const value = read()
    const before = JSON.stringify(x.choices)
    control.binding = fresh.binding
    ;({ ctx, x } = fresh.binding)
    if (!own) help = fresh.binding.help
    if (choice && before !== JSON.stringify(x.choices)) {
      // Moving options can change both selects' values. Restore by value last.
      fill()
      set(value)
      if (control.refocus) control.focus({ preventScroll: true })
      control.refocus = false
    }
    saved = x.value
    configure()
    // Setting even an untouched number loses the browser's selection.
    // Keep its original base until the person edits it or leaves the field.
    if (!dirty && read() !== saved) {
      incoming.textContent = t("Im Projekt") + " · " + shown(saved)
      incoming.hidden = false
      follow()
    } else {
      if (!dirty) set(saved)
      refresh()
    }
  }
  control.restore = (value, base, text) => {
    if (base != null) control.base = base
    set(value, text)
    refresh()
  }
  control.copyDraft = (old) => {
    control.failure = old.failure
    control.restore(old.read(), old.base, old.text())
  }
  return container
}

// All parameters of a page in the product's order, tables and lines included.
export function parameterRows(ctx, { parameters, tables }) {
  const nodes = []
  const built = new Map()
  for (const x of parameters) {
    if (!x.cell) nodes.push(parameter(ctx, x))
    else if (!built.has(x.cell.table)) {
      const cells = parameters.filter((other) => other.cell?.table === x.cell.table)
      const shape = tables[x.cell.table]
      const node = (shape.columns.length ? matrix : line)(ctx, shape, cells)
      built.set(x.cell.table, node)
      nodes.push(node)
    }
  }
  return nodes
}
// One help button for fields that share their text, or none if they differ.
function shared(ctx, ref, title, cells) {
  const fields = cells.filter((x) => x.kind in texts === false)
  const key = fields[0]?.help
  if (!key || fields.length < 2 || fields.some((x) => x.help !== key)) return null
  return helper(ref, () => ctx, () => ({ title, key }))
}
function line(ctx, shape, cells) {
  const [{ label }] = shape.rows
  const help = shared(ctx, "line" + cells[0].cell.table, label, cells)
  // Some products repeat the label of the line in each of its fields.
  const own = (x) => (x.own_label === label ? { ...x, own_label: "" } : x)
  const group = el("div", "control", ...cells.map((x) => parameter(ctx, own(x), { bare: true, help })))
  group.setAttribute("role", "group")
  group.ariaLabel = label
  const indent = cells.find((x) => x.indent)?.indent
  return el(
    "div",
    "fields" + (indent ? " indent" + indent : ""),
    el("div", "entry", el("div", "name", el("span", "", label)), group, help),
  )
}
function matrix(ctx, shape, cells) {
  const table = "table" + cells[0].cell.table
  const of = (part, n) => cells.filter((x) => x.cell[part] === n)
  const all = shared(ctx, table, "", cells)
  const columns = shape.columns.map(
    (title, i) => all ?? shared(ctx, table + "-c" + i, title, of("column", i + 1)),
  )
  const named = shape.rows.some((r) => r.label)
  const titled = shape.columns.some(Boolean)
  const heads = shape.columns.map((title, i) => {
    const th = el("th", "", title, all ? !named && !i && all : columns[i])
    th.scope = "col"
    return th
  })
  const rows = shape.rows.map(({ number, label }) => {
    const th = el("th", "", label)
    th.scope = "row"
    return el(
      "tr",
      "",
      named && th,
      ...shape.columns.map((title, i) => {
        const td = el(
          "td",
          "",
          ...of("row", number)
            .filter((x) => x.cell.column === i + 1)
            .map((x) =>
              parameter(ctx, { ...x, cell: { ...x.cell, titled: true } }, { bare: true, help: columns[i] }),
            ),
        )
        td.dataset.title = title
        return td
      }),
    )
  })
  return el(
    "div",
    "matrix columns" + Math.min(shape.columns.length, 5),
    !titled && all,
    el(
      "table",
      "",
      titled && el("thead", "", el("tr", "", named && el("td", "", all), ...heads)),
      el("tbody", "", ...rows),
    ),
    cells.some((x) => x.changed) &&
      el("p", "legend", el("span", "marker"), t("Weicht vom Standard ab")),
  )
}

const fields = (node) => new Map([...node.querySelectorAll("[data-ref-id]")].map((f) => [f.dataset.refId, f]))
// Do not allow the remaining digits of an interrupted number to start a
// different parameter. The browser continues to handle Tab and focus.
function pauseInput(control) {
  const warning = el(
    "p",
    "notice warning",
    t("Feld gewechselt. Eingabe pausiert bis Tab, Eingabetaste oder Klick."),
  )
  warning.setAttribute("role", "alert")
  control.closest(".param").append(warning)
  const listeners = new AbortController()
  const options = { signal: listeners.signal, capture: true }
  const resume = () => {
    listeners.abort()
    warning.remove()
    control.paused = false
  }
  control.paused = true
  control.addEventListener(
    "keydown",
    (event) => {
      if (event.key === "Tab" || event.key === "Enter") resume()
      else if (!event.ctrlKey && !event.metaKey) event.preventDefault()
    },
    options,
  )
  control.addEventListener("beforeinput", (event) => event.preventDefault(), options)
  for (const name of ["pointerdown", "click", "blur"]) control.addEventListener(name, resume, options)
}
const above = (node, root) => {
  const path = []
  for (; node !== root; node = node.parentElement) path.unshift(node)
  return path
}
export function reconcile(work, next) {
  const inner = work.querySelector(".inner")
  const incoming = fields(next)
  const active = document.activeElement
  let keep, place, successor
  const previous = fields(work)
  for (const item of work.querySelectorAll(".unsaved, .skipped")) next.prepend(item)
  for (const [key, old] of previous) {
    let fresh = incoming.get(key)
    const param = old.closest(".param")
    const dirty = param.querySelector(".draft:not([hidden])")
    // Several elements can belong to one parameter: radio buttons, a slider.
    const here = param.contains(active)
    if ((here || dirty) && old.kind === "choice" && fresh?.kind === "choice" && old.look !== fresh.look) {
      // Other choices can ask for another control. Nobody loses the one in use,
      // and only a list can show a draft that is no choice any more.
      fresh = fresh.restyle(here && old.look !== "switch" ? old.look : "select")
      incoming.set(key, fresh)
    }
    if (!fresh || old.kind !== fresh.kind) {
      if (here) {
        successor = [...incoming.values()][[...previous.keys()].indexOf(key)]
        if (successor && (dirty || old.paused)) pauseInput(successor)
      }
      if (dirty) {
        const item = el(
          "div",
          "row draft unsaved",
          el(
            "span",
            "grow",
            [
              t("Nicht gespeichert"),
              old.ariaLabel,
              old.text(),
              here && ["number", "text"].includes(old.type) && t("Eingabe unvollständig"),
              old.failure,
            ]
              .filter(Boolean)
              .join(" · "),
          ),
          tool(t("Verwerfen"), "undo", () => item.remove()),
        )
        next.prepend(item)
      }
      continue
    }
    if (here && old.look === fresh.look) {
      const from = above(param, inner)
      const to = above(fresh.closest(".param"), next)
      if (from.map((n) => n.tagName).join() === to.map((n) => n.tagName).join()) {
        // Never detach a focused editor. Number inputs expose no selection offsets.
        old.adopt(fresh)
        keep = from
        place = to
        continue
      }
    }
    if (dirty) fresh.copyDraft(old)
    if (here && old.paused) pauseInput(fresh)
  }
  if (!keep) {
    work.replaceChildren(next)
    return successor
  }
  // Put everything new around the kept editor, from the page down to its table cell.
  let from = next,
    to = inner
  keep.forEach((node, i) => {
    for (const other of [...to.childNodes]) if (other !== node) other.remove()
    while (from.firstChild !== place[i]) to.insertBefore(from.firstChild, node)
    place[i].remove()
    to.append(...from.childNodes)
    if (i < keep.length - 1) node.className = place[i].className
    from = place[i]
    to = node
  })
}
// Show a parameter that was searched for, ready to be changed.
export function reveal(work, route) {
  const ref = route.find
  delete route.find
  const found = fields(work).get(ref)
  if (!found) return
  const param = found.closest(".param")
  param.classList.add("found")
  param.scrollIntoView({ block: "center" })
  found.focus({ preventScroll: true })
}
// The parameter that has the focus, whichever of its elements that is.
export const parameterRef = (node) =>
  node?.matches("button")
    ? undefined
    : node?.closest(".param")?.querySelector("[data-ref-id]")?.dataset.refId

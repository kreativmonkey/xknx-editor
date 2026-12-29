import { button, close, dialog, el, field, hint, input, pop, row, select, tool, notify } from "./ui.js"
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

export function parameter(ctx, x) {
  if (x.kind === "heading") return el("h3", "", x.label)
  const label = x.label + (x.changed ? " •" : "") + (x.unit ? " (" + x.unit + ")" : "")
  if (!x.editable || !["check", "choice", "text", "number"].includes(x.kind))
    return el("div", "param", field(label, el("span", "", x.shown)), x.help && hint(x.help))
  const check = x.kind === "check",
    choice = x.kind === "choice"
  const control = choice
    ? select(
        x.label,
        x.choices.map((c) => [c.value, c.label]),
        x.value,
        () => save(),
      )
    : input(check ? "checkbox" : x.kind, x.label, x.value)
  const status = el("span", "grow")
  const apply = button(t("Übernehmen"), "check", () => save(true), "outline")
  const discard = tool(t("Verwerfen"), "undo", undo)
  apply.tabIndex = discard.tabIndex = -1
  const draft = el("div", "row draft", status, apply, discard)
  const incoming = el("p", "hint project-value")
  incoming.hidden = true
  incoming.setAttribute("role", "status")
  const container = el("div", "param", field(label, control), incoming, draft, x.help && hint(x.help))
  control.dataset.refId = x.ref_id
  control.base = x.value
  control.binding = { ctx, x }
  let saved = x.value
  let latest
  const read = () => (check ? (control.checked ? "1" : "0") : control.value)
  function set(value, label = x.shown) {
    if (check) control.checked = ["1", "true"].includes(value)
    else if (control.value !== value) control.value = value
    if (choice && control.selectedIndex < 0) {
      // Preserve a withdrawn value for display, without offering it as a new choice.
      const unavailable = new Option(label, value)
      unavailable.disabled = true
      control.add(unavailable)
      control.value = value
    }
  }
  function shown(value) {
    if (check) return t(["1", "true"].includes(value) ? "Aktiviert" : "Deaktiviert")
    if (!choice) return value
    return [...control.options].find((option) => option.value === value)?.text ?? value
  }
  function refresh() {
    incoming.hidden = true
    draft.hidden = read() === saved && !latest && !control.failure
    if (draft.hidden) control.base = saved
    status.textContent = [t("Nicht gespeichert"), control.failure, t("Im Projekt") + " · " + shown(saved)]
      .filter(Boolean)
      .join(" · ")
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
  function configure() {
    if (x.minimum != null) control.min = x.minimum
    if (x.maximum != null) control.max = x.maximum
    if (x.kind === "text" && x.maximum != null) control.maxLength = x.maximum
    if (x.kind === "number") control.step = "any"
  }
  configure()
  set(saved)
  refresh()
  control.onblur = () => {
    if (!incoming.hidden) undo()
  }
  control.oninput = () => {
    control.failure = ""
    refresh()
  }
  if (check) control.onchange = () => save()
  control.onkeydown = (e) => {
    if (e.isComposing || e.repeat) return
    if (e.key === "Escape") undo()
    if (check || choice) return
    if (e.key === "Enter") e.preventDefault()
    // The browser moves focus on Tab, even during a slow or refused save.
    if (e.key === "Enter" || e.key === "Tab") save()
  }
  control.adopt = (fresh) => {
    const dirty = !draft.hidden
    if (choice && JSON.stringify(x.choices) !== JSON.stringify(fresh.binding.x.choices)) {
      // Moving options can change both selects' values. Restore by value last.
      const value = control.value
      const label = control.selectedOptions[0]?.text ?? value
      control.replaceChildren(...fresh.querySelectorAll("option:enabled"))
      set(value, label)
    }
    control.binding = fresh.binding
    ;({ ctx, x } = fresh.binding)
    saved = x.value
    configure()
    // Setting even an untouched number loses the browser's selection.
    // Keep its original base until the person edits it or leaves the field.
    if (!dirty && read() !== saved) {
      incoming.textContent = t("Im Projekt") + " · " + shown(saved)
      incoming.hidden = false
    } else {
      if (!dirty) set(saved)
      refresh()
    }
    control.closest("label").firstChild.textContent = fresh.closest("label").firstChild.textContent
  }
  control.copyDraft = (old) => {
    control.base = old.base
    control.failure = old.failure
    set(check ? (old.checked ? "1" : "0") : old.value, old.selectedOptions?.[0]?.text)
    refresh()
  }
  return container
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
export function reconcile(work, next) {
  const inner = work.querySelector(".inner")
  const incoming = fields(next)
  const active = document.activeElement
  let anchor, replacement, successor
  const previous = fields(work)
  for (const item of work.querySelectorAll(".unsaved, .skipped")) next.prepend(item)
  for (const [key, old] of previous) {
    const fresh = incoming.get(key)
    const dirty = old.closest(".param").querySelector(".draft:not([hidden])")
    if (!fresh || old.type !== fresh.type) {
      if (old === active) {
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
              old.type === "checkbox" ? String(old.checked) : old.value,
              old === active && ["number", "text"].includes(old.type) && t("Eingabe unvollständig"),
              old.failure,
            ]
              .filter(Boolean)
              .join(" · "),
          ),
          tool(t("Verwerfen"), "undo", () => item.remove()),
        )
        next.prepend(item)
      }
    } else if (old === active) {
      // Never detach a focused editor. Number inputs expose no selection offsets.
      old.adopt(fresh)
      anchor = old.closest(".param")
      replacement = fresh.closest(".param")
    } else if (dirty) fresh.copyDraft(old)
  }
  if (!anchor) {
    work.replaceChildren(next)
    return successor
  }
  for (const node of [...inner.children]) if (node !== anchor) node.remove()
  while (next.firstChild !== replacement) inner.insertBefore(next.firstChild, anchor)
  replacement.remove()
  inner.append(...next.childNodes)
}

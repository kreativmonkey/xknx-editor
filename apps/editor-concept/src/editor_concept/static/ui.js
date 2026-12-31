import { icon } from "./art.js"
import { t } from "./words.js"

// Only local SVG templates go through the HTML parser. Strings from the API
// always become text nodes, even in buttons, select options and messages.
export function el(tag, cls, ...children) {
  const node = document.createElement(tag)
  node.className = cls
  node.append(...children.flat().filter((x) => x != null && x !== false))
  return node
}
export function image(svg) {
  const template = document.createElement("template")
  template.innerHTML = svg
  return template.content
}
export const pic = (name) => image(icon(name))
export const deviceNames = {
  button: "Taster",
  presence: "Präsenz- oder Bewegungsmelder",
  switch: "Schaltaktor",
  blind: "Jalousieaktor",
  dimmer: "Dimmer oder DALI",
  climate: "Heizung oder Klima",
  weather: "Wetterstation",
  system: "Systemgerät",
}
export function deviceSymbol(kind) {
  const known = Object.hasOwn(deviceNames, kind)
  const symbol = pic(known ? kind : "chip").firstElementChild
  symbol.classList.add("device-" + (known ? kind : "unknown"))
  return symbol
}
export function showDevice(button, kind) {
  button.ariaDescription = Object.hasOwn(deviceNames, kind) ? t(deviceNames[kind]) : null
  const symbol = deviceSymbol(kind)
  if (button.classList.contains("face")) symbol.classList.add("hardware")
  button.querySelector("svg")?.remove()
  button.prepend(symbol)
}
export const row = (...xs) => el("div", "row", ...xs)
export const hint = (text) => el("p", "hint", text)
export const title = (text, ...actions) => el("div", "heading", el("h2", "grow", text), ...actions)
export function button(text, symbol, fn, cls = "", compact = false) {
  const b = el("button", cls, symbol && pic(symbol), !compact && text)
  b.type = "button"
  b.title = text
  b.ariaLabel = text
  b.disabled = !fn
  b.onclick = fn
  return b
}
export const tool = (text, symbol, fn, cls = "") => button(text, symbol, fn, "sq " + cls, true)
// Keep the popover with its trigger so a pane redraw removes both. The
// native invoker handles light dismissal, Escape and a second button click.
export function actionMenu(label, entries, icon) {
  const trigger = icon ? button(label, icon, null, "outline") : tool(label, "more", null)
  trigger.disabled = false
  trigger.ariaHasPopup = "menu"
  trigger.ariaExpanded = "false"
  const menu = el("div", "actionMenu")
  if (icon) menu.classList.add("matchTrigger")
  menu.popover = "auto"
  menu.role = "menu"
  menu.ariaLabelledByElements = [trigger]
  trigger.popoverTargetElement = menu
  const items = entries.map(([text, icon, run, reason]) => {
    const choice = button(text, icon, () => {
      menu.hidePopover()
      trigger.focus({ preventScroll: true })
      run()
    })
    if (reason) {
      choice.disabled = true
      choice.title = reason
      choice.append(el("small", "", reason))
    }
    choice.role = "menuitem"
    choice.tabIndex = -1
    return choice
  })
  items[0].autofocus = true
  menu.onbeforetoggle = (event) => {
    const open = event.newState === "open"
    // A resize event queued before opening may arrive after it.
    menu.viewport = innerWidth + "/" + innerHeight
    trigger.ariaExpanded = String(open)
    if (!open && menu.contains(document.activeElement)) trigger.focus({ preventScroll: true })
    menu.replaceChildren(...(open ? items : []))
  }
  menu.onkeydown = (event) => {
    if (event.key === "Escape") {
      event.stopPropagation()
      event.preventDefault()
      menu.hidePopover()
      trigger.focus({ preventScroll: true })
      return
    }
    const enabled = items.filter((b) => !b.disabled)
    const i = enabled.indexOf(event.target)
    if (event.key === "Tab") {
      menu.hidePopover()
      return
    }
    const next = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: enabled.length - 1 }[event.key]
    if (next == null) return
    event.preventDefault()
    enabled[(next + enabled.length) % enabled.length].focus()
  }
  return [trigger, menu]
}
function dismissMenus(event) {
  for (const menu of document.querySelectorAll(".actionMenu:popover-open"))
    if (event.type === "resize" ? menu.viewport !== innerWidth + "/" + innerHeight : event.target.contains(menu)) menu.hidePopover()
}
document.addEventListener("scroll", dismissMenus, true)
window.addEventListener("resize", dismissMenus)

export function item(text, sub, symbol, fn, additional) {
  const b = button([text, additional, sub].filter(Boolean).join(" · "), null, fn, "option", true)
  b.append(
    el("span", "tile", pic(symbol)),
    el("span", "grow", el("b", "", text), additional && el("small", "additional", additional), el("small", "", sub)),
    pic("right"),
  )
  return b
}
export function input(type, label, value = "") {
  const node = Object.assign(el("input", ""), { type, value, ariaLabel: label, placeholder: label })
  node.initial = node.value
  return node
}
export function select(label, options, value, change) {
  const s = el("select", "")
  s.ariaLabel = label
  for (const [id, text] of options) s.add(new Option(text, String(id)))
  s.value = String(value)
  s.initial = s.value
  s.onchange = () => change(s.value)
  return s
}
export const field = (label, control) => el("label", "field", label, control)
export const dialog = document.querySelector("dialog")
export const close = () => dialog.close()
// A dialog opened from another one leads back there: "back" is set after pop(),
// as is "entered" for what was typed earlier and isn't applied yet.
const dismiss = () => (dialog.back ? dialog.back() : close())
dialog.addEventListener("cancel", (e) => {
  if (!dialog.back) return
  e.preventDefault()
  dialog.back()
})
export function pop(text, ...body) {
  dialog.revisionBound = dialog.entered = false
  dialog.back = null
  dialog.restoreFocus = null
  dispose(dialog)
  dialog.replaceChildren(title(text, tool(t("Schließen"), "close", dismiss)), ...body.filter(Boolean))
  dialog.querySelector("h2").id = "popTitle"
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
  mount(dialog)
  ;(dialog.querySelector("input,select") || dialog.querySelector("button"))?.focus({ preventScroll: true })
}
// Press and release on the backdrop close the dialog like Escape. Its padding
// belongs to it, and selecting text may end outside. Clicks from the keyboard
// have no press, and the second one of a double click belongs to the opener.
let pressed = false
function outside(e) {
  const box = dialog.getBoundingClientRect()
  return (
    e.target === dialog &&
    (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)
  )
}
dialog.addEventListener("pointerdown", (e) => (pressed = outside(e)))
dialog.addEventListener("click", (e) => {
  const leaving = pressed && e.detail === 1 && outside(e)
  pressed = false
  if (!leaving) return
  if (dialog.back || !keepsTyped()) dismiss()
})
export const typed = () =>
  (dialog.open && dialog.entered) ||
  [...dialog.querySelectorAll("input:not([type=search],[type=checkbox]),select,textarea")].some(
    (x) => x.value !== x.initial,
  )
// Whether the dialog has to stay for what was typed into it; if so, says why.
export function keepsTyped() {
  if (!typed()) return false
  notify(t("Eingabe nicht gespeichert. Zum Verwerfen „Schließen“ wählen."))
  return true
}
const statusMessage = document.querySelector(".message")
let timer
export function notify(text, sticky = false) {
  clearTimeout(timer)
  const message = statusMessage
  ;(dialog.open ? dialog : document.body).append(message)
  message.textContent = text
  if (!sticky) timer = setTimeout(() => (message.textContent = ""), 4800)
}
dialog.addEventListener("close", () => {
  if (!dialog.open) {
    dispose(dialog)
    const message = dialog.querySelector(".message")
    if (message) document.body.append(message)
    dialog.replaceChildren()
    dialog.restoreFocus?.()
    dialog.restoreFocus = null
  }
})

export class TransportError extends Error {
  constructor(reason) {
    super(reason)
    this.reason = reason
  }
}
export async function api(path, body, method = "POST", signal) {
  const upload = body instanceof FormData
  const response = await fetch(
    "api/" + path,
    body === undefined
      ? { cache: "no-store" }
      : {
          method,
          signal,
          headers: upload ? {} : { "Content-Type": "application/json" },
          body: upload ? body : JSON.stringify(body),
        },
  ).catch(() => {
    throw new TransportError("offline")
  })
  const json = response.headers.get("content-type")?.split(";")[0].trim().toLowerCase() === "application/json"
  if ([401, 403].includes(response.status)) throw new TransportError("expired")
  if (path === "state" && (response.status === 404 || (response.ok && !json)))
    throw new TransportError("interface")
  if ([502, 503, 504].includes(response.status)) throw new TransportError("offline")
  function invalidResponse(error) {
    if (error instanceof TypeError) throw new TransportError("offline")
    if (path === "links/preview" && response.status >= 400 && response.status < 500)
      throw Object.assign(new Error(), {
        code: "refused",
        text: t("Vorschau abgelehnt") + " (" + response.status + ")",
      })
    throw Object.assign(new Error(), {
      code: "refused",
      text: t("Ungültige Antwort") + " (" + response.status + ")",
    })
  }
  if (!json) {
    if (!response.ok && response.headers.get("content-type")?.startsWith("text/plain")) {
      const text = await response.text().catch(invalidResponse)
      if (text) throw Object.assign(new Error(text), { code: "refused", text })
    }
    invalidResponse()
  }
  const result = await response.json().catch(invalidResponse)
  if (!response.ok) {
    if (!result?.error?.code) invalidResponse()
    throw Object.assign(new Error(result.error.text), result.error)
  }
  return result
}

// Use intrinsic spacer heights so virtualization works under style-src 'self'.
// Keep overlapping rows (and their keyboard focus) when the window moves.
export function windowed(source, rowHeight, render, cls = "", columns = () => 1, draw = null) {
  if (typeof source !== "function" && !source.length) return hint(t("Keine Einträge"))
  const box = el("div", "window")
  const spacer = () => document.createElementNS("http://www.w3.org/2000/svg", "svg")
  const before = spacer(),
    after = spacer()
  const rows = el("div", cls)
  box.append(before, rows, after)
  box.mount = () => {
    const scroller = box.closest(".scroll,.work,dialog")
    const buffer = 2
    let first = -1,
      last = -1,
      width = -1,
      visible = ""
    function update() {
      const rect = box.getBoundingClientRect()
      const view = scroller.getBoundingClientRect()
      const height = typeof rowHeight === "function" ? rowHeight(rect.width) : rowHeight
      const cols = columns(rect.width)
      const items = typeof source === "function" ? source(rect.width) : source
      const total = Math.ceil(items.length / cols)
      const start = Math.max(0, Math.min(total - 1, Math.floor((view.top - rect.top) / height) - buffer))
      const end = Math.min(total, Math.max(start + 1, Math.ceil((view.bottom - rect.top) / height) + buffer))
      const low = Math.floor((view.top - rect.top) / height)
      const high = Math.ceil((view.bottom - rect.top) / height)
      if (first === start && last === end && width === rect.width && (!draw || visible === low + ":" + high))
        return
      visible = low + ":" + high
      rows.querySelector(".wires")?.remove()
      if (width !== rect.width) rows.replaceChildren()
      first = start
      last = end
      width = rect.width
      before.setAttribute("height", start * height)
      after.setAttribute("height", (total - end) * height)
      for (const child of [...rows.children]) {
        if (+child.dataset.index < start || +child.dataset.index >= end) child.remove()
      }
      for (let i = start; i < end; i++) {
        const child = rows.children[i - start]
        if (child && +child.dataset.index === i) continue
        const line = el("div", "line")
        line.dataset.index = i
        line.classList.add("h" + height)
        for (let j = i * cols; j < Math.min(items.length, (i + 1) * cols); j++)
          line.append(render(items[j], j))
        rows.insertBefore(line, child || null)
      }
      draw?.(rows, low, high)
    }
    const observer = new ResizeObserver(update)
    observer.observe(scroller)
    observer.observe(box)
    scroller.addEventListener("scroll", update)
    box.dispose = () => {
      observer.disconnect()
      scroller.removeEventListener("scroll", update)
    }
    update()
  }
  return box
}
export function mount(root) {
  root.querySelectorAll(".window, .pages, .board").forEach((box) => box.mount())
}
export function dispose(root) {
  root.querySelectorAll(".window").forEach((box) => box.dispose?.())
}

function containsWords(text, part) {
  // Unlike a regex word boundary, an umlaut also continues a word.
  for (let at = text.indexOf(part); at !== -1; at = text.indexOf(part, at + 1)) {
    if (!/[\p{L}\p{N}]$/u.test(text.slice(0, at)) && !/^[\p{L}\p{N}]/u.test(text.slice(at + part.length)))
      return true
  }
  return false
}
export function deviceLabel(n, shown, fallback = t("Ohne Namen")) {
  const parts = shown.map((key) => (n[key] ?? (key === "device_name" ? n.name : ""))?.trim() || "")
  const lower = parts.map((part) => part.toLowerCase())
  const unique = parts.filter((part, i) => {
    if (!part) return false
    if (shown[i] === "address") return true
    return !lower.some((other, j) => (other === lower[i] ? j < i : containsWords(other, lower[i])))
  })
  return unique.join(" ") || fallback
}

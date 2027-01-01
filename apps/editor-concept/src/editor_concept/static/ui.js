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
// The trigger belongs to a view. Keep the open menu outside the panes so a
// refresh between pointer down and pointer up doesn't remove the pressed item.
const menu = el("div", "actionMenu")
menu.popover = "auto"
menu.role = "menu"
document.body.append(menu)
let opener
export const menuOpen = () => menu.matches(":popover-open")
export function closeMenu() {
  if (menuOpen()) menu.hidePopover()
}
export function actionMenu(label, entries, { icon, subject, current }) {
  const trigger = icon ? button(label, icon, open, "outline") : tool(label, "more", open)
  trigger.ariaHasPopup = "menu"
  trigger.ariaExpanded = "false"
  trigger.popoverTargetElement = menu
  trigger.openAt = (event) => {
    closeMenu()
    trigger.click()
    if (!menuOpen() || (!event.clientX && !event.clientY)) return
    menu.dataset.x = Math.max(6, Math.min(event.clientX, innerWidth - menu.offsetWidth - 6))
    menu.dataset.y = Math.max(6, Math.min(event.clientY, innerHeight - menu.offsetHeight - 6))
  }
  trigger.actions = entries
  trigger.current = current
  trigger.subject = subject
  function open() {
    if (opener === trigger) return // The native invoker toggles it closed.
    closeMenu()
    menu.route = trigger.closest(".pane")?.route
    menu.subject = subject()
    menu.viewport = [innerWidth, innerHeight]
    menu.classList.toggle("matchTrigger", !!icon)
    bindMenu(trigger)
  }
  return trigger
}

function sameTarget(trigger) {
  return trigger.isConnected && trigger.current() && trigger.subject() === menu.subject
}

function bindMenu(trigger) {
  opener = trigger
  trigger.ariaExpanded = "true"
  menu.ariaLabelledByElements = [trigger]
  const scroller = trigger.closest(".work, .side")
  menu.scrollOrigin = [scroller.scrollLeft, scroller.scrollTop]
  // Product data can enable copying while Remove is focused. Match by
  // command, never by position, and use the fresh view's callbacks.
  const remaining = new Map(Array.from(menu.children, (b) => [b.ariaLabel, b]))
  for (const [i, [text, icon, run, reason]] of trigger.actions.entries()) {
    const item = remaining.get(text) || button(text, icon, null)
    remaining.delete(text)
    item.onclick = () => {
      if (trigger !== opener || !sameTarget(trigger)) return closeMenu()
      closeMenu()
      trigger.focus({ preventScroll: true })
      run()
    }
    item.disabled = !!reason
    item.title = reason || text
    if (reason && !item.querySelector("small")) item.append(el("small", "", reason))
    if (!reason) item.querySelector("small")?.remove()
    item.role = "menuitem"
    item.tabIndex = -1
    item.autofocus = i === 0
    if (menu.children[i] !== item) menu.insertBefore(item, menu.children[i] || null)
  }
  for (const item of remaining.values()) item.remove()
}

// Called after the new views are mounted and their scroll positions restored.
export function refreshMenu() {
  if (!menuOpen()) return
  const triggers = document.querySelectorAll('button[aria-haspopup="menu"]')
  const next = [...triggers].find((b) => b.closest(".pane")?.route === menu.route && sameTarget(b))
  if (!next) return closeMenu()
  bindMenu(next)
  if (!menu.contains(document.activeElement)) menu.querySelector(":enabled")?.focus({ preventScroll: true })
}
menu.onbeforetoggle = (event) => {
  if (event.newState === "open") return
  delete menu.dataset.x
  delete menu.dataset.y
  opener.ariaExpanded = "false"
  if (menu.contains(document.activeElement)) opener.focus({ preventScroll: true })
  menu.replaceChildren()
  menu.ariaLabelledByElements = []
  opener = menu.route = null
}
menu.onkeydown = (event) => {
  if (event.key === "Escape" || event.key === "Tab") {
    if (event.key === "Escape") {
      event.stopPropagation()
      event.preventDefault()
    }
    closeMenu()
    return
  }
  const enabled = [...menu.querySelectorAll(":enabled")]
  if (!enabled.length) return
  const i = enabled.indexOf(event.target)
  const next = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: enabled.length - 1 }[event.key]
  if (next == null) return
  event.preventDefault()
  enabled[(next + enabled.length) % enabled.length].focus()
}
document.addEventListener("scroll", ({ target }) => {
  if (!opener || target !== opener.closest(".work, .side")) return
  if (target.scrollLeft !== menu.scrollOrigin[0] || target.scrollTop !== menu.scrollOrigin[1]) closeMenu()
}, true)
window.addEventListener("resize", () => {
  if (opener && (menu.viewport[0] !== innerWidth || menu.viewport[1] !== innerHeight)) closeMenu()
})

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
export const mac = /Mac|iPhone|iPad/.test(navigator.platform)
export const findKeys = mac ? "⌘K" : "Ctrl K"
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

import { t } from "./words.js"
import { el } from "./ui.js"

// Everything about entries that needs a look or an answer stands in one bar over
// the edge of the pane. It takes no space, so that no control ever moves away
// from the pointer because of typing or saving.
export function bar(node) {
  const pane = node.closest(".pane")
  let found = pane.querySelector(":scope > .pending")
  if (!found) pane.append((found = el("div", "pending")))
  return found
}
// New entries go on top, where they move none of the others. For a moment they let
// clicks through: those were meant for the control below.
export function raise(node, item) {
  const box = bar(node)
  item.classList.add("fresh")
  setTimeout(() => item.classList.remove("fresh"), 350)
  box.prepend(item)
  place(box)
}
// Never cover the field that is being edited.
function place(box) {
  box.classList.remove("up")
  const field = document.activeElement.closest(".param")
  if (field && box.parentElement.contains(field))
    box.classList.toggle("up", field.getBoundingClientRect().bottom > box.getBoundingClientRect().top)
}
const planned = new WeakSet()
// Show the lines of all fields that ask for one, once the event at hand is over.
export function plan(node) {
  const pane = node.closest(".pane")
  if (!pane || planned.has(pane)) return
  planned.add(pane)
  setTimeout(() => {
    planned.delete(pane)
    const lines = [...pane.querySelectorAll("[data-ref-id]")].map((field) => field.line?.()).filter(Boolean)
    const box = lines.length ? bar(pane) : pane.querySelector(":scope > .pending")
    for (const old of box?.querySelectorAll(":scope > .answer") ?? []) if (!lines.includes(old)) old.remove()
    for (const line of lines.reverse()) if (line.parentElement !== box) raise(box, line)
    if (box) place(box)
    if (!timer) updateStatus()
  })
}

// Both the project button and the start page reflect the same edits. A drain
// covers the whole queue, including retries while product data is loading.
let timer, saving = false, failed = false, currentFile
const root = document.querySelector("#app")
export function updateStatus() {
  const unsaved = !saving && (failed || !!root.querySelector(".draft:not([hidden])"))
  for (const node of root.querySelectorAll(".saveStatus")) {
    const text = saving ? t("Wird gespeichert …") : unsaved ? t("Nicht gespeichert") : node.saved
    if (node.textContent !== text) node.textContent = text
    node.classList.toggle("unsavedStatus", unsaved)
  }
}
export function saveStatus(state) {
  if (state.file !== currentFile) failed = false
  currentFile = state.file
  const node = el("small", "saveStatus")
  node.setAttribute("role", "status")
  node.saved = t(state.mirrored ? "Lokal gespeichert" : "Alle Änderungen gespeichert")
  node.textContent = node.saved
  requestAnimationFrame(updateStatus)
  return node
}
export function beginSave() {
  timer = setTimeout(() => {
    saving = true
    updateStatus()
  }, 180)
}
export function endSave(refused = false) {
  clearTimeout(timer)
  timer = null
  saving = false
  failed = refused
  updateStatus()
}

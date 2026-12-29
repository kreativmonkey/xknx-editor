import { addDevice } from "./adding.js"
import { api, button, dispose, el, hint, input, mount, row, select, title, windowed } from "./ui.js"
import { count, t } from "./words.js"

// One job for the whole editor, even with two catalog panes.
const listeners = new Set()
let timer,
  request = 0,
  current,
  transferring = false

function publish(job) {
  ++request
  clearTimeout(timer)
  const finished = current?.state === "running" && job?.state !== "running"
  current = job
  for (const show of listeners) show(job, finished)
  if (listeners.size && job?.state === "running") timer = setTimeout(poll, 500)
}
async function poll() {
  const id = ++request
  let job
  try {
    job = await api("catalog/job")
  } catch (error) {
    if (id === request && listeners.size) timer = setTimeout(poll, 500)
    throw error // The page handles connection loss.
  }
  if (id === request) publish(job)
}
async function upload(file) {
  if (!file || transferring) return
  const body = new FormData()
  body.append("file", file)
  transferring = true
  for (const show of listeners) show(current)
  try {
    publish(await api("catalog/import", body))
  } finally {
    transferring = false
    for (const show of listeners) show(current)
  }
}
function jobBar(bar, job) {
  // A press on Cancel can span two polls. Keep its element and the live
  // announcement in place until the job changes state.
  if (job && bar.job?.id === job.id && bar.job.state === job.state) {
    bar.advance?.(job)
    return
  }
  bar.job = job
  bar.advance = null
  bar.replaceChildren()
  if (!job) return
  const label = el("b", "clip grow", job.label)
  label.title = job.label
  const phase = el("span", "", job.phase)
  const line = row(label, phase)
  bar.append(line)
  if (job.state === "running") {
    const progress = el("progress", "")
    const number = el("span", "")
    number.ariaHidden = "true"
    const cancel = button(
      t("Abbrechen"),
      null,
      async () => publish(await api("catalog/job/cancel", { id: job.id })),
      "outline",
    )
    line.append(number, cancel)
    bar.append(progress)
    bar.advance = (next) => {
      if (phase.textContent !== next.phase) phase.textContent = next.phase
      progress.ariaLabel = next.phase
      cancel.hidden = !next.can_cancel
      number.hidden = !next.total
      if (next.total) {
        progress.max = next.total
        progress.value = next.done
        number.textContent = Math.round(100 * next.done / next.total) + " %"
      } else progress.removeAttribute("value")
    }
    bar.advance(job)
  }
  if (job.error) bar.append(hint(job.error))
  if (job.result) {
    const result = job.result
    bar.append(
      hint(
        count(result.new, "neues Produkt", "neue Produkte") + ", " +
          count(result.products.length - result.new, "schon vorhanden", "schon vorhanden"),
      ),
    )
    if (!result.refreshed) bar.append(hint(t("Bitte öffne das Projekt erneut, um die Produkte zu verwenden.")))
  }
}

function actions(ctx, product) {
  return [button(t("Hinzufügen …"), null, () => addDevice(ctx, product), "outline")]
}

export async function catalog(ctx) {
  const state = (ctx.r.catalog ??= { query: "", manufacturer: "", limit: 200 })
  const path = () =>
    "catalog/products?" +
    new URLSearchParams({ q: state.query, manufacturer: state.manufacturer, limit: state.limit })
  const initial = path()
  const page = await api(initial)
  const box = el("div", "window catalog")
  const bar = el("div", "catalogJob")
  bar.role = "status"
  bar.ariaAtomic = "false"
  const file = el("input", "")
  file.type = "file"
  file.accept = ".knxprod"
  file.hidden = true
  file.onchange = () => {
    const chosen = file.files[0]
    file.value = ""
    upload(chosen)
  }
  const choose = button(t("Produktdatei hochladen …"), "plus", () => file.click(), "primary")
  const note = hint(t("Die Produkte kommen in den normalen Katalog und werden durch Rückgängig nicht entfernt."))
  const summary = el("span", "catalogCount muted")
  summary.role = "status"
  const query = input("search", t("Produkt oder Bestellnummer"), state.query)
  query.classList.add("catalogSearch")
  const maker = select(t("Hersteller"), [], "", (value) => {
    state.manufacturer = value
    state.limit = 200
    load()
  })
  const filters = el("div", "row catalogFilters", query, maker)
  const results = el("div", "")
  const empty = hint(t("Der Katalog ist leer."))
  const more = button(
    t("Weitere anzeigen"),
    null,
    () => {
      state.limit += 200
      load()
    },
    "outline",
  )
  box.append(
    title(t("Produktkatalog"), summary),
    empty,
    el("div", "row catalogUpload", choose, note, file),
    bar,
    filters,
    results,
    more,
  )

  function entry(product) {
    const name = el("b", "clip", product.name)
    name.title = product.name
    const details = [product.manufacturer, product.order_number, product.version].filter(Boolean).join(" · ")
    const sub = el("small", "clip", details)
    sub.title = details
    return el("div", "row catalogProduct", el("div", "grow", name, sub), ...actions(ctx, product))
  }
  function show(data) {
    const work = box.closest(".work")
    const top = work.scrollTop
    empty.hidden = !!data.catalog_size
    filters.hidden = !data.catalog_size
    summary.textContent = data.catalog_size ? count(data.total, "Produkt", "Produkte") : ""
    maker.replaceChildren(new Option(t("Alle Hersteller"), ""))
    for (const m of data.manufacturers) maker.add(new Option(m.label, m.value))
    maker.value = state.manufacturer
    more.hidden = data.products.length >= data.total
    dispose(results)
    results.replaceChildren()
    if (data.catalog_size) results.append(windowed(data.products, 76, entry))
    mount(results)
    work.scrollTop = top
    work.dispatchEvent(new Event("scroll"))
  }

  let sequence = 0,
    delay
  function load(wait = 0) {
    clearTimeout(delay)
    const id = ++sequence
    delay = setTimeout(async () => {
      const data = await api(path())
      if (id === sequence && box.isConnected) show(data)
    }, wait)
  }
  query.oninput = () => {
    state.query = query.value
    state.limit = 200
    load(140)
  }
  function update(job, finished) {
    choose.disabled = transferring || job?.state === "running"
    jobBar(bar, job)
    if (finished) load()
  }
  box.mount = () => {
    query.value = state.query
    show(page)
    if (path() !== initial) load()
    if (ctx.r.catalogFocus) {
      const focus = ctx.r.catalogFocus
      delete ctx.r.catalogFocus
      queueMicrotask(() => {
        if (!box.isConnected || box.closest("[inert], [hidden]")) return
        if (focus === "manufacturer") maker.focus({ preventScroll: true })
        else {
          query.focus({ preventScroll: true })
          query.setSelectionRange(...focus)
        }
      })
    }
    listeners.add(update)
    update(current)
    if (listeners.size === 1) poll()
  }
  box.dispose = () => {
    if (document.activeElement === query) ctx.r.catalogFocus = [query.selectionStart, query.selectionEnd]
    if (document.activeElement === maker) ctx.r.catalogFocus = "manufacturer"
    clearTimeout(delay)
    listeners.delete(update)
    if (!listeners.size) {
      ++request
      clearTimeout(timer)
    }
  }
  return [box]
}

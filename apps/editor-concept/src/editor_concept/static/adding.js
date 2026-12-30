import { api, dialog, el, field, hint, input, pop, row, select, TransportError } from "./ui.js"
import { rooms } from "./views.js"
import { t } from "./words.js"

function reason(line) {
  return line?.refusal || (line && line.next_number == null ? t("Die Linie ist voll.") : "")
}

function addresses(nodes, taken) {
  for (const node of nodes) {
    if (node.address) taken.add(node.address)
    if (node.children.length) addresses(node.children, taken)
  }
}

export function addDevice(ctx, product) {
  const ref = {
    product_ref_id: product.product_ref_id,
    hardware2program_ref_id: product.hardware2program_ref_id,
  }
  let placement, reading = 0, changed = false
  const taken = new Set()
  const space = select(t("Standort"), [], "", load)
  const line = select(t("Linie"), [], "", show)
  const quantity = input("number", t("Anzahl"), "1")
  Object.assign(quantity, { min: 1, max: 20, required: true, oninput: show })
  const name = input("text", t("Name"))
  name.maxLength = 255
  name.placeholder = t("Optional")
  const number = input("number", t("Gerätenummer"))
  number.max = 255
  number.oninput = () => {
    changed = number.value !== number.initial
    show()
  }
  const prefix = el("span", "")
  const address = field(t("Gerätenummer"), row(prefix, number))
  const naming = hint(t("Bei mehreren Geräten wird der Name fortlaufend nummeriert."))
  const secure = hint("")
  const info = hint("")
  const status = el("p", "hint note")
  status.role = "alert"
  const uncertain = hint("")
  uncertain.role = "alert"
  const submit = el("button", "primary", t("Hinzufügen"))
  const form = el("form", "adding",
    el("strong", "", product.name),
    hint([product.manufacturer, product.order_number, product.version].filter(Boolean).join(" · ")),
    field(t("Standort"), space), field(t("Linie"), line),
    row(field(t("Anzahl"), quantity), address),
    field(t("Name"), name), naming, secure, info, uncertain, status, submit,
  )
  const target = () => Number(space.value) || null
  const chosen = () => Number(line.value) || null

  function show() {
    if (!placement) return
    const option = placement.lines.find((l) => l.segment_id === (chosen() ?? placement.automatic))
    const single = quantity.valueAsNumber === 1
    naming.hidden = single
    address.hidden = number.disabled = !single || !option
    number.required = !address.hidden
    prefix.textContent = option?.prefix || ""
    number.min = option?.next_number === 0 ? 0 : 1
    if (!changed) {
      number.value = option?.next_number ?? ""
      number.initial = number.value
    }
    let why = reason(option)
    if (!option && (chosen() || placement.lines.length || (single && changed))) why = t("Diese Linie ist nicht mehr verfügbar.")
    if (!address.hidden && changed && (taken.has(option.prefix + number.valueAsNumber) ||
        (number.valueAsNumber === 0 && option.next_number !== 0)))
      why = t("Diese Gerätenummer ist bereits vergeben.")
    info.textContent = !placement.lines.length ? t("Ohne Linie bleibt das Gerät ohne Adresse.") : ""
    status.textContent = why
    submit.disabled = !!why
  }

  async function load() {
    const id = ++reading
    placement = null
    submit.disabled = true
    status.textContent = t("Bitte warten …")
    try {
      const result = await api("devices/placement", { ...ref, space_id: target() })
      if (id !== reading || !form.isConnected || !dialog.open) return
      placement = result
      const previous = line.value
      const automatic = result.lines.find((l) => l.segment_id === result.automatic)
      line.parentElement.hidden = !result.lines.length && !previous
      line.replaceChildren()
      function add(value, label, why) {
        const option = new Option(label + (why ? " · " + why : ""), value)
        option.disabled = !!why
        line.add(option)
      }
      add("", t("Automatisch") + (automatic ? " (" + automatic.label + ")" : ""), reason(automatic))
      for (const l of result.lines) add(l.segment_id, l.label, reason(l))
      if (previous && !result.lines.some((l) => String(l.segment_id) === previous))
        add(previous, t("Diese Linie ist nicht mehr verfügbar."), "")
      line.value = previous
      secure.textContent = t({
        yes: "Das Gerät wird mit KNX Data Secure hinzugefügt.",
        no_password: "Ohne Projektpasswort bleibt KNX Data Secure aus. Das Passwort kannst du in der klassischen Oberfläche festlegen.",
        no: "Das Produkt unterstützt kein KNX Data Secure.",
      }[result.secure])
      show()
    } catch (e) {
      if (id !== reading || !form.isConnected || !dialog.open) return
      status.textContent = e.text || t("Bitte warten …")
      if (e.code === "busy" || e instanceof TransportError)
        setTimeout(() => id === reading && form.isConnected && dialog.open && load(), 1500)
      if (e instanceof TransportError) throw e
    }
  }

  form.refresh = (revision, spaces, unplaced) => {
    taken.clear()
    addresses(spaces, taken)
    addresses(unplaced, taken)
    const previous = space.options.length ? target() : ctx.r.space
    space.replaceChildren(new Option(t("Ohne Standort"), ""))
    for (const [id, label] of rooms(spaces)) space.add(new Option(label, id))
    space.value = previous ?? ""
    if (!space.selectedOptions.length) {
      space.add(new Option(t("Dieser Standort ist nicht mehr verfügbar."), previous))
      space.value = previous
      ++reading
      placement = null
      submit.disabled = true
      status.textContent = t("Dieser Standort ist nicht mehr verfügbar.")
      return
    }
    return load()
  }

  form.onsubmit = async (event) => {
    event.preventDefault()
    if (form.inert || submit.disabled || !placement) return
    const focused = document.activeElement
    const data = {
      ...ref, revision: placement.revision, space_id: target(), segment_id: chosen(),
      count: quantity.valueAsNumber, name: name.value,
    }
    if (changed && !address.hidden) data.number = number.valueAsNumber
    form.inert = true
    uncertain.textContent = ""
    status.textContent = t("Gerät wird hinzugefügt …")
    let current = false
    try {
      const result = await ctx.edit("devices", data, () => {
        current = dialog.open && form.isConnected
      })
      if (current && result && !dialog.open && ctx.onRoute())
        ctx.go(data.count > 1 && data.space_id
          ? { kind: "space", id: data.space_id }
          : { kind: "device", id: result.device_ids[0] })
      if (!result) status.textContent = t("Bitte warten …")
    } catch (e) {
      if (e.code === "busy" || e instanceof TransportError) {
        if (form.isConnected) {
          submit.disabled = true
          uncertain.textContent = t("Bitte prüfe, ob die Geräte hinzugefügt wurden.")
        }
        await ctx.reload()
        if (e instanceof TransportError) throw e
      } else if (e.code === "refused" || e.code === "not_found") status.textContent = e.text
      else throw e
    } finally {
      form.inert = false
      if (form.isConnected && dialog.open) focused.focus()
    }
  }
  address.hidden = line.parentElement.hidden = true
  pop(t("Gerät hinzufügen"), form)
  form.refresh(ctx.state.revision, ctx.tree.spaces, ctx.tree.unplaced)
  space.initial = space.value
}

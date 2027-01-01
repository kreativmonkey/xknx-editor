import { api, button, close, dialog, el, field, hint, input, pop, row, select } from "./ui.js"
import { count, t } from "./words.js"

// A dialog may outlive its pane's view. Refresh the target, keeping the controls
// and their typed values in place. Only the latest read can enable submission.
function editor(ctx, title, action, fields, path, values, show, after) {
  let revision = ctx.state.revision
  let reading = 0
  const error = el("p", "hint note")
  error.setAttribute("role", "alert")
  const submit = el("button", "primary", t(action))
  const form = el("form", "", ...fields, error, submit)
  let confirmation
  form.refresh = async (next, spaces) => {
    if (revision === next && !submit.disabled) return
    const request = ++reading
    submit.disabled = true
    try {
      const update = await show(spaces)
      if (request !== reading || !form.isConnected) return
      if (!update) return close()
      update()
      revision = next
      confirmation?.remove()
      confirmation = null
      submit.hidden = false
      error.textContent = ""
      submit.disabled = false
    } catch (e) {
      if (request !== reading || !form.isConnected) return
      if (e.code === "not_found") return close()
      error.textContent = e.text || t("Bitte warten …")
      setTimeout(() => request === reading && form.isConnected && form.refresh(next, spaces), 1500)
    }
  }
  submit.onclick = (event) => {
    if (event.detail > 1) event.preventDefault()
  }
  form.onsubmit = (event) => {
    event.preventDefault()
    if (!confirmation) save(false)
  }
  async function save(confirmed) {
    if (submit.disabled || form.inert) return
    let focused = document.activeElement
    form.inert = true
    let current = false
    try {
      const result = await ctx.edit(path, { revision, ...values(confirmed) }, () => {
        current = dialog.open && form.isConnected
      })
      if (current && result && !dialog.open && ctx.onRoute()) after?.(result)
    } catch (e) {
      if (!["refused", "loses_key"].includes(e.code)) throw e
      if (!form.isConnected || !dialog.open) return
      error.textContent = e.text
      if (e.code === "loses_key") {
        // The confirmation is neither the default submit action nor under
        // the pointer that pressed Remove. Repeated Enter stays on the warning.
        submit.hidden = true
        error.tabIndex = -1
        focused = error
        const confirm = button(t("Gerät und Schlüssel entfernen"), null, (event) => {
          if (event.detail < 2) save(true)
        }, "primary")
        confirmation?.remove()
        confirmation = row(el("span", "grow"), confirm)
        form.append(confirmation)
      }
    } finally {
      form.inert = false
      if (form.isConnected) focused.focus()
    }
  }
  pop(t(title), form)
  return form
}

export function spaceIn(spaces, id) {
  for (const space of spaces) {
    if (space.kind !== "space") continue
    if (space.id === id) return space
    const child = spaceIn(space.children, id)
    if (child) return child
  }
}

// Keep the building order. Moving a space excludes its entire subtree.
export function parentOptions(spaces, accepts, exclude, path = []) {
  const options = []
  for (const n of spaces) {
    if (n.kind !== "space" || n.id === exclude) continue
    const label = [...path, n.name || t("Ohne Namen")]
    if (accepts(n)) options.push(new Option(label.join(" › "), n.id))
    options.push(...parentOptions(n.children, accepts, exclude, label))
  }
  return options
}

const areaTypes = ["Floor", "Room", "Corridor", "Stairway", "BuildingPart"]
export const acceptsType = (tree, node, type) =>
  tree.child_types[node.type]?.some((choice) => choice.value === type)

export function cabinetLocation(tree, nodes = tree.spaces) {
  for (const n of nodes) {
    if (n.kind !== "space") continue
    if (acceptsType(tree, n, "DistributionBoard")) return n
    const found = cabinetLocation(tree, n.children)
    if (found) return found
  }
}

export function addSpace(ctx, parent = null, cabinet = false) {
  const name = input("text", t("Name"))
  name.maxLength = 255
  const building = !parent
  const area = parent && !cabinet
  const floor = parent?.type === "Building" && !parent.children.some((n) => n.type === "Floor")
  let available = ctx.tree.spaces
  const location = select(t("Standort"), [], "", () => {})
  const type = area && select(t("Typ"),
    areaTypes.map((id) => [id, ctx.tree.child_types.Building.find((c) => c.value === id).label]),
    floor ? "Floor" : "Room", () => update(available, Number(location.value)))
  const kind = () => building ? "Building" : cabinet ? "DistributionBoard" : type.value
  function update(spaces, id) {
    available = spaces
    const options = parentOptions(spaces, (n) => acceptsType(ctx.tree, n, kind()))
    location.replaceChildren(...options)
    if (options.some((o) => Number(o.value) === id)) location.value = id
    location.required = true
  }
  if (parent) {
    update(available, parent.id)
    location.initial = location.value
  }
  const form = editor(
    ctx,
    building ? "Gebäude hinzufügen …" : cabinet ? "Schaltschrank hinzufügen …" : "Bereich hinzufügen …",
    "Hinzufügen",
    [area && field(t("Typ"), type), building ? hint(ctx.state.project) : field(t("Standort"), location), field(t("Name"), name)],
    "spaces",
    () => ({ parent_id: Number(location.value) || null, type: kind(), name: name.value }),
    async (spaces) => {
      if (building) return () => {}
      const id = Number(location.value)
      const node = spaceIn(spaces, id)
      if (!node || !acceptsType(ctx.tree, node, kind())) return
      return () => update(spaces, id)
    },
    ({ space_id }) => ctx.go({ kind: "space", id: space_id }),
  )
  form.buildingDraft = () => ({ parent: Number(location.value) || null, type: kind(), name: name.value })
  form.restore = (draft) => {
    if (area) {
      type.value = draft.type
      update(available, draft.parent)
    }
    name.value = draft.name
  }
  if (!area) name.focus()
  return form
}

export function removeSpace(ctx, space, back) {
  const name = el("strong", "")
  const note = hint("")
  const id = space.id
  function show(node) {
    name.textContent = node.name || t("Ohne Namen")
    let spaces = 0, cabinets = 0, devices = 0
    function visit(n) {
      if (n.kind === "device") devices++
      else {
        if (n.type === "DistributionBoard") cabinets++
        else spaces++
        n.children.forEach(visit)
      }
    }
    visit(node)
    const total = spaces + cabinets
    const removed = [
      spaces && count(spaces, "Bereich", "Bereiche"),
      cabinets && count(cabinets, "Schaltschrank", "Schaltschränke"),
    ].filter(Boolean).join(" " + t("und") + " ")
    note.hidden = total === 1 && !devices
    note.textContent = removed + " " + t(total === 1 ? "wird entfernt." : "werden entfernt.") +
      (devices ? " " + count(devices,
        "Gerät bleibt im Projekt und steht danach unter „Ohne Standort“.",
        "Geräte bleiben im Projekt und stehen danach unter „Ohne Standort“.") : "")
  }
  show(space)
  editor(ctx, space.type === "DistributionBoard" ? "Schaltschrank entfernen?" :
    space.type === "Building" ? "Gebäude entfernen?" : "Bereich entfernen?", "Entfernen", [name, note], "spaces/" + id + "/remove",
    () => ({}), async (spaces) => {
      const current = spaceIn(spaces, id)
      if (current) return () => show(current)
    })
  dialog.back = back
}

export function removeDevice(ctx, device, back) {
  const id = device.card.id
  ctx.leaving(id, () => {
    const target = el("strong", "")
    const links = hint("")
    function show(d) {
      target.textContent = d.card.name || d.card.address || t("Ohne Namen")
      const pairs = new Set()
      for (const point of d.points)
        for (const object of point.objects)
          for (const link of object.links) pairs.add(object.id + "/" + link.group_address_id)
      links.textContent = d.card.loaded
        ? t("Mit dem Gerät werden auch seine Verbindungen zu Gruppenadressen entfernt.") +
          " " + count(pairs.size, "Verbindung", "Verbindungen")
        : t("Alle Verbindungen zu Gruppenadressen werden ebenfalls entfernt.")
    }
    show(device)
    editor(
      ctx,
      "Gerät entfernen?",
      "Entfernen",
      [target, links],
      "devices/" + id + "/remove",
      (confirm_lost_key) => ({ confirm_lost_key }),
      async () => {
        const latest = await api("devices/" + id)
        return () => show(latest)
      },
    )
    dialog.back = back
  })
}

export function copyDevice(ctx, device) {
  const id = device.card.id
  const number = Object.assign(input("number", t("Anzahl"), "1"), { min: 1, max: 20, required: true })
  const links = input("checkbox", t("Gruppenadressen mitkopieren"))
  const target = hint(device.card.name)
  const form = editor(
    ctx,
    "Gerät kopieren",
    "Kopieren",
    [
      target,
      field(t("Anzahl"), number),
      el("label", "radio", links, t("Gruppenadressen mitkopieren")),
      hint(t("Dann reagieren beide Geräte auf dieselben Gruppenadressen.")),
    ],
    "devices/" + id + "/copy",
    () => ({ count: number.valueAsNumber, include_links: links.checked }),
    async () => {
      const latest = await api("devices/" + id)
      return () => {
        target.textContent = latest.card.name
        device = latest
      }
    },
    ({ device_ids }) => {
      if (device_ids.length === 1 || device.space_id == null) ctx.go({ kind: "device", id: device_ids[0] })
      else ctx.go({ kind: "space", id: device.space_id })
    },
  )
  links.onchange = () => (dialog.entered = links.checked)
  form.buildingDraft = () => ({ device: id, count: number.value, links: links.checked })
  form.restore = (draft) => {
    number.value = draft.count
    dialog.entered = links.checked = draft.links
  }
  number.select()
  return form
}

// Session renewal replaces the document. Reopen only the original target,
// never replay the edit or a confirmation to lose a key.
export async function restoreBuilding(ctx, draft) {
  const copying = draft.device != null
  const path = copying ? "devices/" + draft.device : "spaces/" + draft.parent
  const current = ctx.state.revision
  try {
    const target = copying || draft.parent != null ? await api(path) : null
    if (!ctx.current() || dialog.open || (target && target.revision !== current)) return
    const form = copying ? copyDevice(ctx, target) : addSpace(ctx, spaceIn(ctx.tree.spaces, draft.parent), draft.type === "DistributionBoard")
    form.restore(draft)
  } catch (e) {
    if (e.code !== "not_found") throw e
  }
}

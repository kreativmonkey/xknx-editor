import {
  api,
  button,
  dispose,
  el,
  input,
  item,
  mount,
  pop,
  title,
  tool,
  TransportError,
  windowed,
} from "./ui.js"
import { t } from "./words.js"

// The Markdown manufacturers use in their help texts, as DOM nodes. Text never
// goes through the HTML parser; tags other than the few known stay visible text.
const inlineRule =
  /\\([\\`*_{}[\]()#+.!~>|-])|`([^`]+)`|!\[([^\]]*)\]\([^)]*\)|\[([^\]]+)\]\(\s*<?([^\s)>]+)>?[^)]*\)|(https?:\/\/[^\s<>()"]*[^\s<>()".,;:!?'])|\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|__(.+?)__|\*([^\s*](?:[^*]*[^\s*])?)\*|(?<!\w)_([^\s_](?:[^_]*[^\s_])?)_(?!\w)|<(sub|sup|kbd|b|i|u)>(.*?)<\/\12>|<br\s*\/?>/gis
function link(url, ...content) {
  let target
  try {
    target = new URL(url)
  } catch {}
  if (!["http:", "https:"].includes(target?.protocol)) return el("span", "", ...content)
  const node = el("a", "", ...content)
  node.href = target.href
  node.target = "_blank"
  node.rel = "noopener noreferrer"
  return node
}
function inline(text) {
  const nodes = []
  let end = 0
  for (const m of text.matchAll(inlineRule)) {
    nodes.push(text.slice(end, m.index))
    end = m.index + m[0].length
    const [, escaped, code, image, name, target, url, both, strong, strong2, em, em2, tag, form] = m
    if (escaped) nodes.push(escaped)
    else if (code) nodes.push(el("code", "", code))
    else if (image != null) nodes.push(image)
    else if (name) nodes.push(link(target, ...inline(name)))
    else if (url) nodes.push(link(url, url))
    else if (both) nodes.push(el("strong", "", el("em", "", ...inline(both))))
    else if (strong || strong2) nodes.push(el("strong", "", ...inline(strong || strong2)))
    else if (em || em2) nodes.push(el("em", "", ...inline(em || em2)))
    else if (tag) nodes.push(el(tag.toLowerCase(), "", ...inline(form)))
    else nodes.push(el("br", ""))
  }
  return [...nodes, text.slice(end)].filter((x) => x !== "")
}
const bullet = /^(\s*)([*+-]|\d+[.)])\s+(.*)$/
const fence = /^\s*(```|~~~)/
const special = /^\s*(#{1,6}\s|>|```|~~~|([*_-])(\s*\2){2,}\s*$)/
const cells = (line) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((x) => x.trim())
function list(lines) {
  // Lines of one list, deeper items indented further than their parent.
  const [, indent, sign] = lines[0].match(bullet)
  const node = el(/\d/.test(sign) ? "ol" : "ul", "")
  let entry, below
  const finish = () => {
    if (!entry) return
    const li = el("li", "", ...inline(entry.join(" ")))
    if (below.length) li.append(list(below))
    node.append(li)
  }
  for (const line of lines) {
    const found = line.match(bullet)
    if (found && found[1].length <= indent.length) {
      finish()
      entry = [found[3]]
      below = []
    } else if (found || below.length) below.push(line)
    else entry.push(line.trim())
  }
  finish()
  return node
}
export function markdown(text) {
  const lines = text.replace(/\t/g, "    ").split(/\r\n?|\n/)
  const nodes = []
  for (let i = 0; i < lines.length; ) {
    const line = lines[i]
    const take = (wanted) => {
      const from = i
      while (i < lines.length && wanted(lines[i], i - from)) i++
      return lines.slice(from, i)
    }
    if (!line.trim()) i++
    else if (fence.test(line)) {
      const mark = line.match(fence)[1]
      i++
      const code = take((x) => !x.trim().startsWith(mark))
      i++
      nodes.push(el("pre", "", el("code", "", code.join("\n"))))
    } else if (/^\s*#{1,6}\s/.test(line)) {
      const [, marks, title] = line.match(/^\s*(#+)\s+(.*?)\s*#*\s*$/)
      const node = el(marks.length < 4 ? "h4" : "h5", "", ...inline(title))
      nodes.push(node)
      i++
    } else if (/^\s*>/.test(line)) {
      const quoted = take((x) => /^\s*>/.test(x)).map((x) => x.replace(/^\s*> ?/, ""))
      nodes.push(el("blockquote", "", ...markdown(quoted.join("\n"))))
    } else if (special.test(line)) {
      nodes.push(el("hr", ""))
      i++
    } else if (bullet.test(line))
      nodes.push(list(take((x) => x.trim() && (bullet.test(x) || !special.test(x)))))
    else if (line.includes("|") && /^[\s|:-]*-[\s|:-]*$/.test(lines[i + 1] ?? "")) {
      const [head, , ...rows] = take((x) => x.includes("|")).map(cells)
      const line = (tag, texts) => el("tr", "", ...texts.map((x) => el(tag, "", ...inline(x))))
      nodes.push(
        el("table", "", el("thead", "", line("th", head)), el("tbody", "", ...rows.map((x) => line("td", x)))),
      )
    } else {
      const part = take((x, n) => !n || (x.trim() && !special.test(x) && !bullet.test(x)))
      // Two spaces at the end of a line break it.
      const content = part.flatMap((x, n) => [
        ...inline(x.trim()),
        n < part.length - 1 && (/ {2}$/.test(x) ? el("br", "") : " "),
      ])
      nodes.push(el("p", "", ...content))
    }
  }
  return nodes
}

// Texts come from the product file and stay the same while the project is open.
const texts = new Map()
function load(ctx, key) {
  const { state, r } = ctx
  const name = JSON.stringify([state.file, state.project, r.id, key])
  if (!texts.has(name)) {
    if (texts.size > 60) texts.clear()
    const answer = api("devices/" + r.id + "/help?page=" + encodeURIComponent(key))
    texts.set(name, answer)
    answer.then(
      ({ text }) => texts.set(name, text),
      () => texts.delete(name),
    )
  }
  return texts.get(name)
}
const plain = (text) => text.replace(/\s+/g, " ").replace(/:\s*$/, "").trim()
const named = (title) => [t("Hilfe"), title].filter(Boolean).join(": ")
function panel(ctx, help) {
  const body = el("div", "helptext")
  // Back to the field it was entered from, or to the button that opened it.
  const back = () => {
    const form = node.parentElement
    const field = [...form.querySelectorAll("[data-ref-id]")].find((x) => x.dataset.refId === help.field)
    return field ?? openers(form).find((b) => b.helpRef === help.ref)
  }
  const shut = tool(t("Hilfe schließen"), "close", () => {
    const target = back()
    close(ctx, node.parentElement)
    target?.focus({ preventScroll: true })
  })
  const keys = help.keys && el("kbd", "", t("Umschalt") + "+F1")
  if (keys) keys.title = t("Mit der Tastatur in die Hilfe")
  const node = el(
    "aside",
    "help",
    el("div", "row", el("strong", "grow", help.title || t("Hilfe")), keys, shut),
    body,
  )
  node.ariaLabel = named(help.title)
  // The Tab key goes from field to field past the help, and through it once inside.
  const stops = (on) => {
    for (const x of [shut, body, ...body.querySelectorAll("a, button")]) x.tabIndex = on ? 0 : -1
  }
  node.addEventListener("focusin", () => stops(true))
  node.addEventListener("focusout", (e) => node.contains(e.relatedTarget) || stops(false))
  node.onkeydown = (e) => {
    if (e.key === "F1") shut.click()
    else if (e.key === "Escape") back()?.focus({ preventScroll: true })
    else return
    e.preventDefault()
  }
  body.setAttribute("aria-live", "polite")
  body.onscroll = () => (help.scroll = body.scrollTop)
  const show = (text) => {
    const nodes = markdown(text)
    if (/^H\d$/.test(nodes[0]?.tagName) && plain(nodes[0].textContent) === plain(help.title)) nodes.shift()
    body.replaceChildren(...nodes)
    stops(node.contains(document.activeElement))
    if (help.scroll) requestAnimationFrame(() => (body.scrollTop = help.scroll))
  }
  const text = load(ctx, help.key)
  if (typeof text === "string") show(text)
  else {
    body.append(t("Wird geladen …"))
    text.then(
      (answer) => show(answer.text),
      (error) => {
        body.replaceChildren(
          el(
            "p",
            "",
            error instanceof TransportError ? t("Verbindung unterbrochen") : error.text || t("Nicht geladen"),
          ),
          button(t("Erneut laden"), "undo", () => node.replaceWith(panel(ctx, help)), "outline"),
        )
        stops(node.contains(document.activeElement))
      },
    )
  }
  stops(false)
  return node
}
const openers = (node) => [...node.querySelectorAll(".helper")]
function mark(form, ref) {
  for (const b of openers(form)) b.ariaExpanded = String(b.helpRef === ref)
}
function close(ctx, form) {
  ctx.r.help = null
  form.querySelector(":scope > .help")?.remove()
  mark(form)
}
export function toggleHelp(ctx, opener) {
  const form = opener.closest(".form")
  const open = ctx.r.help?.ref === opener.helpRef
  close(ctx, form)
  if (open) return
  const help = (ctx.r.help = {
    ...opener.help(),
    ref: opener.helpRef,
    page: ctx.r.page,
    keys: opener.tabIndex < 0,
  })
  const node = panel(ctx, help)
  form.append(node)
  mark(form, help.ref)
  // It lies over the lower edge of the pane, but not over what it explains.
  const row = (opener.closest(".param, .matrix tr") ?? opener).getBoundingClientRect()
  const hidden = row.bottom + 12 - node.getBoundingClientRect().top
  if (hidden > 0) form.closest(".work").scrollTop += hidden
}
// From the keyboard into the text, opened first if it isn't yet.
export function enterHelp(ctx, opener, field) {
  if (ctx.r.help?.ref !== opener.helpRef) toggleHelp(ctx, opener)
  ctx.r.help.field = field
  opener.closest(".form").querySelector(":scope > .help > .helptext").focus()
}
// A help button. Where F1 opens the help from the field, the Tab key passes it by.
export function helper(ref, context, help, field = true) {
  const click = (e) => {
    toggleHelp(context(), b)
    if (!field && !e.detail && context().r.help) enterHelp(context(), b)
  }
  const b = tool(t("Hilfe"), "help", click, "helper")
  b.helpRef = ref
  b.help = help
  b.ariaExpanded = "false"
  b.tabIndex = field ? -1 : 0
  b.describe = () => {
    b.title = t("Hilfe") + (field ? " (F1)" : "")
    b.ariaLabel = named(help().title)
  }
  b.describe()
  // Keep the field that is being edited.
  b.onmousedown = (e) => e.preventDefault()
  return b
}
// Keep the help open when the form is drawn again.
export function restoreHelp(ctx, nodes) {
  const help = ctx.r.help
  if (!help) return nodes
  const at = nodes.findIndex((n) => n.querySelectorAll && openers(n).some((b) => b.helpRef === help.ref))
  if (help.page !== ctx.r.page || at < 0) {
    ctx.r.help = null
    return nodes
  }
  mark(nodes[at], help.ref)
  return [...nodes, panel(ctx, help)]
}
function find(ctx) {
  const { r, go } = ctx
  const q = input("search", t("Parameter suchen …"))
  const results = el("div", "scroll results")
  let timer
  q.oninput = () => {
    clearTimeout(timer)
    const term = q.value
    timer = setTimeout(async () => {
      const hits = await api("devices/" + r.id + "/find?q=" + encodeURIComponent(term))
      if (term !== q.value || !q.isConnected) return
      dispose(results)
      const show = ({ label, path, page, ref_id }) =>
        item(label, path.join(" · "), "sl", () => go({ ...r, page, scroll: 0, find: ref_id, onlyChanged: false }))
      results.replaceChildren(windowed(hits, 76, show))
      results.scrollTop = 0
      mount(results)
    }, 140)
  }
  pop(t("Parameter suchen"), q, results)
}
// Title of a parameter page with its help and the search over all pages.
export function parameterHead(ctx, page, text, additional) {
  const own = page.help && helper("page", () => ctx, () => ({ title: text, key: page.help }), false)
  const missing = {
    none: "Der Hersteller liefert für dieses Gerät keine Hilfetexte mit.",
    missing: "Hilfetexte fehlen: Die Produktdatei ist nicht im Katalog.",
  }[page.device_help]
  const first = page.parameters[0]
  // Many products repeat the name of the page as its first headline.
  if (first?.kind === "heading" && !first.help && plain(first.label) === plain(text.split(" · ").at(-1)))
    page.parameters.shift()
  return [
    title(additional ? [text, el("small", "additional", additional)] : text, own || null),
    el(
      "div",
      "row finder",
      button(t("Parameter suchen …"), "find", () => find(ctx), "outline"),
      missing && el("p", "hint", t(missing)),
    ),
  ]
}

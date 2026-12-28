import {el,row,hint,title,button,tool,item,input,select,field,dialog,close,pop,notify,api,windowed,mount,dispose,image,pic} from "./ui.js"
import {buildingArt} from "./art.js"
import {t,language} from "./words.js"
import {view} from "./views.js"

const root = document.querySelector("#app")
const narrow = matchMedia("(max-width:960px)")
const system = matchMedia("(prefers-color-scheme:dark)")
let theme = "system"
try { theme = localStorage.getItem("concept-theme") || theme } catch {}
function paint() {
    document.body.classList.toggle("dark",theme==="dark" || theme==="system" && system.matches)
}
system.onchange=paint
paint()
function appearance() {
    pop(t("Darstellung"),...["system","light","dark"].map((id,i)=>
        button(t(["System","Hell","Dunkel"][i]),theme===id?"check":null,()=>{
            theme=id
            try {localStorage.setItem("concept-theme",id)} catch {}
            paint()
            close()
        },"outline")))
}
const themeButton = () => tool(t("Darstellung"),"moon",appearance)
let state,tree,panes=[],active=0,side=!narrow.matches,folded=new Set(),generation=0
let filesOpen=false, writing=false, pending=false
const styles = {
    space:["Übersicht","home"], device:["Gerät","chip"], parameters:["Parameter","sl"],
    links:["Verbindungen","wire"], groups:["Gruppenadressen","layers"], check:["Projekt prüfen","audit"]
}
function replace(...nodes) {
    dispose(root)
    root.replaceChildren(...nodes)
    mount(root)
}
function menu() {
    pop(t("Projekte"),item(t("Projekt öffnen"),state.file,"home",()=>{close(); start()}),
        item(t("Neues Projekt"),"","plus",create),
        item(t("Klassische Oberfläche"),t("Ab dem nächsten Start"),"undo",async()=>{
            const result=await api("interface/classic",{})
            close()
            notify(result.text)
        }),hint("XKNX Editor · "+state.version))
}
function create() {
    const name=input("text",t("Name"))
    name.required=true
    const form=el("form","",field(t("Name"),name),el("button","primary",t("Erstellen")))
    form.onsubmit=e=>{e.preventDefault(); openProject("new",{name:name.value})}
    pop(t("Neues Projekt"),form)
}
async function openProject(path,body) {
    if (writing) return
    writing=true
    notify(t("Wird geladen …"),true)
    try {
        await api("project/"+path,body)
        close()
        filesOpen=false
        panes=[]
        await reload()
        notify("")
    } finally { writing=false; flush() }
}
async function start(selected) {
    filesOpen=true
    const id=++generation
    const files=await api("files")
    if (id!==generation) return
    const password=input("password",t("Passwort (optional)"))
    const copy=input("radio",""), original=input("radio","")
    copy.name=original.name="mode"
    copy.checked=true
    const upload=input("file",t("Hochladen"))
    upload.accept=".xknx,.knxproj"
    upload.onchange=async()=>{
        if (!upload.files.length) return
        const data=new FormData()
        data.append("file",upload.files[0])
        const file=await api("files",data)
        start(file.name)
    }
    const form=el("form","sheet open")
    const list=el("div","scroll files")
    function choose(name) {
        selected=name
        dispose(list)
        list.replaceChildren(windowed(files,76,f=>{
            const b=item(f.name,new Date(f.modified).toLocaleDateString(document.documentElement.lang)+" · "+Math.ceil(f.size/1024)+" KB",f.name===selected?"check":"layers",()=>choose(f.name))
            b.ariaPressed=String(f.name===selected)
            if (f.name===selected) b.classList.add("sel")
            return b
        }))
        mount(list)
        list.querySelector(".sel")?.focus({preventScroll:true})
    }
    const submit=el("button","primary",pic("right"),t("Projekt öffnen"))
    submit.disabled=!files.length || !!state.busy
    form.append(el("h2","",t("Projekt öffnen")),el("label","radio",copy,t("Kopie zum Ausprobieren")),
        el("label","radio",original,t("Original öffnen")),hint(t("Änderungen werden sofort in der geöffneten Datei gespeichert.")),
        field(t("Passwort (optional)"),password),submit)
    form.onsubmit=e=>{
        e.preventDefault()
        openProject("open",{name:selected,copy:copy.checked,...(password.value?{password:password.value}:{})})
    }
    const head=el("div","hero",el("div","herotext",el("b","crumb","XKNX Editor"),el("h1","",t("Projekte")),button(t("Neues Projekt"),"plus",create,"outline")),image(buildingArt))
    replace(el("main","pane",el("div","work",el("div","inner",
        row(el("div","grow",state.project?button(state.project,"left",()=>{filesOpen=false;reload()}):""),themeButton(),tool(t("Menü"),"menu",menu)),
        head,state.busy && hint(state.busy),el("div","start",el("section","",title(t("Projektdateien")),list,field(t("Hochladen"),upload)),form)))))
    choose(selected??files[0]?.name)
}
function remember() {
    for (const [i,node] of root.querySelectorAll(".work[data-pane]").entries()) {
        const p=panes[i]
        if (p) p.current.scroll=node.scrollTop
    }
}
function go(p,route) {
    remember()
    close()
    if (narrow.matches) side=false
    const moving = panes.filter(a=>a===p || !a.pin)
    for (const a of moving) {
        const old=a.current
        a.history.push(old)
        if (a.history.length>50) a.history.shift()
        const next={...route}
        if (p!==a && route.kind==="device" && ["parameters","links"].includes(old.kind)) next.kind=old.kind
        a.current=next
    }
    render()
}
function back(p) {
    if (!p.history.length) return
    p.current=p.history.pop()
    render()
}
function search() {
    const q=input("search",t("Suchen …"))
    q.id="query"
    const results=el("div","scroll results")
    let timer
    q.oninput=()=>{
        clearTimeout(timer)
        const term=q.value
        timer=setTimeout(async()=>{
            const hits=await api("search?q="+encodeURIComponent(term))
            if (term!==q.value || !q.isConnected) return
            dispose(results)
            results.replaceChildren(windowed(hits,76,h=>item(h.title,h.context,"find",async()=>{
                let {kind,id}=h
                if (kind==="point") {
                    const point=(await api("points")).find(x=>x.id===id)
                    return go(panes[active],{kind:"device",id:point?.device_id??parseInt(id),point:id})
                }
                if (kind==="parameter") {
                    const [device,...page]=id.split(":")
                    return go(panes[active],{kind:"parameters",id:+device,page:page.join(":")})
                }
                go(panes[active],{kind:kind==="group_address"?"groups":kind,id:+id})
            })))
            results.scrollTop=0
            mount(results)
        },140)
    }
    pop(t("Suche"),q,results)
    q.focus()
}
document.addEventListener("keydown",e=>{
    if ((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==="k" && panes.length && !filesOpen) {
        e.preventDefault()
        search()
    }
    if (!dialog.open && e.altKey && e.key==="ArrowLeft" && panes.length && !filesOpen) {
        e.preventDefault()
        back(panes[active])
    }
})
let treeScroll=0
function navigation(p) {
    const r=p.current
    const jump=kind=>go(p,{kind})
    const toggle=()=>{side=!side; redraw()}
    const undo=key=>tool(t(key==="undo"?"Rückgängig":"Wiederholen")+(state[key]?" · "+state[key]:""),"undo",state[key]&&(()=>edit(key,{})),key)
    const rail=el("nav","rail",tool(t("Projekte"),"logo",menu,"logo"),tool(t("Gebäude"),"home",toggle,side?"chosen":""),
        tool(t("Suche"),"find",search),...["links","groups","check"].map(key=>tool(t(styles[key][0]),styles[key][1],()=>jump(key))),
        el("div","grow"),undo("undo"),undo("redo"),el("div","divider"),themeButton(),tool(t("Menü"),"info",menu))
    if (!side) return [rail]
    const rows=[]
    function walk(node,depth) {
        rows.push({node,depth})
        if (!folded.has(node.id)) node.children.forEach(n=>walk(n,depth+1))
    }
    tree.spaces.forEach(n=>walk(n,0))
    if (tree.unplaced.length) {
        rows.push({label:t("Ohne Raum")})
        tree.unplaced.forEach(n=>walk(n,0))
    }
    const list=el("div","tree scroll grow",windowed(rows,48,({node:n,depth,label})=>{
        if (!n) return el("div","sub",label)
        const unit=n.kind==="device"
        const on=r.id===n.id && (unit?["device","parameters","links"].includes(r.kind):r.kind==="space")
        const b=button(n.name||n.address||"—",unit?"box":depth===0?"home":depth===1?"layers":"couch",()=>go(p,{kind:n.kind,id:n.id}),"node grow",true)
        b.append(el("span","clip",b.title))
        if (on) b.ariaCurrent="page"
        const fold=tool(t(folded.has(n.id)?"Aufklappen":"Zuklappen"),folded.has(n.id)?"right":"down",()=>{
            folded.has(n.id)?folded.delete(n.id):folded.add(n.id)
            redraw()
        })
        fold.ariaExpanded=String(!folded.has(n.id))
        return el("div","branch depth"+Math.min(depth,3)+(on?" highlight":""),!unit && n.children.length?fold:el("span","indent"),b)
    }))
    list.onscroll=()=>treeScroll=list.scrollTop
    const project=item(state.project,state.is_copy?t("Kopie zum Ausprobieren"):state.file,"home",menu)
    project.classList.add("project")
    const aside=el("aside","side",project,button(t("Suchen …"),"find",search,"search"),
        row(el("div","sub grow",t("Gebäudestruktur")),tool(t("Schließen"),"close",toggle,"mobile")),list,
        el("div","divider"),el("div","tree",button(t("Projekt prüfen"),"audit",()=>jump("check")),button(t("Neues Projekt"),"plus",create)),
        row(undo("undo"),undo("redo"),themeButton()),hint(state.busy||"XKNX Editor · "+state.version))
    const scrim=el("div","scrim")
    scrim.onclick=toggle
    return [rail,scrim,aside]
}
function redraw() { remember(); return render() }
async function render() {
    const id=++generation
    const focused=document.activeElement
    const focus=focused?.ariaLabel
    const panels=panes.map((p,i)=>{
        const r=p.current
        const work=el("div","work",hint(t("Wird geladen …")))
        work.dataset.pane=i
        work.tabIndex=-1
        const keys=["space","parameters","links","groups"]
        if (r.kind==="check") keys.push("check")
        const tabs=keys.map(k=>{
            const [text,symbol]=styles[k]
            const selected=r.kind===k || k==="space" && r.kind==="device"
            const b=button(t(text),symbol,()=>go(p,{kind:k,id:k==="space"?p.room:k==="groups"||k==="check"?undefined:p.device}),"tab"+(selected?" active":""),true)
            b.append(el("span","",t(text)))
            b.ariaPressed=String(selected)
            return b
        })
        const pin=tool(t(p.pin?"Fixierung lösen":"Ansicht fixieren"),"pin",()=>{
            p.pin=!p.pin
            const other=panes.find(x=>x!==p)
            if (!p.pin && other) {
                remember()
                p.history.push(r)
                p.current={...other.current}
                render()
            } else redraw()
        },p.pin?"sel":"")
        pin.ariaPressed=String(p.pin)
        const split=panes.length===1
        const bar=el("div","tabs",tool(t("Gebäude"),"menu",()=>{side=true;redraw()},"mobile"),
            tool(t("Zurück"),"left",p.history.length?()=>back(p):null),el("div","tabstrip",...tabs),pin,
            tool(t(split?"Arbeitsfläche teilen":"Teilansicht schließen"),split?"split":"close",()=>{
                remember()
                if (split) panes.push({...p,current:structuredClone(r),history:[],pin:false})
                else {panes.splice(i,1);active=0}
                render()
            },"wide"),tool(t("Suche"),"find",search,"mobile"))
        const pane=el("section","pane",bar,work)
        pane.onfocusin=pane.onpointerdown=()=>active=i
        if (narrow.matches && i!==active) pane.hidden=true
        return pane
    })
    replace(...navigation(panes[active]),el("main","desktop",...panels))
    const list=root.querySelector(".tree.scroll")
    if (list) list.scrollTop=treeScroll
    await Promise.all(panes.map(async(p,i)=>{
        const r=p.current,work=panels[i].querySelector(".work")
        const contents=await view({width:work.clientWidth,r,tree,state,go:route=>go(p,route),edit,redraw,remember,p})
        if (generation!==id) return
        work.replaceChildren(el("div","inner",...contents))
        mount(work)
        work.scrollTop=r.scroll||0
        if (i===active && !dialog.open) {
            const target=focus && [...panels[i].querySelectorAll("[aria-label]")].find(b=>b.ariaLabel===focus)
            ;(target||work).focus({preventScroll:true})
        }
    }))
}
narrow.onchange=()=>{side=!narrow.matches;if (!filesOpen && panes.length) redraw()}
async function reload(changed=false) {
    const id=++generation
    const s=await api("state")
    if (id!==generation) return
    language(s.language)
    const reset=!state || state.file!==s.file || state.project!==s.project
    state=s
    if (reset) {
        close()
        panes=[]
        active=treeScroll=0
        folded.clear()
    }
    if (!s.project || filesOpen) return start()
    const next=await api("tree")
    if (id!==generation) return
    tree=next
    if (!panes.length) {
        const first=nodes=>nodes.find(n=>n.type==="Room") || nodes.map(n=>first(n.children)).find(Boolean)
        const room=first(tree.spaces)||tree.spaces[0]||tree.unplaced[0]
        panes=[{current:{kind:room?.kind||"space",id:room?.id},history:[],pin:false}]
        active=0
    }
    if (changed) {
        close()
        notify(t("Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut."))
    }
    await redraw()
}
async function edit(path,data,done) {
    if (writing) return
    if (state.busy) return notify(state.busy)
    writing=true
    try {
        const result=await api(path,path==="links/apply"?data:{revision:state.revision,...data})
        done?.()
        close()
        await reload()
        notify([result.step,...result.notes.map(n=>n.text)].join(" · "))
    } catch (e) {
        if (e.code!=="loses_links") throw e
        pop(t("Verbindungen entfernen?"),hint(e.text),row(button(t("Abbrechen"),null,close,"outline"),
            button(t("Übernehmen"),"check",()=>edit(path,{...data,confirm_lost_links:true}),"primary")))
    } finally {writing=false;flush()}
}
function flush() {
    if (pending) {
        const event=pending
        pending=null
        handle(event)
    }
}
function handle(event) {
    if (writing) {pending=event;return}
    if (event.kind==="message") notify(event.text)
    else if (event.kind==="closed" || event.kind==="busy" || state?.revision!==event.revision) reload(event.kind==="changed")
}
let offline=false
function listen() {
    const socket=new WebSocket(new URL("api/events",document.baseURI))
    socket.onmessage=e=>handle(JSON.parse(e.data))
    socket.onclose=()=>{
        offline=true
        notify(t("Verbindung unterbrochen"),true)
        setTimeout(listen,2000)
    }
    socket.onopen=()=>{
        if (offline) {
            offline=false
            notify(t("Verbindung wiederhergestellt"))
            reload()
        }
    }
}
window.addEventListener("unhandledrejection",event=>{
    const e=event.reason
    if (!e?.code && !(e instanceof TypeError)) return
    if (e.code==="stale" || e.code==="no_project") reload(true)
    else notify(e.text||t("Verbindung unterbrochen"))
    if (e.code) event.preventDefault()
})
replace(hint(t("Wird geladen …")))
listen()
reload()

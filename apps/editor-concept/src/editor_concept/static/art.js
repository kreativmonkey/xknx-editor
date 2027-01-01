const paths = {
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  upload: '<path d="M12 16V3m-6 6 6-6 6 6M4 15v6h16v-6"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 5V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h1"/>',
  trash: '<path d="M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7"/>',
  button: '<rect x="4" y="3" width="16" height="18" rx="3"/><path d="M4 12h16M10 7h4m-4 10h4"/>',
  presence: '<circle cx="12" cy="12" r="2"/><path d="M8 7a6 6 0 0 0 0 10m8-10a6 6 0 0 1 0 10M5 4a10 10 0 0 0 0 16M19 4a10 10 0 0 1 0 16"/>',
  switch: '<circle cx="6" cy="15" r="2"/><circle cx="18" cy="15" r="2"/><path d="M2 15h2m16 0h2M7 13l10-8"/>',
  blind: '<path d="M3 4h18M5 8h14M5 12h14M5 16h14M5 20h14M7 4v16M17 4v16"/>',
  dimmer: '<path d="M8 16c0-3-3-3-3-7a7 7 0 0 1 14 0c0 4-3 4-3 7zM9 20h6m-5 2h4M7 13l10-8"/>',
  climate: '<path d="M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0ZM12 9v8m6-12h2m-2 4h2"/><circle cx="12" cy="17" r="1"/>',
  weather: '<path d="M7 11a5 5 0 1 1 9-4M5 3l1 1M2 8h1m8-7v1m7 1-1 1M7 18a4 4 0 1 1 1-8 6 6 0 0 1 11 2 3 3 0 0 1 0 6ZM9 21l-1 1m6-1-1 1"/>',
  system: '<rect x="8" y="2" width="8" height="6" rx="1"/><rect x="2" y="16" width="7" height="6" rx="1"/><rect x="15" y="16" width="7" height="6" rx="1"/><path d="M12 8v4M5.5 16v-4h13v4"/>',
  wing: '<path d="M3 21V4h10v17M13 10h8v11H3M7 8h2m-2 4h2m-2 4h2m7-2h2m-2 3h2"/>',
  stairs: '<path d="M2 20h5v-5h5v-5h5V5h5"/>',
  corridor: '<path d="M3 3h18v18H3zM3 3l6 5h6l6-5M3 21l6-5h6l6 5M9 8v8m6-8v8"/>',
  cabinet: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M7 7h10M7 11h10M7 15h10"/>',
  warning: '<path d="M12 3 2 21h20ZM12 9v5M12 17v.5"/>',
  logo: '<path d="M4 5l6 7-6 7M20 5l-6 7 6 7" stroke-width="3.3" stroke="#93e3be"/><path d="M9 19L20 5" stroke="white" stroke-width="3.3"/>',
  home: '<path d="m3 10 9-7 9 7v10H3zM9 20v-7h6v7"/>',
  tree: '<path d="M5 3v15q0 1 1 1h4M5 8h5"/><rect x="10" y="5" width="10" height="6" rx="1"/><rect x="10" y="16" width="10" height="6" rx="1"/>',
  find: '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
  book: '<path d="M4 19V5a3 3 0 0 1 3-3h13v15H7a2 2 0 0 0 0 4h13m-1-4v4"/><path d="M11 2v9l2.5-2 2.5 2V2"/>',
  box: '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M3 12h18M12 3v18"/>',
  layers: '<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  link: '<path d="M9 15l6-6m-5-3 2-2a5.6 5.6 0 0 1 8 8l-3 3m-3 3-2 2a5.6 5.6 0 0 1-8-8l3-3"/>',
  wire: '<rect x="2" y="3" width="6" height="6" rx="1.5"/><rect x="16" y="15" width="6" height="6" rx="1.5"/><path d="M8 6h7a3 3 0 0 1 0 6H9a3 3 0 0 0 0 6h7"/>',
  chip: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 1v3m8-3v3M8 20v3m8-3v3M1 8h3m-3 8h3m16-8h3m-3 8h3M9 9h6v6H9z"/>',
  moon: '<path d="M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/>',
  undo: '<path d="M8 4 3 9l5 5m-5-5h11a6 6 0 0 1 0 12h-2"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  pin: '<path d="m14 3 7 7-3 1-4 4v4l-9-9h4l4-4zM9 15l-6 6"/>',
  close: '<path d="M6 6l12 12M6 18 18 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  split: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M12 4v16"/>',
  stack: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M2 12h20"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  pair: '<path d="M3 6h18l-3-3M3 18h18l-3-3M3 12h18l-3-3"/>',
  sl: '<path d="M3 6h5m5 0h8M3 18h10m5 0h3"/><circle cx="10.5" cy="6" r="2.5"/><circle cx="15.5" cy="18" r="2.5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v.5"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9 9.5a3 3 0 1 1 4.2 2.7c-.8.4-1.2.9-1.2 1.8M12 17v.5"/>',
  couch:
    '<path d="M5 12V7a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v5M5 18v2m14-2v2M6 14h12v-2a2 2 0 0 1 4 0v5a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1v-5a2 2 0 0 1 4 0z"/>',
  off: '<path d="M3 3 21 21M8 12l-4 4 4 4 4-4m0-8 4-4 4 4-4 4M2 22l4-4M18 6l4-4"/>',
  lamp0: '<path d="M12 2v6m-8 8v-1a8 7 0 0 1 16 0v1zM10 19a2 2 0 0 0 4 0"/>',
  lamp1: '<path d="M8 3h8l3 9H5zM12 12v9m-4 0h8M16 12v3"/>',
  lamp2: '<path d="M3 21h11m-6 0 5-8-6-5 5-4 3 2m4 0-5 5 7 2z"/>',
  lamp3: '<path d="M4 6v13m0-5h8V9M8 9h10l-2-6h-6zM10 15l-2 3m6-3 2 3"/>',
  matrix: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18m6-18v18"/>',
  table: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M10 3v18"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
}
const svg = (s) =>
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${s}</svg>`,
  icon = (n) => svg(paths[n])
const keyIcon = (i) =>
  svg(
    [0, 1, 2, 3]
      .map(
        (j) =>
          `<rect x="${3 + (j % 2) * 10}" y="${3 + Math.floor(j / 2) * 10}" width="7.5" height="7.5" stroke-width="1.4" rx="1.4" fill="${j === i ? "currentColor" : "none"}"/>`,
      )
      .join(""),
  )

const art = `<svg class="art" viewBox="0 0 430 180" preserveAspectRatio="xMaxYMax meet" aria-hidden="true">
<path fill="#f3d9b4" opacity=".42" d="M58 180c-17-80 62-85 112-118S260-33 340 9s45 1 90-9v180"/>
<rect x="244" y="12" width="136" height="123" rx="8" fill="#fffff5"/><rect x="251" y="19" width="122" height="107" rx="3" fill="#b9e2dd"/>
<circle cx="340" cy="45" r="15" fill="#ffdb85"/>
<path fill="#eaf7ed" d="M257 46q7-11 13-7 11-17 26 3l8 4z"/>
<path fill="#92c8b3" d="M251 95q56-51 88-25l34 14v42H251Z"/><path fill="#5b9e8d" d="M251 110q44 1 74-23t48-23v62H251Z"/>
<path d="M310 17v108M249 64h125" stroke="#fffdf3" stroke-width="5"/><rect x="237" y="123" width="150" height="6" rx="3" fill="#e9bb8c"/>
<rect x="145" y="33" width="49" height="55" rx="2" fill="#ba855e"/><rect x="148" y="36" width="43" height="49" fill="#fffbea"/><circle cx="167" cy="54" r="9" fill="#f9b66f"/><path d="M153 80v-9l11-8 9 5 13-13v25" fill="#669e8d"/><path d="M153 80l15-9 18 2v7" fill="#245e58"/>
<ellipse cx="225" cy="167" rx="179" ry="9" fill="#795332" opacity=".11"/>
<path d="M82 0v48" stroke="#375955" stroke-width="2"/><circle cx="82" cy="70" r="10" fill="#fff8d4"/><path d="M52 68q4-21 25-22V41h10v5q22 1 25 22" fill="#efaa4c"/><ellipse cx="82" cy="68" rx="30" ry="3" fill="#ffce72"/>
<g fill="#7f503c"><path d="M129 149h9l-3 17h-6zM287 149h9v17h-6z"/></g>
<rect x="122" y="96" width="179" height="57" rx="14" fill="#cd6f4f"/><rect x="126" y="95" width="83" height="43" rx="10" fill="#ee9873"/><rect x="211" y="95" width="86" height="43" rx="10" fill="#ee9873"/>
<rect x="119" y="133" width="184" height="25" rx="6" fill="#cf7556"/>
<rect x="128" y="127" width="80" height="15" rx="6" fill="#ffb38b"/><rect x="211" y="127" width="80" height="15" rx="6" fill="#ffb38b"/>
<rect x="111" y="114" width="23" height="44" rx="9" fill="#e98962"/><rect x="289" y="114" width="23" height="44" rx="9" fill="#e98962"/>
<g transform="rotate(-13 155 115)"><rect x="141" y="99" width="30" height="30" rx="5" fill="#247464"/><path d="M145 114h21m-10-10v20" stroke="#80b8a6"/></g><rect x="258" y="102" width="28" height="26" rx="5" transform="rotate(13 272 115)" fill="#ffdb89"/>
<path d="M62 167l5-32m29 32-6-32" stroke="#845433" stroke-width="4"/><rect x="48" y="130" width="59" height="7" rx="3" fill="#b27651"/>
<rect x="60" y="124" width="24" height="6" rx="2" fill="#357e76"/><rect x="65" y="119" width="25" height="5" rx="1" fill="#ffebbc"/>
<path d="M356 137q-3-31-19-43m19 39q0-30 20-40m-20 38V79" fill="none" stroke="#366853" stroke-width="2.5"/>
<path fill="#35785b" d="M357 107q-22-28-3-51 12 27 3 51M345 106q-20 1-28-27 21 5 28 27M361 119q17-28 37-21-19 25-37 21"/>
<path fill="#6faa71" d="M357 114q0-34 25-42-2 26-25 42M352 128q-30-4-31-19 21-4 31 19M358 131q8-11 30-7-13 13-30 7"/>
<path d="M335 132h43l-5 30q-2 7-16 7t-17-7" fill="#d89553"/><rect x="333" y="130" width="47" height="8" rx="3" fill="#edb169"/>
</svg>`
Object.assign(paths, {
  edit: '<path d="m4 16 13-13 4 4L8 20l-5 1zM14 6l4 4"/>',
  play: '<path d="M7 4v16l13-8z"/>',
  list: '<path d="M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1"/>',
  catalog: '<path d="M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 5l9 5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  audit: '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V2h6v2m-6 9 2 2 4-5"/>',
  door: '<path d="M5 21V3h14v18M2 21h20M14 12h1"/>',
  arrow: '<path d="M3 12h17m-6-6 6 6-6 6"/>',
})
const buildingArt = `<svg class="art" viewBox="0 0 430 180" preserveAspectRatio="xMaxYMax meet" aria-hidden="true">
<circle cx="301" cy="106" r="115" fill="#f3d9b4" opacity=".42"/>
<circle cx="345" cy="46" r="23" fill="#ffdb85"/>
<path d="M37 156Q116 77 219 113T430 89V180H37Z" fill="#92c8b3"/>
<path d="M51 148Q126 171 237 128T430 124V180H51Z" fill="#5b9e8d"/>
<ellipse cx="227" cy="160" rx="181" ry="12" fill="#143b35" opacity=".17"/>
<path d="M114 87l66-54 66 54v69H114Z" fill="#fffdf3"/>
<path d="M246 87h78v69h-78Z" fill="#f4d7ab"/>
<path d="M180 33h86l69 60h-86Z" fill="#d87b53"/>
<path d="M103 96l77-63 69 60" fill="none" stroke="#985339" stroke-width="9" stroke-linejoin="round"/>
<path d="M125 104h30v32h-30zM204 104h30v32h-30zM165 65h30v28h-30zM264 103h45v33h-45z" fill="#317c70"/>
<path d="M140 104v32m79-32v32m-39-71v28m105 10v33" stroke="#fff4dd" stroke-width="3"/>
<path d="M165 156v-38a15 15 0 0 1 30 0v38Z" fill="#e69f49"/>
<path d="M165 156h30l16 24h-79Z" fill="#f6dbab"/>
<path d="M80 159v-44m283 40v-54" stroke="#885940" stroke-width="7"/>
<ellipse cx="80" cy="108" rx="24" ry="35" fill="#347766"/><ellipse cx="363" cy="92" rx="27" ry="45" fill="#276754"/>
<path d="M302 157q3-24 23-19 18-21 32 4 22-4 24 15Z" fill="#85b477"/>
</svg>`
export { icon, keyIcon, art, buildingArt }

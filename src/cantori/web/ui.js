// Small native DOM helpers. All variable content is inserted as plain text.
const zh = (sessionStorage.language || navigator.language).startsWith('zh')
document.documentElement.lang = zh ? 'zh-CN' : 'en'
export const t = (cn, en) => zh ? cn : en
export const $ = selector => document.querySelector(selector)
export const id = () => crypto.randomUUID().replaceAll('-', '')
export const names = {codex: 'Codex', claude: 'Claude Code', agy: 'Antigravity', dsh: 'DSH', pi: 'Pi',
  opencode: 'OpenCode', 'gemini-cli': 'Gemini CLI', acp: 'ACP'}
const profiles = new Map([['cursor','Cursor'],['opencode','OpenCode'],['copilot','GitHub Copilot'],
  ['gemini-cli','Gemini CLI'],['qwen','Qwen Code'],['droid','Factory Droid']])
export const agentName = key => profiles.get(key) || key || 'ACP'
export const shortPath = path => path.split(/[\\/]/).filter(Boolean).pop() || path
export const clock = ms => new Date(ms).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'})

const paths = {
  tools:'M4 12h.5m7.25 0h.5m7.25 0h.5',
  arrow:'M4 12h16m-6-6 6 6-6 6', back:'M20 12H4m6-6-6 6 6 6',
  quote:'M10 6H4v7h5q0 5-5 5M20 6h-6v7h5q0 5-5 5',
  review:'M15 9a5 5 0 1 1-10 0 5 5 0 1 1 10 0M2 20q0-5 8-5m4 3 2 2 6-7',
  link:'M10 7l3-3a5 5 0 0 1 7 7l-3 3M7 10l-3 3a5 5 0 0 0 7 7l3-3m-6 0 9-9',
  import:'M12 3v12m-5-5 5 5 5-5M3 14v5q0 2 2 2h14q2 0 2-2v-5',
  lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2M8 10V7a4 4 0 0 1 8 0v3m-4 4v3',
  orbit:'M12 15a3 3 0 1 1 0-6 3 3 0 0 1 0 6M9 3a9 9 0 0 0-6 7m0 4q1 6 8 7m4 0q6-2 6-9m0-3q-2-5-8-6',
  spark:'m10 3 2.2 7.3L19 13l-6.8 2.4L10 22l-2.2-6.6L1 13l6.8-2.7zM19 2v6m-3-3h6',
  panel:'M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1m11 0v16',
  checkCircle:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M7 12l3 3 7-7',
  alert:'M12 2 1 21h22zM12 9v5m0 3v1',
  split:'M4 12h5q3 0 3-3V7q0-2 2-2h6m-4-3 4 3-4 3m-7 4q3 0 3 3v2q0 2 2 2h6m-4-3 4 3-4 3',
  layers:'m12 3 10 5-10 5L2 8zm-10 9 10 5 10-5M2 16l10 5 10-5',
  menu: 'M4 3.5h16a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1M9 4v16',
  plus: 'M5 12h14M12 5v14', close:'M6 6l12 12M18 6L6 18',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  chat:'M8 19l-5 2 1-5a9 9 0 1 1 4 3zM8 10h8m-8 4h5',
  people:'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0zM2 20v-1a5 5 0 0 1 5-5h5a5 5 0 0 1 5 5v1M17 5a3 3 0 0 1 0 6m2 4q3 1 3 5',
  terminal:'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6q0-2 2-2M6 9l3 3-3 3m6 0h5',
  book:'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  inbox:'M3 13l3-9h12l3 9v6H3zm0 0h5l2 3h4l2-3h5',
  sliders:'M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zm6 10h4v4h-4z',
  folder:'M3 6q0-2 2-2h5l2 3h7q2 0 2 2v9q0 2-2 2H5q-2 0-2-2z',
  down:'M6 9l6 6 6-6', right:'M9 6l6 6-6 6', up:'M12 20V4M5 11l7-7 7 7',
  parallel:'M5 19V5m-3 3 3-3 3 3m4 11V5m-3 3 3-3 3 3m4 11V5m-3 3 3-3 3 3',
  round:'M21 12a9 9 0 0 1-16 6l-2-3m0 5v-5h5M3 12a9 9 0 0 1 16-6l2 3m0-5v5h-5',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5m-8 3 6-16',
  plan:'M9 5H5v16h14V5h-4M9 3h6v4H9zm-1 9h8m-8 4h5',
  idea:'M9 18c0-4-4-4-4-9a7 7 0 1 1 14 0c0 5-4 5-4 9zM10 21h4',
  check:'M5 12l5 5L20 7', copy:'M9 9h12v12H9zm6-4V3H3v12h2',
  trash:'M4 6h16m-14 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  edit:'M4 16L16 4l4 4L8 20l-5 1zm9-9 4 4',
  moon:'M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2',
  monitor:'M3 4h18v13H3zM8 21h8m-4-4v4', stop:'M5 5h14v14H5z',
  history:'M3 5v5h5M3 10a9 9 0 1 1 1 7M12 7v5l4 2',
  wave:'M3 12h3l3-8 5 16 3-8h4', invite:'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20q0-6 7-6t7 6m3-14v6m-3-3h6',
  branch:'M8 4a2 2 0 1 1-4 0 2 2 0 1 1 4 0M6 6v12m0-3q12 0 12-7m2-2a2 2 0 1 1-4 0 2 2 0 1 1 4 0M8 20a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
}

export function el(spec, ...children) {
  const [tag, ...classes] = spec.split('.')
  const node = document.createElement(tag || 'div')
  node.className = classes.join(' ')
  for (const item of children.flat()) {
    if (item == null || item === false) continue
    if (typeof item === 'object' && !(item instanceof Node)) Object.assign(node, item)
    else node.append(item)
  }
  return node
}

function svg(tag, attributes) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
  return node
}

export function icon(key, size = 18) {
  const node = svg('svg', {viewBox:'0 0 24 24', width:size, height:size, fill:'none', stroke:'currentColor',
    'stroke-width':1.7, 'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':true})
  node.append(svg('path', {d:paths[key]}))
  return node
}

export function avatar(key, agent) {
  if (key === 'acp' && profiles.has(agent)) key = agent
  else if (!Object.hasOwn(names, key) || key === 'acp') return el('span.avatar.acp',icon('terminal'))
  return el('img.avatar.' + key,{alt:'', src:'/' + key + '.svg'})
}

let timer
export function toast(message) {
  clearTimeout(timer)
  const target = $('dialog[open]') || document.body
  target.append($('#toast'))
  $('#toast').textContent = message
  $('#toast').hidden = false
  timer = setTimeout(() => $('#toast').hidden = true, 4200)
}

export function btn(cls, label, action, ...body) {
  const b = el('button.' + cls, {type:'button', title:label, onclick:async event => {
    try { await action(event) } catch (e) { toast(e.message) }
  }}, ...body)
  b.setAttribute('aria-label', label)
  return b
}

export const tool = (key, label, action) => btn('tool', label, action, icon(key))
export const primary = (text, action) => btn('primary', text, action, text)
// Some embedded views have no async clipboard API. Keep the fallback inside
// the user's click and the active modal. It never reads the clipboard.
export async function writeClipboard(text) {
  if (navigator.clipboard?.writeText) {
    try { return await navigator.clipboard.writeText(text) }
    catch { /* Try the editor copy operation in the focused document. */ }
  }
  const previous = document.activeElement
  const field = el('textarea.clipboard-text',{value:text,readOnly:true,tabIndex:-1})
  const container = $('dialog[open]') || document.body
  container.append(field)
  try {
    field.focus({preventScroll:true})
    field.select()
    if (document.execCommand?.('copy')) return
  } finally {
    field.remove()
    previous?.focus({preventScroll:true})
  }
  throw Error(t('无法复制，请选中文字后按 ⌘C 或 Ctrl+C','Select the text and press ⌘C or Ctrl+C to copy'))
}

export const copy = text => tool('copy', t('复制','Copy'), async () => {
  await writeClipboard(typeof text==='function' ? text() : text)
  toast(t('已复制','Copied'))
})

const localDate = options => new Intl.DateTimeFormat(document.documentElement.lang,options)
const hours = {hour:'2-digit',minute:'2-digit'}
const day = {month:'short',day:'numeric',...hours}
const today = localDate(hours), earlier = localDate(day), older = localDate({year:'numeric',...day})
const exact = localDate({dateStyle:'full',timeStyle:'long'})
let midnight

function shortTime(date) {
  const now = new Date()
  // A meeting can stay open overnight. Only touch mounted timestamps, once
  // at local midnight, without replacing any of the surrounding replies.
  if (!midnight) {
    midnight = setTimeout(()=>{
      midnight = null
      for (const node of document.querySelectorAll('time.message-time')) {
        node.textContent = shortTime(new Date(node.dateTime))
      }
    },new Date(now).setHours(24,0,0,0)-now.getTime())
  }
  const format = date.getFullYear()!==now.getFullYear() ? older :
    date.toDateString()===now.toDateString() ? today : earlier
  return format.format(date)
}

function messageTime(ms) {
  const date = new Date(ms)
  if (!Number.isFinite(ms) || ms<=0 || !Number.isFinite(date.getTime())) {
    const unavailable = t('原记录没有时间戳','No timestamp in the original message')
    const empty = el('span.message-time',{title:unavailable},'—')
    empty.setAttribute('aria-label',unavailable)
    return empty
  }
  return el('time.message-time',{dateTime:date.toISOString(),title:exact.format(date)},shortTime(date))
}

export function messageTools(message,text=message.text) {
  const timestamp = messageTime(message.receivedAt || message.time)
  if (!text) return [timestamp]
  const button = copy(text)
  button.classList.add('message-copy')
  return [timestamp,button]
}

export const product = document.title
export const brand = () => el('.line.wordmark',el('img',{src:'/mark.svg',alt:''}),product)
export const close = () => $('dialog').close()
export function modal(title, ...content) {
  const dialog = $('dialog')
  document.body.append($('#toast'))
  dialog.replaceChildren(el('.bar', el('h2', title), tool('close', t('关闭','Close'), close)), ...content.filter(item => item != null))
  dialog.setAttribute('aria-label', title)
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
  dialog.querySelector('input:not([type=checkbox]), textarea')?.focus()
}

export const input = (placeholder, value = '', maxLength = 256) => el('input', {placeholder, value, maxLength})
export const label = (name, field) => el('label.field', name, field)
export function select(options, value) {
  const field = el('select', Object.entries(options).map(([key, text]) => el('option', {value:key}, text)))
  if (value != null) field.value = value
  return field
}

const token = location.hash.slice(1) || sessionStorage.token
if (token && token !== sessionStorage.token) {
  for (const key of ['current','languageDraft']) sessionStorage.removeItem(key)
  sessionStorage.token = token
}
history.replaceState(null, '', '/')
export async function api(action, data = {}) {
  const response = await fetch('/api', {method:'POST', body:JSON.stringify({...data, action}),
    headers:{'Authorization':'Bearer ' + token, 'Content-Type':'application/json'}})
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || response.statusText)
  return result
}

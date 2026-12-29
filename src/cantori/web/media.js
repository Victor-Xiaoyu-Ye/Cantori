// Presentation only. Project authority is resolved again by the local server.
import { $, api, btn, close, el, icon, modal, primary, t, toast } from './ui.js'

const kind = /(?:\.(?:c|cc|cpp|h|hpp|cs|go|java|kt|kts|swift|m|mm|rs|rb|php|lua|pyi?|[jt]sx?|[cm][jt]s|dart|r|scala|sh|ps1|bash|zsh|bat|sql|html?|css|scss|sass|less|vue|svelte|xml|astro|json[cl]?|toml|ya?ml|ini|mdx?|markdown|rst|txt|csv|tsv|tex|graphql|proto|diff|patch|cfg|conf|gradle|cmake|log|png|jpe?g|gif|webp)|(?:^|[/\\])(?:readme|license|makefile|dockerfile))$/i

function reference(value) {
  if (!value || value.length>4096) return
  const suffix = /(?:#L(\d+)(?:-L?\d+)?|:(\d+)(?::\d+)?)$/i.exec(value)
  const path = suffix ? value.slice(0,suffix.index) : value
  if (!kind.test(path) || /[<>|*?"\x00-\x1f]/.test(path) || /^[/\\]{2}|(?:^|[/\\])\.\.?(?:[/\\]|$)/.test(path.replace(/^\.([/\\])/,''))
      || path.replace(/^[a-z]:[/\\]/i,'').includes(':')) return
  return {path,line:suffix ? Number(suffix[1] || suffix[2]) : 0}
}

function local(ref,scope,image=false) {
  const {origin,session,harness,cwd} = scope || {}
  return api('media.preview',{path:ref.path,origin,session,harness,cwd,image})
}

function readFile(data,line) {
  const lines = data.text.split(/\r\n?|\n/)
  const active = line>0 && line<=lines.length
  const start = lines.length>5000 ? Math.max(0,Math.min(lines.length-5000,(active ? line : 1)-2500)) : 0
  const block = el('pre.media-file-lines',{tabIndex:0})
  for (const [i,text] of lines.slice(start,start+5000).entries()) {
    const n = start+i+1
    const row = el(n===line ? 'span.current' : 'span',text || '\n')
    row.dataset.line = n
    block.append(row)
  }
  const hint = line && !active ? t('行号超出文件范围','Line outside file') :
    lines.length>5000 ? t('只读节选','Read-only excerpt') : t('只读','Read only')
  modal(data.path.split(/[/\\]/).pop(),el('.media-view',el('small',data.path+' · '+hint),block))
  const current = block.querySelector('.current')
  if (current) current.scrollIntoView({block:'center',inline:'nearest'})
}

async function decode(data) {
  const bytes = Uint8Array.from(atob(data.base64),c=>c.charCodeAt(0))
  const bitmap = await createImageBitmap(new Blob([bytes],{type:data.mime}))
  try {
    const canvas = el('canvas',{width:bitmap.width,height:bitmap.height})
    canvas.getContext('2d').drawImage(bitmap,0,0)
    return canvas
  } finally { bitmap.close() }
}

function zoom(canvas,name) {
  const copy = el('canvas',{width:canvas.width,height:canvas.height})
  copy.getContext('2d').drawImage(canvas,0,0)
  const label = t('切换原始大小','Toggle actual size')
  const action = btn('media-zoom',label,()=>action.classList.toggle('actual'),copy)
  modal(name,el('.media-view',el('small',canvas.width+' × '+canvas.height+' · '+label),el('.media-stage',action)))
}

const unavailable = t('无法预览。请选择项目目录中的常用文本或图片文件。','Preview unavailable. Choose a supported text or image file inside the project.')

// Use a focusable anchor without a navigable file:// URL. Never pass a local
// reference to an external application or attempt to run the linked file.
export function fileLink(target,scope) {
  let ref
  try { ref=reference(decodeURIComponent(target)) } catch { return null }
  if (!ref) return null
  const node = el('a.media-file',{title:ref.path+(ref.line ? ':'+ref.line : ''),tabIndex:0})
  node.setAttribute('role','button')
  const open = async event=>{
    if (!event.isTrusted || node.hasAttribute('aria-busy')) return
    event.preventDefault()
    node.setAttribute('aria-busy','true')
    try {
      const data = await local(ref,scope)
      const image = data.mime && await decode(data)
      if (!node.isConnected || $('dialog').open) return
      if (image) zoom(image,ref.path.split(/[/\\]/).pop())
      else readFile(data,ref.line)
    } catch { if (node.isConnected) toast(unavailable) }
    finally { node.removeAttribute('aria-busy') }
  }
  node.onclick = open
  node.onkeydown = e=>{ if (e.key==='Enter' || e.key===' ') open(e) }
  return node
}

export function inlineFile(text,scope) {
  if (/\s/.test(text) && !/[/\\]/.test(text)) return null
  const link = fileLink(text,scope)
  link?.append(el('code',text))
  return link
}

export function imagePreview(target,alt,scope,webLink) {
  const name = alt || t('图片','Image')
  const link = webLink(target)
  link.append(name)
  const remote = link.matches('a')
  let ref
  if (!remote) {
    try { ref=reference(decodeURIComponent(target)) } catch { return link }
    if (!ref || !/\.(?:png|jpe?g|gif|webp)$/i.test(ref.path)) return link
  } else if (link.protocol!=='https:' || link.port) return link
  // Bind one-time consent to the URL shown, even if the DOM changes.
  const destination = remote && {url:link.href,allowHost:link.hostname}

  let canvas
  const load = async()=>{
    if (!trigger.isConnected || trigger.disabled) return
    trigger.disabled = true
    trigger.setAttribute('aria-busy','true')
    try {
      const data = await (remote ? api('media.preview',destination) :
        local(ref,scope,true))
      canvas = await decode(data)
      if (!trigger.isConnected) return
      trigger.replaceChildren(canvas)
      trigger.classList.add('media-thumb')
      trigger.title = t('放大图片','Enlarge image')
      trigger.setAttribute('aria-label',trigger.title+' · '+name)
    } catch {
      if (trigger.isConnected) toast(remote ?
        t('无法加载图片。可通过原链接在浏览器中查看。','Could not load image. Open the original link in your browser.') : unavailable)
    } finally {
      trigger.disabled = false
      trigger.removeAttribute('aria-busy')
    }
  }
  const label = t('预览图片','Preview image')
  const trigger = btn('media-preview',label+' · '+(remote ? link.hostname : ref.path),event=>{
    if (!event.isTrusted) return
    if (canvas) return zoom(canvas,name)
    if (!remote) return load()
    const heading = t('加载外部图片？','Load external image?')
    const once = primary(t('仅本次加载','Load once'),e=>{
      if (!e.isTrusted) return
      close()
      return load()
    })
    modal(heading,el('p',t('将向以下网站请求图片，对方可看到你的 IP 地址。','This request shares your IP address with the website.')),
      el('strong',destination.allowHost),el('code.media-url',destination.url),
      el('.bar',btn('soft',t('取消','Cancel'),close,t('取消','Cancel')),once))
  },icon('search',13),remote ? label : name)
  return el('span.media-image',remote ? link : null,trigger)
}

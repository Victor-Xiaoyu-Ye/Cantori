// Agent output is untrusted. Use the parser only for tokens. Never render its
// HTML, copy arbitrary attributes, or fetch resources mentioned in a reply.
import MarkdownIt from './markdown-it.js'
import { el, copy, t, btn, icon, toast, writeClipboard } from './ui.js'
import { fileLink, inlineFile, imagePreview } from './media.js'
import { installMath, renderMath, diagram } from './rich.js'

const md = new MarkdownIt({ html:false, linkify:true, maxNesting:32 })
installMath(md)
md.linkify.set({ fuzzyLink:false, fuzzyEmail:false })

// Agents often use <br> in table cells. Recognise that one literal break
// without enabling HTML, including when the source contains code examples.
md.inline.ruler.before('html_inline','line_break',(state,silent)=>{
  if (state.src[state.pos] !== '<') return false
  const match = /^<br\s*\/?>/i.exec(state.src.slice(state.pos))
  if (!match) return false
  if (!silent) state.push('hardbreak','br',0)
  state.pos += match[0].length
  return true
})

// Some transcripts put a blank line between each row. Repair only explicit
// pipe tables, preserving fenced examples, indented code and the stored text.
function tableSource(text) {
  if (!text.includes('|') || !text.includes('-')) return text
  const src = text.replace(/\r\n?/g,'\n')
  const lines = src.split('\n')
  const divider = line => /^ {0,3}\|(?:[ \t]*:?-+:?[ \t]*\|)+[ \t]*$/.test(line)
  if (!lines.some(divider)) return src
  const literal = new Set()
  if (src.includes('```') || src.includes('~~~')) {
    const blocks = []
    md.block.parse(src,md,{tableCellBudget:2048},blocks)
    for (const block of blocks) {
      if (block.type !== 'fence') continue
      for (let i=block.map[0]; i<block.map[1]; i++) literal.add(i)
    }
  }
  const row = i => !literal.has(i) && /^ {0,3}\|.*\|[ \t]*$/.test(lines[i])
  const next = i => lines[i+1]?.trim() ? i+1 : i+2
  const header = i => row(i) && !literal.has(next(i)) && divider(lines[next(i)])
  // Protect shell pipes in inline code even if the agent forgot to escape them.
  const cellCode = line => line.replace(/`[^`]*`/g, span => span.replace(/\\?\|/g,'\\|'))
  const output = []
  for (let i=0; i<lines.length; i++) {
    if (!header(i)) {
      output.push(lines[i])
      continue
    }
    output.push(cellCode(lines[i]))
    i = next(i)
    output.push(lines[i])
    while (row(next(i)) && !header(next(i))) {
      i = next(i)
      output.push(cellCode(lines[i]))
    }
    // Without this separator a following sentence becomes a one-cell row.
    if (lines[i+1]?.trim() && (!lines[i+1].includes('|') || header(i+1))) output.push('')
  }
  return output.join('\n')
}

function webLink(target) {
  if (target?.length <= 8192 && /^https?:\/\//i.test(target) && !/[\\\s\x00-\x1f\x7f]/.test(target)) {
    try {
      const url = new URL(target)
      if (!url.username && !url.password && url.origin !== location.origin && url.href.length <= 8192) {
        return el('a',{href:url.href,title:url.href,target:'_blank',rel:'noopener noreferrer',
          referrerPolicy:'no-referrer', onclick:event=>{ if (!event.isTrusted) event.preventDefault() }})
      }
    } catch { /* Display the label for malformed or unsupported destinations. */ }
  }
  return el('span',{title:target || ''})
}

// Highlight only named languages. Keep time-consuming grammar matching off
// the UI thread. Plain code and its copy action work even without a worker.
let highlighter, serial = 0
const waiting = new Map()
function colorCode(pre, language, source) {
  if (!language || !source || source.length > 32000 || highlighter === null) return
  try {
    if (!highlighter) {
      highlighter = new Worker('./highlight.js',{type:'module'})
      highlighter.onmessage = ({data:{id,tokens}})=>{
        const target = waiting.get(id)?.deref()
        waiting.delete(id)
        if (!target || !tokens) return
        const fragment = document.createDocumentFragment()
        for (const [classes,text] of tokens) fragment.append(classes ? el('span',{className:classes},text) : text)
        target.replaceChildren(fragment)
      }
      highlighter.onerror = ()=>{
        waiting.clear()
        highlighter.terminate()
        highlighter = null
      }
    }
    waiting.set(++serial,new WeakRef(pre))
    highlighter.postMessage({id:serial,language,source})
  } catch { waiting.delete(serial) }
}

function snippet(token, pending) {
  const source = token.content.replace(/\n$/,'')
  const language = token.info.trim().split(/\s+/,1)[0].toLowerCase()
  if (!pending && ['math','latex'].includes(language)) return renderMath({type:'math_block',content:source})
  if (!pending && language==='mermaid') return diagram(source)
  const pre = el('pre',{tabIndex:0},source)
  if (!pending) colorCode(pre,language,source)
  const lines = source.split('\n').length
  const heading = language || t('代码','Code')
  const title = el('small.cut',heading)
  const label = t('折叠代码','Collapse code')
  const fold = lines < 6 ? null : btn('fold',label,()=>{
    pre.hidden = !pre.hidden
    fold.title = pre.hidden ? t('展开代码','Expand code') : label
    fold.setAttribute('aria-label',fold.title)
    fold.setAttribute('aria-expanded',String(!pre.hidden))
    title.textContent = pre.hidden ? heading + ' · ' + lines + t(' 行',' lines') : heading
  },icon('down',14),title)
  fold?.setAttribute('aria-expanded','true')
  return el('.snippet',el('.bar',fold || title,copy(source)),pre)
}

export function rowValues(row) {
  return Array.from(row.cells,cell=>cell.innerText.replace(/[\t\r\n]+/g,' ').trim())
}

function tableFrame(table) {
  const viewport = el('.table-scroll',{tabIndex:0},table)
  viewport.setAttribute('role','region')
  viewport.setAttribute('aria-label',t('表格','Table'))
  const label = t('复制表格到电子表格','Copy table for spreadsheet')
  const action = btn('grid-copy',label,async()=>{
    // Treat a cell starting with a spreadsheet formula as literal text.
    const literal = value => /^[=+@-]/.test(value) && !/^[+-]?\d+(?:\.\d+)?%?$/.test(value) ? "'"+value : value
    const rows = Array.from(table.rows,row=>rowValues(row).map(literal).join('\t'))
    await writeClipboard(rows.join('\n'))
    toast(t('已复制表格，可直接粘贴到电子表格','Table copied. Paste it into a spreadsheet.'))
  },icon('copy',15))
  return el('.table-frame',viewport,action)
}

const allowed = new Set(['p','strong','em','s','h1','h2','h3','h4','h5','h6','blockquote',
  'ol','ul','li','table','thead','tbody','tr','th','td'])

function element(token,scope) {
  if (token.type==='link_open') return fileLink(token.attrGet('href'),scope) || webLink(token.attrGet('href'))
  const node = el(allowed.has(token.tag) ? token.tag : 'span')
  if (token.tag==='ol') node.start = Number(token.attrGet('start') ?? 1)
  if (token.tag==='th') node.scope = 'col'
  const align = token.attrGet('style')
  if (align==='text-align:right') node.className = 'align-right'
  if (align==='text-align:center') node.className = 'align-center'
  return node
}

function task(parent, first) {
  const li = parent.closest('li')
  if (!li || (li.firstChild && li.firstChild!==parent) || parent.firstChild || first?.type!=='text') return
  const marker = /^\[([ xX])\]\s+/.exec(first.content)
  if (!marker) return
  const checked = marker[1]!==' '
  li.classList.add('task')
  const check = el('input',{type:'checkbox',disabled:true,checked})
  check.setAttribute('aria-label',checked ? t('已完成','Done') : t('待办','To do'))
  parent.append(check)
  first.content = first.content.slice(marker[0].length)
}

function render(root,tokens,scope,pending) {
  let parent = root
  const stack = []
  for (const token of tokens) {
    if (token.hidden) continue // paragraph wrappers in tight lists
    if (token.nesting===1) {
      const node = element(token,scope)
      stack.push(parent)
      parent.append(token.tag==='table' ? tableFrame(node) : node)
      parent = node
    } else if (token.nesting===-1) {
      parent = stack.pop()
    } else if (token.type==='inline') {
      task(parent,token.children[0])
      render(parent,token.children,scope,pending)
    } else if (token.type==='code_inline') parent.append((!parent.closest('a') && inlineFile(token.content,scope)) || el('code',token.content))
    else if (token.type==='fence' || token.type==='code_block') parent.append(snippet(token,pending))
    else if (token.type==='softbreak' || token.type==='hardbreak') parent.append(el('br'))
    else if (token.type==='hr') parent.append(el('hr'))
    else if (token.type==='math_inline' || token.type==='math_block') parent.append(renderMath(token))
    else if (token.type==='image') {
      parent.append(parent.closest('a') ? token.content : imagePreview(token.attrGet('src'),token.content,scope,webLink))
    } else parent.append(token.content)
  }
}

// Each block owns its DOM. While the source grows only parse from the
// previous trailing block. A completed snapshot resolves references afresh.
const layouts = new WeakMap()

function extend(old, next) {
  // Keep the scroll container, selection and all completed rows of a growing table.
  if (old.matches('.table-frame') && next.matches('.table-frame')) {
    const table = old.querySelector('table')
    const updated = next.querySelector('table')
    if (!table.tHead?.isEqualNode(updated.tHead)) return false
    const a = table.tBodies[0], b = updated.tBodies[0]
    if (!a || !b) {
      if (b) table.append(b)
      else a?.remove()
    } else {
      const rows = [...b.rows]
      while (a.rows.length>rows.length) a.lastChild.remove()
      rows.forEach((row,i)=>{
        if (!a.rows[i]) a.append(row)
        else if (!a.rows[i].isEqualNode(row)) a.rows[i].replaceWith(row)
      })
    }
    return true
  }
  if (old.matches('p,li,h1,h2,h3,h4,h5,h6,em,strong,code,blockquote,ul,ol') &&
      old.cloneNode().isEqualNode(next.cloneNode())) {
    const children = [...next.childNodes]
    while (old.childNodes.length>children.length) old.lastChild.remove()
    children.forEach((node,i)=>{
      const prior = old.childNodes[i]
      if (!prior) old.append(node)
      else if (prior.nodeType===3 && node.nodeType===3 && node.data.startsWith(prior.data)) {
        prior.appendData(node.data.slice(prior.length))
      } else if (!prior.isEqualNode(node) && !(prior.nodeType===1 && node.nodeType===1 && extend(prior,node))) {
        prior.replaceWith(node)
      }
    })
    return true
  }
  return false
}

export function updateReply(content,text,scope,pending=false) {
  const prev = layouts.get(content)
  if (prev?.text===text && prev.pending===pending) return
  const source = tableSource(text).replace(/\r\n?/g,'\n')
  const references = source.includes(']:') || prev?.source.includes(']:')
  const append = pending && prev?.pending && !references && source.startsWith(prev.source)
  const blocks = append ? prev.blocks.slice(0,-1) : []
  const start = append ? prev.blocks.at(-1)?.start || 0 : 0
  const rest = source.slice(start)
  const offsets = [start]
  for (let i=0; i<rest.length; i++) if (rest[i]==='\n') offsets.push(start+i+1)
  try {
    const tokens = md.parse(rest,{tableCellBudget:2048})
    for (let i=0; i<tokens.length;) {
      const token = tokens[i]
      const from = i++
      if (token.nesting===1) while (i<tokens.length && tokens[i++].level!==0) {}
      const at = offsets[token.map?.[0]] ?? start
      const end = offsets[token.map?.[1]] ?? source.length
      const unfinished = pending && i===tokens.length &&
        tokens.slice(from,i).some(t=>t.type==='fence' || t.type==='code_block')
      const block = {start:at, key:source.slice(at,end),type:token.type,unfinished}
      const prior = prev?.blocks[blocks.length]
      const old = content.children[blocks.length]
      blocks.push(block)
      // A trailing fence may be nested inside a list or blockquote.
      if (old && prior?.key===block.key && prior.type===block.type &&
          prior.unfinished===unfinished && !references) continue
      const holder = document.createDocumentFragment()
      render(holder,tokens.slice(from,i),scope,pending && i===tokens.length)
      const node = holder.firstElementChild
      if (!node) throw Error('Missing block')
      if (!old) content.append(node)
      else if ((prior?.unfinished && !unfinished) || !extend(old,node)) {
        const folded = old.querySelector('.fold[aria-expanded=false]')
        const pre = old.querySelector('pre')
        const offset = pre && [pre.scrollTop,pre.scrollLeft]
        old.replaceWith(node)
        if (folded) node.querySelector('.fold')?.click()
        if (offset && node.querySelector('pre')) {
          node.querySelector('pre').scrollTop = offset[0]
          node.querySelector('pre').scrollLeft = offset[1]
        }
      }
    }
    while (content.children.length>blocks.length) content.lastChild.remove()
    layouts.set(content,{text,source,pending,blocks})
  } catch {
    layouts.delete(content)
    content.replaceChildren(el('.plain',text))
  }
}

export function reply(text,scope,pending=false) {
  const content = el('.content')
  updateReply(content,text,scope,pending)
  return content
}

export function sourceButton(content) {
  const label = t('查看 Markdown 原文','View Markdown source')
  const button = btn('show-source',label,()=>{
    const raw = content.hidden = !content.hidden
    button.setAttribute('aria-pressed',String(raw))
    button.title = raw ? t('返回排版视图','Show formatted reply') : label
    button.setAttribute('aria-label',button.title)
    if (raw) content.after(el('.raw-reply',layouts.get(content)?.text ?? content.textContent))
    else content.nextElementSibling?.remove()
  },icon('code',16))
  return button
}

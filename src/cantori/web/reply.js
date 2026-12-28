// Agent output is untrusted. Use the parser only for tokens. Never render its
// HTML, copy arbitrary attributes, or fetch resources mentioned in a reply.
import MarkdownIt from './markdown-it.js'
import { el, copy, t } from './ui.js'

const md = new MarkdownIt({ html:false, linkify:true, maxNesting:32 })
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

function snippet(token) {
  const source = token.content.replace(/\n$/,'')
  const language = token.info.trim().split(/\s+/,1)[0].toLowerCase()
  const pre = el('pre',{tabIndex:0},source)
  colorCode(pre,language,source)
  return el('.snippet',el('.bar',el('small.cut',language || t('代码','Code')),copy(source)),pre)
}

const allowed = new Set(['p','strong','em','s','h1','h2','h3','h4','h5','h6','blockquote',
  'ol','ul','li','table','thead','tbody','tr','th','td'])

function element(token) {
  if (token.type==='link_open') return webLink(token.attrGet('href'))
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

function render(root,tokens) {
  let parent = root
  const stack = []
  for (const token of tokens) {
    if (token.hidden) continue // paragraph wrappers in tight lists
    if (token.nesting===1) {
      const node = element(token)
      stack.push(parent)
      if (token.tag==='table') {
        const viewport = el('.table-scroll',{tabIndex:0},node)
        viewport.setAttribute('role','region')
        viewport.setAttribute('aria-label',t('表格','Table'))
        parent.append(viewport)
      } else parent.append(node)
      parent = node
    } else if (token.nesting===-1) {
      parent = stack.pop()
    } else if (token.type==='inline') {
      task(parent,token.children[0])
      render(parent,token.children)
    } else if (token.type==='code_inline') parent.append(el('code',token.content))
    else if (token.type==='fence' || token.type==='code_block') parent.append(snippet(token))
    else if (token.type==='softbreak' || token.type==='hardbreak') parent.append(el('br'))
    else if (token.type==='hr') parent.append(el('hr'))
    else if (token.type==='image') {
      // Even an innocent-looking tracking pixel can leak that a chat was read.
      const link = parent.closest('a') ? el('span') : webLink(token.attrGet('src'))
      link.append(token.content || t('查看图片','View image'))
      parent.append(link)
    } else parent.append(token.content)
  }
}

export function reply(text) {
  const content = el('.content')
  try {
    render(content,md.parse(tableSource(text),{tableCellBudget:2048}))
  } catch {
    content.replaceChildren(el('.plain',text))
  }
  return content
}

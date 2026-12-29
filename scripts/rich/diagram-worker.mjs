import { renderMermaid } from 'beautiful-mermaid'

// Accept common compact flowcharts and ignore presentation directives.
// Never process Mermaid callbacks, URLs, or document-provided settings.
function normalize(source) {
  const clean = source.split('\n').filter(line=>!/^\s*%%/.test(line)).join('\n').trim()
  if (!/^(?:flowchart|graph)\s/i.test(clean)) return clean
  return clean
    .replace(/"[^"\n]*"|\[[^\]\n]*\]|;/g,part=>part===';' ? '\n' : part)
    .replace(/^\s*(?:style|classDef|class|linkStyle|click)\s+.*$/gm,'')
    .replace(/--[ \t]+([^|\n]+?)[ \t]+-->/g,'-->|$1|')
    .replace(/-->[ \t]+\|/g,'-->|')
}

self.onmessage = async ({data:source})=>{
  try {
    const svg = await renderMermaid(normalize(source),{transparent:true,padding:20})
    self.postMessage(svg.length<=1000000 ? svg : null)
  } catch {
    self.postMessage(null)
  }
}

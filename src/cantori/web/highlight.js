import { common, createLowlight } from './lowlight.js'

const syntax = createLowlight(common)

// Send text and token classes only. Never serialise code as HTML.
function flatten(children, result, style='') {
  for (const node of children) {
    if (node.type==='text') result.push([style,node.value])
    else flatten(node.children,result,node.properties.className.join(' '))
  }
}

self.onmessage = ({data:{id,language,source}})=>{
  try {
    if (syntax.registered(language)) {
      const tokens = []
      flatten(syntax.highlight(language,source).children,tokens)
      self.postMessage({id,tokens})
      return
    }
  } catch { /* Unknown grammar or malformed input. Keep the original text. */ }
  self.postMessage({id})
}

// Run with Chrome and an editable Cantori install on PATH. Use the packaged
// renderer, asset allowlist and CSP, without opening a room or invoking agents.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

const diagrams = [
  'flowchart LR\n A[主持人] --> B{"有分歧？"}\n B -->|是| C["交叉复核"]\n B -- 否 --> D[纪要]\n C-->D',
  'sequenceDiagram\n Alice->>Bob: 审查\n Bob-->>Alice: 通过',
  'graph TD;A-->B;B-->C;',
  'stateDiagram-v2\n[*] --> Draft\nDraft --> Ready\nReady --> [*]',
  'classDiagram\nAnimal <|-- Duck\nAnimal : +int age',
  'erDiagram\nCUSTOMER ||--o{ ORDER : places',
  'flowchart LR\nA["<img onerror=alert(1)>"] --> B\nclick A "https://example.org/"\nstyle A fill:url(https://example.org/)',
]
const fence = value=>'```mermaid\n'+value+'\n```'
const sample = [
  '$n^2$ 和 \\(x+y=12\\)。费用 $9.50 以及 $21。 `$4$` and \\$5',
  '$$\n\\int_0^1 x \\, dx = \\frac12\n$$',
  '\\[\\sum_{i=1}^n i = \\frac{n(n+1)}2\\]',
  '$$\\href{https://example.org/}{oops}$$',
  '$$\\includegraphics{https://example.org/img.png}$$',
  fence('flowchart LR\nA-->'), ...diagrams.map(fence)
].join('\n\n')

test('math and diagrams render offline and retain source on failure', {timeout:30000}, async t=>{
  const home = await mkdtemp(join(tmpdir(),'cantori-rich-'))
  const server = spawn('cantori',['--home',home,'--state-dir',join(home,'state'),'web','--no-open'],{cwd:home})
  t.after(async()=>{
    if (server.exitCode===null) server.kill()
    await rm(home,{recursive:true,force:true})
  })
  const lines = createInterface({input:server.stdout})
  const {value} = await lines[Symbol.asyncIterator]().next()
  const url = new URL(value.match(/http:\/\/\S+/)[0])
  const browser = await chromium.launch({channel:'chrome'})
  t.after(()=>browser.close())
  const page = await browser.newPage({locale:'zh-CN',viewport:{width:390,height:844}})
  page.setDefaultTimeout(6000)
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>window.copied=s}}))
  const issues = [], resources = []
  page.on('pageerror',e=>issues.push(e.message))
  page.on('console',m=>{ if (m.type()==='error') issues.push(m.text()) })
  await page.route('**/*',route=>{
    const dest = new URL(route.request().url())
    if (dest.origin!==url.origin || dest.pathname==='/api') {
      issues.push(dest.href)
      return route.abort()
    }
    resources.push(dest.pathname)
    if (dest.pathname==='/app.js') return route.fulfill({contentType:'text/javascript',body:'import "./reply.js"'})
    return route.continue()
  })
  await page.goto(url.href)
  assert.ok(!resources.some(path=>path.endsWith('-engine.js')))
  await page.evaluate(async sample=>{
    const {reply} = await import('/reply.js')
    document.documentElement.dataset.theme = 'light'
    const stream = document.createElement('div')
    stream.className = 'stream'
    stream.append(reply(sample))
    document.querySelector('#workspace').append(stream)
  },sample)
  const content = page.locator('.content')
  const stages = content.locator('.diagram-stage')
  await stages.nth(diagrams.length-1).waitFor()
  assert.equal(await content.locator('.math-inline math').count(),2)
  assert.equal(await content.locator('.math-block math').count(),2)
  assert.match(await content.innerText(),/费用 \$9.50 以及 \$21/)
  assert.match(await content.innerText(),/\\includegraphics/)
  assert.equal(await content.locator('a, img, style, script, [href], [onerror], [style]').count(),0)
  assert.equal(await content.locator('.diagram pre').innerText(),'flowchart LR\nA-->')
  assert.match(await stages.first().textContent(),/交叉复核/)
  assert.ok(await content.evaluate(node=>node.scrollWidth<=node.offsetWidth+1))
  await content.locator('.math-block .tool').first().click()
  assert.equal(await page.evaluate(()=>window.copied),'\\int_0^1 x \\, dx = \\frac12')
  await page.evaluate(()=>document.documentElement.classList.add('dark'))
  await stages.first().click()
  await page.locator('dialog .diagram-view svg').waitFor()
  await page.keyboard.press('Escape')
  await content.locator('.diagram .bar .tool[aria-label="显示源码"]').first().click()
  assert.equal(await content.locator('.diagram pre').last().innerText(),diagrams[0])
  await content.locator('.diagram .bar .tool[aria-label="复制"]').nth(1).click()
  assert.equal(await page.evaluate(()=>window.copied),diagrams[0])
  assert.deepEqual(issues,[])
})

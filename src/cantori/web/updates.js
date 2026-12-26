import { $, api, btn, close, el, icon, modal, primary, product, t, toast } from './ui.js'

const title = t('检查更新','Check for updates')
const names = {'mac-arm64':'macOS · Apple Silicon', 'mac-x64':'macOS · Intel', 'win-x64':'Windows · x64'}
const megabytes = bytes=>(bytes/1048576).toFixed(1)+' MB'
const notes = t('发布记录','Release notes')
const retry = t('重试','Try again')
let state = 'idle', release, saved, view

export function updateButton(env, kind='nav') {
  if (!env.desktop) return null
  return btn(kind+'.update-entry',title,()=>checkUpdates(env),icon('download',16),title,
    kind === 'nav' ? el('span.tag','v'+env.desktop.version) : null)
}

export function checkUpdates(env) {
  if (!env.desktop) return
  const info = env.desktop
  const native = window.webkit?.messageHandlers?.cantoriUpdates
  if (info.target.startsWith('mac-') && native) {
    native.postMessage('check')
    return
  }
  const panel = el('.release-panel')
  const open = btn('soft',notes,()=>api('desktop.releases'),notes,icon('arrow',14))
  const actions = el('.bar')
  modal(t('软件更新','Software update'), el('.line.release-app',
    el('.release-logo',el('img',{src:'/mark.svg',alt:''})),
    el('.grow',el('strong',product),el('small',names[info.target]+'   ·   v'+info.version))),
    panel,actions)

  function draw() {
    if (!panel.isConnected) return
    const message = (heading, detail)=>panel.replaceChildren(el('strong',{role:'status'},heading),el('small',detail))
    const button = (text, handler)=>actions.replaceChildren(open,primary(text,handler))
    if (state==='checking') {
      message(t('正在检查新版本…','Checking for updates…'),t('从 GitHub 获取适合这台电脑的版本。','Looking for a matching GitHub release.'))
      actions.replaceChildren(open)
    } else if (state==='failed') {
      message(t('无法完成更新','Update unavailable'),t('请检查网络或稍后重试。也可以从发布记录下载。','Check your connection or try again later. You can also download from Release notes.'))
      button(retry,check)
    } else if (state==='current') {
      message(t('已是最新版本','You’re up to date'),t('当前使用的是适用于这台电脑的最新稳定版。','You’re running the latest stable version for this computer.'))
      button(t('完成','Done'),close)
    } else if (state==='available') {
      message(t('发现新版本 ','Available update ')+'v'+release.version+' · '+megabytes(release.size),
        t('下载到本机后会校验 SHA-256。安装前请先结束正在进行的讨论。','We’ll verify the download with SHA-256. Finish active discussions before installing.'))
      button(t('下载更新','Download update'),download)
    } else if (state==='downloading') {
      message(t('正在下载并校验…','Downloading and verifying…'),t('可以关闭此面板，请保持应用运行。','You can dismiss this panel. Keep the app running.'))
      panel.append(el('progress',{max:release.size,value:0}))
      button(t('后台下载','Continue in background'),close)
    } else if (state==='ready') {
      message(t('更新包已通过校验','Download verified'),info.target==='win-x64' ?
        t('退出 Cantori 后运行安装程序。会议记录会保留。','Quit Cantori, then run the installer. Your meetings will be preserved.') :
        t('退出 Cantori，打开磁盘映像，将新版本拖入「应用程序」并替换旧版。','Quit Cantori. Open the disk image and drag the new app into Applications to replace the old version.'))
      panel.append(el('code',saved))
      button(t('显示安装包','Show installer'),()=>api('desktop.reveal'))
    }
  }

  async function check() {
    state='checking'
    draw()
    try {
      release=await api('desktop.check')
      state=release.version ? 'available' : 'current'
    } catch { state='failed' }
    view()
  }

  async function download() {
    state='downloading'
    draw()
    const timer=setInterval(async()=>{
      const bar=$('.release-panel progress')
      if (!bar) return
      try { bar.value=(await api('desktop.progress')).received } catch {}
    },800)
    try {
      saved=(await api('desktop.download',{version:release.version})).path
      state='ready'
    } catch { state='failed' }
    finally { clearInterval(timer) }
    view()
    if (!$('dialog').open || !$('.release-panel')) toast(state==='ready' ?
      t('更新包已就绪，可在「检查更新」中查看。','Download ready. Open Check for updates to view it.') :
      t('下载失败，请稍后重试。','Download failed. Try again later.'))
  }

  view=draw
  if (['checking','downloading','ready'].includes(state)) draw()
  else check()
}

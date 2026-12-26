import { $, api, btn, close, el, icon, label, modal, primary, product, select, t, toast } from './ui.js'

const title = t('检查更新','Check for updates')
const names = {'mac-arm64':'macOS · Apple Silicon', 'mac-x64':'macOS · Intel', 'win-x64':'Windows · x64'}
const megabytes = bytes=>(bytes/1048576).toFixed(1)+' MB'
const notes = t('发布记录','Release notes')
const retry = t('重试','Try again')
let state = 'idle', release, saved, view
const windows = window.cantoriWindowsUpdates && window.chrome?.webview
let windowsPanel, lastStatus

if (windows) windows.addEventListener('message', ({data})=>{
  if (data?.type !== 'cantoriUpdate') return
  const previous = lastStatus
  lastStatus = data.state
  if (windowsPanel?.visible()) return windowsPanel.draw(data)
  if (previous === data.state) return
  if (data.state==='ready') toast(data.scheduled ?
    t('更新已就绪，将在退出时安装。','Update ready. It will install when you quit.') :
    t('更新已就绪，点「检查更新」安装。','Update ready. Open Check for updates to install.'))
  if (data.state==='available') toast(t('发现新版本，请查看「检查更新」。','A new version is available. Open Check for updates.'))
})

function windowsUpdates(panel, actions, open, preferences) {
  const send = action=>windows.postMessage(action)
  const mode = select({
    manual:t('手动检查','Check manually'),
    notify:t('自动检查，有新版时通知','Check automatically and notify me'),
    auto:t('自动下载并在退出时安装','Download and install on quit')
  },'manual')
  mode.disabled = true
  mode.onchange = ()=>send(mode.value)
  preferences.append(label(t('更新方式','Update preferences'),mode))
  const check = ()=>send('check')
  const restart = async ()=>{
    if (!await window.cantoriCanRestart()) return toast(
      t('请先结束讨论并处理未发送的草稿。','Finish the discussion and send or clear your draft first.'))
    send('restart')
  }
  const message = (heading,detail)=>panel.replaceChildren(el('strong',{role:'status'},heading),el('small',detail))
  const waiting = ()=>message(t('正在检查新版本…','Checking for updates…'),
    t('正在验证 Windows 版更新清单。','Verifying the Windows update feed.'))
  function draw(data) {
    mode.disabled = false
    mode.value = data.mode
    if (data.error==='settings') toast(t('无法保存设置。','Could not save settings.'))
    const version = 'v'+data.version+' · '+megabytes(data.size)
    if (data.state==='ready') {
      message(t('更新已就绪 ','Update ready ')+version, data.scheduled ?
        t('退出时安装，再次打开即为新版。','Installs when you quit. Reopen to use the new version.') :
        t('签名和安装包已通过校验。','The signature and installer have been verified.'))
      const later = data.scheduled ? t('本次跳过','Skip this time') : t('退出时安装','Install on quit')
      actions.replaceChildren(btn('soft',later,()=>send(data.scheduled?'unschedule':'later'),later),
        primary(t('安装并重启','Install and restart'),restart))
    } else if (data.state==='downloading') {
      let progress = panel.querySelector('progress')
      if (!progress) {
        message(t('正在下载并校验…','Downloading and verifying…'),version)
        progress = el('progress',{max:data.size})
        panel.append(progress)
        actions.replaceChildren(open,primary(t('后台下载','Continue in background'),close))
      }
      progress.value = data.received
    } else if (data.state==='available') {
      message(t('发现新版本 ','Available update ')+version,
        t('下载后可选择重启或退出时安装。','After downloading, restart now or install on quit.'))
      actions.replaceChildren(open,primary(t('下载更新','Download update'),()=>send('download')))
    } else if (data.state==='current') {
      message(t('已是最新版本','You’re up to date'),t('当前使用的是最新稳定版。','You’re running the latest stable version.'))
      actions.replaceChildren(open,primary(t('完成','Done'),close))
    } else if (data.state==='failed') {
      message(t('无法完成更新','Update unavailable'),data.error==='verify' ?
        t('更新校验失败，已停止安装。','Verification failed. Nothing was installed.') :
        t('请检查网络和可用空间，或从发布记录手动下载。','Check your connection and free space, or download from Release notes.'))
      actions.replaceChildren(open,primary(retry,check))
    } else {
      waiting()
      actions.replaceChildren(open)
    }
  }
  windowsPanel = {draw, visible:()=>panel.isConnected && $('dialog').open}
  waiting()
  check()
}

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
  const settings = windows && info.target==='win-x64' ? el('div') : null
  modal(t('软件更新','Software update'), el('.line.release-app',
    el('.release-logo',el('img',{src:'/mark.svg',alt:''})),
    el('.grow',el('strong',product),el('small',names[info.target]+'   ·   v'+info.version))),
    panel,settings,actions)
  if (settings) return windowsUpdates(panel,actions,open,settings)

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

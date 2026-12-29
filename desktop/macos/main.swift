import AppKit
import Sparkle
import UniformTypeIdentifiers
import WebKit

private let smoke = CommandLine.arguments.contains("--smoke-test")
private let chinese = Locale.preferredLanguages.first?.hasPrefix("zh") == true
private func text(_ en: String, _ zh: String) -> String { chinese ? zh : en }

// The only announcement on stdout is a private loopback URL. Bound the input
// and never echo a subprocess response, a URL, or a WebKit error to the console.
private func readEndpoint(_ handle: FileHandle) -> URL? {
    var bytes = Data()
    while bytes.count < 512 {
        guard let byte = try? handle.read(upToCount: 1), !byte.isEmpty else { return nil }
        if byte.first == 10 {
            guard let line = String(data: bytes, encoding: .ascii),
                  line.range(of: #"^http://127\.0\.0\.1:[1-9][0-9]{0,4}/#[A-Za-z0-9_-]{16,256}$"#,
                             options: .regularExpression) != nil,
                  let url = URL(string: line), let port = url.port, (1...65535).contains(port)
            else { return nil }
            return url
        }
        bytes.append(byte)
    }
    return nil
}

@main
@MainActor
private final class Desktop: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate,
                             WKScriptMessageHandler, SPUUpdaterDelegate, NSMenuItemValidation {
    static func main() {
        let app = NSApplication.shared
        let delegate = Desktop()
        app.setActivationPolicy(smoke ? .accessory : .regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    private var window: NSWindow!
    private var page: WKWebView!
    private var splash: NSStackView!
    private var process: Process?
    private var input: FileHandle?
    private var port: Int?
    private var timeout: Timer?
    private var temporaryHome: URL?
    private var colorObserver: NSKeyValueObservation?
    private var ready = false
    private var closing = false
    private var failed = false
    private var updates: SPUStandardUpdaterController?
    private var restarting = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSWindow.allowsAutomaticWindowTabbing = false
        let config = WKWebViewConfiguration()
        if !smoke {
            updates = SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: self, userDriverDelegate: nil)
            config.userContentController.add(self, name: "cantoriUpdates")
        }
        makeMenu()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        let size = NSSize(width: min(1370, screen.width * 0.92), height: min(900, screen.height * 0.90))
        window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
        window.title = "Cantori"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.titlebarSeparatorStyle = .none
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.contentMinSize = NSSize(width: 780, height: 540)
        window.backgroundColor = .windowBackgroundColor
        window.center()

        let view = window.contentView!
        page = WKWebView(frame: view.bounds, configuration: config)
        page.autoresizingMask = [.width, .height]
        page.navigationDelegate = self
        page.uiDelegate = self
        page.allowsLinkPreview = false
        page.alphaValue = 0
        view.addSubview(page)

        let spinner = NSProgressIndicator()
        spinner.style = .spinning
        spinner.startAnimation(nil)
        let label = NSTextField(labelWithString: text("Starting Cantori…", "正在启动 Cantori…"))
        label.textColor = .secondaryLabelColor
        splash = NSStackView(views: [spinner, label])
        splash.orientation = .vertical
        splash.spacing = 14
        splash.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(splash)
        NSLayoutConstraint.activate([splash.centerXAnchor.constraint(equalTo: view.centerXAnchor),
                                     splash.centerYAnchor.constraint(equalTo: view.centerYAnchor)])
        colorObserver = page.observe(\.underPageBackgroundColor) { [weak self] _, _ in
            DispatchQueue.main.async { self?.syncWindowBackground() }
        }
        if !smoke {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
        launch()
    }

    private func syncWindowBackground() {
        // Only tint the transparent title bar. WebKit derives prefers-color-scheme
        // from the inherited appearance, even while the page has a manual theme.
        guard ready else { return }
        let color = page.underPageBackgroundColor ?? .windowBackgroundColor
        window.backgroundColor = color.alphaComponent == 1 ? color : .windowBackgroundColor
    }

    private func launch() {
        guard let resources = Bundle.main.resourceURL else { return fail() }
        let child = Process()
        child.executableURL = resources.appendingPathComponent("runtime/bin/python3")
        child.arguments = ["-I", "-B", "-X", "utf8", resources.appendingPathComponent("server.py").path]
        let stdin = Pipe(), stdout = Pipe()
        child.standardInput = stdin
        child.standardOutput = stdout
        child.standardError = FileHandle.nullDevice
        do {
            var project = FileManager.default.homeDirectoryForCurrentUser
            if smoke {
                // No user history, login profile, or persistent app settings in a smoke test.
                project = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                try FileManager.default.createDirectory(at: project, withIntermediateDirectories: false,
                                                        attributes: [.posixPermissions: 0o700])
                temporaryHome = project
                child.environment = ["HOME": project.path, "TMPDIR": project.path,
                                     "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"]
            } else {
                let args = Array(CommandLine.arguments.dropFirst())
                let path = args.first == "--project" ? args.dropFirst().first : args.first
                if let path, !path.hasPrefix("-") {
                    project = URL(fileURLWithPath: (path as NSString).expandingTildeInPath, isDirectory: true)
                }
            }
            child.currentDirectoryURL = project
            child.terminationHandler = { [weak self] ended in
                DispatchQueue.main.async {
                    if self?.process === ended { self?.fail() }
                }
            }
            process = child
            input = stdin.fileHandleForWriting
            try child.run()
        } catch {
            process = nil
            return fail()
        }

        let output = stdout.fileHandleForReading
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let endpoint = readEndpoint(output)
            DispatchQueue.main.async {
                guard let self, self.process === child, !self.failed else { return }
                guard let endpoint else { return self.fail() }
                self.port = endpoint.port
                self.page.load(URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData))
            }
        }
        armTimeout()
    }

    private func armTimeout() {
        timeout?.invalidate()
        timeout = Timer.scheduledTimer(withTimeInterval: smoke ? 45 : 90, repeats: false) { [weak self] _ in
            DispatchQueue.main.async { self?.fail() }
        }
    }

    // Closing stdin is the graceful shutdown signal, including when the app
    // dies unexpectedly. Escalate only for this child if it cannot shut down.
    private func stop(_ completion: @escaping () -> Void) {
        closing = true
        timeout?.invalidate()
        page?.stopLoading()
        port = nil
        let child = process
        process = nil
        try? input?.close()
        input = nil
        let home = temporaryHome
        temporaryHome = nil
        DispatchQueue.global().async {
            if let child {
                for _ in 0..<80 where child.isRunning { usleep(25_000) }
                if child.isRunning { child.terminate() }
                for _ in 0..<40 where child.isRunning { usleep(25_000) }
                if child.isRunning { kill(child.processIdentifier, SIGKILL) }
                child.waitUntilExit()
            }
            if let home { try? FileManager.default.removeItem(at: home) }
            DispatchQueue.main.async { completion() }
        }
    }

    private func finishSmoke(_ success: Bool) {
        stop {
            if success { print("OK") }
            exit(success ? 0 : 1)
        }
    }

    private func fail() {
        guard !failed, !closing else { return }
        failed = true
        timeout?.invalidate()
        if smoke { return finishSmoke(false) }
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = text("Cantori couldn’t connect to its local service", "无法连接 Cantori 本地服务")
        alert.informativeText = text("Quit and reopen the app. If the problem continues, reinstall it from the disk image.",
                                     "请退出并重新打开应用。如果问题仍然存在，请使用磁盘镜像重新安装。")
        alert.addButton(withTitle: text("Quit", "退出"))
        alert.beginSheetModal(for: window) { _ in NSApp.terminate(nil) }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func updaterWillRelaunchApplication(_ updater: SPUUpdater) {
        restarting = true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if closing { return .terminateLater }
        if restarting && ready && !failed && local(page.url) {
            restarting = false
            // Work may have started since the user opened the update panel.
            page.callAsyncJavaScript("return await window.cantoriCanRestart()", arguments: [:],
                                     in: nil, in: .page) { [weak self] result in
                guard let self else { return sender.reply(toApplicationShouldTerminate: false) }
                if (try? result.get() as? Bool) != true {
                    let alert = NSAlert()
                    alert.messageText = text("Restart Cantori now?", "现在重启 Cantori？")
                    alert.informativeText = text("A discussion may still be running or a draft unsent. Finish your work before restarting.",
                                                 "可能还有进行中的讨论或未发送的草稿。建议先完成工作。")
                    alert.addButton(withTitle: text("Keep working", "继续工作"))
                    alert.addButton(withTitle: text("Restart", "重启"))
                    guard alert.runModal() == .alertSecondButtonReturn else {
                        return sender.reply(toApplicationShouldTerminate: false)
                    }
                }
                self.stop { sender.reply(toApplicationShouldTerminate: true) }
            }
            return .terminateLater
        }
        stop { sender.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    // ui.js immediately removes the fragment, and reloading to change
    // languages must still work. Nothing outside this exact origin and path
    // can become the top-level document, including redirects and popups.
    private func local(_ url: URL?) -> Bool {
        guard let url, let port else { return false }
        return url.scheme == "http" && url.host == "127.0.0.1" && url.port == port && url.path == "/"
            && url.query == nil && url.user == nil && url.password == nil
    }

    private func trusted(_ frame: WKFrameInfo) -> Bool {
        let origin = frame.securityOrigin
        return !smoke && ready && frame.isMainFrame && local(page.url) && origin.protocol == "http"
            && origin.host == "127.0.0.1" && origin.port == port
    }

    // Reply links target a new window. Never let an external page enter the
    // web view or share the local document's capabilities.
    private func openReplyLink(_ action: WKNavigationAction) {
        guard !closing, !failed, trusted(action.sourceFrame), action.targetFrame == nil,
              action.navigationType == .linkActivated, !action.shouldPerformDownload,
              action.request.httpMethod == "GET", let url = action.request.url,
              url.absoluteString.utf8.count <= 8192, url.scheme == "https" || url.scheme == "http",
              let host = url.host, !host.isEmpty, url.user == nil, url.password == nil,
              !(host == "127.0.0.1" && url.port == port) else { return }
        NSWorkspace.shared.open(url)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.targetFrame == nil {
            decisionHandler(.cancel)
            openReplyLink(action)
            return
        }
        guard action.targetFrame?.isMainFrame == true, let url = action.request.url else {
            return decisionHandler(.cancel)
        }
        if action.shouldPerformDownload, trusted(action.sourceFrame), let port,
           url.absoluteString.hasPrefix("blob:http://127.0.0.1:\(port)/") {
            return decisionHandler(.download)
        }
        decisionHandler(local(url) && action.request.httpMethod == "GET" ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let reply = response.response as? HTTPURLResponse
        let allowed = response.isForMainFrame && local(reply?.url) && reply?.statusCode == 200
            && reply?.mimeType == "text/html"
        decisionHandler(allowed ? .allow : .cancel)
        if !allowed && !ready { fail() }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        checkReady()
    }

    private func checkReady() {
        guard !closing, !failed, local(page.url) else { return }
        let script = """
        (() => {
          const root = document.querySelector('#workspace')
          // A restored meeting can include failed turns nested under .desk.
          if (root?.querySelector(':scope > .problem')) return -1
          return root?.childElementCount && document.querySelector('.brand') ? 1 : 0
        })()
        """
        page.evaluateJavaScript(script) { [weak self] value, _ in
            guard let self, !self.closing, !self.failed else { return }
            if value as? Int == -1 { return self.fail() }
            if value as? Int == 1 {
                self.timeout?.invalidate()
                self.ready = true
                if smoke { return self.finishSmoke(true) }
                self.splash.isHidden = true
                self.page.alphaValue = 1
                self.window.makeFirstResponder(self.page)
                self.syncWindowBackground()
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { self.checkReady() }
            }
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled { fail() }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled { fail() }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { fail() }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        openReplyLink(navigationAction)
        return nil
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        guard prompt == "cantori:choose-directory", trusted(frame) else { return completionHandler(nil) }
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = text("Choose Folder", "选取文件夹")
        if let path = defaultText, path.hasPrefix("/"), !path.hasPrefix("//") {
            panel.directoryURL = URL(fileURLWithPath: path, isDirectory: true)
        }
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.url?.standardizedFileURL.path : nil)
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        guard trusted(frame) else { return completionHandler(false) }
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: text("Continue", "继续"))
        alert.addButton(withTitle: text("Cancel", "取消")).keyEquivalent = "\u{1b}"
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        guard !smoke, local(page.url), response.mimeType == "text/markdown" else { return completionHandler(nil) }
        let save = NSSavePanel()
        save.allowedContentTypes = [UTType(filenameExtension: "md") ?? .plainText]
        save.nameFieldStringValue = suggestedFilename.hasSuffix(".md") ? suggestedFilename : "Cantori.md"
        save.beginSheetModal(for: window) { result in completionHandler(result == .OK ? save.url : nil) }
    }

    private func makeMenu() {
        let bar = NSMenu()
        NSApp.mainMenu = bar
        func menu(_ name: String) -> NSMenu {
            let menu = NSMenu(title: name)
            bar.addItem(withTitle: name, action: nil, keyEquivalent: "").submenu = menu
            return menu
        }
        let app = menu("Cantori")
        app.addItem(withTitle: text("About Cantori", "关于 Cantori"),
                    action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        if let updates {
            app.addItem(withTitle: text("Check for Updates…", "检查更新…"),
                        action: #selector(SPUStandardUpdaterController.checkForUpdates(_:)), keyEquivalent: "").target = updates
            app.addItem(withTitle: text("Check for Updates Automatically", "自动检查更新"),
                        action: #selector(toggleChecks), keyEquivalent: "").target = self
            app.addItem(withTitle: text("Download and Install on Quit", "自动下载并在退出时安装"),
                        action: #selector(toggleDownloads), keyEquivalent: "").target = self
        }
        app.addItem(.separator())
        app.addItem(withTitle: text("Hide Cantori", "隐藏 Cantori"),
                    action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: text("Hide Others", "隐藏其他"),
                    action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
            .keyEquivalentModifierMask = [.option, .command]
        app.addItem(withTitle: text("Show All", "全部显示"),
                    action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: text("Quit Cantori", "退出 Cantori"),
                    action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")

        let file = menu(text("File", "文件"))
        file.addItem(withTitle: text("New Meeting", "新会议"), action: #selector(newMeeting), keyEquivalent: "n").target = self
        file.addItem(withTitle: text("Search Meetings…", "搜索会议…"), action: #selector(search), keyEquivalent: "k").target = self
        file.addItem(.separator())
        file.addItem(withTitle: text("Close Window", "关闭窗口"),
                     action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")

        let edit = menu(text("Edit", "编辑"))
        for (title, selector, key) in [(text("Undo", "撤销"), "undo:", "z"), (text("Redo", "重做"), "redo:", "Z"),
                                       ("", "", ""), (text("Cut", "剪切"), "cut:", "x"),
                                       (text("Copy", "拷贝"), "copy:", "c"), (text("Paste", "粘贴"), "paste:", "v"),
                                       (text("Select All", "全选"), "selectAll:", "a")] {
            if title.isEmpty { edit.addItem(.separator()) }
            else { edit.addItem(withTitle: title, action: Selector(selector), keyEquivalent: key) }
        }
        edit.addItem(.separator())
        edit.addItem(withTitle: text("Find in Meeting…", "在会议中查找…"), action: #selector(findInMeeting), keyEquivalent: "f").target = self
        let windows = menu(text("Window", "窗口"))
        NSApp.windowsMenu = windows
        windows.addItem(withTitle: text("Minimize", "最小化"),
                        action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: text("Zoom", "缩放"),
                        action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        windows.addItem(withTitle: text("Enter Full Screen", "进入全屏幕"),
                        action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
            .keyEquivalentModifierMask = [.control, .command]
    }

    private func invoke(_ script: String) {
        if ready && !closing && local(page.url) { page.evaluateJavaScript(script, completionHandler: nil) }
    }

    // Only the local top-level page may ask Sparkle to show its native UI.
    // The web view cannot choose a feed, an installer, or change consent.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "cantoriUpdates", message.body as? String == "check",
              message.webView === page, trusted(message.frameInfo), !closing,
              let updates, updates.updater.canCheckForUpdates else { return }
        updates.checkForUpdates(nil)
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        guard let updater = updates?.updater else { return true }
        switch item.action {
        case #selector(toggleChecks):
            item.state = updater.automaticallyChecksForUpdates ? .on : .off
        case #selector(toggleDownloads):
            let enabled = updater.automaticallyChecksForUpdates
            item.state = enabled && updater.automaticallyDownloadsUpdates ? .on : .off
            return enabled
        default: break
        }
        return true
    }

    @objc private func toggleChecks() {
        updates?.updater.automaticallyChecksForUpdates.toggle()
    }
    @objc private func toggleDownloads() {
        updates?.updater.automaticallyDownloadsUpdates.toggle()
    }
    @objc private func newMeeting() {
        invoke("document.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyN', altKey: true}))")
    }
    @objc private func findInMeeting() {
        invoke("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'f', metaKey: true}))")
    }
    @objc private func search() {
        invoke("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'k', metaKey: true}))")
    }
}

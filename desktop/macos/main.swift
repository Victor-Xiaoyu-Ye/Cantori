import AppKit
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
private final class Desktop: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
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

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSWindow.allowsAutomaticWindowTabbing = false
        makeMenu()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        let size = NSSize(width: min(1370, screen.width * 0.92), height: min(900, screen.height * 0.90))
        window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
        window.title = "Harness Mux"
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
        let label = NSTextField(labelWithString: text("Starting Harness Mux…", "正在启动 Harness Mux…"))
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
        alert.messageText = text("Harness Mux couldn’t connect to its local service", "无法连接 Harness Mux 本地服务")
        alert.informativeText = text("Quit and reopen the app. If the problem continues, reinstall it from the disk image.",
                                     "请退出并重新打开应用。如果问题仍然存在，请使用磁盘镜像重新安装。")
        alert.addButton(withTitle: text("Quit", "退出"))
        alert.beginSheetModal(for: window) { _ in NSApp.terminate(nil) }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if closing { return .terminateLater }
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

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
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
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? { nil }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        guard prompt == "hmux:choose-directory", trusted(frame) else { return completionHandler(nil) }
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
        save.nameFieldStringValue = suggestedFilename.hasSuffix(".md") ? suggestedFilename : "Harness Mux.md"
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
        let app = menu("Harness Mux")
        app.addItem(withTitle: text("About Harness Mux", "关于 Harness Mux"),
                    action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(withTitle: text("Check for Updates…", "检查更新…"),
                    action: #selector(checkUpdates), keyEquivalent: "").target = self
        app.addItem(.separator())
        app.addItem(withTitle: text("Hide Harness Mux", "隐藏 Harness Mux"),
                    action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: text("Hide Others", "隐藏其他"),
                    action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
            .keyEquivalentModifierMask = [.option, .command]
        app.addItem(withTitle: text("Show All", "全部显示"),
                    action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: text("Quit Harness Mux", "退出 Harness Mux"),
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

    @objc private func checkUpdates() { invoke("window.hmuxCheckUpdates?.()") }
    @objc private func newMeeting() {
        invoke("document.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyN', altKey: true}))")
    }
    @objc private func search() {
        invoke("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'k', metaKey: true}))")
    }
}

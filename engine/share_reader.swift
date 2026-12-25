// Short-lived, cookie-free WebKit renderer for a user-selected public conversation.
// Runs outside the desktop WebView, with no bridge, file URL access or browser profile.
import AppKit
import WebKit

struct Site {
  let domains: [String]
  let assets: [String]

  static let supported = [
    Site(
      domains: ["chatgpt.com", "chat.openai.com"],
      assets: ["cdn.oaistatic.com", "persistent.oaistatic.com"]),
    Site(domains: ["claude.ai"], assets: ["assets-proxy.anthropic.com", "assets.claude.ai"]),
    Site(
      domains: ["g.co", "gemini.google.com"],
      assets: ["gemini.gstatic.com", "www.gstatic.com", "ssl.gstatic.com", "fonts.googleapis.com"]),
    Site(domains: ["chat.deepseek.com"], assets: ["fe-static.deepseek.com", "cdn.deepseek.com"]),
  ]

  func permits(_ url: URL) -> Bool {
    guard url.scheme == "https", let host = url.host, domains.contains(host), url.user == nil,
      url.password == nil, url.port == nil
    else { return false }
    let prefix = host == "g.co" ? "/gemini/share/" : "/share/"
    return url.path.range(of: "^" + prefix + "[a-zA-Z0-9_-]{4,160}/?$", options: .regularExpression)
      != nil
  }

  var rules: String {
    let hosts = (domains + assets).map { $0.replacingOccurrences(of: ".", with: "\\.") }
    // One allow rule per origin. WebKit content blockers don't support alternation.
    var policy: [[String: Any]] = [
      ["trigger": ["url-filter": ".*"], "action": ["type": "block"]]
    ]
    for host in hosts {
      policy.append([
        "trigger": ["url-filter": "^https://" + host + "/"],
        "action": ["type": "ignore-previous-rules"],
      ])
    }
    policy.append([
      "trigger": ["url-filter": ".*", "resource-type": ["image", "media", "font"]],
      "action": ["type": "block"],
    ])
    return String(data: try! JSONSerialization.data(withJSONObject: policy), encoding: .utf8)!
  }
}

// Collect rendered message text. Do not read the page's internal data stores.
let collect = #"""
  (() => {
      const messages = [];
      const user = '[data-message-role="user"], [data-message-author-role="user"], [data-testid="user-message"], user-query';
      const bot = '[data-message-role="assistant"], [data-message-author-role="assistant"], [data-testid="assistant-message"], .font-claude-response, model-response';
      const sel = user + ', ' + bot + ', .ds-message';
      let size = 0;
      for (const box of document.querySelectorAll(sel)) {
          if (box.parentElement?.closest(sel) || !box.getClientRects().length || box.closest('[aria-hidden="true"]')) continue;
          let role = box.matches(user) ? 'user' : box.matches(bot) ? 'assistant' : '';
          if (!role && box.matches('.ds-message')) role = box.querySelector('.ds-markdown') ? 'assistant' : 'user';
          if (!role) continue;
          const nodes = box.querySelectorAll('.markdown, .query-text, .ds-markdown, .whitespace-pre-wrap, .standard-markdown');
          const parts = Array.from(nodes).filter(n => !n.parentElement.closest('.markdown,.query-text,.ds-markdown,.whitespace-pre-wrap,.standard-markdown') && n.getClientRects().length);
          const text = (parts.length ? parts.map(n => n.innerText).join('\n') : box.innerText).trim();
          if (text) messages.push({role,content:text});
          size += text.length;
          if (size > 4000000 || messages.length > 20000) return 'large';
      }
      return messages.length ? JSON.stringify({title:document.title,messages}) : '';
  })()
  """#

final class Reader: NSObject, WKNavigationDelegate {
  let url: URL
  let site: Site
  var web: WKWebView!
  var previous = ""
  var stable = 0
  var loaded = false

  init(url: URL, site: Site) {
    self.url = url
    self.site = site
  }

  func permits(_ target: URL) -> Bool {
    site.permits(target) && target.lastPathComponent == url.lastPathComponent
  }

  func start() {
    let config = WKWebViewConfiguration()
    config.websiteDataStore = .nonPersistent()
    config.preferences.javaScriptCanOpenWindowsAutomatically = false
    config.mediaTypesRequiringUserActionForPlayback = .all
    let store = WKContentRuleListStore(url: FileManager.default.temporaryDirectory)!
    store.compileContentRuleList(
      forIdentifier: "ailab3-public-" + url.host!,
      encodedContentRuleList: site.rules
    ) { rules, error in
      guard let rules = rules else { exit(4) }
      config.userContentController.add(rules)
      self.web = WKWebView(
        frame: CGRect(x: 0, y: 0, width: 1100, height: 850), configuration: config)
      self.web.navigationDelegate = self
      self.web.load(
        URLRequest(url: self.url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15))
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 21) { exit(5) }
  }

  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let u = action.request.url, permits(u), action.targetFrame?.isMainFrame == true,
      action.request.httpMethod == "GET", !action.shouldPerformDownload
    else {
      decisionHandler(.cancel)
      return
    }
    decisionHandler(.allow)
  }

  func webView(
    _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
    decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
  ) {
    guard response.isForMainFrame, let u = response.response.url, permits(u),
      let http = response.response as? HTTPURLResponse, http.statusCode == 200,
      http.mimeType == "text/html", http.expectedContentLength <= 8_000_000
    else {
      decisionHandler(.cancel)
      exit(6)
    }
    decisionHandler(.allow)
  }

  func webView(
    _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
    withError error: Error
  ) { exit(6) }
  func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
    exit(6)
  }
  func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
    guard !loaded else { return }
    loaded = true
    poll(0)
  }
  func poll(_ n: Int) {
    guard let u = web.url, permits(u), n < 18 else { exit(7) }
    web.evaluateJavaScript(collect, in: nil, in: .defaultClient) { result in
      guard case .success(let value) = result, let raw = value as? String else { exit(8) }
      if raw == "large" { exit(9) }
      self.stable = !raw.isEmpty && raw == self.previous ? self.stable + 1 : 0
      if self.stable >= 2 {
        FileHandle.standardOutput.write(Data(raw.utf8))
        exit(0)
      }
      self.previous = raw
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.55) { self.poll(n + 1) }
    }
  }
}

let input = FileHandle.standardInput.readDataToEndOfFile()
guard let link = String(data: input, encoding: .utf8), let url = URL(string: link),
  url.query == nil, url.fragment == nil,
  let site = Site.supported.first(where: { $0.permits(url) })
else { exit(2) }
_ = NSApplication.shared
NSApp.setActivationPolicy(.prohibited)
let reader = Reader(url: url, site: site)
reader.start()
NSApp.run()

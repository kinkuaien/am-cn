import AppKit
import ApplicationServices
import Foundation

// Only the Music app is addressed. No mouse events, key events or clipboard.
typealias Element = AXUIElement
struct Request: Decodable {
  let catalogID: String
  let title: String
  let artists: [String]
  let playlistID: String
  let album: String
  let playlist: String
}
struct Issue: Error {
  let message: String
  init(_ message: String) { self.message = message }
}
func reply(_ status: String, _ detail: String) {
  let data = try! JSONSerialization.data(withJSONObject: ["status": status, "detail": detail])
  FileHandle.standardOutput.write(data)
}
func get(_ item: Element, _ name: String) -> CFTypeRef? {
  var result: CFTypeRef?
  AXUIElementCopyAttributeValue(item, name as CFString, &result)
  return result
}
func text(_ e: Element, _ name: String) -> String { get(e, name) as? String ?? "" }
func children(_ e: Element, _ name: String = "AXChildren") -> [Element] {
  get(e, name) as? [Element] ?? []
}
func role(_ e: Element) -> String { text(e, "AXRole") }
func identifier(_ e: Element) -> String { text(e, "AXIdentifier") }
func enabled(_ e: Element) -> Bool { (get(e, "AXEnabled") as? Bool) == true }
func pause(_ seconds: Double) { Thread.sleep(forTimeInterval: seconds) }
func normalized(_ s: String) -> String {
  s.precomposedStringWithCompatibilityMapping.lowercased().replacingOccurrences(of: "’", with: "'")
    .filter {
      !$0.isWhitespace && !$0.isNewline
        && !["\u{200b}", "\u{200e}", "\u{200f}", "\u{feff}"].contains($0)
    }
}
func albumKey(_ s: String) -> String {
  let name = normalized(s)
  for suffix in ["-single", "-ep", "-单曲"] where name.hasSuffix(suffix) {
    return String(name.dropLast(suffix.count))
  }
  return name
}
func action(_ e: Element, _ name: String) -> AXError {
  // Cocoa opens menus synchronously. A timeout on the first press can be normal.
  AXUIElementSetMessagingTimeout(e, 0.35)
  return AXUIElementPerformAction(e, name as CFString)
}
func details(_ e: Element, _ depth: Int) -> [Element] {
  if identifier(e) == "detailsScroller" { return [e] }
  if depth == 0 || !["AXWindow", "AXSplitGroup", "AXGroup"].contains(role(e)) { return [] }
  return children(e).flatMap { details($0, depth - 1) }
}
func locate(_ ref: Element, _ req: Request) -> Element? {
  let pages = children(ref, "AXWindows").filter {
    text($0, "AXSubrole") == "AXStandardWindow" && (get($0, "AXMinimized") as? Bool) != true
  }.flatMap { details($0, 4) }
  guard pages.count == 1 else { return nil }
  let contents = children(pages[0])
  guard let title = contents.first(where: { identifier($0) == "title" }),
    albumKey(text(title, "AXValue")) == albumKey(req.album)
  else { return nil }
  let artists = contents.filter { identifier($0) == "artist" }.map { text($0, "AXValue") }
  let tables = contents.filter { identifier($0) == "trackTable" && role($0) == "AXTable" }
  let rows = tables.flatMap { children($0, "AXSelectedRows") }
  guard rows.count == 1 else { return nil }
  let cells = children(rows[0]).flatMap { children($0) }
  let labels = cells.filter { role($0) == "AXStaticText" }
  let rowArtists = labels.filter { ["secondaryLine", "valueField"].contains(identifier($0)) }.map {
    text($0, "AXValue")
  }
  let allowed = Set(req.artists.map(normalized))
  guard labels.contains(where: { normalized(text($0, "AXValue")) == normalized(req.title) }),
    (rowArtists.isEmpty ? artists : rowArtists).contains(where: { allowed.contains(normalized($0)) }
    )
  else { return nil }
  let buttons = cells.filter {
    identifier($0) == "actionButton" && role($0) == "AXButton" && enabled($0)
  }
  return buttons.count == 1 ? buttons.first : nil
}

func findPlaylist(_ menu: Element, _ wanted: String, _ depth: Int = 0) -> Element? {
  guard depth < 12 else { return nil }
  let options = children(menu).filter { role($0) == "AXMenuItem" }
  if let result = options.first(where: {
    identifier($0) == "doAddToPlaylistCommand:" && text($0, "AXTitle") == wanted && enabled($0)
  }) {
    return result
  }
  for entry in options {
    for sub in children(entry) where role(sub) == "AXMenu" {
      if let result = findPlaylist(sub, wanted, depth + 1) { return result }
    }
  }
  return nil
}

// Read back the name-to-ID mapping after navigation. No interpolated script input.
func stillUnique(_ req: Request) throws -> Bool {
  let task = Process()
  let pipe = Pipe()
  task.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
  task.arguments = [
    "-l", "JavaScript", "-e",
    """
    function run([id, name]) {
        const lists = Application('Music').userPlaylists
        const names = lists.name(), ids = lists.persistentID()
        const pos = ids.indexOf(id)
        return pos >= 0 && names[pos] === name && names.filter(n=>n===name).length===1 &&
          !lists.smart()[pos] && lists.specialKind()[pos]==='none' && lists.class()[pos]==='userPlaylist'
    }
    """, req.playlistID, req.playlist,
  ]
  task.standardOutput = pipe
  try task.run()
  task.waitUntilExit()
  let result = String(decoding: pipe.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
  return task.terminationStatus == 0
    && result.trimmingCharacters(in: .whitespacesAndNewlines) == "true"
}

func submit(_ req: Request) throws {
  guard req.catalogID.range(of: "^[1-9][0-9]{0,18}$", options: .regularExpression) != nil,
    !req.artists.isEmpty,
    req.playlistID.range(of: "^[0-9A-F]{16}$", options: .regularExpression) != nil,
    [req.title, req.album, req.playlist].allSatisfy({ !$0.isEmpty }),
    let url = URL(string: "music://music.apple.com/cn/song/" + req.catalogID)
  else { throw Issue("国区歌曲参数无效") }
  guard
    let app = NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.Music")
      .first
  else {
    throw Issue("请先打开音乐 App")
  }
  let ref = AXUIElementCreateApplication(app.processIdentifier)
  AXUIElementSetMessagingTimeout(ref, 1)
  guard !children(ref, "AXWindows").isEmpty else { throw Issue("请打开音乐 App 主窗口") }
  let opener = Process()
  opener.executableURL = URL(fileURLWithPath: "/usr/bin/open")
  opener.arguments = ["-g", "-b", "com.apple.Music", url.absoluteString]
  try opener.run()
  opener.waitUntilExit()
  guard opener.terminationStatus == 0 else { throw Issue("无法打开国区歌曲链接") }
  let deadline = ProcessInfo.processInfo.systemUptime + 10
  pause(0.42)
  var verified: Element?
  repeat {
    if let candidate = locate(ref, req) {
      pause(0.18)
      if let second = locate(ref, req), CFEqual(candidate, second) {
        verified = second
        break
      }
    }
    pause(0.22)
  } while ProcessInfo.processInfo.systemUptime < deadline
  guard let button = verified else { throw Issue("无法在音乐 App 同时确认选中行、曲名、艺人和专辑，未点击添加。请检查窗口、网络及语言。") }
  guard try stillUnique(req) else { throw Issue("目标歌单 ID 和名称未能再次确认，已停止") }
  guard children(button).isEmpty else { throw Issue("歌曲菜单已被打开，请收起菜单后再试") }
  _ = action(button, "AXPress")
  var popup: Element?
  for _ in 0..<14 {
    if let m = children(button).first(where: { role($0) == "AXMenu" }) {
      popup = m
      break
    }
    pause(0.08)
  }
  guard let menu = popup else { throw Issue("未找到歌曲操作菜单，未添加") }
  defer { _ = action(menu, "AXCancel") }
  guard
    let add = children(menu).first(where: {
      identifier($0) == "addToPlaylistBaseAction:" && enabled($0)
    }),
    let choices = children(add).first(where: { role($0) == "AXMenu" }),
    let dest = findPlaylist(choices, req.playlist)
  else {
    throw Issue("未找到同名的可写播放列表，请检查同步状态和歌单权限")
  }
  guard let again = locate(ref, req), CFEqual(again, button), text(dest, "AXTitle") == req.playlist
  else {
    throw Issue("页面或目标歌单已变化，已停止")
  }
  if CommandLine.arguments.contains("--inspect") {
    reply("matched", "")
    return
  }
  let result = action(dest, "AXPress")
  reply("submitted", String(result.rawValue))  // The caller verifies actual playlist membership.
}

do {
  if !AXIsProcessTrusted() {
    throw Issue("需要在系统设置的隐私与安全性 → 辅助功能中允许当前宿主控制音乐界面")
  }
  if CommandLine.arguments.contains("--check") {
    reply("ready", "")
  } else {
    let request = try JSONDecoder().decode(
      Request.self, from: FileHandle.standardInput.readDataToEndOfFile())
    try submit(request)
  }
} catch let issue as Issue { reply("blocked", issue.message) } catch {
  reply("blocked", "音乐界面操作失败，请检查歌曲参数及系统权限")
}

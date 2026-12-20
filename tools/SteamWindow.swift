import AppKit

/// Only the Steam webhelper working in this bottle can own its login and library
/// windows. The Wine executable (and even the client name) can match other bottles.
struct SteamWindow {
    let directory: URL

    var helpers: [NSRunningApplication] { applications(named: "steamwebhelper_real.exe") }

    enum State { case waiting, hidden, visible }

    func state(includingHidden: Bool = false) -> State {
        let owners = helpers.map(\.processIdentifier)
        let scope: CGWindowListOption = includingHidden ? .optionAll : .optionOnScreenOnly
        guard !owners.isEmpty,
              let windows = CGWindowListCopyWindowInfo([scope, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]] else { return .waiting }
        return Self.state(of: windows, owners: owners)
    }

    static func state(of windows: [[String: Any]], owners: [pid_t]) -> State {
        var result: State = .waiting
        for info in windows {
            guard let pid = info[kCGWindowOwnerPID as String] as? pid_t, owners.contains(pid),
                  info[kCGWindowLayer as String] as? Int == 0,
                  let bounds = info[kCGWindowBounds as String] as? [String: CGFloat],
                  let width = bounds["Width"], let height = bounds["Height"],
                  width >= 300, height >= 200 else { continue }
            if info[kCGWindowIsOnscreen as String] as? Bool == true { return .visible }
            // CEF creates a hidden square surface before it can accept Open.
            // Only use a landscape client window as an early readiness hint.
            if width > height { result = .hidden }
        }
        return result
    }

    // The wrapper itself never owns a window. A regular application under
    // Steam's original name means the client launched the browser directly.
    var hasUnwrappedBrowser: Bool { !applications(named: "steamwebhelper.exe").isEmpty }

    private func applications(named executable: String) -> [NSRunningApplication] {
        var folder = stat()
        guard stat(directory.path, &folder) == 0 else { return [] }
        return NSWorkspace.shared.runningApplications.filter { app in
            guard app.activationPolicy == .regular else { return false }
            var name = [CChar](repeating: 0, count: 128)
            guard proc_name(app.processIdentifier, &name, UInt32(name.count)) > 0,
                  String(cString: name) == executable else { return false }
            var paths = proc_vnodepathinfo()
            let size = Int32(MemoryLayout.size(ofValue: paths))
            guard proc_pidinfo(app.processIdentifier, PROC_PIDVNODEPATHINFO, 0, &paths, size) == size else { return false }
            let cwd = paths.pvi_cdir.vip_vi.vi_stat
            return cwd.vst_dev == folder.st_dev && cwd.vst_ino == folder.st_ino
        }
    }
}

/// Steam can load its desktop hidden before Wine creates a macOS window.
/// Look only at new events in this bottle, never at an earlier launch.
struct SteamReopen {
    static let grace: TimeInterval = 0.5

    private let log: URL
    private var start = stat()

    init(directory: URL) {
        log = directory.appendingPathComponent("logs/webhelper.txt")
        stat(log.path, &start)
    }

    func shouldRetry(_ state: SteamWindow.State, after elapsed: TimeInterval) -> Bool {
        // Give the first Open time to land. Preserve the old fallback when
        // neither the window nor a desktop load event is available.
        guard state != .visible, elapsed >= Self.grace else { return false }
        if state == .hidden || elapsed >= 5 { return true }

        var current = stat()
        guard stat(log.path, &current) == 0, current.st_mode & S_IFMT == S_IFREG else { return false }
        let same = current.st_ino == start.st_ino && current.st_size >= start.st_size
        let offset = max(same ? start.st_size : 0, current.st_size - 16 * 1024)
        guard current.st_size > offset, let file = try? FileHandle(forReadingFrom: log) else { return false }
        defer { try? file.close() }
        guard (try? file.seek(toOffset: UInt64(offset))) != nil,
              let data = try? file.read(upToCount: Int(current.st_size - offset)) else { return false }
        return String(decoding: data, as: UTF8.self).split(whereSeparator: \.isNewline).contains {
            $0.contains("] SP Desktop_") && $0.contains(": STARTUP LoadEnd")
        }
    }
}

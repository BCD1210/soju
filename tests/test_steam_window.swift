import AppKit

@main struct SteamWindowTests {
    static func main() throws {
        func window(_ width: CGFloat, _ height: CGFloat, shown: Bool = false,
                    pid: pid_t = 10, layer: Int = 0) -> [String: Any] {
            var info: [String: Any] = [
                kCGWindowOwnerPID as String: pid, kCGWindowLayer as String: layer,
                kCGWindowBounds as String: ["Width": width, "Height": height]
            ]
            if shown { info[kCGWindowIsOnscreen as String] = true }
            return info
        }
        let noise = [window(500, 500), window(1280, 800, shown: true, pid: 11),
                     window(420, 220, shown: true, layer: 3), window(1, 1, shown: true)]
        assert(SteamWindow.state(of: noise, owners: [10]) == .waiting)
        let hidden = noise + [window(1280, 800)]
        assert(SteamWindow.state(of: hidden, owners: [10]) == .hidden)
        let login = window(520, 620, shown: true)
        assert(SteamWindow.state(of: hidden + [login], owners: [10]) == .visible)

        let files = FileManager.default
        let steam = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let log = steam.appendingPathComponent("logs/webhelper.txt")
        try files.createDirectory(at: log.deletingLastPathComponent(), withIntermediateDirectories: true)
        defer { try? files.removeItem(at: steam) }
        let missing = SteamReopen(directory: steam)
        assert(!missing.shouldRetry(.hidden, after: 0.2))
        assert(missing.shouldRetry(.hidden, after: 0.6))
        assert(!missing.shouldRetry(.waiting, after: 3))
        assert(missing.shouldRetry(.waiting, after: 5))
        assert(!missing.shouldRetry(.visible, after: 5))

        // The desktop can load before Wine registers any window with macOS.
        let ready = Data("[09:48:38] SP Desktop_uid0: STARTUP LoadEnd t=4.093 +31.8ms from create\r\n".utf8)
        try ready.write(to: log)
        assert(missing.shouldRetry(.waiting, after: 3))
        let request = SteamReopen(directory: steam)
        let file = try FileHandle(forWritingTo: log)
        try file.seekToEnd()
        try file.write(contentsOf: Data("[09:48:36] SP Desktop_uid0: STARTUP BrowserCreated\r\n[09:48:36] SteamBrowser: STARTUP LoadEnd\r\n".utf8))
        assert(!request.shouldRetry(.waiting, after: 2))
        try file.write(contentsOf: ready)
        try file.close()
        assert(request.shouldRetry(.waiting, after: 3))
        assert(!request.shouldRetry(.visible, after: 3))
        let next = SteamReopen(directory: steam)
        assert(!next.shouldRetry(.waiting, after: 3))
        try ready.write(to: log, options: .atomic)
        assert(next.shouldRetry(.waiting, after: 3))
        print("Steam window: ok")
    }
}

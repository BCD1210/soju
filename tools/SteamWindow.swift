import AppKit

/// Only the Steam webhelper working in this bottle can own its login and library
/// windows. The Wine executable (and even the client name) can match other bottles.
struct SteamWindow {
    let directory: URL

    var helpers: [NSRunningApplication] { applications(named: "steamwebhelper_real.exe") }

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

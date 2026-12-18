import AppKit
import SwiftUI

private extension SteamWindow {
    var isVisible: Bool {
        let owners = helpers.map(\.processIdentifier)
        guard !owners.isEmpty,
              let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]] else { return false }
        return windows.contains { info in
            // Ignore menus, tooltips and the tiny hidden browser surfaces.
            guard let pid = info[kCGWindowOwnerPID as String] as? pid_t, owners.contains(pid),
                  info[kCGWindowLayer as String] as? Int == 0,
                  let bounds = info[kCGWindowBounds as String] as? [String: CGFloat] else { return false }
            return bounds["Width", default: 0] >= 300 && bounds["Height", default: 0] >= 200
        }
    }
}

/// A non-activating window for desktop launches. Only the user can cancel.
private struct StartupView: View {
    let icon: NSImage?
    @ObservedObject var progress: StartupProgress
    let cancel: () -> Void

    var body: some View {
        VStack(spacing: 18) {
            HStack(spacing: 16) {
                if let icon {
                    Image(nsImage: icon).resizable().interpolation(.high)
                        .frame(width: 56, height: 56).clipShape(Circle()).accessibilityHidden(true)
                }
                VStack(alignment: .leading, spacing: 4) {
                    Text("Steam").font(.system(size: 21, weight: .semibold))
                    HStack {
                        Text(progress.stage)
                        Spacer(minLength: 4)
                        Text(progress.detail).monospacedDigit()
                    }
                    .font(.system(size: 14)).foregroundStyle(.white.opacity(0.8))
                }
            }
            // AppKit otherwise keeps animating the indeterminate indicator.
            ProgressView(value: progress.fraction).id(progress.fraction != nil)
                .progressViewStyle(.linear).tint(Color(red: 0.3, green: 0.76, blue: 1))
                .accessibilityLabel(progress.stage)
        }
        .padding(22).frame(width: 366)
        .background(LinearGradient(colors: [Color(red: 0.12, green: 0.20, blue: 0.28),
                                           Color(red: 0.09, green: 0.11, blue: 0.15)],
                                   startPoint: .topLeading, endPoint: .bottomTrailing))
        .overlay(alignment: .topTrailing) {
            Button(action: cancel) {
                Image(systemName: "xmark").frame(width: 28, height: 28).contentShape(Rectangle())
            }
            .buttonStyle(.plain).foregroundStyle(.secondary).padding(6)
            .help("Cancel Steam launch").accessibilityLabel("Cancel Steam launch")
        }
        .preferredColorScheme(.dark)
    }
}

@MainActor private final class StartupProgress: ObservableObject {
    @Published var stage = "Preparing to launch…"
    @Published var detail = ""
    @Published var fraction: Double?
    private(set) var lastUpdate = ProcessInfo.processInfo.systemUptime

    private func show(_ label: String, fraction: Double? = nil, detail: String = "") {
        lastUpdate = ProcessInfo.processInfo.systemUptime
        stage = label
        self.fraction = fraction
        self.detail = detail
    }

    func receive(_ line: String) {
        let download = "download "
        if line.hasPrefix(download) {
            guard let meter = DownloadMeter.last(in: String(line.dropFirst(download.count))) else { return }
            if meter.done {
                show("Verifying download…")
            } else {
                show("Downloading update…", fraction: meter.fraction, detail: meter.fraction.formatted(.percent))
            }
        } else if let step = line.wholeMatch(of: #/([0-9]+)/([0-9]+) (.+)/#),
                  let count = Int(step.1), let steps = Int(step.2), steps > 0, count <= steps {
            show(String(step.3), fraction: Double(count) / Double(steps), detail: "\(count) of \(steps)")
        } else {
            show(line)
        }
    }
}

@main struct SteamStartup {
    @MainActor static func main() {
        guard CommandLine.arguments.count == 2, let launcher = pid_t(CommandLine.arguments[1]),
              launcher > 1, getppid() == launcher,
              let prefix = ProcessInfo.processInfo.environment["WINEPREFIX"] else { return }
        let directory = URL(fileURLWithPath: prefix).appendingPathComponent("drive_c/Program Files (x86)/Steam")
        let steam = SteamWindow(directory: directory)
        guard steam.helpers.isEmpty else { return }
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let progress = StartupProgress()
        let icon = NSImage(contentsOf: directory.appendingPathComponent("public/steam_tray_posix.png"))
        let content = NSHostingView(rootView: StartupView(icon: icon, progress: progress) {
            if !steam.isVisible && getppid() == launcher {
                FileHandle.standardOutput.write(Data("cancel".utf8))
                kill(launcher, SIGTERM)
            }
            DispatchQueue.main.async { NSApp.terminate(nil) }
        })
        content.safeAreaRegions = []
        let panel = NSPanel(contentRect: NSRect(origin: .zero, size: content.fittingSize),
                            styleMask: [.nonactivatingPanel, .titled, .fullSizeContentView],
                            backing: .buffered, defer: false)
        panel.title = "Opening Steam"
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.hidesOnDeactivate = false
        panel.isMovableByWindowBackground = true
        panel.contentView = content
        panel.center()
        // Launch in the background first. Becoming an accessory before
        // AppKit finishes launching can steal focus even with a nonactivating panel.
        _ = NotificationCenter.default.addObserver(forName: NSApplication.didFinishLaunchingNotification,
                                                   object: app, queue: .main) { _ in
            app.setActivationPolicy(.accessory)
            panel.orderFrontRegardless()
        }

        DispatchQueue.global().async {
            while let line = readLine() {
                DispatchQueue.main.async { progress.receive(line) }
            }
        }
        // Steam keeps the launch process alive for hours. Wait for an actual
        // window, with a backstop if a future client changes its window owner.
        Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { _ in
            MainActor.assumeIsolated {
                let stalled = ProcessInfo.processInfo.systemUptime - progress.lastUpdate >= 180
                if getppid() != launcher || stalled || steam.isVisible { NSApp.terminate(nil) }
            }
        }
        app.run()
    }
}

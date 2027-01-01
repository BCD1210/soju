import SwiftUI
import AppKit

struct InstalledGame: Decodable, Identifiable {
    let id: String
    let platform: Launcher
    let title: String
    let installPath: String
    let artwork: String?
    let issue: String?
    /// Something worth knowing that does not stop Play: the game carries an anti-cheat that may close it on a Mac.
    let note: String?
    /// The game's anti-cheat is kept off Wine by its makers (Are We Anti-Cheat Yet? says Denied): it never starts.
    let blocked: String?
    let owned: Bool?
    let downloaded: Bool?
    let format: String?
    /// Xbox PC: false while the external drive holding the download is not connected.
    let available: Bool?
    /// Xbox PC: the drive the download is on ("this Mac" for the internal disk).
    let volume: String?
    /// How many Soju players got this game running (site/soju-plays.json, through scripts/game-library.py).
    let players: Int?
    /// "ran for 27 Soju players", for a game that is not blocked; nil when nobody has played it in Soju yet.
    var playersText: String? {
        guard blocked == nil, let n = players, n > 0 else { return nil }
        return "ran for " + String(n) + (n == 1 ? " Soju player" : " Soju players")
    }
    var isOnUnpluggedDrive: Bool { available == false }
    /// Xbox PC: a folder with an unfinished download is not installed yet.
    var isInstalled: Bool { platform == .xbox ? downloaded == true : !installPath.isEmpty }
    var isPartialDownload: Bool { platform == .xbox && !installPath.isEmpty && downloaded != true }
    /// Owned but not downloadable (for example MSIXVC2 packages).
    var downloadBlocked: Bool { platform == .xbox && !isInstalled && !isPartialDownload && issue != nil }
    enum CodingKeys: String, CodingKey {
        case id, platform, title, artwork, issue, note, blocked, owned, downloaded, format, available, volume, players
        case installPath = "install_path"
    }
}
extension Launcher: Decodable {}
struct LibrarySnapshot: Decodable {
    let accounts: [AccountSummary]?
    let games: [InstalledGame]
    let launcherIcons: [String: String]?
    let warnings: [String]
    let xboxLocation: XboxLocation?
    enum CodingKeys: String, CodingKey {
        case accounts, games, warnings
        case launcherIcons = "launcher_icons"
        case xboxLocation = "xbox_location"
    }
}
/// Where new Xbox PC downloads go (scripts/xbox_locations.py describe()).
struct XboxLocation: Decodable, Equatable {
    let path: String
    let volume: String
    let isDefault: Bool
    let available: Bool
    let freeBytes: Int64?
    enum CodingKeys: String, CodingKey {
        case path, volume, available
        case isDefault = "default"
        case freeBytes = "free_bytes"
    }
}
struct LibraryPreferences: Codable {
    var favorites: Set<String> = []
    var opened: [String: Date] = [:]
    static func load() -> Self {
        guard let data = UserDefaults.standard.data(forKey: "soju.library.v1"),
              let value = try? JSONDecoder().decode(Self.self, from: data) else { return Self() }
        return value
    }
}

extension SojuModel {
    /// Where people ask for help: linked from the launch-failure alert and Diagnostics.
    static let discord = URL(string: "https://discord.gg/ttBDcF5ftz")!
    func savePreferences() {
        if let data = try? JSONEncoder().encode(preferences) {
            UserDefaults.standard.set(data, forKey: "soju.library.v1")
        }
    }
    func favorite(_ game: InstalledGame) {
        if preferences.favorites.contains(game.id) { preferences.favorites.remove(game.id) }
        else { preferences.favorites.insert(game.id) }
        savePreferences()
    }
    func refreshLibrary() {
        guard !scanning else { return }
        scanning = true
        do {
            let iconArgs = clients.filter { $0.key.opensAWindow }.flatMap { ["--launcher-icon", $0.key.rawValue, $0.value.path] }
            let (p, url) = try task(["library"] + iconArgs, logName: "library-scan")
            scanner = p
            p.terminationHandler = { [weak self] process in
                // Decode off the main thread; a library can contain many games.
                let data = (try? Data(contentsOf: url)) ?? Data()
                let result = try? JSONDecoder().decode(LibrarySnapshot.self, from: data)
                let icons = result?.launcherIcons?.compactMapValues { path -> NSImage? in
                    guard let icon = NSImage(contentsOfFile: path), icon.isValid else { return nil }
                    icon.size = NSSize(width: 18, height: 18)
                    return icon
                }
                DispatchQueue.main.async {
                    guard let self, self.scanner === process else { return }
                    self.scanning = false; self.scanner = nil
                    if process.terminationStatus == 0, let result {
                        self.games = result.games; self.scanWarnings = result.warnings
                        self.launcherIcons = icons ?? [:]
                        self.accountSummaries = result.accounts ?? []
                        self.xboxLocation = result.xboxLocation
                        self.sendStats(["library"], logName: "stats-library")
                    } else {
                        self.scanWarnings = ["Could not refresh your library. Check that Python 3 is installed, then retry."]
                    }
                }
            }
            try p.run()
            DispatchQueue.main.asyncAfter(deadline: .now() + 25) { [weak self, weak p] in
                guard let self, let p, self.scanner === p, p.isRunning else { return }
                p.terminate()
                self.scanning = false; self.scanner = nil
                self.scanWarnings = ["Scanning took too long. If macOS asks whether Soju may access a drive or folder, answer it; reconnect any external game drives, then refresh."]
            }
        } catch {
            scanner = nil; scanning = false
            scanWarnings = ["Could not scan installed games: " + error.localizedDescription]
        }
    }
    func launchIssue(for game: InstalledGame) -> String? {
        if !game.isInstalled { return nil }
        if let issue = game.issue { return issue }
        if !FileManager.default.fileExists(atPath: game.installPath) {
            return "This game folder is unavailable. Reconnect its drive and refresh."
        }
        if game.platform == .didim { return nil }
        if game.platform == .steam {
            let local = base.appendingPathComponent("steam-runtime/bin/wine").path
            let upstream = base.appendingPathComponent("steam-wine/bin/wine").path
            let stable = "/Applications/Wine Stable.app/Contents/Resources/wine/bin/wine"
            if !FileManager.default.isExecutableFile(atPath: local) && !FileManager.default.isExecutableFile(atPath: upstream) && !FileManager.default.isExecutableFile(atPath: stable) {
                return "Install Steam in Stores to prepare its Windows environment."
            }
        } else {
            if !FileManager.default.isExecutableFile(atPath: base.appendingPathComponent("cx26-engine/bin/wine").path) {
                return "Install this platform to prepare its Windows environment."
            }
            if !FileManager.default.fileExists(atPath: base.appendingPathComponent("cx26-engine/lib/external/libd3dshared.dylib").path) {
                return "Add Apple's Game Porting Toolkit in Stores (Settings, Apple GPTK) before playing."
            }
        }
        return nil
    }
    func play(_ game: InstalledGame) {
        guard game.isInstalled else { libraryIssue = "Install this game through its official launcher first."; return }
        guard !busy, !launchingGames.contains(game.id) else { return }
        if let issue = launchIssue(for: game) { libraryIssue = issue; return }
        if let blocked = game.blocked {
            // Starting it only ends in an error window from its anti-cheat: say so first, and let a player try anyway.
            let alert = NSAlert()
            alert.messageText = game.title + " won't start on a Mac"
            alert.informativeText = blocked
            alert.addButton(withTitle: "OK")
            alert.addButton(withTitle: "Try Anyway")
            guard alert.runModal() == .alertSecondButtonReturn else { return }
        }
        if game.platform == .didim, game.id.hasSuffix("-demo"), !didimSignedIn {
            requestedPage = "store"; requestedDemoPlay = game.id; return
        }
        do {
            let (p, url) = try task(["game", game.id], logName: "game-" + game.id.replacingOccurrences(of: ":", with: "-"))
            let opening = game.platform == .didim ? "Playing " + game.title + "…" : "Opening " + game.title + " through " + game.platform.title + "…"
            launchingGames.insert(game.id); gameLaunches[game.id] = p
            p.terminationHandler = { [weak self] process in
                DispatchQueue.main.async {
                    guard let self else { return }
                    if self.gameLaunches[game.id] === process {
                        self.gameLaunches.removeValue(forKey: game.id)
                        self.launchingGames.remove(game.id)
                    }
                    let unconfirmed = game.platform == .steam && process.terminationStatus == EX_TEMPFAIL
                    if self.stoppingGames.remove(game.id) != nil {
                        self.activity = game.title + " stopped."
                    } else if process.terminationStatus == 0 && game.platform == .didim {
                        self.activity = game.title + " closed."
                    } else if process.terminationStatus == 0 || unconfirmed {
                        guard !self.busy, self.activity == opening else { return }
                        self.activity = unconfirmed
                            ? "Steam hasn’t confirmed the launch of " + game.title + ". Check Steam before trying again."
                            : "Ready."
                    } else {
                        let text = (try? String(contentsOf: url, encoding: .utf8)) ?? ""
                        let reason = text.split(separator: "\n").last(where: { $0.hasPrefix("soju: ") }).map { String($0.dropFirst(6)) }
                        // Steam waiting on the player or updating first is not a failure to start: name the game only.
                        self.issueTitle = reason?.hasPrefix("Steam is ") == true ? game.title : "Couldn't start " + game.title
                        self.libraryIssue = reason ?? (game.platform.opensAWindow
                            ? "Use Diagnose or open " + game.platform.title + " to check its installation and login."
                            : "Use Diagnose to check the game and your Xbox sign-in.")
                        if !self.busy {
                            self.failed = true; self.activity = game.title + " needs attention."
                            if let data = try? Data(contentsOf: url) { self.log = String(decoding: data.suffix(60000), as: UTF8.self) }
                        }
                    }
                }
            }
            try p.run()
            trackPlay(game, ["play", game.id, "--launcher", game.platform.rawValue, "--title", game.title,
                             "--path", game.installPath, "--pid", String(p.processIdentifier)],
                      logName: "stats-" + game.id.replacingOccurrences(of: ":", with: "-"))
            failed = false
            preferences.opened[game.id] = Date(); savePreferences()
            starAsk.launched(game.id); starAsk.save()
            activity = opening
            // Steam's watcher exits when the launch resolves. Other store clients can stay open for hours.
            if !game.platform.runsInSoju && game.platform != .steam { DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self, weak p] in
                guard let self, let p, self.gameLaunches[game.id] === p else { return }
                self.launchingGames.remove(game.id)
                if !self.busy && self.activity == opening { self.activity = "Ready." }
            } }
        } catch {
            launchingGames.remove(game.id); gameLaunches.removeValue(forKey: game.id)
            libraryIssue = "Could not start the game: " + error.localizedDescription
        }
    }
    /// D2R VR Unleashed in the VR copy of the Battle.net bottle (`soju vr play`, offline).
    /// `flat` plays the same copy on the Mac screen (mouse look, W A S D) in `view`: first, third or classic.
    func playVR(_ game: InstalledGame, flat: Bool = false, view: String = "first") {
        guard !busy, !launchingGames.contains(game.id) else { return }
        do {
            let (p, url) = try task(flat ? ["vr", "flat", view] : ["vr", "play"], logName: "d2r-vr")
            launchingGames.insert(game.id); gameLaunches[game.id] = p
            p.terminationHandler = { [weak self] process in
                DispatchQueue.main.async {
                    guard let self else { return }
                    if self.gameLaunches[game.id] === process {
                        self.gameLaunches.removeValue(forKey: game.id)
                        self.launchingGames.remove(game.id)
                    }
                    if process.terminationStatus != 0 {
                        let text = (try? String(contentsOf: url, encoding: .utf8)) ?? ""
                        let reason = text.split(separator: "\n").last(where: { $0.hasPrefix("soju vr: ") })
                            .map { String($0.dropFirst(9)) }
                        self.issueTitle = "Couldn't start " + game.title + " in VR"
                        self.libraryIssue = reason ?? "Run Set Up VR again, then try once more."
                    }
                }
            }
            try p.run()
            activity = flat ? "Starting " + game.title + " on the Mac screen (" + (view == "classic" ? "game camera" : view + " person") + ", offline characters)…"
                : "Starting " + game.title + " in VR (offline characters)…"
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self, weak p] in
                guard let self, let p, self.gameLaunches[game.id] === p else { return }
                self.launchingGames.remove(game.id)
            }
        } catch {
            libraryIssue = "Could not start VR: " + error.localizedDescription
        }
    }
    /// An Xbox game runs inside Soju's task: SIGTERM reaches xbox-run.py, which asks the
    /// backend to close the game and copy its saves back (or stops first-launch setup).
    func stopGame(_ game: InstalledGame) {
        guard game.platform == .xbox, let p = gameLaunches[game.id], p.isRunning, !stoppingGames.contains(game.id) else { return }
        stoppingGames.insert(game.id)
        activity = "Stopping " + game.title + " and saving…"
        p.terminate()
    }
}

private extension Launcher {
    var accent: Color {
        switch self {
        case .battlenet: return Color(red: 0.28, green: 0.63, blue: 0.91)
        case .steam: return Color(red: 0.36, green: 0.67, blue: 0.77)
        case .epic: return Color(red: 0.82, green: 0.64, blue: 0.40)
        case .gog: return Color(red: 0.70, green: 0.47, blue: 0.87)
        case .ea: return Color(red: 0.29, green: 0.42, blue: 0.95)
        case .rockstar: return Color(red: 0.96, green: 0.70, blue: 0.20)
        case .ubisoft: return Color(red: 0.36, green: 0.55, blue: 0.98)
        case .nexon: return Color(red: 0.15, green: 0.48, blue: 0.96)
        case .xbox: return Color(red: 0.24, green: 0.66, blue: 0.33)
        case .didim: return Color(red: 0.79, green: 0.36, blue: 0.27)
        }
    }
}

struct LibraryView: View {
    @EnvironmentObject var model: SojuModel
    @FocusState private var searchFocused: Bool
    @AppStorage("libraryLauncher") private var preferredLauncher: Launcher = .steam
    @State private var page = "library"
    @State private var query = ""
    @State private var platform = "all"
    @State private var order = "name"
    @State private var availability = "all"
    @State private var selected: InstalledGame?
    @State private var vrGame: InstalledGame?
    @State private var showDiagnostics = false
    @Environment(\.colorScheme) private var scheme
    private var green: Color { scheme == .dark ? Color(red: 0.42, green: 0.83, blue: 0.67) : Color(red: 0.12, green: 0.34, blue: 0.28) }
    private var visibleGames: [InstalledGame] {
        model.games.filter {
            (page != "favorites" || model.preferences.favorites.contains($0.id)) &&
            (platform == "all" || $0.platform.rawValue == platform) &&
            (availability == "all" || (availability == "installed") == $0.isInstalled) &&
            (query.isEmpty || $0.title.localizedStandardContains(query))
        }.sorted {
            if order == "recent" {
                let a = model.preferences.opened[$0.id] ?? .distantPast
                let b = model.preferences.opened[$1.id] ?? .distantPast
                if a != b { return a > b }
            }
            let comparison = $0.title.localizedStandardCompare($1.title)
            return comparison == .orderedSame ? $0.id < $1.id : comparison == .orderedAscending
        }
    }

    var body: some View {
        HStack(spacing: 0) {
            sidebar
            Divider()
            if page == "discover" { DiscoverView() }
            else if page == "store" { StoreView() }
            else if page == "tv" { TVView() }
            else if page == "accounts" { AccountsView() }
            else { library }
        }
        .frame(minWidth: 1010, minHeight: 710)
        .background(Color(nsColor: .windowBackgroundColor))
        .sheet(item: $selected) { game in detail(game) }
        .sheet(item: $vrGame) { game in D2RVRSheet(model: model, game: game, close: { vrGame = nil }) }
        .sheet(isPresented: $showDiagnostics) { diagnostics }
        .alert(model.issueTitle, isPresented: Binding(get: { model.libraryIssue != nil }, set: { if !$0 { model.libraryIssue = nil; model.missingLauncher = nil; model.issueTitle = "Game needs attention" } })) {
            if let launcher = model.missingLauncher, launcher.supportedHere, !model.installed.contains(launcher) {
                Button("Install " + launcher.title) {
                    model.missingLauncher = nil; model.libraryIssue = nil; selected = nil
                    model.run(["install", launcher.rawValue], title: "Installing " + launcher.title + "…")
                }
            }
            // A launcher that is not installed yet: take the player to where it is installed.
            if model.libraryIssue?.contains("Stores") == true {
                Button("Open Stores") { model.libraryIssue = nil; selected = nil; page = "accounts" }
            }
            Button("Show Log") { model.libraryIssue = nil; showDiagnostics = true }
            Button("Ask on Discord") { model.libraryIssue = nil; NSWorkspace.shared.open(SojuModel.discord) }
            Button("OK", role: .cancel) { model.libraryIssue = nil }
        } message: { Text(model.libraryIssue ?? "") }
        .onChange(of: model.libraryIssue) { if model.libraryIssue == nil { model.missingLauncher = nil } }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            model.refresh(); model.refreshLibrary()
        }
        .onChange(of: model.requestedPage) {
            if let next = model.requestedPage { selected = nil; page = next == "platforms" ? "accounts" : next; model.requestedPage = nil }
        }
        // The browser finished a Didim Labs sign-in (soju://auth/done), whichever page started it.
        .onChange(of: model.requestedAuth) {
            guard let handoff = model.requestedAuth, handoff.count == 2 else { return }
            model.requestedAuth = nil
            AccountModel.shared.received(state: handoff[0], code: handoff[1])
        }
    }

    private var sidebar: some View {
        GeometryReader { size in
            ScrollView {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 9) {
                        SojuLogo(size: 44)
                        VStack(alignment: .leading, spacing: 0) {
                            Text("Soju").font(.system(size: 25, weight: .bold, design: .rounded))
                            Text("by Didim Labs").font(.system(size: 12)).foregroundStyle(.secondary)
                        }
                    }.padding(.horizontal, 9).padding(.bottom, 10)
                    nav("library", "Library", "square.grid.2x2.fill", count: model.games.count)
                    nav("favorites", "Favorites", "star", count: model.games.filter { model.preferences.favorites.contains($0.id) }.count)
                    nav("discover", "Discover", "magnifyingglass")
                    HStack(spacing: 0) {
                        nav("store", "Didim Labs", "bag")
                        Button { model.installDidimGame() } label: {
                            Image(systemName: "plus").frame(width: 34, height: 34).contentShape(Rectangle())
                        }.buttonStyle(.plain).disabled(model.busy).foregroundStyle(.secondary)
                            .accessibilityLabel("Add Didim Labs game").help("Install a native Mac game from a downloaded .zip")
                    }
                    Divider().padding(10)
                    nav("accounts", "Stores", "square.stack.3d.up")
                    nav("tv", "TV & iPad", "tv")
                    Spacer(minLength: 8)
                    UpdateCard(current: model.version, busy: model.busy, upToDate: { model.startComponentUpdateWhenIdle() })
                    SponsorCard()
                    SojuGardenButton(green: green).padding(.horizontal, 10)
                    Divider().padding(10)
                    HStack {
                        Button("Diagnostics", systemImage: "terminal") { showDiagnostics = true }.buttonStyle(.plain)
                        Spacer()
                        Menu {
                            Text("Soju " + model.version)
                            Link("Project and app updates", destination: URL(string: "https://github.com/BCD1210/soju/releases")!)
                        } label: { Image(systemName: "ellipsis") }
                        .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                        .accessibilityLabel("About Soju and updates").help("Soju " + model.version)
                    }.font(.system(size: 13)).foregroundStyle(.secondary).padding(.horizontal, 12).frame(height: 26)
                }.padding(.horizontal, 12).padding(.vertical, 17).frame(minHeight: size.size.height)
            }
        }.frame(width: 205).background(Color.primary.opacity(0.035))
    }
    private func nav(_ id: String, _ title: String, _ symbol: String, count: Int? = nil) -> some View {
        Button { page = id } label: {
            HStack(spacing: 11) {
                Image(systemName: symbol).frame(width: 18)
                Text(title)
                Spacer()
                if let count, count > 0 { Text(String(count)).font(.system(size: 12)).opacity(0.8) }
            }.font(.system(size: 14, weight: page == id ? .semibold : .medium))
                .padding(.horizontal, 11).frame(height: 37).contentShape(Rectangle())
                .background(page == id ? green.opacity(0.13) : .clear, in: RoundedRectangle(cornerRadius: 9))
                .foregroundStyle(page == id ? green : Color.primary)
        }.buttonStyle(.plain).accessibilityAddTraits(page == id ? .isSelected : [])
    }

    private var toolbar: some View {
        let filters = [Launcher(rawValue: platform)?.title, availability == "all" ? nil :
                       availability == "installed" ? "Installed" : "Not installed"].compactMap { $0 }
        return HStack(spacing: 18) {
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary).accessibilityHidden(true)
                TextField("Search games", text: $query).textFieldStyle(.plain).font(.system(size: 14))
                    .focused($searchFocused).accessibilityLabel("Search games")
                if !query.isEmpty {
                    Button("Clear search", systemImage: "xmark.circle.fill") { query = ""; searchFocused = true }
                        .labelStyle(.iconOnly).buttonStyle(.plain)
                }
                Button("⌘F") { searchFocused = true }.buttonStyle(.plain).keyboardShortcut("f")
                    .foregroundStyle(.secondary).font(.system(size: 12)).accessibilityLabel("Focus search")
            }.padding(.horizontal, 12).frame(minWidth: 165, maxWidth: 362, minHeight: 34)
                .background(Color.primary.opacity(0.065), in: RoundedRectangle(cornerRadius: 9))
                .overlay(RoundedRectangle(cornerRadius: 9).stroke(searchFocused ? green : Color.primary.opacity(0.07)))
            Menu(filters.count > 1 ? "Filters (2)" : filters.first ?? "Filters",
                 systemImage: filters.isEmpty ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill") {
                Picker("Availability", selection: $availability) {
                    Text("All games").tag("all")
                    Text("Installed").tag("installed")
                    Text("Not installed").tag("owned")
                }.pickerStyle(.inline)
                Divider()
                Picker("Platform", selection: $platform) {
                    Text("All platforms").tag("all")
                    ForEach(Launcher.allCases) { Text($0.title).tag($0.rawValue) }
                }.pickerStyle(.inline)
                if !filters.isEmpty {
                    Divider()
                    Button("Clear filters") { platform = "all"; availability = "all" }
                }
            }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                .accessibilityLabel("Filters").accessibilityValue(filters.joined(separator: ", "))
            Menu(order == "name" ? "Name" : "Recent", systemImage: "arrow.up.arrow.down") {
                Picker("Sort games", selection: $order) {
                    Text("Name").tag("name")
                    Text("Recently opened").tag("recent")
                }.pickerStyle(.inline)
            }.menuStyle(.borderlessButton).fixedSize().accessibilityLabel("Sort games")
            Spacer(minLength: 0)
            Button { model.refresh(); model.refreshLibrary() } label: {
                if model.scanning { ProgressView().controlSize(.small) }
                else { Image(systemName: "arrow.clockwise").font(.system(size: 16)) }
            }.buttonStyle(.plain).frame(width: 22).foregroundStyle(.secondary)
                .disabled(model.scanning || model.busy).accessibilityLabel("Refresh library").help("Rescan local installation records")
            launchButton
        }.font(.system(size: 14, weight: .medium))
    }

    private func launcherLabel(_ launcher: Launcher, running: Bool = false) -> some View {
        Label { Text(running ? launcher.title + " running" : "Open " + launcher.title) } icon: {
            model.logo(for: launcher) ?? Image(systemName: launcher.symbol)
        }
    }

    @ViewBuilder private var launchButton: some View {
        let launchers = model.launchers
        if let primary = [preferredLauncher, .steam].first(where: launchers.contains) ?? launchers.first {
            Divider().frame(height: 20)
            HStack(spacing: 0) {
                Button { model.launch(primary) } label: {
                    launcherLabel(primary, running: primary != .steam && model.launching.contains(primary))
                        .padding(.horizontal, 11).frame(height: 34).contentShape(Rectangle())
                }.buttonStyle(.plain).disabled(!model.canOpen(primary))
                if launchers.count > 1 {
                    Divider().frame(height: 17)
                    Menu {
                        ForEach(launchers) { launcher in
                            Button {
                                preferredLauncher = launcher
                                model.launch(launcher)
                            } label: { launcherLabel(launcher) }
                            .disabled(!model.canOpen(launcher))
                        }
                        Divider()
                        Button("Manage stores…") { page = "accounts" }
                    } label: { Image(systemName: "chevron.down").frame(width: 28, height: 28) }
                    .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                    .accessibilityLabel("Open another launcher").help("Open another launcher and make it the default")
                }
            }.fixedSize().background(Color.primary.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
                .overlay(RoundedRectangle(cornerRadius: 9).stroke(Color.primary.opacity(0.1)))
        }
    }

    private var library: some View {
        let games = visibleGames
        let mixed = model.games.contains { $0.platform != model.games.first?.platform }
        return VStack(alignment: .leading, spacing: 18) {
            toolbar
            if model.busy { BusyBanner() }
            if page == "library", model.starAsk.shouldAsk(), let id = model.starAsk.favorite() {
                StarCard(title: model.games.first(where: { $0.id == id })?.title)
            }
            if !model.scanWarnings.isEmpty {
                Label(model.scanWarnings.joined(separator: "\n"), systemImage: "exclamationmark.triangle")
                    .font(.system(size: 12)).foregroundStyle(.orange).textSelection(.enabled)
            }
            if games.isEmpty {
                Spacer()
                VStack(spacing: 14) {
                    Image(systemName: model.scanning ? "arrow.clockwise" : page == "favorites" ? "star" : "gamecontroller")
                        .font(.system(size: 46, weight: .light)).foregroundStyle(green)
                    Text(model.scanning ? "Finding your games…" : model.games.isEmpty ? "Your library starts here" : "No games to show")
                        .font(.system(size: 23, weight: .semibold))
                    Text(model.games.isEmpty ? (Launcher.steam.supportedHere ? "Open Stores to install a launcher,\nor sign in to Steam, GOG or Xbox to see the games you own."
                                                : "Open Stores to install Epic Games, GOG GALAXY, Battle.net or Xbox PC.\nSteam games need macOS 26 or later.") : page == "favorites" ? "Star a game in your library to keep it here." : "Try another search or platform filter.")
                        .font(.system(size: 13)).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    Button(model.games.isEmpty ? "Open Stores" : "Show all games") {
                        if model.games.isEmpty { page = "accounts" }
                        else { page = "library"; query = ""; platform = "all"; availability = "all" }
                    }.buttonStyle(.borderedProminent).tint(green)
                }.frame(maxWidth: .infinity)
                Spacer()
            } else {
                ScrollView {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 162, maximum: 210), spacing: 26, alignment: .topLeading)], spacing: 16) {
                        ForEach(games) { game in gameCard(game, mixed: mixed) }
                    }
                }
            }
            if !model.busy && (model.failed || model.activity != "Ready.") {
                Button(model.activity, systemImage: model.failed ? "exclamationmark.triangle.fill" : "info.circle") { showDiagnostics = true }
                    .buttonStyle(.plain).font(.system(size: 12)).foregroundStyle(model.failed ? Color.orange : Color.secondary)
                    .help("Show diagnostics")
            }
        }.padding(.horizontal, 30).padding(.top, 18).padding(.bottom, 10)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func gameCard(_ game: InstalledGame, mixed: Bool) -> some View {
        let issue = model.launchIssue(for: game)
        let favorite = model.preferences.favorites.contains(game.id)
        return VStack(alignment: .leading, spacing: 7) {
            Button { selected = game } label: {
                // Size the slot like a library capsule. Artwork still fills it edge to edge.
                Color.clear.aspectRatio(2 / 3, contentMode: .fit).overlay { GameArtwork(game: game) }.clipped()
            }.buttonStyle(.plain).accessibilityLabel("Details for " + game.title)
                .help([game.title, game.platform.title, issue ?? game.blocked ?? game.note ?? game.playersText].compactMap { $0 }.joined(separator: "\n"))
            HStack(spacing: 5) {
                VStack(alignment: .leading, spacing: 1) {
                    Text(game.title).font(.system(size: 14, weight: .semibold)).lineLimit(2)
                        .allowsTightening(true).minimumScaleFactor(0.88).help(game.title)
                    if let caption = status(game, issue: issue) ?? (mixed ? game.platform.title : nil) {
                        Text(caption).font(.system(size: 12)).lineLimit(1).minimumScaleFactor(0.9)
                            .foregroundStyle(issue != nil || game.blocked != nil ? Color.orange : Color.secondary)
                            .help(model.downloads[game.id] ?? issue ?? game.blocked ?? game.note ?? caption)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading)
                if game.id == "battlenet:osi" && game.isInstalled {
                    Button("VR and first person for " + game.title, systemImage: "eyeglasses") { vrGame = game }
                        .labelStyle(.iconOnly).buttonStyle(.plain).help("Play in VR or in first person on this Mac")
                }
                Button { model.favorite(game) } label: {
                    Image(systemName: favorite ? "star.fill" : "star").font(.system(size: 16))
                        .foregroundStyle(favorite ? Color.yellow : Color.secondary)
                        .frame(width: 27, height: 27).contentShape(Rectangle())
                }.buttonStyle(.plain).accessibilityLabel((favorite ? "Unfavorite " : "Favorite ") + game.title)
                gameAction(game, issue: issue)
            }
            if let fraction = downloadFraction(game) {
                ProgressView(value: fraction).controlSize(.small).tint(green)
                    .accessibilityLabel("Download progress for " + game.title)
                    .accessibilityValue(model.downloads[game.id] ?? "")
            }
        }
            .contextMenu {
                Button("Show details") { selected = game }
                Button("Show in Finder") { revealInstallPath(game.installPath) }.disabled(!game.isInstalled || game.isOnUnpluggedDrive)
                if game.platform.opensAWindow {
                    Button("Open " + game.platform.title) { model.launch(game.platform) }.disabled(!model.canOpen(game.platform))
                }
                Button("Diagnose") { diagnose(game) }.disabled(model.busy)
                Button("Report How It Ran…") { model.report(game) }
                if game.id == "battlenet:osi" && game.isInstalled {
                    Divider()
                    Button("VR and First Person…") { vrGame = game }
                }
            }
    }

    @ViewBuilder private func gameAction(_ game: InstalledGame, issue: String?) -> some View {
        let starting = model.launchingGames.contains(game.id)
        if model.downloads[game.id] != nil {
            action("Pause download", game, "pause.fill") { model.stopDownload(game) }
        } else if starting && game.platform == .xbox {
            action("Stop", game, "stop.fill") { model.stopGame(game) }
                .disabled(model.stoppingGames.contains(game.id)).help("Close the game. Soju copies its saves back first.")
        } else if starting && game.platform.runsInSoju {
            Image(systemName: "play.circle.fill").font(.system(size: 26)).foregroundStyle(.secondary)
                .accessibilityLabel("Running " + game.title)
        } else if starting {
            ProgressView().controlSize(.small).frame(width: 27, height: 27).accessibilityLabel("Starting " + game.title)
        } else if game.downloadBlocked || issue != nil {
            action("Details for", game, "info") { selected = game }
        } else {
            action(primaryTitle(game), game, game.isInstalled ? "play.fill" : "arrow.down") {
                if game.isInstalled { model.play(game) } else { model.installOwnedGame(game) }
            }.disabled(model.busy)
        }
    }

    private func action(_ name: String, _ game: InstalledGame, _ icon: String, perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            Image(systemName: icon).font(.system(size: 12, weight: .bold))
                .frame(width: 27, height: 27).foregroundStyle(scheme == .dark ? Color.black : Color.white)
                .background(green, in: Circle()).contentShape(Circle())
        }.buttonStyle(.plain).help(name + " " + game.title).accessibilityLabel(name + " " + game.title)
    }

    /// "42% · 3.1 GB / 7.4 GB · 48 MB/s" -> 0.42; nil while preparing or when not downloading.
    private func downloadFraction(_ game: InstalledGame) -> Double? {
        guard let progress = model.downloads[game.id], let head = progress.split(separator: "%").first,
              head.count < progress.count, let value = Double(head) else { return nil }
        return min(max(value / 100, 0), 1)
    }
    private func status(_ game: InstalledGame, issue: String?) -> String? {
        // Keep detailed byte counts in the tooltip and the progress bar's accessible value.
        if let progress = model.downloads[game.id] {
            let parts = progress.components(separatedBy: " · ")
            return parts.count > 2 ? parts[0] + " · " + parts[2] : parts[0]
        }
        if game.isOnUnpluggedDrive { return "Drive offline" }
        if game.platform == .xbox {
            if game.isPartialDownload { return "Paused" }
            if game.downloadBlocked { return "Not supported" }
        }
        if model.stoppingGames.contains(game.id) { return "Stopping…" }
        if model.launchingGames.contains(game.id) { return game.platform.runsInSoju ? "Running" : "Starting…" }
        if !game.isInstalled { return primaryTitle(game) }
        if issue != nil { return "Needs attention" }
        if game.blocked != nil { return "Anti-cheat block" }
        if game.note != nil { return "Anti-cheat" }
        return nil
    }

    private func installedLabel(_ game: InstalledGame) -> String {
        guard game.isInstalled else { return "Owned · not installed" }
        if let volume = game.volume, volume != "this Mac" {
            return game.isOnUnpluggedDrive ? "On " + volume + " · drive not connected" : "Installed on " + volume
        }
        return "Installed on this Mac"
    }
    private func diagnose(_ game: InstalledGame) {
        selected = nil
        model.run(["game-doctor", game.id], title: "Checking " + game.title + "…")
        showDiagnostics = true
    }
    private func detail(_ game: InstalledGame) -> some View {
        VStack(alignment: .leading, spacing: 20) {
            HStack(alignment: .top, spacing: 22) {
                GameArtwork(game: game).frame(width: 150, height: 225).clipped().clipShape(RoundedRectangle(cornerRadius: 12))
                VStack(alignment: .leading, spacing: 13) {
                    Text(game.platform.title).font(.system(size: 12, weight: .semibold)).foregroundStyle(game.platform.accent)
                    Text(game.title).font(.system(size: 26, weight: .bold, design: .rounded))
                    Label(installedLabel(game), systemImage: !game.isInstalled ? "cloud" : game.volume.map { $0 != "this Mac" } == true ? "externaldrive" : "internaldrive").font(.system(size: 13)).foregroundStyle(.secondary)
                    Text(game.platform == .didim ? "A native Mac game from Didim Labs. It runs without Windows or Wine." : game.platform == .xbox ? "Downloaded from the Microsoft Store. Xbox PC support is experimental: not every game works. The first launch may download about 600 MB of Xbox runtime files and take a few minutes to set up." : "Opens through " + game.platform.title + ". You may need to sign in or finish an update in the launcher.")
                        .font(.system(size: 13)).foregroundStyle(.secondary)
                    if let players = game.playersText {
                        Label("This game " + players + ".", systemImage: "person.2").font(.system(size: 13)).foregroundStyle(.secondary)
                    }
                    if game.downloadBlocked, let issue = game.issue {
                        Label(issue, systemImage: "exclamationmark.triangle").font(.system(size: 13)).foregroundStyle(.orange)
                    }
                    if let issue = model.launchIssue(for: game) {
                        Label(issue, systemImage: "exclamationmark.triangle").font(.system(size: 13)).foregroundStyle(.orange)
                    } else if let blocked = game.blocked {
                        Label(blocked, systemImage: "shield.slash").font(.system(size: 13)).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                    } else if let note = game.note {
                        Label(note, systemImage: "shield.lefthalf.filled").font(.system(size: 13)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    }
                    Text(game.platform == .didim ? "Files are in " + game.installPath + ". Saves stay in ~/Library/Application Support." : game.platform == .xbox ? (game.isInstalled ? "Files are in " + game.installPath + ". Saves sync with your Xbox account when the game exits." : "This game is in your Xbox library. Download it to play; compatibility varies by game.") : game.isInstalled ? "Installation detected. Compatibility varies by game and Mac." : "This game is in your imported library. Open its launcher to install it; compatibility varies by game.")
                        .font(.system(size: 12)).foregroundStyle(.secondary)
                    Spacer()
                }
            }
            if game.isInstalled {
                Divider()
                GameSettingsSection(game: game, close: { selected = nil })
            }
            if model.busy { BusyBanner(compact: true) }
            HStack {
                Button("Show files") { revealInstallPath(game.installPath) }.disabled(!game.isInstalled || game.isOnUnpluggedDrive)
                Button("Diagnose") { diagnose(game) }.disabled(model.busy)
                if game.platform.opensAWindow {
                    Button("Open " + game.platform.title) { model.launch(game.platform) }.disabled(!model.canOpen(game.platform))
                }
                if game.isInstalled { Button("Report How It Ran…") { model.report(game) } }
                Spacer()
                if game.id == "battlenet:osi" && game.isInstalled {
                    Button { selected = nil; DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { vrGame = game } } label: {
                        Label("VR and First Person", systemImage: "eyeglasses")
                    }
                }
            }
            Divider()
            HStack {
                Button("Stores") { selected = nil; page = "accounts" }
                Spacer()
                Button("Close") { selected = nil }.keyboardShortcut(.cancelAction)
                if model.downloads[game.id] != nil {
                    Button("Pause Download") { model.stopDownload(game) }.keyboardShortcut(.defaultAction)
                } else if game.platform == .xbox && model.launchingGames.contains(game.id) {
                    Button(model.stoppingGames.contains(game.id) ? "Stopping…" : "Stop Game") { model.stopGame(game) }
                        .keyboardShortcut(.defaultAction).disabled(model.stoppingGames.contains(game.id))
                } else if !game.downloadBlocked {
                    Button(primaryTitle(game)) {
                        selected = nil
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.32) {
                            if game.isInstalled { model.play(game) } else { model.installOwnedGame(game) }
                        }
                    }
                        .buttonStyle(.borderedProminent).tint(green).keyboardShortcut(.defaultAction)
                        .disabled(model.busy || model.launchIssue(for: game) != nil || model.launchingGames.contains(game.id))
                }
            }
        }.padding(28).frame(width: 640)
    }
    private func primaryTitle(_ game: InstalledGame) -> String {
        if game.platform == .xbox {
            return game.isInstalled ? "Play" : game.isPartialDownload ? "Resume Download" : "Download"
        }
        return game.isInstalled ? "Play" : game.platform == .steam ? "Install in Steam" : "Open Galaxy"
    }
    private var diagnostics: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("Diagnostics").font(.system(size: 19, weight: .bold))
                Spacer()
                Button("Done") { showDiagnostics = false }.keyboardShortcut(.cancelAction)
            }
            HStack {
                if model.busy { ProgressView().controlSize(.small) }
                Text(model.activity).font(.system(size: 13)).foregroundStyle(model.failed ? Color.orange : Color.secondary)
            }
            ScrollView {
                Text(model.log).font(.system(size: 12, design: .monospaced)).textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }.padding(12).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 9))
            HStack {
                Button("Check all platforms") { model.run(["doctor"], title: "Checking your setup…") }.disabled(model.busy)
                Spacer()
                Button("Ask on Discord") { model.copyLog(); NSWorkspace.shared.open(SojuModel.discord) }
                    .help("Copies the log, then opens the Soju Discord so you can paste it")
                Button("Copy log", action: model.copyLog)
                Button("Open logs") { NSWorkspace.shared.open(model.base.appendingPathComponent("logs")) }
            }
        }.padding(24).frame(width: 720, height: 480)
    }
}

struct GameArtwork: View {
    let game: InstalledGame
    @State private var artwork: NSImage?
    private static let cache: NSCache<NSString, NSImage> = {
        let value = NSCache<NSString, NSImage>(); value.countLimit = 150
        value.totalCostLimit = 64 * 1024 * 1024; return value
    }()
    var body: some View {
        ZStack {
            LinearGradient(colors: [game.platform.accent.opacity(0.55), Color(red: 0.06, green: 0.09, blue: 0.13)], startPoint: .topLeading, endPoint: .bottomTrailing)
            if let artwork {
                if game.artwork?.lowercased().hasSuffix(".ico") == true ||
                    (game.platform == .xbox && artwork.size.width == artwork.size.height) {
                    Image(nsImage: artwork).resizable().scaledToFit().padding(38).shadow(color: .black.opacity(0.35), radius: 16, y: 8)
                } else {
                    GeometryReader { proxy in
                        Image(nsImage: artwork).resizable().scaledToFill().frame(width: proxy.size.width, height: proxy.size.height).clipped()
                    }
                }
            } else {
                VStack(spacing: 18) {
                    Image(systemName: game.platform.symbol).font(.system(size: 40, weight: .light)).opacity(0.75)
                    Text(game.title).font(.system(size: 21, weight: .bold, design: .rounded)).multilineTextAlignment(.center)
                        .lineLimit(3).allowsTightening(true).minimumScaleFactor(0.68)
                }.foregroundStyle(.white).padding(16)
            }
        }.accessibilityHidden(true)
        .task(id: game.artwork) {
            artwork = nil
            guard let path = game.artwork else { return }
            if let cached = Self.cache.object(forKey: path as NSString) { artwork = cached; return }
            let result: NSImage? = await Task.detached(priority: .utility) {
                guard let attributes = try? FileManager.default.attributesOfItem(atPath: path),
                      let size = attributes[.size] as? NSNumber, size.intValue < 16 * 1024 * 1024 else { return nil }
                return NSImage(contentsOfFile: path)
            }.value
            guard !Task.isCancelled else { return }
            if let result { Self.cache.setObject(result, forKey: path as NSString, cost: Int(result.size.width * result.size.height * 4)) }
            artwork = result
        }
    }
}

/// Shown only to players who keep coming back to a game (StarAsk). One click opens the repository.
struct StarCard: View {
    @EnvironmentObject var model: SojuModel
    let title: String?
    var body: some View {
        HStack(alignment: .center, spacing: 16) {
            Image(systemName: "star.fill").font(.system(size: 32)).foregroundStyle(.yellow)
            VStack(alignment: .leading, spacing: 5) {
                Text((title.map { $0 + " keeps running on Soju." } ?? "Soju keeps working for you.") + " Would you star it on GitHub?")
                    .font(.system(size: 15, weight: .semibold)).fixedSize(horizontal: false, vertical: true)
                Text("Soju is free and open source. Stars are how other Mac players find it, and it takes one click.")
                    .font(.system(size: 13)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 8)
            VStack(alignment: .trailing, spacing: 6) {
                Button {
                    NSWorkspace.shared.open(StarAsk.repo); model.starAsk.finish(); model.starAsk.save()
                } label: { Label("Star on GitHub", systemImage: "star") }
                    .buttonStyle(.borderedProminent).controlSize(.large).keyboardShortcut(.defaultAction)
                HStack(spacing: 10) {
                    Button("Join Discord") { NSWorkspace.shared.open(SojuModel.discord) }.buttonStyle(.link)
                    Button("Later") { model.starAsk.later(); model.starAsk.save() }.buttonStyle(.link)
                    Button("Don't ask again") { model.starAsk.finish(); model.starAsk.save() }.buttonStyle(.link)
                }.font(.system(size: 12))
            }
        }.padding(16).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.yellow.opacity(0.10), in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color.yellow.opacity(0.35)))
            .accessibilityElement(children: .contain)
    }
}

/// Shown while Soju runs an operation (an engine update, an install): the buttons that start
/// games are off until it ends, so say what runs, how far it is and that Play comes back.
struct BusyBanner: View {
    @EnvironmentObject var model: SojuModel
    var compact = false
    @Environment(\.colorScheme) private var scheme
    private var green: Color { scheme == .dark ? Color(red: 0.42, green: 0.83, blue: 0.67) : Color(red: 0.12, green: 0.34, blue: 0.28) }

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 10) {
                Image(systemName: "arrow.down.circle.fill").font(.system(size: compact ? 16 : 20)).foregroundStyle(green)
                Text(model.activity).font(.system(size: compact ? 13 : 15, weight: .semibold))
                Spacer()
                if let p = model.progress {
                    Text(String(Int(p * 100)) + "%").font(.system(size: compact ? 13 : 15, weight: .semibold).monospacedDigit())
                }
            }
            if let p = model.progress {
                ProgressView(value: p).tint(green)
            } else {
                ProgressView().progressViewStyle(.linear).tint(green)
            }
            Text(([model.progressDetail].filter { !$0.isEmpty } + ["Play comes back when this finishes."]).joined(separator: " · "))
                .font(.system(size: 12)).foregroundStyle(.secondary)
        }.padding(compact ? 12 : 16).frame(maxWidth: .infinity, alignment: .leading)
            .background(green.opacity(0.09), in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(green.opacity(0.25), lineWidth: 1))
            .accessibilityElement(children: .combine)
    }
}

/// Reveal a game's install folder in Finder or a user-configured NSFileViewer (#309).
private func revealInstallPath(_ path: String) {
    let viewer = UserDefaults.standard.string(forKey: "NSFileViewer")
    if let viewer, !viewer.isEmpty, viewer != "com.apple.finder" {
        NSWorkspace.shared.selectFile(path, inFileViewerRootedAtPath: "")
    } else {
        NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: path)
    }
}

import AppKit
import SwiftUI

private let ko = Locale.preferredLanguages.first?.hasPrefix("ko") == true

private func streakTitle(_ days: Int) -> String {
    if days == 0 { return ko ? "소주잔디" : "Soju Garden" }
    return ko ? "\(days)일 연속" : "\(days)-day streak"
}

/// The Soju Garden: a year of play as rows of shot glasses (30 minutes
/// of play pours one shot), like a contribution graph, with the app's bottle cheering you on.
/// Reads play-log.jsonl, which only this Mac keeps (scripts/play-stats.py). Korean when the Mac's
/// first language is Korean, English otherwise.
struct SojuGardenButton: View {
    @EnvironmentObject var model: SojuModel
    @State private var garden = Garden(sessions: [])
    @State private var open = false
    private let refresh = Timer.publish(every: 120, on: .main, in: .common).autoconnect()

    var body: some View {
        Button { open.toggle() } label: {
            HStack(spacing: 8) {
                Image(systemName: "flame.fill").font(.system(size: 17)).foregroundStyle(.orange).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text(streakTitle(garden.streak)).font(.system(size: 13, weight: .semibold))
                    Text(ko ? "올해 \(garden.shotsThisYear)잔" :
                         "\(garden.shotsThisYear) \(garden.shotsThisYear == 1 ? "shot" : "shots") this year")
                        .font(.system(size: 11.5)).foregroundStyle(.secondary)
                }.lineLimit(1).minimumScaleFactor(0.88).layoutPriority(1)
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.system(size: 10)).foregroundStyle(.secondary).accessibilityHidden(true)
            }.frame(height: 44).contentShape(Rectangle())
        }.buttonStyle(.plain)
        .help(ko ? "소주잔디 보기" : "Show Soju Garden")
        .popover(isPresented: $open, arrowEdge: .trailing) {
            SojuGardenCard(garden: garden)
        }
        .onAppear(perform: reload)
        .onChange(of: model.launchingGames) { reload() }
        .onReceive(refresh) { _ in reload() }
    }

    private func reload() {
        let url = model.base.appendingPathComponent("play-log.jsonl")
        let text = (try? String(contentsOf: url, encoding: .utf8)) ?? ""
        garden = Garden(sessions: Garden.parse(text))
    }
}

private struct SojuGardenCard: View {
    let garden: Garden
    @State private var showYear = false
    @State private var previewDay: GardenDay?
    @State private var hoverTip = ""
    @Environment(\.colorScheme) private var scheme
    // The app's accent (Library.swift, Soju.swift).
    private var green: Color { scheme == .dark ? Color(red: 0.42, green: 0.83, blue: 0.67) : Color(red: 0.12, green: 0.34, blue: 0.28) }

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            HStack(alignment: .top, spacing: 10) {
                if showYear {
                    Button { showYear = false } label: {
                        Label(ko ? "최근 7일" : "Last 7 days", systemImage: "chevron.left").labelStyle(.iconOnly)
                            .frame(width: 22, height: 22).contentShape(Rectangle())
                    }.buttonStyle(.plain)
                    Text(ko ? "소주잔디" : "Soju Garden").font(.system(size: 17, weight: .semibold))
                } else {
                    SojuLogo(size: 46)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(streakTitle(garden.streak)).font(.system(size: 19, weight: .bold, design: .rounded))
                        HStack(spacing: 6) {
                            if let day = previewDay {
                                Text(day.titles.joined(separator: ", "))
                                Text(duration(day.minutes)).fontWeight(.medium).foregroundStyle(green).fixedSize()
                            } else { Text(message) }
                        }.font(.system(size: 12.5)).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.88)
                    }
                }
            }
            if showYear {
                year
            } else {
                week
                rank
                HStack {
                    if garden.bestStreak > 0 {
                        Text(ko ? "최장 \(garden.bestStreak)일 연속" : "Best streak of \(garden.bestStreak) \(garden.bestStreak == 1 ? "day" : "days")")
                    } else {
                        Text(shotRule)
                    }
                    Spacer()
                    Button { showYear = true } label: {
                        HStack(spacing: 4) {
                            Text(ko ? "한 해 보기" : "View year")
                            Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold)).accessibilityHidden(true)
                        }.foregroundStyle(green).fontWeight(.medium)
                    }.buttonStyle(.plain)
                }.font(.system(size: 12)).foregroundStyle(.secondary)
            }
        }
        .frame(width: 340)
        .padding(12)
        .presentationBackground {
            Color(nsColor: .windowBackgroundColor).opacity(0.92)
            green.opacity(0.06)
        }
    }

    private var week: some View {
        let days = garden.recentDays
        return HStack(spacing: 0) {
            ForEach(days, id: \.date) { day in
                let today = day.date == days.last?.date
                let label = today ? (ko ? "오늘" : "Today") :
                    day.date.formatted(.dateTime.weekday(.abbreviated).locale(Locale(identifier: ko ? "ko_KR" : "en_US")))
                let detail = tip(day)
                VStack(spacing: 5) {
                    ShotGlass(level: day.level, accent: green).frame(width: 34, height: 34)
                    Text(label).font(.system(size: 11, weight: today ? .semibold : .regular))
                        .foregroundStyle(today ? green : .secondary)
                }
                .frame(maxWidth: .infinity).contentShape(Rectangle())
                .onHover { over in previewDay = over && day.minutes > 0 ? day : nil }
                .help(detail).accessibilityElement(children: .ignore).accessibilityLabel(detail)
            }
        }
    }

    private var year: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                stat(garden.shotsThisYear, ko ? "올해 마신 잔" : "Shots this year")
                Spacer()
                stat(garden.streak, ko ? "현재 연속" : "Streak", days: true)
                Spacer()
                stat(garden.bestStreak, ko ? "최장 연속" : "Best streak", days: true)
                Spacer()
                stat(garden.shotsToday, ko ? "오늘 마신 잔" : "Shots today")
            }
            // Split the year into two bands so each glass stays large enough to inspect.
            let middle = garden.weeks.count / 2
            grid(garden.weeks.prefix(middle))
            grid(garden.weeks.dropFirst(middle))
            HStack(spacing: 4) {
                Text(shotRule)
                Spacer()
                Text(ko ? "안 마심" : "None")
                ForEach(0..<5) { ShotGlass(level: $0, accent: green).frame(width: 14, height: 14) }
                Text(ko ? "원샷" : "Bottoms up")
            }.font(.system(size: 11)).foregroundStyle(.secondary)
            if let top = garden.topGame {
                HStack(spacing: 4) {
                    Text((ko ? "제일 많이 마신 게임" : "Most poured") + " ·").foregroundStyle(.secondary)
                    Text(top).fontWeight(.semibold).foregroundStyle(green).lineLimit(1).help(top)
                }.font(.system(size: 13))
            }
            let badges = shownBadges
            VStack(alignment: .leading, spacing: 6) {
                ForEach(Array(stride(from: 0, to: badges.count, by: 3)), id: \.self) { i in
                    HStack(spacing: 6) {
                        ForEach(badges[i...].prefix(3), id: \.0.id) { badge, left in chip(badge, left: left) }
                    }
                }
            }
        }
    }

    private var message: String {
        let g = garden
        if !g.any { return ko ? "게임을 하면 첫 잔이 채워져요." : "Play a game to pour your first shot." }
        if g.playedToday { return ko ? "오늘 \(g.shotsToday)잔 짠!" : "\(g.shotsToday) \(g.shotsToday == 1 ? "shot" : "shots") today. Cheers!" }
        if let yesterday = g.recentDays.dropLast().last, yesterday.shots > 0 {
            if ko { return "어제 \(yesterday.shots)잔. 오늘도 한 잔 할까요?" }
            return yesterday.shots == 1 ? "One shot yesterday. Another today?" : "\(yesterday.shots) shots yesterday. Another today?"
        }
        return ko ? "오랜만이에요. 오늘 한 잔 할까요?" : "Been a while. One shot today?"
    }

    /// Medal colours from iron to grandmaster.
    private static let medal: [Color] = [Color(red: 0.45, green: 0.45, blue: 0.47), Color(red: 0.72, green: 0.45, blue: 0.24),
        Color(red: 0.6, green: 0.63, blue: 0.68), Color(red: 0.85, green: 0.65, blue: 0.13), Color(red: 0.2, green: 0.62, blue: 0.6),
        Color(red: 0.27, green: 0.55, blue: 0.9), Color(red: 0.6, green: 0.35, blue: 0.85), Color(red: 0.86, green: 0.25, blue: 0.3)]

    private var shotRule: String { ko ? "게임 30분 = 소주 한 잔" : "30 min of play = 1 shot" }

    private var rank: some View {
        let r = garden.rank, promotion = garden.nextRank
        return VStack(spacing: 5) {
            HStack(spacing: 5) {
                Image(systemName: r.tier >= 6 ? "crown.fill" : "shield.fill").foregroundStyle(Self.medal[r.tier])
                Text(ko ? r.ko : r.en).fontWeight(.semibold)
                Spacer()
                if let (next, left) = promotion {
                    Text(ko ? "\(next.ko)까지 \(left)잔" : "\(left) \(left == 1 ? "shot" : "shots") to \(next.en)")
                        .foregroundStyle(.secondary)
                }
            }.font(.system(size: 12))
            if let (next, _) = promotion {
                let progress = CGFloat(garden.allShots - r.shots) / CGFloat(next.shots - r.shots)
                GeometryReader { size in
                    Capsule().fill(Color.primary.opacity(0.10)).overlay(alignment: .leading) {
                        Capsule().fill(green).frame(width: size.size.width * progress)
                    }
                }.frame(height: 4).accessibilityHidden(true)
            }
        }.help(shotRule)
    }

    private func stat(_ n: Int, _ label: String, days: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            HStack(alignment: .firstTextBaseline, spacing: ko ? 0 : 3) {
                Text(String(n)).font(.system(size: 18, weight: .semibold, design: .rounded))
                if days { Text(ko ? "일" : n == 1 ? "day" : "days").font(.system(size: 12, weight: .medium)) }
            }.foregroundStyle(green)
            Text(label).font(.system(size: 12)).foregroundStyle(.secondary)
        }
    }

    /// Earned badges, then the next play-time badge greyed out with the shots it still needs.
    private var shownBadges: [(Garden.Badge, Int?)] {
        var out: [(Garden.Badge, Int?)] = garden.badges.filter { $0.earned }.map { ($0, nil) }
        if let (next, left) = garden.nextBadge { out.append((next, left)) }
        return out
    }

    private func chip(_ b: Garden.Badge, left: Int?) -> some View {
        let name = ko ? b.ko : b.en
        let more = left.map { ko ? " · \($0)잔 남음" : " · \($0) left" } ?? ""
        return HStack(spacing: 4) {
            ShotGlass(level: b.id == "first" ? 2 : b.shots != nil ? 3 : 4, accent: green).frame(width: 12, height: 12)
            Text(name + more).font(.system(size: 11, weight: .medium)).lineLimit(1).minimumScaleFactor(0.9)
        }
        .padding(.horizontal, 6).padding(.vertical, 4)
        .foregroundStyle(left == nil ? green : Color.secondary)
        .background(left == nil ? green.opacity(0.13) : Color.primary.opacity(0.05), in: Capsule())
        .help(left == nil ? name : (ko ? "다음 배지: " : "Next badge: ") + name + more)
    }

    private func grid(_ weeks: ArraySlice<[GardenDay?]>) -> some View {
        let cell: CGFloat = 10, gap: CGFloat = 1.5
        let cal = Calendar.current
        let f = DateFormatter()
        f.locale = Locale(identifier: ko ? "ko_KR" : "en_US")
        f.setLocalizedDateFormatFromTemplate("MMM")
        let firstDays = weeks.map { $0.first ?? nil }
        return HStack(alignment: .top, spacing: 6) {
            VStack(alignment: .trailing, spacing: gap) {
                Color.clear.frame(width: 1, height: 12)
                ForEach(0..<7) { r in
                    Text(r % 2 == 1 ? weekday(r, cal) : "").font(.system(size: 10)).foregroundStyle(.secondary).frame(height: cell)
                }
            }
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: gap) {
                    ForEach(Array(firstDays.enumerated()), id: \.offset) { i, day in
                        let label: String = {
                            guard let d = day, i < firstDays.count - 1 else { return "" }
                            // A single trailing week of the first month has no room for a label.
                            if i == 0, let next = firstDays[1], !cal.isDate(d.date, equalTo: next.date, toGranularity: .month) { return "" }
                            let prev = i > 0 ? firstDays[i - 1] : nil
                            return prev.map { cal.component(.month, from: $0.date) != cal.component(.month, from: d.date) } ?? true
                                ? f.string(from: d.date) : ""
                        }()
                        Text(label).font(.system(size: 10)).foregroundStyle(.secondary).fixedSize().frame(width: cell, height: 12, alignment: .leading)
                    }
                }
                // Draw a whole band at once instead of creating a canvas per day.
                let step = cell + gap, accent = green
                Canvas { ctx, _ in
                    let face = Color(nsColor: .windowBackgroundColor)
                    for (c, week) in weeks.enumerated() {
                        for r in 0..<7 {
                            guard r < week.count, let day = week[r] else { continue }
                            ShotGlass.draw(&ctx, in: CGRect(x: CGFloat(c) * step, y: CGFloat(r) * step, width: cell, height: cell), level: day.level, accent: accent, face: face)
                        }
                    }
                }
                .frame(width: max(cell, CGFloat(weeks.count) * step - gap), height: 7 * step - gap)
                .onContinuousHover { phase in
                    guard case .active(let at) = phase else { hoverTip = ""; return }
                    let c = Int(at.x / step), r = Int(at.y / step)
                    let column = weeks.startIndex + c
                    let day = weeks.indices.contains(column) && weeks[column].indices.contains(r) ? weeks[column][r] : nil
                    let now = day.map(tip) ?? ""
                    if now != hoverTip { hoverTip = now }
                }
                .help(hoverTip)
            }
        }
    }

    private func weekday(_ row: Int, _ cal: Calendar) -> String {
        let symbols = ko ? ["일", "월", "화", "수", "목", "금", "토"] : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        return symbols[(cal.firstWeekday - 1 + row) % 7]
    }

    private func duration(_ minutes: Int) -> String {
        let h = minutes / 60, m = minutes % 60
        return ko ? (h > 0 ? "\(h)시간 \(m)분" : "\(m)분") : (h > 0 ? "\(h)h \(m)m" : "\(m)m")
    }

    private func tip(_ d: GardenDay) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: ko ? "ko_KR" : "en_US")
        f.setLocalizedDateFormatFromTemplate(ko ? "MMMdE" : "EMMMd")
        let date = f.string(from: d.date)
        if d.minutes == 0 { return date + " · " + (ko ? "안 마심" : "no shots") }
        let shots = ko ? "\(d.shots)잔" : "\(d.shots) \(d.shots == 1 ? "shot" : "shots")"
        return ([date + " · " + shots + ", " + duration(d.minutes)] + (d.titles.isEmpty ? [] : [d.titles.joined(separator: ", ")])).joined(separator: "\n")
    }
}

/// A shot glass like the one in the app icon: 0 an empty dashed glass, then fuller in the accent
/// colour; from 3 it smiles, at 4 it sparkles.
struct ShotGlass: View {
    var level: Int
    var accent: Color
    var body: some View {
        Canvas { ctx, size in
            var ctx = ctx
            ShotGlass.draw(&ctx, in: CGRect(x: 0, y: 0, width: size.width, height: size.width), level: level, accent: accent, face: Color(nsColor: .windowBackgroundColor))
        }
        .accessibilityHidden(true)
    }

    /// One glass drawn into `rect` (a square): used alone above, and for every day of the garden's year in one canvas.
    static func draw(_ ctx: inout GraphicsContext, in rect: CGRect, level: Int, accent: Color, face: Color) {
            let s = rect.width / 16
            func p(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: rect.minX + x * s, y: rect.minY + y * s) }
            func poly(_ pts: [(CGFloat, CGFloat)]) -> Path {
                var path = Path(); path.addLines(pts.map { p($0.0, $0.1) }); path.closeSubpath(); return path
            }
            let l = max(0, min(4, level))
            if l > 0 {
                let y = 14 - [0, 4.5, 7.5, 10.5, 12.6][l]
                ctx.fill(poly([(3.6, y), (12.4, y), (11.3, 14), (4.7, 14)]), with: .color(accent.opacity([0, 0.35, 0.55, 0.8, 1][l])))
            }
            let glass = poly([(2.6, 2.2), (13.4, 2.2), (11.6, 14.4), (4.4, 14.4)])
            if l == 0 {
                ctx.stroke(glass, with: .color(Color.primary.opacity(0.2)),
                           style: StrokeStyle(lineWidth: 1.1 * s, lineJoin: .round, dash: [1.6 * s, 1.4 * s]))
                return
            }
            ctx.stroke(glass, with: .color(Color.primary.opacity(0.75)), style: StrokeStyle(lineWidth: 1.2 * s, lineJoin: .round))
            // (face: the window's colour, which reads on the accent in light and dark mode)
            if l >= 3 {
                for x in [6.3, 9.7] { ctx.fill(Path(ellipseIn: CGRect(x: rect.minX + (x - 0.75) * s, y: rect.minY + 8.85 * s, width: 1.5 * s, height: 1.5 * s)), with: .color(face)) }
                var smile = Path(); smile.move(to: p(6.8, 11.3)); smile.addQuadCurve(to: p(9.2, 11.3), control: p(8, 12.4))
                ctx.stroke(smile, with: .color(face), style: StrokeStyle(lineWidth: 0.8 * s, lineCap: .round))
                for x in [5.2, 10.8] {
                    ctx.fill(Path(ellipseIn: CGRect(x: rect.minX + (x - 0.8) * s, y: rect.minY + 11.35 * s, width: 1.6 * s, height: 0.9 * s)),
                             with: .color(Color(red: 0.96, green: 0.65, blue: 0.65).opacity(0.8)))
                }
            }
            if l == 4 {
                ctx.fill(poly([(14.2, 0.6), (14.7, 1.7), (15.8, 2.2), (14.7, 2.7), (14.2, 3.8), (13.7, 2.7), (12.6, 2.2), (13.7, 1.7)]),
                         with: .color(Color(red: 0.91, green: 0.64, blue: 0.24)))
            }
    }
}

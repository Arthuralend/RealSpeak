import AppKit
import SwiftUI

struct ContentView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        NavigationSplitView {
            List(AppSection.allCases, selection: $model.section) { s in
                Label(s.title, systemImage: s.icon).tag(s)
            }
            .navigationSplitViewColumnWidth(min: 170, ideal: 190)
            .safeAreaInset(edge: .bottom) {
                EngineStatusBadge()
                    .padding(10)
            }
        } detail: {
            VStack(spacing: 0) {
                switch model.engine.state {
                case .running:
                    switch model.section ?? .speak {
                    case .speak: SpeakView()
                    case .voices: VoicesView()
                    case .history: HistoryView()
                    }
                case .starting, .stopped:
                    ProgressView("Запуск нейросетевого движка…")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                case .failed(let message):
                    EngineFailedView(message: message)
                case .needsSetup(let reason):
                    SetupView(reason: reason, installing: false)
                case .installing:
                    SetupView(reason: "", installing: true)
                }
                if model.player.currentURL != nil {
                    Divider()
                    PlayerBar()
                }
            }
        }
        .alert("Ошибка", isPresented: Binding(
            get: { model.errorMessage != nil },
            set: { if !$0 { model.errorMessage = nil } }
        )) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(model.errorMessage ?? "")
        }
        .alert("Установка", isPresented: Binding(
            get: { model.noticeMessage != nil },
            set: { if !$0 { model.noticeMessage = nil } }
        )) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(model.noticeMessage ?? "")
        }
    }
}

struct EngineStatusBadge: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 8, height: 8)
            Text(text).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            Spacer()
        }
    }

    private var color: Color {
        switch model.engine.state {
        case .running: return model.isWarmingUp ? .orange : .green
        case .starting: return .orange
        case .stopped: return .gray
        case .failed: return .red
        case .needsSetup, .installing: return .orange
        }
    }

    private var text: String {
        switch model.engine.state {
        case .running:
            if model.isWarmingUp { return "Загружаю модели в память…" }
            let loaded = model.health?.engines.filter(\.loaded).map(\.name) ?? []
            return loaded.isEmpty ? "Движок готов" : loaded.joined(separator: ", ")
        case .starting: return "Запуск…"
        case .stopped: return "Остановлен"
        case .failed: return "Ошибка движка"
        case .needsSetup: return "Нужна установка"
        case .installing: return "Установка…"
        }
    }
}

struct EngineFailedView: View {
    @Environment(AppModel.self) private var model
    let message: String

    var body: some View {
        ContentUnavailableView {
            Label("Движок не запущен", systemImage: "exclamationmark.triangle")
        } description: {
            Text(message).textSelection(.enabled)
        } actions: {
            Button("Повторить") { Task { await model.engine.restart(); await model.refreshAll() } }
            SettingsLink { Text("Настройки…") }
            if FileManager.default.fileExists(atPath: EngineController.setupLogFile.path) {
                Button("Журнал установки") { NSWorkspace.shared.open(EngineController.setupLogFile) }
            }
        }
    }
}

struct PlayerBar: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        let player = model.player
        HStack(spacing: 12) {
            Button { player.toggle() } label: {
                Image(systemName: player.isPlaying ? "pause.fill" : "play.fill").frame(width: 18)
            }
            .buttonStyle(.borderless)
            .font(.title3)
            Text(player.title).lineLimit(1).frame(maxWidth: 280, alignment: .leading)
            Slider(value: Binding(get: { player.position }, set: { player.seek(to: $0) }),
                   in: 0...max(player.duration, 0.01))
            Text("\(format(player.position)) / \(format(player.duration))")
                .monospacedDigit().foregroundStyle(.secondary).font(.caption)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(.bar)
    }

    private func format(_ t: TimeInterval) -> String {
        let s = Int(t.rounded())
        return String(format: "%d:%02d", s / 60, s % 60)
    }
}

struct SetupView: View {
    @Environment(AppModel.self) private var model
    let reason: String
    let installing: Bool
    @State private var selected: Set<EngineController.Component> = []

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "waveform.circle.fill")
                .font(.system(size: 64))
                .foregroundStyle(.tint)
            Text("Добро пожаловать в RealSpeak").font(.largeTitle.bold())
            if installing {
                ProgressView()
                Text("Устанавливаю и скачиваю нейросети. Это может занять 10–40 минут — один раз.")
                    .foregroundStyle(.secondary)
            } else {
                Text(reason).font(.title3)
                Text("Выберите, какие движки скачать. Добавить или удалить их можно позже в Настройках → Модели.")
                    .foregroundStyle(.secondary)
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(EngineController.Component.allCases) { c in
                        Toggle(isOn: Binding(
                            get: { selected.contains(c) },
                            set: { if $0 { selected.insert(c) } else { selected.remove(c) } }
                        )) {
                            VStack(alignment: .leading, spacing: 2) {
                                HStack {
                                    Text(c.title).font(.headline)
                                    if model.engine.isInstalled(c) {
                                        Text("установлен").font(.caption).foregroundStyle(.green)
                                    }
                                }
                                Text(c.summary).font(.callout).foregroundStyle(.secondary)
                            }
                        }
                        .toggleStyle(.checkbox)
                    }
                }
                .padding(16)
                .frame(maxWidth: 560, alignment: .leading)
                .background(.quaternary.opacity(0.3), in: RoundedRectangle(cornerRadius: 10))
                if !selected.contains(.omnivoice) && !model.engine.isInstalled(.omnivoice) {
                    Label("Без OmniVoice армянский язык будет недоступен.", systemImage: "exclamationmark.triangle")
                        .foregroundStyle(.orange).font(.callout)
                }
                Button {
                    let components = selected
                    Task { await model.install(components) }
                } label: {
                    Label("Установить", systemImage: "arrow.down.circle").padding(.horizontal, 10)
                }
                .controlSize(.large)
                .buttonStyle(.borderedProminent)
                .disabled(selected.isEmpty)
            }
            if FileManager.default.fileExists(atPath: EngineController.setupLogFile.path) && !installing {
                Button("Открыть журнал установки") { NSWorkspace.shared.open(EngineController.setupLogFile) }
                    .buttonStyle(.link)
            }
            if !model.engine.setupLog.isEmpty {
                ScrollViewReader { proxy in
                    ScrollView {
                        Text(model.engine.setupLog)
                            .font(.system(.caption, design: .monospaced))
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .textSelection(.enabled)
                        Color.clear.frame(height: 1).id("end")
                    }
                    .frame(maxWidth: 720, maxHeight: 220)
                    .padding(8)
                    .background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 8))
                    .onChange(of: model.engine.setupLog) { _, _ in proxy.scrollTo("end", anchor: .bottom) }
                }
            }
        }
        .padding(40)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onAppear {
            // Update: keep what is installed. First run: suggest both.
            let installed = Set(EngineController.Component.allCases.filter { model.engine.isInstalled($0) })
            selected = installed.isEmpty ? Set(EngineController.Component.allCases) : installed
        }
    }
}

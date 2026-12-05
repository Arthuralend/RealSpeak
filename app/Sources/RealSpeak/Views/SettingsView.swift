import AppKit
import SwiftUI

struct SettingsView: View {
    var body: some View {
        TabView {
            ModelsSettings().tabItem { Label("Модели", systemImage: "cpu") }
            SavingSettings().tabItem { Label("Сохранение", systemImage: "square.and.arrow.down") }
            EngineSettingsTab().tabItem { Label("Движок", systemImage: "terminal") }
        }
    }
}

struct ModelsSettings: View {
    @Environment(AppModel.self) private var model
    @State private var draft: EngineSettings?
    @State private var systemVoices: SystemVoices?

    var body: some View {
        Form {
            SwiftUI.Section("Движки") {
                ForEach(EngineController.Component.allCases) { c in
                    ComponentRow(component: c)
                }
                Text("Встроен и не требует скачивания: «Голос macOS → ваш тембр» — системный голос macOS читает русский или английский текст, Chatterbox переносит его в ваш клонированный голос.")
                    .font(.caption).foregroundStyle(.secondary)
                if let mock = model.engineInfo("mock") {
                    Text("Также всегда доступен «\(mock.name)» — для проверки интерфейса без нейросетей.")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }

            SwiftUI.Section("Где хранятся файлы") {
                if let cache = model.modelsReport?.cacheDir {
                    FolderRow(title: "Нейросети (кэш Hugging Face)", path: cache)
                }
                FolderRow(title: "Python-окружения", path: EngineController.appSupport.path)
                if FileManager.default.fileExists(atPath: EngineController.setupLogFile.path) {
                    HStack {
                        Text("Журнал установки")
                        Spacer()
                        Button("Открыть") { NSWorkspace.shared.open(EngineController.setupLogFile) }
                    }
                }
                if let data = model.health?.dataDir {
                    FolderRow(title: "Голоса и история", path: data)
                }
            }

            if let binding = Binding($draft) {
                SwiftUI.Section("Маршрутизация") {
                    Picker("Русский и английский озвучивает", selection: binding.preferredEngineRuEn) {
                        Text("OmniVoice (MLX)").tag("omnivoice")
                        Text("Chatterbox (PyTorch MPS)").tag("chatterbox")
                        Text("Голос macOS → ваш тембр (Chatterbox VC)").tag("macos")
                    }
                    if binding.wrappedValue.preferredEngineRuEn == "macos" {
                        Text("Текст читает системный голос macOS (ударения и дикция от Apple), затем Chatterbox сразу переносит запись в тембр выбранного клонированного голоса. Без выбранного голоса звучит сам голос macOS.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    Toggle("Автоматические ударения в русском (RUAccent)", isOn: Binding(
                        get: { binding.wrappedValue.russianAutoStress ?? true },
                        set: { binding.wrappedValue.russianAutoStress = $0 }
                    ))
                    Text("Нейросеть расставляет ударения с учётом контекста (за́мок / замо́к) и восстанавливает «ё». Ударение в любом слове можно задать вручную: «+» перед гласной.")
                        .font(.caption).foregroundStyle(.secondary)
                    Toggle("Усиление сходства для армянского (Chatterbox VC)", isOn: binding.armenianSimilarityBoost)
                    Text("Армянский всегда синтезирует OmniVoice. Опция дополнительно прогоняет результат через голосовой конвертер Chatterbox — тембр ближе к образцу, но синтез медленнее.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                SwiftUI.Section("Голоса macOS для гибридного режима") {
                    SystemVoicePicker(title: "Русский", lang: "ru", voices: systemVoices,
                                      selection: Binding(get: { binding.wrappedValue.macosVoiceRu ?? "" },
                                                         set: { binding.wrappedValue.macosVoiceRu = $0 }))
                    SystemVoicePicker(title: "Английский", lang: "en", voices: systemVoices,
                                      selection: Binding(get: { binding.wrappedValue.macosVoiceEn ?? "" },
                                                         set: { binding.wrappedValue.macosVoiceEn = $0 }))
                    HStack {
                        Text("Лучше всего звучат голоса «улучшенного» и «премиум» качества (Milena, Yuri, Ava, Zoe…): их можно бесплатно скачать в Системных настройках → Универсальный доступ → Устный контент → Системный голос → Управление голосами.")
                            .font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        VStack(alignment: .trailing) {
                            Button("Открыть настройки") {
                                NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.universalaccess")!)
                            }
                            Button("Обновить список") { Task { await loadSystemVoices(refresh: true) } }
                        }
                    }
                }
                SwiftUI.Section("Модели") {
                    TextField("OmniVoice (Hugging Face id)", text: binding.omnivoiceModel)
                    TextField("Whisper для расшифровки", text: binding.whisperModel)
                    TextField("Python для Chatterbox", text: binding.chatterboxPython,
                              prompt: Text("~/Library/Application Support/RealSpeak/chatterbox-venv/bin/python"))
                    Picker("Устройство Chatterbox", selection: binding.chatterboxDevice) {
                        Text("GPU (Metal / MPS)").tag("mps")
                        Text("CPU").tag("cpu")
                    }
                }
                SwiftUI.Section("Скорость") {
                    Toggle("Загружать модели в память при запуске", isOn: Binding(
                        get: { binding.wrappedValue.preloadOnStart ?? true },
                        set: { binding.wrappedValue.preloadOnStart = $0 }
                    ))
                    Text("Первая озвучка не будет ждать 15–30 с загрузки модели. На Mac с 8 ГБ памяти лучше выключить. Изменение применяется после перезапуска движка.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                SwiftUI.Section("Звук") {
                    LabeledSlider(title: "Громкость (LUFS)", value: binding.targetLufs, range: -30 ... -10, format: "%.0f")
                }
                HStack {
                    Spacer()
                    Button("Сохранить") {
                        if let d = draft { Task { await model.saveSettings(d) } }
                    }
                    .keyboardShortcut(.defaultAction)
                    .disabled(draft == model.settings)
                }
            }
        }
        .formStyle(.grouped)
        .onAppear { draft = model.settings }
        .onChange(of: model.settings) { _, s in draft = s }
        .task {
            await model.refreshHealth()
            await model.refreshModels()
            await loadSystemVoices()
        }
    }

    private func loadSystemVoices(refresh: Bool = false) async {
        guard let client = model.client else { return }
        systemVoices = try? await client.systemVoices(refresh: refresh)
    }
}

/// Choose the built-in macOS voice the hybrid engine reads with; ▶ plays a sample.
struct SystemVoicePicker: View {
    let title: String
    let lang: String
    let voices: SystemVoices?
    @Binding var selection: String

    private var list: [SystemVoice] {
        (voices?.voices ?? []).filter { $0.lang == lang }
            .sorted { ($0.novelty ? 1 : 0, $0.name) < ($1.novelty ? 1 : 0, $1.name) }
    }

    var body: some View {
        HStack {
            Picker(title, selection: $selection) {
                Text("Авто" + ((voices?.current[lang]).map { $0.isEmpty ? " — голос не найден" : " — \($0)" } ?? "")).tag("")
                if !list.isEmpty { Divider() }
                ForEach(list) { v in Text(v.title).tag(v.name) }
            }
            Button {
                let name = selection.isEmpty ? (voices?.current[lang] ?? "") : selection
                guard !name.isEmpty else { return }
                let p = Process()
                p.executableURL = URL(fileURLWithPath: "/usr/bin/say")
                p.arguments = ["-v", name, lang == "ru" ? "Здравствуйте! Так звучит этот голос." : "Hello! This is how this voice sounds."]
                try? p.run()
            } label: { Image(systemName: "play.fill") }
            .help("Прослушать системный голос (без переноса тембра)")
        }
    }
}

struct EngineSettingsTab: View {
    @Environment(AppModel.self) private var model
    @State private var python = ""
    @State private var external = ""

    var body: some View {
        Form {
            SwiftUI.Section("Python-движок") {
                TextField("Интерпретатор", text: $python)
                TextField("Внешний движок (URL, необязательно)", text: $external, prompt: Text("http://127.0.0.1:47821"))
                HStack {
                    Text(stateText).foregroundStyle(.secondary)
                    Spacer()
                    Button("Применить и перезапустить") {
                        model.engine.pythonPath = python
                        model.engine.externalURL = external
                        Task { await model.engine.restart(); await model.refreshAll() }
                    }
                }
                if let dir = model.health?.dataDir {
                    LabeledContent("Данные") {
                        Button(dir) { NSWorkspace.shared.open(URL(fileURLWithPath: dir)) }.buttonStyle(.link)
                    }
                }
            }
            SwiftUI.Section("Журнал") {
                ScrollView {
                    Text(model.engine.log.isEmpty ? "—" : model.engine.log)
                        .font(.system(.caption, design: .monospaced))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                }
                .frame(minHeight: 220)
            }
        }
        .formStyle(.grouped)
        .onAppear {
            python = model.engine.pythonPath
            external = model.engine.externalURL
        }
    }

    private var stateText: String {
        switch model.engine.state {
        case .running: return "Работает"
        case .starting: return "Запуск…"
        case .stopped: return "Остановлен"
        case .failed(let m): return m
        case .needsSetup(let m): return m
        case .installing: return "Установка…"
        }
    }
}

struct ComponentRow: View {
    @Environment(AppModel.self) private var model
    let component: EngineController.Component
    @State private var confirmRemove = false

    private var info: EngineInfo? { model.engineInfo(component.rawValue) }
    private var report: ModelsReport.EngineModels? { model.modelsReport?.engines[component.rawValue] }
    /// Chatterbox counts as installed only once the engine is configured to use it
    /// (the installer does that last, after checking the environment works).
    private var installed: Bool {
        guard model.engine.isInstalled(component) else { return false }
        if component == .chatterbox { return !(model.settings?.chatterboxPython ?? "").isEmpty }
        return true
    }
    private var incomplete: Bool { !installed && model.engine.isInstalled(component) }

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Circle().fill(statusColor).frame(width: 9, height: 9).padding(.top, 5)
            VStack(alignment: .leading, spacing: 3) {
                HStack {
                    Text(component.title).font(.headline)
                    Text(statusText).font(.caption).foregroundStyle(.secondary)
                }
                Text(component.summary).font(.caption).foregroundStyle(.secondary)
                if let report, report.bytes > 0 {
                    Text("На диске: \(ByteCountFormatter.string(fromByteCount: Int64(report.bytes), countStyle: .file))")
                        .font(.caption)
                }
                if incomplete {
                    Text("Установка не завершилась — нажмите «Переустановить».").font(.caption).foregroundStyle(.orange)
                } else if installed, let info, !info.reason.isEmpty {
                    Text(info.reason).font(.caption).foregroundStyle(.orange).textSelection(.enabled)
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 6) {
                if !installed {
                    Button(incomplete ? "Переустановить" : "Установить") {
                        Task { await model.install([component]) }
                    }
                    .disabled(!model.engine.canInstall)
                } else {
                    if let info, info.available, !info.loaded {
                        Button("Загрузить в память") { Task { await model.preload(component.rawValue) } }
                    }
                    Button("Удалить…", role: .destructive) { confirmRemove = true }
                }
            }
        }
        .padding(.vertical, 4)
        .confirmationDialog("Удалить \(component.title) и его модели?", isPresented: $confirmRemove) {
            Button("Удалить", role: .destructive) { Task { await model.remove(component) } }
        } message: {
            Text(component == .omnivoice
                 ? "Армянский станет недоступен, пока движок не будет установлен снова."
                 : "Русский и английский будет озвучивать OmniVoice.")
        }
    }

    private var statusColor: Color {
        guard installed else { return .gray }
        if info?.loaded == true { return .green }
        return info?.available == true ? .orange : .red
    }

    private var statusText: String {
        if incomplete { return "установка не завершена" }
        guard installed else { return "не установлен" }
        if info?.loaded == true { return "установлен · в памяти" }
        if report?.downloaded == false { return "установлен · модели скачаются при первом использовании" }
        return "установлен"
    }
}

struct FolderRow: View {
    let title: String
    let path: String

    var body: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                Text(path).font(.caption).foregroundStyle(.secondary).textSelection(.enabled).lineLimit(2)
            }
            Spacer()
            Button("Показать в Finder") {
                let url = URL(fileURLWithPath: path)
                try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
                NSWorkspace.shared.activateFileViewerSelecting([url])
            }
        }
    }
}

struct SavingSettings: View {
    @Environment(AppModel.self) private var model
    @State private var folder = ""
    @AppStorage("defaultFormat") private var defaultFormat = "wav"

    var body: some View {
        Form {
            SwiftUI.Section {
                Toggle("Автоматически сохранять каждую озвучку в папку", isOn: Binding(
                    get: { !folder.isEmpty },
                    set: { on in
                        if on { choose() } else { folder = ""; model.autoSaveFolder = "" }
                    }
                ))
                if !folder.isEmpty {
                    HStack {
                        Text(folder).font(.callout).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                        Spacer()
                        Button("Изменить…") { choose() }
                        Button("Открыть") { NSWorkspace.shared.open(URL(fileURLWithPath: folder)) }
                    }
                }
            } footer: {
                Text("Без автосохранения озвучки хранятся в Истории; сохранить файл можно кнопкой «Сохранить…» (⌘S) или из контекстного меню в Истории.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            SwiftUI.Section("Формат по умолчанию") {
                Picker("Формат", selection: $defaultFormat) {
                    Text("WAV (24-bit, без потерь)").tag("wav")
                    Text("FLAC (без потерь, меньше)").tag("flac")
                    Text("M4A / AAC (компактный)").tag("m4a")
                    Text("MP3").tag("mp3")
                }
                .onChange(of: defaultFormat) { _, f in model.request.format = f }
            }
        }
        .formStyle(.grouped)
        .onAppear { folder = model.autoSaveFolder }
    }

    private func choose() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Выбрать"
        panel.directoryURL = FileManager.default.urls(for: .musicDirectory, in: .userDomainMask).first
        if panel.runModal() == .OK, let url = panel.url {
            folder = url.path
            model.autoSaveFolder = url.path
        }
    }
}

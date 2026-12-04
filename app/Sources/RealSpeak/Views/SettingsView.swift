import AppKit
import SwiftUI

struct SettingsView: View {
    var body: some View {
        TabView {
            ModelsSettings().tabItem { Label("Модели", systemImage: "cpu") }
            EngineSettingsTab().tabItem { Label("Движок", systemImage: "terminal") }
        }
    }
}

struct ModelsSettings: View {
    @Environment(AppModel.self) private var model
    @State private var draft: EngineSettings?

    var body: some View {
        Form {
            SwiftUI.Section("Статус моделей") {
                ForEach(model.health?.engines ?? []) { e in
                    HStack(alignment: .top) {
                        Circle().fill(e.loaded ? .green : (e.available ? .orange : .gray)).frame(width: 8, height: 8).padding(.top, 5)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(e.name).font(.headline)
                            Text("\(e.backend) · \(e.languages.map { $0.uppercased() }.joined(separator: ", "))")
                                .font(.caption).foregroundStyle(.secondary)
                            if !e.available { Text(e.reason).font(.caption).foregroundStyle(.orange) }
                        }
                        Spacer()
                        if e.available && !e.loaded && e.id != "mock" {
                            Button("Загрузить") { Task { await model.preload(e.id) } }
                        } else if e.loaded {
                            Text("загружена").font(.caption).foregroundStyle(.green)
                        }
                    }
                }
                Text("При первой загрузке модели скачиваются с Hugging Face (OmniVoice ≈ 2–3 ГБ, Chatterbox ≈ 3 ГБ). Дальше всё работает офлайн.")
                    .font(.caption).foregroundStyle(.secondary)
            }

            if let binding = Binding($draft) {
                SwiftUI.Section("Маршрутизация") {
                    Picker("Русский и английский озвучивает", selection: binding.preferredEngineRuEn) {
                        Text("OmniVoice (MLX)").tag("omnivoice")
                        Text("Chatterbox (PyTorch MPS)").tag("chatterbox")
                    }
                    Toggle("Усиление сходства для армянского (Chatterbox VC)", isOn: binding.armenianSimilarityBoost)
                    Text("Армянский всегда синтезирует OmniVoice. Опция дополнительно прогоняет результат через голосовой конвертер Chatterbox — тембр ближе к образцу, но синтез медленнее.")
                        .font(.caption).foregroundStyle(.secondary)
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
        .task { await model.refreshHealth() }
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

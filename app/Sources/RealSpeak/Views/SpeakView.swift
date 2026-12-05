import AppKit
import SwiftUI

struct SpeakView: View {
    @Environment(AppModel.self) private var model
    @State private var showInspector = true
    @State private var preview: [PreviewChunk] = []
    @State private var showPreview = false

    var body: some View {
        @Bindable var model = model
        VStack(spacing: 0) {
            topBar
            Divider()
            ZStack(alignment: .topLeading) {
                TextEditor(text: $model.request.text)
                    .font(.system(size: 16))
                    .scrollContentBackground(.hidden)
                    .padding(12)
                if model.request.text.isEmpty {
                    Text("Введите или вставьте текст на армянском, русском или английском…\nՄուտքագրեք տեքստը… · Type your text…")
                        .foregroundStyle(.tertiary)
                        .font(.system(size: 16))
                        .padding(.horizontal, 17)
                        .padding(.vertical, 12)
                        .allowsHitTesting(false)
                }
            }
            .background(Color(nsColor: .textBackgroundColor))
            if let item = model.lastResult {
                Divider()
                ResultBar(item: item)
            }
            Divider()
            bottomBar
        }
        .inspector(isPresented: $showInspector) {
            SynthSettingsPanel()
                .inspectorColumnWidth(min: 260, ideal: 290, max: 360)
        }
        .toolbar {
            ToolbarItem {
                Button { showInspector.toggle() } label: { Label("Параметры", systemImage: "slider.horizontal.3") }
            }
        }
        .sheet(isPresented: $showPreview) { PreviewSheet(chunks: preview) }
        .sheet(isPresented: $model.showNewVoice) { NewVoiceSheet() }
    }

    private var topBar: some View {
        @Bindable var model = model
        return HStack(spacing: 14) {
            Picker("Голос", selection: $model.request.voiceId) {
                Text("Стандартный (без клонирования)").tag(String?.none)
                if !model.voices.isEmpty { Divider() }
                ForEach(model.voices) { v in
                    Text(v.name).tag(Optional(v.id))
                }
            }
            .frame(minWidth: 230, maxWidth: 300)

            Button {
                model.showNewVoice = true
            } label: {
                Label("Клонировать голос…", systemImage: "person.crop.circle.badge.plus")
            }
            .fixedSize()
            .help("Создать голос из записи 10–30 секунд речи")

            Picker("Язык", selection: $model.request.language) {
                ForEach(Language.allCases) { l in Text(l.title).tag(l.rawValue) }
            }
            .pickerStyle(.segmented)
            .frame(maxWidth: 360)
            Spacer()
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
    }

    private var bottomBar: some View {
        HStack(spacing: 12) {
            Text("\(model.request.text.count) символов")
                .font(.caption).foregroundStyle(.secondary).monospacedDigit()
            Text("Ударение: «+» перед гласной — з+амок")
                .font(.caption).foregroundStyle(.secondary)
                .help("Если слово прочитано с неправильным ударением, поставьте + перед ударной гласной. «Разбор текста» показывает, где RealSpeak поставит ударения (когда Chatterbox загружен).")
            Button("Разбор текста") {
                Task {
                    guard let client = model.client else { return }
                    do {
                        preview = try await client.preview(text: model.request.text, language: model.request.language)
                        showPreview = true
                    } catch { model.report(error) }
                }
            }
            .buttonStyle(.link)
            .disabled(model.request.text.isEmpty)

            Spacer()

            if let job = model.currentJob, !job.isFinished {
                VStack(alignment: .trailing, spacing: 2) {
                    ProgressView(value: job.progress).frame(width: 220)
                    Text(job.message).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Button("Отмена") { model.cancel() }
            } else if let job = model.currentJob, !job.warnings.isEmpty {
                Label(job.warnings.joined(separator: "\n"), systemImage: "info.circle")
                    .font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }

            Button {
                model.generate()
            } label: {
                Label("Озвучить", systemImage: "waveform")
                    .padding(.horizontal, 8)
            }
            .controlSize(.large)
            .buttonStyle(.borderedProminent)
            .keyboardShortcut(.return, modifiers: .command)
            .disabled(model.isBusy || model.request.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
    }
}

struct SynthSettingsPanel: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        Form {
            SwiftUI.Section("Модель") {
                Picker("Движок", selection: $model.request.engine) {
                    Text("Авто").tag("auto")
                    ForEach(model.health?.engines ?? []) { e in
                        Text(e.available ? e.name : "\(e.name) — недоступен").tag(e.id)
                    }
                }
                if let info = selectedEngine, !info.available {
                    Text(info.reason).font(.caption).foregroundStyle(.orange)
                }
                if usesHybrid {
                    Text(model.request.voiceId == nil
                         ? "Выберите клонированный голос сверху — иначе прозвучит обычный голос macOS."
                         : "Голос macOS читает текст, Chatterbox сразу переносит его в выбранный тембр. Армянский по-прежнему озвучивает OmniVoice.")
                        .font(.caption)
                        .foregroundStyle(model.request.voiceId == nil ? .orange : .secondary)
                }
                Picker("Качество", selection: $model.request.quality) {
                    Text("Быстро").tag("fast")
                    Text("Баланс").tag("balanced")
                    Text("Максимум").tag("best")
                }
            }

            SwiftUI.Section("Голос") {
                LabeledSlider(title: "Скорость", value: $model.request.speed, range: 0.5...2.0, format: "%.2f×")
                LabeledSlider(title: "Стабильность", value: $model.request.stability, range: 0...1, format: "%.2f",
                              hint: "Выше — ровнее и ближе к образцу; ниже — живее и разнообразнее")
                LabeledSlider(title: "Эмоциональность", value: $model.request.expressiveness, range: 0...1, format: "%.2f",
                              hint: expressivenessHint)
                    .disabled(!supportsExpressiveness)
                TextField("Стиль (необязательно)", text: $model.request.style, prompt: Text("напр. female, low pitch"))
            }

            SwiftUI.Section("Паузы") {
                Stepper("Между предложениями: \(model.request.sentencePauseMs) мс",
                        value: $model.request.sentencePauseMs, in: 0...2000, step: 50)
                Stepper("Между абзацами: \(model.request.paragraphPauseMs) мс",
                        value: $model.request.paragraphPauseMs, in: 0...4000, step: 50)
            }

            SwiftUI.Section("Вывод") {
                Picker("Формат", selection: $model.request.format) {
                    Text("WAV (24-bit)").tag("wav")
                    Text("FLAC").tag("flac")
                    Text("M4A (AAC)").tag("m4a")
                    Text("MP3").tag("mp3")
                }
                HStack {
                    Text("Seed")
                    TextField("случайный", value: $model.request.seed, format: .number.grouping(.never))
                        .multilineTextAlignment(.trailing)
                }
            }
        }
        .formStyle(.grouped)
    }

    private var usesHybrid: Bool {
        model.request.engine == "macos"
            || (model.request.engine == "auto" && model.settings?.preferredEngineRuEn == "macos")
    }

    private var selectedEngine: EngineInfo? {
        model.request.engine == "auto" ? nil : model.engineInfo(model.request.engine)
    }

    private var supportsExpressiveness: Bool {
        if let e = selectedEngine { return e.supportsExpressiveness }
        return model.health?.engines.contains { $0.available && $0.supportsExpressiveness } ?? false
    }

    private var expressivenessHint: String {
        supportsExpressiveness
            ? "Интенсивность эмоций (Chatterbox, RU/EN)"
            : "Доступно с движком Chatterbox (RU/EN)"
    }
}

struct LabeledSlider: View {
    let title: String
    @Binding var value: Double
    let range: ClosedRange<Double>
    let format: String
    var hint: String? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(title)
                Spacer()
                Text(String(format: format, value)).monospacedDigit().foregroundStyle(.secondary)
            }
            Slider(value: $value, in: range)
            if let hint {
                Text(hint).font(.caption2).foregroundStyle(.secondary)
            }
        }
    }
}

struct PreviewSheet: View {
    let chunks: [PreviewChunk]
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Как будет прочитан текст").font(.headline).padding()
            Divider()
            List(Array(chunks.enumerated()), id: \.offset) { _, c in
                HStack(alignment: .top, spacing: 10) {
                    Text(c.lang.uppercased())
                        .font(.caption.bold())
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(color(c.lang).opacity(0.2), in: Capsule())
                    VStack(alignment: .leading, spacing: 2) {
                        Text(c.text).textSelection(.enabled)
                        if let stressed = c.stressed, stressed != c.text {
                            Text("Ударения: \(stressed)")
                                .font(.callout).foregroundStyle(.blue).textSelection(.enabled)
                        }
                        if c.pauseAfterMs > 0 {
                            Text("пауза \(c.pauseAfterMs) мс").font(.caption2).foregroundStyle(.secondary)
                        }
                    }
                }
            }
            Divider()
            HStack { Spacer(); Button("Готово") { dismiss() }.keyboardShortcut(.defaultAction) }.padding()
        }
        .frame(width: 620, height: 480)
    }

    private func color(_ lang: String) -> Color {
        switch lang {
        case "hy": return .orange
        case "ru": return .blue
        default: return .green
        }
    }
}

/// The last generated clip: play, save to a file, show in Finder.
struct ResultBar: View {
    @Environment(AppModel.self) private var model
    let item: HistoryItem

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
            VStack(alignment: .leading, spacing: 1) {
                Text("Готово · \(item.voiceName) · \(String(format: "%d:%02d", Int(item.duration) / 60, Int(item.duration) % 60))"
                     + (item.elapsed.map { String(format: " · создано за %.1f с", $0) } ?? ""))
                    .font(.callout.weight(.medium))
                if let saved = model.lastSavedURL {
                    Text("Сохранено: \(saved.path)").font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                } else {
                    Text("Хранится в Истории. Нажмите «Сохранить…», чтобы выбрать файл.")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            Button { Task { await model.play(item) } } label: { Label("Слушать", systemImage: "play.fill") }
            Button { Task { await model.export(item) } } label: { Label("Сохранить…", systemImage: "square.and.arrow.down") }
                .keyboardShortcut("s", modifiers: .command)
                .buttonStyle(.borderedProminent)
            Button { Task { await model.revealInFinder(item) } } label: { Image(systemName: "folder") }
                .help("Показать в Finder")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .background(Color.green.opacity(0.06))
    }
}

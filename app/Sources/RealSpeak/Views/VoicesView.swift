import SwiftUI
import UniformTypeIdentifiers

private let audioTypes: [UTType] = [.audio, .wav, .mp3, .mpeg4Audio, .aiff]

struct VoicesView: View {
    @Environment(AppModel.self) private var model
    @State private var selection: String?

    var body: some View {
        HSplitView {
            List(selection: $selection) {
                ForEach(model.voices) { v in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(v.name).font(.headline)
                        Text("\(Language(rawValue: v.language)?.title ?? v.language) · образцов: \(v.samples.count)")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 4)
                    .tag(v.id)
                }
            }
            .frame(minWidth: 220, idealWidth: 250, maxWidth: 320)
            .overlay {
                if model.voices.isEmpty {
                    ContentUnavailableView {
                        Label("Нет голосов", systemImage: "person.wave.2")
                    } description: {
                        Text("Загрузите или запишите 10–30 секунд чистой речи — и RealSpeak будет говорить этим голосом.")
                    } actions: {
                        Button("Клонировать голос…") { model.showNewVoice = true }.buttonStyle(.borderedProminent)
                    }
                }
            }

            Group {
                if let id = selection, let voice = model.voices.first(where: { $0.id == id }) {
                    VoiceDetailView(voice: voice)
                        .id(voice.id)
                } else {
                    ContentUnavailableView("Выберите голос", systemImage: "person.crop.circle")
                }
            }
            .frame(minWidth: 420, maxWidth: .infinity, maxHeight: .infinity)
        }
        .toolbar {
            ToolbarItem {
                Button { model.showNewVoice = true } label: { Label("Клонировать голос", systemImage: "plus") }
            }
        }
        .sheet(isPresented: Binding(get: { model.showNewVoice && model.section == .voices },
                                    set: { model.showNewVoice = $0 })) { NewVoiceSheet() }
    }
}

struct VoiceDetailView: View {
    @Environment(AppModel.self) private var model
    let voice: Voice
    @State private var name = ""
    @State private var transcripts: [Int: String] = [:]
    @State private var busy = false
    @State private var confirmDelete = false
    @State private var showRecorder = false
    @State private var importing = false

    var body: some View {
        Form {
            SwiftUI.Section {
                TextField("Имя", text: $name)
                    .onSubmit { Task { await model.updateVoice(voice, .init(name: name)) } }
                Picker("Родной язык", selection: Binding(
                    get: { voice.language },
                    set: { lang in Task { await model.updateVoice(voice, .init(language: lang)) } }
                )) {
                    ForEach(Language.allCases) { l in Text(l.title).tag(l.rawValue) }
                }
                HStack {
                    Button("Озвучить этим голосом") {
                        model.request.voiceId = voice.id
                        model.section = .speak
                    }
                    .buttonStyle(.borderedProminent)
                    Spacer()
                    Button("Удалить голос", role: .destructive) { confirmDelete = true }
                }
            }

            SwiftUI.Section {
                ForEach(Array(voice.samples.enumerated()), id: \.offset) { index, sample in
                    sampleRow(index: index, sample: sample)
                }
            } header: {
                HStack {
                    Text("Образцы")
                    Spacer()
                    if busy { ProgressView().controlSize(.small) }
                    Button("Записать…") { showRecorder = true }
                    Button("Добавить файлы…") { importing = true }
                }
            } footer: {
                Text("★ — образец, по которому клонируется голос. Точная расшифровка образца заметно улучшает сходство. Лучше всего: 10–30 с чистой речи без музыки и шума, в том стиле, в котором должен звучать результат.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .onAppear {
            name = voice.name
            transcripts = Dictionary(uniqueKeysWithValues: voice.samples.enumerated().map { ($0.offset, $0.element.transcript) })
        }
        .onChange(of: voice) { _, v in
            transcripts = Dictionary(uniqueKeysWithValues: v.samples.enumerated().map { ($0.offset, $0.element.transcript) })
        }
        .dropDestination(for: URL.self) { urls, _ in
            add(urls)
            return true
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: audioTypes, allowsMultipleSelection: true) { result in
            if case .success(let urls) = result { add(urls) }
        }
        .sheet(isPresented: $showRecorder) {
            RecorderSheet { url in add([url]) }
        }
        .confirmationDialog("Удалить голос «\(voice.name)»?", isPresented: $confirmDelete) {
            Button("Удалить", role: .destructive) { Task { await model.deleteVoice(voice) } }
        }
    }

    @ViewBuilder
    private func sampleRow(index: Int, sample: VoiceSample) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Button {
                    Task { await model.updateVoice(voice, .init(primary: index)) }
                } label: {
                    Image(systemName: voice.primary == index ? "star.fill" : "star")
                        .foregroundStyle(voice.primary == index ? .yellow : .secondary)
                }
                .buttonStyle(.borderless)
                .help("Использовать как основной образец")
                Button { Task { await model.playSample(voice: voice, index: index) } } label: {
                    Image(systemName: "play.circle")
                }
                .buttonStyle(.borderless)
                Text("Образец \(index + 1)")
                if let d = sample.report.usedSeconds { Text(String(format: "%.1f с", d)).foregroundStyle(.secondary) }
                if let snr = sample.report.snrDb { Text(String(format: "SNR %.0f дБ", snr)).foregroundStyle(.secondary) }
                Spacer()
                Button("Расшифровать") {
                    Task { busy = true; await model.transcribe(voice, index: index); busy = false }
                }
                .disabled(model.health?.transcription != true)
                Button(role: .destructive) {
                    Task { await model.deleteSample(voice, index: index) }
                } label: { Image(systemName: "trash") }
                .buttonStyle(.borderless)
            }
            .font(.callout)
            ForEach(sample.report.warnings ?? [], id: \.self) { w in
                Label(w, systemImage: "exclamationmark.triangle").font(.caption).foregroundStyle(.orange)
            }
            TextField("Что сказано в образце (расшифровка)", text: Binding(
                get: { transcripts[index] ?? "" },
                set: { transcripts[index] = $0 }
            ), axis: .vertical)
            .lineLimit(1...4)
            .onSubmit { saveTranscript(index) }
            if (transcripts[index] ?? "") != sample.transcript {
                Button("Сохранить расшифровку") { saveTranscript(index) }.controlSize(.small)
            }
        }
        .padding(.vertical, 4)
    }

    private func saveTranscript(_ index: Int) {
        let text = transcripts[index] ?? ""
        Task { await model.updateVoice(voice, .init(transcripts: [String(index): text])) }
    }

    private func add(_ urls: [URL]) {
        let files = urls.filter { url in
            guard let type = UTType(filenameExtension: url.pathExtension) else { return false }
            return audioTypes.contains { type.conforms(to: $0) }
        }
        guard !files.isEmpty else { return }
        Task {
            busy = true
            let accessed = files.map { $0.startAccessingSecurityScopedResource() }
            await model.addSamples(voice, files: files)
            for (url, ok) in zip(files, accessed) where ok { url.stopAccessingSecurityScopedResource() }
            busy = false
        }
    }
}

struct NewVoiceSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var language = "hy"
    @State private var description = ""
    @State private var transcript = ""
    @State private var files: [URL] = []
    @State private var consent = false
    @State private var importing = false
    @State private var showRecorder = false
    @State private var creating = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Клонирование голоса").font(.title2.bold()).padding([.top, .horizontal], 20)
            Form {
                TextField("Имя", text: $name, prompt: Text("напр. Ани — диктор"))
                Picker("Родной язык диктора", selection: $language) {
                    ForEach(Language.allCases.filter { $0 != .auto }) { l in Text(l.title).tag(l.rawValue) }
                }
                TextField("Описание", text: $description, prompt: Text("необязательно"))

                SwiftUI.Section("Образцы речи") {
                    VStack(spacing: 8) {
                        Image(systemName: "waveform.badge.plus").font(.largeTitle).foregroundStyle(.secondary)
                        Text("Перетащите аудиофайлы сюда (WAV, MP3, M4A, FLAC)")
                        HStack {
                            Button("Выбрать файлы…") { importing = true }
                            Button("Записать с микрофона…") { showRecorder = true }
                        }
                    }
                    .frame(maxWidth: .infinity, minHeight: 110)
                    .background(RoundedRectangle(cornerRadius: 10).strokeBorder(style: StrokeStyle(lineWidth: 1, dash: [5])).foregroundStyle(.secondary))
                    .dropDestination(for: URL.self) { urls, _ in
                        files.append(contentsOf: urls)
                        return true
                    }
                    ForEach(files, id: \.self) { f in
                        HStack {
                            Image(systemName: "music.note")
                            Text(f.lastPathComponent).lineLimit(1)
                            Spacer()
                            Button { files.removeAll { $0 == f } } label: { Image(systemName: "xmark.circle.fill") }
                                .buttonStyle(.borderless)
                        }
                    }
                    if files.count == 1 {
                        TextField("Расшифровка образца (если пусто — распознается автоматически)", text: $transcript, axis: .vertical)
                            .lineLimit(1...4)
                    }
                }

                SwiftUI.Section {
                    Toggle(isOn: $consent) {
                        Text("Это мой голос, или у меня есть явное согласие человека на клонирование его голоса. Я не буду использовать его для обмана или выдачи себя за другого.")
                            .font(.callout)
                    }
                }
            }
            .formStyle(.grouped)
            HStack {
                if creating { ProgressView().controlSize(.small); Text("Обработка образцов…").foregroundStyle(.secondary) }
                Spacer()
                Button("Отмена") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Создать") {
                    Task {
                        creating = true
                        let accessed = files.map { $0.startAccessingSecurityScopedResource() }
                        let ok = await model.createVoice(name: name, language: language, description: description,
                                                         transcript: transcript, files: files)
                        for (url, a) in zip(files, accessed) where a { url.stopAccessingSecurityScopedResource() }
                        creating = false
                        if ok { dismiss() }
                    }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(name.isEmpty || files.isEmpty || !consent || creating)
            }
            .padding(20)
        }
        .frame(width: 600, height: 640)
        .fileImporter(isPresented: $importing, allowedContentTypes: audioTypes, allowsMultipleSelection: true) { result in
            if case .success(let urls) = result { files.append(contentsOf: urls) }
        }
        .sheet(isPresented: $showRecorder) {
            RecorderSheet { url in files.append(url) }
        }
    }
}

struct RecorderSheet: View {
    @Environment(\.dismiss) private var dismiss
    @State private var recorder = AudioRecorder()
    let onFinish: (URL) -> Void

    private let script = """
    Прочитайте вслух естественным голосом, в спокойном темпе (≈20–30 секунд):

    Հայերեն: Բարև ձեզ։ Այսօր եղանակը շատ գեղեցիկ է, և ես ուզում եմ զբոսնել քաղաքում։ Երևանը հին ու գեղեցիկ քաղաք է։

    Русский: Добрый день! Сегодня прекрасная погода, и я хочу прогуляться по городу. Утром я выпил чашку кофе и прочитал новости.

    English: Hello! Today the weather is beautiful, and I would like to take a walk around the city.
    """

    var body: some View {
        VStack(spacing: 16) {
            Text("Запись образца").font(.title2.bold())
            ScrollView {
                Text(script).font(.callout).frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
            }
            .frame(height: 170)
            .padding(10)
            .background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 8))

            ProgressView(value: Double(recorder.level)).tint(recorder.level > 0.92 ? .red : .green)
            Text(String(format: "%.1f с", recorder.elapsed)).font(.title.monospacedDigit())
            if recorder.permissionDenied {
                Text("Нет доступа к микрофону: разрешите его в Системных настройках → Конфиденциальность → Микрофон.")
                    .foregroundStyle(.red).font(.caption)
            }
            HStack {
                Button("Отмена") {
                    _ = recorder.stop()
                    dismiss()
                }
                Spacer()
                if recorder.isRecording {
                    Button("Стоп и сохранить") {
                        if let url = recorder.stop() { onFinish(url) }
                        dismiss()
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.red)
                } else {
                    Button("Начать запись") { Task { await recorder.start() } }
                        .buttonStyle(.borderedProminent)
                }
            }
        }
        .padding(24)
        .frame(width: 520)
    }
}

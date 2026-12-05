import AppKit
import Foundation
import Observation
import UniformTypeIdentifiers

enum AppSection: String, CaseIterable, Identifiable {
    case speak, voices, history
    var id: String { rawValue }
    var title: String {
        switch self {
        case .speak: return "Озвучить"
        case .voices: return "Голоса"
        case .history: return "История"
        }
    }
    var icon: String {
        switch self {
        case .speak: return "waveform"
        case .voices: return "person.wave.2"
        case .history: return "clock.arrow.circlepath"
        }
    }
}

@MainActor
@Observable
final class AppModel {
    let engine = EngineController()
    let player = AudioPlayer()

    var section: AppSection? = .speak
    var health: Health?
    var voices: [Voice] = []
    var history: [HistoryItem] = []
    var settings: EngineSettings?
    var modelsReport: ModelsReport?
    var showNewVoice = false
    var lastSavedURL: URL?

    /// When set, every generated clip is also copied into this folder.
    var autoSaveFolder: String {
        get { UserDefaults.standard.string(forKey: "autoSaveFolder") ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: "autoSaveFolder") }
    }

    // Synthesis form
    var request = SynthRequest(text: "", format: UserDefaults.standard.string(forKey: "defaultFormat") ?? "wav")
    var currentJob: Job?
    var lastResult: HistoryItem?
    var errorMessage: String?
    var noticeMessage: String?

    private var pollTask: Task<Void, Never>?

    var client: APIClient? { engine.client }
    var isBusy: Bool { currentJob.map { !$0.isFinished } ?? false }

    // MARK: - Lifecycle

    func boot() async {
        await engine.start()
        await refreshAll()
    }

    /// True while installed models are still being loaded into memory
    var isWarmingUp: Bool {
        guard case .running = engine.state, let engines = health?.engines else { return false }
        // In the macOS hybrid mode only Chatterbox's voice converter is preloaded
        let hybrid = settings?.preferredEngineRuEn == "macos"
        let installed = engines.filter {
            !["mock", "macos"].contains($0.id) && $0.available && !(hybrid && $0.id == "chatterbox")
        }
        return (settings?.preloadOnStart ?? true) && !installed.isEmpty && installed.contains { !$0.loaded }
    }

    private var watchingWarmup = false

    /// Refresh status while the engine loads models in the background (up to 5 min).
    func watchWarmup() async {
        guard !watchingWarmup else { return }
        watchingWarmup = true
        defer { watchingWarmup = false }
        var polls = 0
        while isWarmingUp && polls < 100 {
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            await refreshHealth()
            polls += 1
        }
    }

    func refreshAll() async {
        guard let client else { return }
        do {
            async let h = client.health()
            async let v = client.voices()
            async let hi = client.history()
            async let s = client.settings()
            health = try await h
            voices = try await v
            history = try await hi
            settings = try await s
            modelsReport = try? await client.models()
            if isWarmingUp { Task { await watchWarmup() } }
        } catch {
            report(error)
        }
    }

    func refreshHealth() async {
        guard let client else { return }
        health = try? await client.health()
    }

    func report(_ error: Error) {
        errorMessage = error.localizedDescription
    }

    // MARK: - Synthesis

    func engineInfo(_ id: String) -> EngineInfo? {
        health?.engines.first { $0.id == id }
    }

    func generate() {
        guard let client, !request.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        let req = request
        pollTask?.cancel()
        pollTask = Task {
            do {
                var job = try await client.synthesize(req)
                currentJob = job
                while !job.isFinished {
                    try await Task.sleep(nanoseconds: 250_000_000)
                    job = try await client.job(job.id)
                    currentJob = job
                }
                if job.status == "done", let rid = job.resultId {
                    history = try await client.history()
                    if let item = history.first(where: { $0.id == rid }) {
                        lastResult = item
                        lastSavedURL = nil
                        if !autoSaveFolder.isEmpty {
                            await saveCopy(item, to: URL(fileURLWithPath: autoSaveFolder, isDirectory: true))
                        }
                        await play(item)
                    }
                    await refreshHealth()
                } else if job.status == "error" {
                    errorMessage = job.error ?? "Synthesis failed"
                }
            } catch is CancellationError {
            } catch {
                report(error)
            }
        }
    }

    func cancel() {
        guard let client, let job = currentJob, !job.isFinished else { return }
        Task { currentJob = try? await client.cancel(job.id) }
    }

    // MARK: - Audio files

    func localFile(for item: HistoryItem) async throws -> URL {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("RealSpeak", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let url = dir.appendingPathComponent(item.file)
        if !FileManager.default.fileExists(atPath: url.path), let client {
            let data = try await client.data("history/\(item.id)/audio")
            try data.write(to: url)
        }
        return url
    }

    func play(_ item: HistoryItem) async {
        do {
            let url = try await localFile(for: item)
            player.play(url: url, title: "\(item.voiceName) · \(item.text.prefix(60))")
        } catch {
            report(error)
        }
    }

    func playSample(voice: Voice, index: Int) async {
        guard let client else { return }
        do {
            let data = try await client.data("voices/\(voice.id)/samples/\(index)/audio")
            let url = FileManager.default.temporaryDirectory
                .appendingPathComponent("realspeak-sample-\(voice.id)-\(index).wav")
            try data.write(to: url)
            player.play(url: url, title: "\(voice.name) · образец \(index + 1)")
        } catch {
            report(error)
        }
    }

    func export(_ item: HistoryItem) async {
        do {
            let src = try await localFile(for: item)
            let panel = NSSavePanel()
            panel.nameFieldStringValue = suggestedName(for: item)
            if !autoSaveFolder.isEmpty { panel.directoryURL = URL(fileURLWithPath: autoSaveFolder) }
            if let type = UTType(filenameExtension: item.fileExtension) {
                panel.allowedContentTypes = [type]
            }
            guard panel.runModal() == .OK, let dst = panel.url else { return }
            try? FileManager.default.removeItem(at: dst)
            try FileManager.default.copyItem(at: src, to: dst)
            if lastResult?.id == item.id { lastSavedURL = dst }
        } catch {
            report(error)
        }
    }

    /// File name built from the start of the text, e.g. "Բարև ձեզ.wav"
    func suggestedName(for item: HistoryItem) -> String {
        let base = item.text.prefix(40)
            .components(separatedBy: CharacterSet.alphanumerics.union(.whitespaces).inverted).joined()
            .trimmingCharacters(in: .whitespaces)
        return "\(base.isEmpty ? "RealSpeak" : base).\(item.fileExtension)"
    }

    /// Copy a clip into a folder without asking (auto-save), never overwriting.
    func saveCopy(_ item: HistoryItem, to folder: URL) async {
        do {
            let src = try await localFile(for: item)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let name = suggestedName(for: item)
            let stem = (name as NSString).deletingPathExtension
            var dst = folder.appendingPathComponent(name)
            var n = 2
            while FileManager.default.fileExists(atPath: dst.path) {
                dst = folder.appendingPathComponent("\(stem) \(n).\(item.fileExtension)")
                n += 1
            }
            try FileManager.default.copyItem(at: src, to: dst)
            lastSavedURL = dst
        } catch {
            report(error)
        }
    }

    func revealInFinder(_ item: HistoryItem) async {
        if let saved = lastSavedURL, lastResult?.id == item.id {
            NSWorkspace.shared.activateFileViewerSelecting([saved])
        } else if let url = try? await localFile(for: item) {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        }
    }

    func deleteHistory(_ item: HistoryItem) async {
        guard let client else { return }
        do {
            try await client.deleteHistory(item.id)
            history.removeAll { $0.id == item.id }
            if lastResult?.id == item.id { lastResult = nil }
        } catch {
            report(error)
        }
    }

    /// Put the text and voice of a past clip back into the editor.
    func reuse(_ item: HistoryItem) {
        request.text = item.text
        request.voiceId = item.voiceId
        section = .speak
    }

    // MARK: - Voices

    func createVoice(name: String, language: String, description: String, transcript: String, files: [URL]) async -> Bool {
        guard let client else { return false }
        do {
            let v = try await client.createVoice(name: name, language: language, description: description,
                                                 transcript: transcript, files: files)
            voices.append(v)
            request.voiceId = v.id  // ready to speak with the new voice
            return true
        } catch {
            report(error)
            return false
        }
    }

    func replace(_ voice: Voice) {
        if let i = voices.firstIndex(where: { $0.id == voice.id }) { voices[i] = voice }
    }

    func addSamples(_ voice: Voice, files: [URL]) async {
        guard let client else { return }
        do { replace(try await client.addSamples(voiceId: voice.id, files: files)) } catch { report(error) }
    }

    func updateVoice(_ voice: Voice, _ patch: APIClient.VoicePatch) async {
        guard let client else { return }
        do { replace(try await client.updateVoice(voice.id, patch)) } catch { report(error) }
    }

    func deleteSample(_ voice: Voice, index: Int) async {
        guard let client else { return }
        do { replace(try await client.deleteSample(voiceId: voice.id, index: index)) } catch { report(error) }
    }

    func transcribe(_ voice: Voice, index: Int) async {
        guard let client else { return }
        do { replace(try await client.transcribeSample(voiceId: voice.id, index: index)) } catch { report(error) }
    }

    func deleteVoice(_ voice: Voice) async {
        guard let client else { return }
        do {
            try await client.deleteVoice(voice.id)
            voices.removeAll { $0.id == voice.id }
            if request.voiceId == voice.id { request.voiceId = nil }
        } catch {
            report(error)
        }
    }

    // MARK: - Settings

    func saveSettings(_ s: EngineSettings) async {
        guard let client else { return }
        do {
            settings = try await client.saveSettings(s)
            await refreshHealth()
        } catch {
            report(error)
        }
    }

    func refreshModels() async {
        guard let client else { return }
        modelsReport = try? await client.models()
    }

    func install(_ components: Set<EngineController.Component>) async {
        await engine.runSetup(components: components)
        await refreshAll()
        if !engine.setupWarnings.isEmpty {
            noticeMessage = "Установка завершена, но не всё получилось:\n\n" + engine.setupWarnings.joined(separator: "\n")
                + "\n\nПодробности — в журнале установки (Настройки → Модели)."
        }
    }

    func remove(_ component: EngineController.Component) async {
        guard let client else { return }
        do {
            try await client.deleteModels(component.rawValue)
            if component == .chatterbox, var s = settings {
                s.chatterboxPython = ""
                settings = try await client.saveSettings(s)
                engine.removeChatterboxEnvironment()
            }
            await refreshHealth()
            await refreshModels()
        } catch {
            report(error)
        }
    }

    func preload(_ engineId: String) async {
        guard let client else { return }
        do {
            try await client.loadEngine(engineId)
            // Poll until loaded (first run downloads the weights)
            for _ in 0..<1200 {
                try await Task.sleep(nanoseconds: 1_000_000_000)
                await refreshHealth()
                if engineInfo(engineId)?.loaded == true { break }
            }
        } catch {
            report(error)
        }
    }
}

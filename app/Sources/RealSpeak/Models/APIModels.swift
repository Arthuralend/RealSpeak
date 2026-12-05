import Foundation

// All JSON from the engine uses snake_case; decoders convert to camelCase.

struct EngineInfo: Codable, Identifiable, Hashable {
    let id: String
    let name: String
    let languages: [String]
    let backend: String
    let supportsCloning: Bool
    let supportsExpressiveness: Bool
    let available: Bool
    let loaded: Bool
    let reason: String
}

struct Health: Codable {
    let status: String
    let version: String
    let dataDir: String
    let languages: [String: String]
    let engines: [EngineInfo]
    let transcription: Bool
}

struct SampleReport: Codable, Hashable {
    var duration: Double?
    var speechRatio: Double?
    var clipping: Double?
    var snrDb: Double?
    var usedSeconds: Double?
    var warnings: [String]?
}

struct VoiceSample: Codable, Hashable {
    var file: String
    var original: String
    var transcript: String
    var report: SampleReport
}

struct Voice: Codable, Identifiable, Hashable {
    let id: String
    var name: String
    var language: String
    var description: String
    var createdAt: Double
    var samples: [VoiceSample]
    var primary: Int
    var consent: Bool
}

struct SynthRequest: Codable {
    var text: String
    var voiceId: String?
    var language: String = "auto"
    var engine: String = "auto"
    var speed: Double = 1.0
    var quality: String = "balanced"
    var stability: Double = 0.6
    var expressiveness: Double = 0.5
    var style: String = ""
    var seed: Int?
    var format: String = "wav"
    var sentencePauseMs: Int = 250
    var paragraphPauseMs: Int = 650
}

struct Job: Codable, Identifiable {
    let id: String
    let status: String
    let progress: Double
    let message: String
    let resultId: String?
    let error: String?
    let warnings: [String]
    let createdAt: Double

    var isFinished: Bool { ["done", "error", "cancelled"].contains(status) }
}

struct HistoryItem: Codable, Identifiable, Hashable {
    let id: String
    let text: String
    let voiceId: String?
    let voiceName: String
    let language: String
    let engine: String
    let file: String
    let duration: Double
    let createdAt: Double
    var elapsed: Double?

    var date: Date { Date(timeIntervalSince1970: createdAt) }
    var fileExtension: String { (file as NSString).pathExtension }
}

struct EngineSettings: Codable, Equatable {
    var preferredEngineRuEn: String
    var omnivoiceModel: String
    var whisperModel: String
    var chatterboxPython: String
    var chatterboxDevice: String
    var armenianSimilarityBoost: Bool
    var targetLufs: Double
    var maxHistory: Int
    var preloadOnStart: Bool?
    var russianAutoStress: Bool?
    var macosVoiceRu: String?
    var macosVoiceEn: String?
}

/// A built-in macOS voice (used by the hybrid "macOS voice → your timbre" engine).
struct SystemVoice: Codable, Hashable, Identifiable {
    let name: String
    let locale: String
    let lang: String
    let quality: String
    let novelty: Bool
    var id: String { name }
    var title: String {
        let q = quality == "premium" ? " · премиум" : quality == "enhanced" ? " · улучшенный" : ""
        return "\(name) (\(locale))\(q)"
    }
}

struct SystemVoices: Codable {
    let voices: [SystemVoice]
    let current: [String: String]
}

struct PreviewChunk: Codable, Hashable {
    let text: String
    let lang: String
    let pauseAfterMs: Int
    let paragraphEnd: Bool
    var stressed: String?
}

struct PreviewResponse: Codable {
    let chunks: [PreviewChunk]
}

enum Language: String, CaseIterable, Identifiable {
    case auto, hy, ru, en
    var id: String { rawValue }
    var title: String {
        switch self {
        case .auto: return "Авто"
        case .hy: return "Հայերեն"
        case .ru: return "Русский"
        case .en: return "English"
        }
    }
    var short: String {
        switch self {
        case .auto: return "Auto"
        case .hy: return "HY"
        case .ru: return "RU"
        case .en: return "EN"
        }
    }
}

struct ModelsReport: Codable {
    struct Repo: Codable, Hashable {
        let repo: String
        let path: String
        let downloaded: Bool
        let bytes: Int
    }
    struct EngineModels: Codable {
        let repos: [Repo]
        let bytes: Int
        let downloaded: Bool
    }
    let cacheDir: String
    let engines: [String: EngineModels]
}

import Foundation

struct APIError: LocalizedError {
    let status: Int
    let message: String
    var errorDescription: String? { message }
}

/// Thin async client for the local engine HTTP API.
struct APIClient: Sendable {
    let baseURL: URL
    let token: String

    private static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    private static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        return e
    }()

    private static let session: URLSession = {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 600
        cfg.timeoutIntervalForResource = 3600
        return URLSession(configuration: cfg)
    }()

    // MARK: - Core

    private func makeRequest(_ method: String, _ path: String) -> URLRequest {
        var req = URLRequest(url: baseURL.appendingPathComponent(path))
        req.httpMethod = method
        req.setValue(token, forHTTPHeaderField: "X-RealSpeak-Token")
        return req
    }

    private func send(_ req: URLRequest) async throws -> Data {
        let (data, response) = try await Self.session.data(for: req)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else {
            var message = String(data: data, encoding: .utf8) ?? "HTTP \(status)"
            if let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                if let detail = obj["detail"] as? String {
                    message = detail
                } else if let detail = obj["detail"] {
                    message = "\(detail)"
                }
            }
            throw APIError(status: status, message: message)
        }
        return data
    }

    func get<T: Decodable>(_ path: String, as type: T.Type = T.self) async throws -> T {
        try Self.decoder.decode(T.self, from: try await send(makeRequest("GET", path)))
    }

    func send<T: Decodable, B: Encodable>(_ method: String, _ path: String, body: B, as type: T.Type = T.self) async throws -> T {
        var req = makeRequest(method, path)
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try Self.encoder.encode(body)
        return try Self.decoder.decode(T.self, from: try await send(req))
    }

    func post<T: Decodable>(_ path: String, as type: T.Type = T.self) async throws -> T {
        try Self.decoder.decode(T.self, from: try await send(makeRequest("POST", path)))
    }

    func delete(_ path: String) async throws {
        _ = try await send(makeRequest("DELETE", path))
    }

    func data(_ path: String) async throws -> Data {
        try await send(makeRequest("GET", path))
    }

    /// multipart/form-data upload
    func upload<T: Decodable>(_ path: String, fields: [String: String], files: [URL], as type: T.Type = T.self) async throws -> T {
        let boundary = "RealSpeak-\(UUID().uuidString)"
        var req = makeRequest("POST", path)
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        func append(_ s: String) { body.append(s.data(using: .utf8)!) }
        for (k, v) in fields {
            append("--\(boundary)\r\n")
            append("Content-Disposition: form-data; name=\"\(k)\"\r\n\r\n")
            append("\(v)\r\n")
        }
        for url in files {
            let fileData = try Data(contentsOf: url)
            append("--\(boundary)\r\n")
            append("Content-Disposition: form-data; name=\"files\"; filename=\"\(url.lastPathComponent)\"\r\n")
            append("Content-Type: application/octet-stream\r\n\r\n")
            body.append(fileData)
            append("\r\n")
        }
        append("--\(boundary)--\r\n")
        req.httpBody = body
        return try Self.decoder.decode(T.self, from: try await send(req))
    }

    // MARK: - Endpoints

    func health() async throws -> Health { try await get("health") }
    func voices() async throws -> [Voice] { try await get("voices") }
    func history() async throws -> [HistoryItem] { try await get("history") }
    func settings() async throws -> EngineSettings { try await get("settings") }

    func saveSettings(_ s: EngineSettings) async throws -> EngineSettings {
        try await send("PUT", "settings", body: s)
    }

    func synthesize(_ r: SynthRequest) async throws -> Job { try await send("POST", "synthesize", body: r) }
    func job(_ id: String) async throws -> Job { try await get("jobs/\(id)") }
    func cancel(_ id: String) async throws -> Job { try await post("jobs/\(id)/cancel") }

    func preview(text: String, language: String) async throws -> [PreviewChunk] {
        struct Body: Encodable { let text: String; let language: String }
        let r: PreviewResponse = try await send("POST", "preview", body: Body(text: text, language: language))
        return r.chunks
    }

    func createVoice(name: String, language: String, description: String, transcript: String, files: [URL]) async throws -> Voice {
        try await upload("voices", fields: [
            "name": name, "language": language, "description": description,
            "consent": "true", "transcript": transcript,
        ], files: files)
    }

    func addSamples(voiceId: String, files: [URL]) async throws -> Voice {
        try await upload("voices/\(voiceId)/samples", fields: [:], files: files)
    }

    struct VoicePatch: Encodable {
        var name: String?
        var language: String?
        var description: String?
        var primary: Int?
        var transcripts: [String: String]?
    }

    func updateVoice(_ id: String, _ patch: VoicePatch) async throws -> Voice {
        try await send("PATCH", "voices/\(id)", body: patch)
    }

    func deleteVoice(_ id: String) async throws { try await delete("voices/\(id)") }

    func deleteSample(voiceId: String, index: Int) async throws -> Voice {
        let req = makeRequest("DELETE", "voices/\(voiceId)/samples/\(index)")
        return try Self.decoder.decode(Voice.self, from: try await send(req))
    }

    func transcribeSample(voiceId: String, index: Int) async throws -> Voice {
        try await post("voices/\(voiceId)/samples/\(index)/transcribe")
    }

    func loadEngine(_ id: String) async throws {
        struct Status: Decodable { let status: String }
        let _: Status = try await post("engines/\(id)/load")
    }

    func deleteHistory(_ id: String) async throws { try await delete("history/\(id)") }

    func models() async throws -> ModelsReport { try await get("models") }
    func systemVoices(refresh: Bool = false) async throws -> SystemVoices {
        try await get(refresh ? "macos/voices/refresh" : "macos/voices")
    }
    func deleteModels(_ engineId: String) async throws { try await delete("models/\(engineId)") }
}

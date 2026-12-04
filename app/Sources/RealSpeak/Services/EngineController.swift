import Foundation
import Observation

/// Starts the Python engine (MLX / PyTorch-MPS models) as a child process and
/// keeps track of whether it is reachable.
@MainActor
@Observable
final class EngineController {
    enum State: Equatable {
        case stopped
        case starting
        case running
        case failed(String)
    }

    var state: State = .stopped
    var log: String = ""
    private(set) var client: APIClient?

    private var process: Process?
    private let token = UUID().uuidString

    static var appSupport: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("RealSpeak", isDirectory: true)
    }

    /// Python interpreter of the engine venv created by scripts/setup_engine.sh
    var pythonPath: String {
        get {
            UserDefaults.standard.string(forKey: "pythonPath")
                ?? Self.appSupport.appendingPathComponent("venv/bin/python").path
        }
        set { UserDefaults.standard.set(newValue, forKey: "pythonPath") }
    }

    /// When set (e.g. http://127.0.0.1:47821) the app connects to an engine
    /// you started yourself instead of launching one.
    var externalURL: String {
        get { UserDefaults.standard.string(forKey: "externalEngineURL") ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: "externalEngineURL") }
    }

    func start() async {
        if case .running = state { return }
        if case .starting = state { return }
        state = .starting

        if !externalURL.isEmpty, let url = URL(string: externalURL) {
            let externalToken = ProcessInfo.processInfo.environment["REALSPEAK_TOKEN"] ?? ""
            await connect(APIClient(baseURL: url, token: externalToken), timeout: 5)
            return
        }

        guard FileManager.default.isExecutableFile(atPath: pythonPath) else {
            state = .failed("Python engine not found at \(pythonPath).\nRun scripts/setup_engine.sh from the RealSpeak folder, or choose the interpreter in Settings.")
            return
        }

        let port = Self.freePort() ?? 47821
        let p = Process()
        p.executableURL = URL(fileURLWithPath: pythonPath)
        p.arguments = ["-m", "realspeak_engine", "--port", String(port)]
        var env = ProcessInfo.processInfo.environment
        env["REALSPEAK_TOKEN"] = token
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
        // Let Metal-backed frameworks use the GPU memory they need
        env["TOKENIZERS_PARALLELISM"] = "false"
        p.environment = env

        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            Task { @MainActor in self?.appendLog(text) }
        }
        p.terminationHandler = { [weak self] proc in
            Task { @MainActor in
                // Ignore processes we already replaced or stopped on purpose
                guard let self, self.process === proc else { return }
                self.process = nil
                self.client = nil
                if proc.terminationReason != .exit || proc.terminationStatus != 0 {
                    self.state = .failed("Engine stopped (code \(proc.terminationStatus)). See the log in Settings → Engine.")
                } else {
                    self.state = .stopped
                }
            }
        }

        do {
            try p.run()
        } catch {
            state = .failed("Could not launch engine: \(error.localizedDescription)")
            return
        }
        process = p
        let url = URL(string: "http://127.0.0.1:\(port)")!
        await connect(APIClient(baseURL: url, token: token), timeout: 90)
    }

    private func connect(_ candidate: APIClient, timeout: TimeInterval) async {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if let _ = try? await candidate.health() {
                client = candidate
                state = .running
                return
            }
            if case .failed = state { return }  // process died meanwhile
            try? await Task.sleep(nanoseconds: 300_000_000)
        }
        state = .failed("Engine did not respond in \(Int(timeout)) s. See the log in Settings → Engine.")
    }

    func stop() {
        process?.terminate()
        process = nil
        client = nil
        state = .stopped
    }

    func restart() async {
        stop()
        try? await Task.sleep(nanoseconds: 500_000_000)
        await start()
    }

    private func appendLog(_ text: String) {
        log += text
        if log.count > 200_000 { log = String(log.suffix(150_000)) }
    }

    /// Ask the OS for a free TCP port on localhost.
    static func freePort() -> Int? {
        let sock = socket(AF_INET, SOCK_STREAM, 0)
        guard sock >= 0 else { return nil }
        defer { close(sock) }
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        var bound = addr
        let ok = withUnsafePointer(to: &bound) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(sock, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        guard ok == 0 else { return nil }
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let got = withUnsafeMutablePointer(to: &bound) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                getsockname(sock, $0, &len)
            }
        }
        guard got == 0 else { return nil }
        return Int(UInt16(bigEndian: bound.sin_port))
    }
}

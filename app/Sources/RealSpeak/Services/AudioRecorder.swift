import AVFoundation
import Foundation
import Observation

/// Records a voice sample from the microphone into a 48 kHz mono WAV file.
@MainActor
@Observable
final class AudioRecorder: NSObject {
    var isRecording = false
    var elapsed: TimeInterval = 0
    var level: Float = 0  // 0...1 for the meter
    var permissionDenied = false

    private var recorder: AVAudioRecorder?
    private var timer: Timer?

    func start() async {
        let granted = await withCheckedContinuation { cont in
            AVCaptureDevice.requestAccess(for: .audio) { cont.resume(returning: $0) }
        }
        guard granted else {
            permissionDenied = true
            return
        }
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("realspeak-recording-\(Int(Date().timeIntervalSince1970)).wav")
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatLinearPCM,
            AVSampleRateKey: 48_000,
            AVNumberOfChannelsKey: 1,
            AVLinearPCMBitDepthKey: 24,
            AVLinearPCMIsFloatKey: false,
            AVLinearPCMIsBigEndianKey: false,
        ]
        do {
            let r = try AVAudioRecorder(url: url, settings: settings)
            r.isMeteringEnabled = true
            r.record()
            recorder = r
            isRecording = true
            elapsed = 0
            timer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in
                Task { @MainActor in
                    guard let self, let r = self.recorder else { return }
                    r.updateMeters()
                    self.elapsed = r.currentTime
                    let db = r.averagePower(forChannel: 0)  // -160...0
                    self.level = max(0, min(1, (db + 50) / 50))
                }
            }
        } catch {
            NSLog("RealSpeak: recording failed: \(error)")
        }
    }

    /// Stops and returns the recorded file.
    func stop() -> URL? {
        timer?.invalidate()
        timer = nil
        guard let r = recorder else { return nil }
        r.stop()
        recorder = nil
        isRecording = false
        level = 0
        return r.url
    }
}

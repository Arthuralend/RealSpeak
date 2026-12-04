import AVFoundation
import Foundation
import Observation

/// Plays one clip at a time and publishes its position for the player bar.
@MainActor
@Observable
final class AudioPlayer: NSObject, AVAudioPlayerDelegate {
    var currentURL: URL?
    var title: String = ""
    var isPlaying = false
    var duration: TimeInterval = 0
    var position: TimeInterval = 0

    private var player: AVAudioPlayer?
    private var timer: Timer?

    func play(url: URL, title: String) {
        do {
            if currentURL == url, let player {
                player.play()
            } else {
                let p = try AVAudioPlayer(contentsOf: url)
                p.delegate = self
                p.prepareToPlay()
                player = p
                currentURL = url
                duration = p.duration
                self.title = title
                p.play()
            }
            isPlaying = true
            startTimer()
        } catch {
            NSLog("RealSpeak: cannot play \(url): \(error)")
        }
    }

    func toggle() {
        guard let player else { return }
        if player.isPlaying {
            player.pause()
            isPlaying = false
        } else {
            player.play()
            isPlaying = true
            startTimer()
        }
    }

    func seek(to t: TimeInterval) {
        player?.currentTime = max(0, min(t, duration))
        position = player?.currentTime ?? 0
    }

    func stop() {
        player?.stop()
        player?.currentTime = 0
        isPlaying = false
        position = 0
    }

    private func startTimer() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self, let p = self.player else { return }
                self.position = p.currentTime
                if !p.isPlaying { self.timer?.invalidate() }
            }
        }
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor in
            self.isPlaying = false
            self.position = 0
        }
    }
}

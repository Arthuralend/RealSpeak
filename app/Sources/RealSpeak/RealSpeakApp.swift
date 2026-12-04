import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    var onTerminate: (() -> Void)?

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Needed when launched from `swift run` (no bundle): show in Dock + menu bar
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationWillTerminate(_ notification: Notification) {
        onTerminate?()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@main
struct RealSpeakApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup("RealSpeak") {
            ContentView()
                .environment(model)
                .frame(minWidth: 980, minHeight: 640)
                .task {
                    let engine = model.engine
                    delegate.onTerminate = { MainActor.assumeIsolated { engine.stop() } }
                    await model.boot()
                }
        }
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(after: .newItem) {
                Button("Озвучить") { model.generate() }
                    .keyboardShortcut(.return, modifiers: .command)
                    .disabled(model.isBusy || model.client == nil)
                Button("Воспроизвести / пауза") { model.player.toggle() }
                    .keyboardShortcut(.space, modifiers: [.command, .shift])
            }
        }

        Settings {
            SettingsView()
                .environment(model)
                .frame(width: 620, height: 560)
        }
    }
}

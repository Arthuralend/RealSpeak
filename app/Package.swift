// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "RealSpeak",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "RealSpeak", targets: ["RealSpeak"]),
    ],
    targets: [
        .executableTarget(
            name: "RealSpeak",
            path: "Sources/RealSpeak"
        ),
    ],
    swiftLanguageVersions: [.v5]
)

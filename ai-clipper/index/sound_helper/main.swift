// ca-sound: Apple's built-in sound classifier (SoundAnalysis, 303 classes) over an audio file.
// On-device, no download. One JSON line per window: {"t": start_s, "d": dur_s, "c": {class: confidence}}
// with every class at or above --min. Progress goes to stderr as "progress <seconds>".
// Usage: ca-sound <audio> [--window 1.0] [--overlap 0.5] [--min 0.15]
import AVFoundation
import Foundation
import SoundAnalysis

var args = Array(CommandLine.arguments.dropFirst())
guard let path = args.first else {
    FileHandle.standardError.write("usage: ca-sound <audio> [--window s] [--overlap f] [--min c]\n".data(using: .utf8)!)
    exit(2)
}
func opt(_ name: String, _ def: Double) -> Double {
    if let i = args.firstIndex(of: name), i + 1 < args.count, let v = Double(args[i + 1]) { return v }
    return def
}
let window = opt("--window", 1.0)
let overlap = opt("--overlap", 0.5)
let minConf = opt("--min", 0.15)

final class Observer: NSObject, SNResultsObserving {
    let out = FileHandle.standardOutput
    var failed: Error?
    var lastProgress = -60.0
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let r = result as? SNClassificationResult else { return }
        let t = r.timeRange.start.seconds
        var c: [String: Double] = [:]
        for k in r.classifications where k.confidence >= minConf {
            c[k.identifier] = (k.confidence * 1000).rounded() / 1000
        }
        let row: [String: Any] = ["t": (t * 1000).rounded() / 1000, "d": r.timeRange.duration.seconds, "c": c]
        if let data = try? JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]) {
            out.write(data)
            out.write("\n".data(using: .utf8)!)
        }
        if t - lastProgress >= 60 {
            lastProgress = t
            FileHandle.standardError.write("progress \(Int(t))\n".data(using: .utf8)!)
        }
    }
    func request(_ request: SNRequest, didFailWithError error: Error) { failed = error }
    func requestDidComplete(_ request: SNRequest) {}
}

do {
    let analyzer = try SNAudioFileAnalyzer(url: URL(fileURLWithPath: path))
    let req = try SNClassifySoundRequest(classifierIdentifier: .version1)
    req.windowDuration = CMTime(seconds: window, preferredTimescale: 48000)
    req.overlapFactor = overlap
    let obs = Observer()
    try analyzer.add(req, withObserver: obs)
    analyzer.analyze()
    if let e = obs.failed {
        FileHandle.standardError.write("ca-sound failed: \(e.localizedDescription)\n".data(using: .utf8)!)
        exit(1)
    }
} catch {
    FileHandle.standardError.write("ca-sound failed: \(error.localizedDescription)\n".data(using: .utf8)!)
    exit(1)
}

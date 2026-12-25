// ca-vision: run Apple Vision over a proxy video and emit one JSON line per sampled frame.
//
//   ca-vision <video> --fps-in 2 [--faces 1] [--ocr 4] [--print 1] [--classify 4] [--skip-until N] [--jobs 4]
//
// --faces/--ocr/--print/--classify N: run that request on every Nth decoded frame (0 = never).
// Output (stdout, JSONL, not ordered): {"i":frame,"t":seconds,"faces":[[x,y,w,h,conf]...],
//   "text":[[string,conf,x,y,w,h]...],"labels":[[id,conf]...],"fp":"<base64 float32>"}
// Boxes are normalized with a TOP-LEFT origin (Vision's bottom-left origin is flipped here).
// Frames with index < --skip-until are decoded but not analyzed (resume support).
//
//   ca-vision --images [--accurate 1] < paths.txt
//
// Image mode (the media library): one image path per stdin line; each gets faces, OCR and labels
// (no feature print), emitted as {"i":line,"path":...,...}. An unreadable image emits {"i","path","error"}.

import AVFoundation
import CoreImage
import Foundation
import Vision

struct Options {
    var video = ""
    var facesEvery = 1
    var ocrEvery = 4
    var printEvery = 1
    var classifyEvery = 4
    var skipUntil = 0
    var jobs = 4
    var accurate = 0  // 1: accurate OCR (slower; small caption text on short videos)
}

func parseArgs() -> Options {
    var o = Options()
    var args = Array(CommandLine.arguments.dropFirst())
    guard !args.isEmpty else {
        FileHandle.standardError.write("usage: ca-vision <video> [--faces N] [--ocr N] [--print N] [--classify N] [--skip-until N] [--jobs N]\n".data(using: .utf8)!)
        exit(2)
    }
    o.video = args.removeFirst()
    while !args.isEmpty {
        let flag = args.removeFirst()
        guard let v = args.first.flatMap(Int.init) else { fatalError("bad value for \(flag)") }
        args.removeFirst()
        switch flag {
        case "--faces": o.facesEvery = v
        case "--ocr": o.ocrEvery = v
        case "--print": o.printEvery = v
        case "--classify": o.classifyEvery = v
        case "--skip-until": o.skipUntil = v
        case "--jobs": o.jobs = max(1, v)
        case "--accurate": o.accurate = v
        case "--fps-in": break  // accepted for symmetry; timestamps come from the file
        default: fatalError("unknown flag \(flag)")
        }
    }
    return o
}

func every(_ n: Int, _ i: Int) -> Bool { n > 0 && i % n == 0 }

func box(_ r: CGRect) -> [Double] {
    // Vision: normalized, origin bottom-left. Emit top-left origin.
    [Double(r.minX), Double(1 - r.maxY), Double(r.width), Double(r.height)].map { ($0 * 10000).rounded() / 10000 }
}

let out = FileHandle.standardOutput
let outLock = NSLock()

func emit(_ obj: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj, options: []) else { return }
    outLock.lock()
    out.write(data)
    out.write("\n".data(using: .utf8)!)
    outLock.unlock()
}

func analyze(_ buffer: CVPixelBuffer, index i: Int, time t: Double, opts o: Options) {
    analyze(VNImageRequestHandler(cvPixelBuffer: buffer, options: [:]), index: i, time: t, opts: o, extra: [:])
}

func analyze(_ handler: VNImageRequestHandler, index i: Int, time t: Double, opts o: Options, extra: [String: Any]) {
    var reqs: [VNRequest] = []
    let faces = VNDetectFaceRectanglesRequest()
    let text = VNRecognizeTextRequest()
    text.recognitionLevel = o.accurate == 1 ? .accurate : .fast
    text.usesLanguageCorrection = false
    let fp = VNGenerateImageFeaturePrintRequest()
    let cls = VNClassifyImageRequest()
    if every(o.facesEvery, i) { reqs.append(faces) }
    if every(o.ocrEvery, i) { reqs.append(text) }
    if every(o.printEvery, i) { reqs.append(fp) }
    if every(o.classifyEvery, i) { reqs.append(cls) }
    if reqs.isEmpty { return }
    do { try handler.perform(reqs) } catch {
        emit(["i": i, "t": t, "error": "\(error)"].merging(extra) { a, _ in a })
        return
    }
    var obj: [String: Any] = ["i": i, "t": (t * 1000).rounded() / 1000].merging(extra) { a, _ in a }
    if every(o.facesEvery, i) {
        obj["faces"] = (faces.results ?? []).map { box($0.boundingBox) + [Double($0.confidence)] }
    }
    if every(o.ocrEvery, i) {
        obj["text"] = (text.results ?? []).compactMap { r -> [Any]? in
            guard let c = r.topCandidates(1).first else { return nil }
            return [c.string, Double(c.confidence)] + box(r.boundingBox)
        }
    }
    if every(o.printEvery, i), let p = fp.results?.first {
        // Store as float32 regardless of the observation's element type.
        var floats = [Float32](repeating: 0, count: p.elementCount)
        p.data.withUnsafeBytes { raw in
            if p.elementType == .float {
                for k in 0..<p.elementCount { floats[k] = raw.load(fromByteOffset: k * 4, as: Float32.self) }
            } else {
                for k in 0..<p.elementCount { floats[k] = Float32(raw.load(fromByteOffset: k * 8, as: Double.self)) }
            }
        }
        obj["fp"] = floats.withUnsafeBufferPointer { Data(buffer: $0) }.base64EncodedString()
    }
    if every(o.classifyEvery, i) {
        let top = (cls.results ?? []).filter { $0.confidence > 0.1 }.prefix(5)
        obj["labels"] = top.map { [$0.identifier, (Double($0.confidence) * 1000).rounded() / 1000] }
    }
    emit(obj)
}

func copyBuffer(_ src: CVPixelBuffer) -> CVPixelBuffer? {
    // Deep copy so the decoder's buffer pool is never starved by frames waiting for Vision.
    var dst: CVPixelBuffer?
    let w = CVPixelBufferGetWidth(src), h = CVPixelBufferGetHeight(src)
    guard CVPixelBufferCreate(nil, w, h, CVPixelBufferGetPixelFormatType(src), nil, &dst) == kCVReturnSuccess,
          let out = dst else { return nil }
    CVPixelBufferLockBaseAddress(src, .readOnly)
    CVPixelBufferLockBaseAddress(out, [])
    defer {
        CVPixelBufferUnlockBaseAddress(out, [])
        CVPixelBufferUnlockBaseAddress(src, .readOnly)
    }
    guard let s = CVPixelBufferGetBaseAddress(src), let d = CVPixelBufferGetBaseAddress(out) else { return nil }
    let sb = CVPixelBufferGetBytesPerRow(src), db = CVPixelBufferGetBytesPerRow(out)
    for row in 0..<h { memcpy(d + row * db, s + row * sb, min(sb, db)) }
    return out
}

if CommandLine.arguments.count > 1 && CommandLine.arguments[1] == "--images" {
    // Image mode: faces, OCR (accurate unless --accurate 0) and labels on each listed image.
    var o = Options()
    o.facesEvery = 1; o.ocrEvery = 1; o.printEvery = 0; o.classifyEvery = 1; o.accurate = 1
    let rest = Array(CommandLine.arguments.dropFirst(2))
    if rest.count == 2 && rest[0] == "--accurate" { o.accurate = Int(rest[1]) ?? 1 }
    var n = 0
    while let line = readLine() {
        let path = line.trimmingCharacters(in: .whitespaces)
        if path.isEmpty { continue }
        let i = n
        n += 1
        let url = URL(fileURLWithPath: path)
        guard FileManager.default.isReadableFile(atPath: path) else {
            emit(["i": i, "path": path, "error": "unreadable"])
            continue
        }
        analyze(VNImageRequestHandler(url: url, options: [:]), index: i, time: 0, opts: o, extra: ["path": path])
    }
    exit(0)
}

let opts = parseArgs()
let asset = AVURLAsset(url: URL(fileURLWithPath: opts.video))
let sem = DispatchSemaphore(value: 0)
var track: AVAssetTrack?
asset.loadTracks(withMediaType: .video) { tracks, _ in
    track = tracks?.first
    sem.signal()
}
sem.wait()
guard let vtrack = track else {
    FileHandle.standardError.write("cannot open video\n".data(using: .utf8)!)
    exit(1)
}

let queue = OperationQueue()
queue.maxConcurrentOperationCount = opts.jobs
var index = 0
var lastPts = -1.0
var restarts = 0
var finished = false
while !finished {
    guard let reader = try? AVAssetReader(asset: asset) else {
        FileHandle.standardError.write("cannot create reader\n".data(using: .utf8)!)
        exit(1)
    }
    if lastPts >= 0 {
        // Resume just after the last good frame (half a proxy frame later).
        reader.timeRange = CMTimeRange(start: CMTime(seconds: lastPts + 0.25, preferredTimescale: 600),
                                       duration: .positiveInfinity)
    }
    let output = AVAssetReaderTrackOutput(
        track: vtrack,
        outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
    )
    output.alwaysCopiesSampleData = false
    reader.add(output)
    reader.startReading()
    while let sample = output.copyNextSampleBuffer() {
        let t = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sample))
        if t <= lastPts { continue }
        lastPts = t
        defer { index += 1 }
        if index < opts.skipUntil { continue }
        guard let src = CMSampleBufferGetImageBuffer(sample), let buf = copyBuffer(src) else { continue }
        let i = index
        while queue.operationCount > opts.jobs * 2 { usleep(2000) }
        queue.addOperation { analyze(buf, index: i, time: t, opts: opts) }
    }
    if reader.status == .failed && restarts < 3 {
        restarts += 1
        FileHandle.standardError.write("decode error after t=\(lastPts), restarting reader (\(restarts)/3): \(String(describing: reader.error))\n".data(using: .utf8)!)
        continue
    }
    if reader.status == .failed {
        queue.waitUntilAllOperationsAreFinished()
        FileHandle.standardError.write("read failed: \(String(describing: reader.error))\n".data(using: .utf8)!)
        exit(1)
    }
    finished = true
}
queue.waitUntilAllOperationsAreFinished()
FileHandle.standardError.write("frames \(index) restarts \(restarts)\n".data(using: .utf8)!)

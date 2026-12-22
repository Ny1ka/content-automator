// ca-motion: frame-to-frame camera motion with Apple Vision (homographic image registration), on device.
//
//   ca-motion <video> [--bands y0:y1,x0:y0:x1:y1,...] [--width px]
//
// One JSON line per decoded frame after the first: {"t": seconds, "b": [h | null, ...]}, one entry per band
// (default: the full frame). h is 9 floats, row-major 3x3, mapping that band of the current frame onto the
// same band of the previous one; null when Vision can't register the pair (a hard cut, a blank frame).
// Bands are horizontal strips (y0:y1) or boxes (x0:y0:x1:y1), as fractions of the frame from the top left:
// a facecam-over-gameplay short zooms one strip, and a picture-in-picture facecam one box, which a
// whole-frame fit would average away. Feed it a small proxy (e.g. 360 px wide): registration
// cost grows with pixels, and edits' zooms are whole-frame, so detail doesn't help.
import AVFoundation
import CoreImage
import Foundation
import Vision

let args = Array(CommandLine.arguments.dropFirst())
guard let path = args.first else {
    FileHandle.standardError.write("usage: ca-motion <video> [--bands y0:y1,x0:y0:x1:y1,...]\n".data(using: .utf8)!)
    exit(2)
}
// (x0, y0, x1, y1), fractions, top-left origin
var bands: [(Double, Double, Double, Double)] = [(0, 0, 1, 1)]
if let i = args.firstIndex(of: "--bands"), i + 1 < args.count {
    bands = args[i + 1].split(separator: ",").compactMap { part in
        let v = part.split(separator: ":").compactMap { Double($0) }
        let r = v.count == 2 ? (0, v[0], 1, v[1]) : v.count == 4 ? (v[0], v[1], v[2], v[3]) : nil
        guard let (x0, y0, x1, y1) = r, x0 < x1, y0 < y1 else { return nil }
        return (max(0, x0), max(0, y0), min(1, x1), min(1, y1))
    }
    if bands.isEmpty { bands = [(0, 0, 1, 1)] }
}
// Registration runs on frames scaled to this width (0: as decoded): cost grows with pixels, and a
// zoom or a jump reads the same at a third of the size. Shifts in h are in these scaled pixels.
var width = 0.0
if let i = args.firstIndex(of: "--width"), i + 1 < args.count, let v = Double(args[i + 1]) { width = max(0, v) }
let out = FileHandle.standardOutput
func emit(_ obj: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys]) else { return }
    out.write(data)
    out.write("\n".data(using: .utf8)!)
}

func copyBuffer(_ src: CVPixelBuffer) -> CVPixelBuffer? {
    var dst: CVPixelBuffer?
    let w = CVPixelBufferGetWidth(src), h = CVPixelBufferGetHeight(src)
    guard CVPixelBufferCreate(nil, w, h, CVPixelBufferGetPixelFormatType(src), nil, &dst) == kCVReturnSuccess,
          let o = dst else { return nil }
    CVPixelBufferLockBaseAddress(src, .readOnly)
    CVPixelBufferLockBaseAddress(o, [])
    defer {
        CVPixelBufferUnlockBaseAddress(o, [])
        CVPixelBufferUnlockBaseAddress(src, .readOnly)
    }
    guard let s = CVPixelBufferGetBaseAddress(src), let d = CVPixelBufferGetBaseAddress(o) else { return nil }
    let sb = CVPixelBufferGetBytesPerRow(src), db = CVPixelBufferGetBytesPerRow(o)
    for row in 0..<h { memcpy(d + row * db, s + row * sb, min(sb, db)) }
    return o
}

let asset = AVURLAsset(url: URL(fileURLWithPath: path))
let sem = DispatchSemaphore(value: 0)
var track: AVAssetTrack?
asset.loadTracks(withMediaType: .video) { tracks, _ in
    track = tracks?.first
    sem.signal()
}
sem.wait()
guard let vtrack = track, let reader = try? AVAssetReader(asset: asset) else {
    FileHandle.standardError.write("cannot open video\n".data(using: .utf8)!)
    exit(1)
}
let output = AVAssetReaderTrackOutput(
    track: vtrack, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
output.alwaysCopiesSampleData = false
reader.add(output)
reader.startReading()
var prev: CVPixelBuffer?
var n = 0
while let sample = output.copyNextSampleBuffer() {
    let t = (CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sample)) * 1000).rounded() / 1000
    guard let src = CMSampleBufferGetImageBuffer(sample), let cur = copyBuffer(src) else { continue }
    defer { prev = cur; n += 1 }
    guard let ref = prev else { continue }
    var row: [Any] = []
    var curImage = CIImage(cvPixelBuffer: cur), refImage = CIImage(cvPixelBuffer: ref)
    if width > 0 && width < curImage.extent.width {
        let k = width / curImage.extent.width
        let scale = CGAffineTransform(scaleX: k, y: k)
        curImage = curImage.transformed(by: scale)
        refImage = refImage.transformed(by: scale)
    }
    let w = curImage.extent.width, hgt = curImage.extent.height
    for (x0, y0, x1, y1) in bands {
        // Core Image: bottom-left origin. Crop the band and move it to the origin.
        let rect = CGRect(x: x0 * w, y: (1 - y1) * hgt, width: (x1 - x0) * w, height: (y1 - y0) * hgt).integral
        let move = CGAffineTransform(translationX: -rect.minX, y: -rect.minY)
        let a = curImage.cropped(to: rect).transformed(by: move)
        let b = refImage.cropped(to: rect).transformed(by: move)
        let req = VNHomographicImageRegistrationRequest(targetedCIImage: a, options: [:])
        let handler = VNImageRequestHandler(ciImage: b, options: [:])
        guard (try? handler.perform([req])) != nil,
              let obs = req.results?.first as? VNImageHomographicAlignmentObservation else {
            row.append(NSNull())
            continue
        }
        let m = obs.warpTransform  // simd_float3x3, column-major
        let rows: [Float] = [m[0][0], m[1][0], m[2][0], m[0][1], m[1][1], m[2][1], m[0][2], m[1][2], m[2][2]]
        row.append(rows.map { (Double($0) * 1e5).rounded() / 1e5 })
    }
    emit(["t": t, "b": row])
}
if reader.status == .failed {
    FileHandle.standardError.write("read failed: \(String(describing: reader.error))\n".data(using: .utf8)!)
    exit(1)
}
FileHandle.standardError.write("frames \(n)\n".data(using: .utf8)!)

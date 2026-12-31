// Turns the rendered pictures into the videos of the website.
//
// Reads a plan written by plan_film.py: one line per video frame with two
// pictures, how far to go from the first to the second, and an optional third
// picture to dissolve into. In-between frames come from Apple's frame rate
// conversion, so few rendered pictures become smooth 60 fps movement.
//
// Build: swiftc -O video/MakeFilm.swift -o make-film        (macOS 15.4 or later)
// Use:   make-film PLAN WIDTH HEIGHT CODEC MEGABITS OUTPUT.mp4 [CODEC MEGABITS OUTPUT.mp4 ...]
//        CODEC is h264 or hevc; every triple writes one more version of the film.

import AVFoundation
import CoreImage
import VideoToolbox

let framesPerSecond: Int32 = 60

struct FrameRecipe {
    let first: String
    let second: String
    let phase: Float
    let dissolveInto: String?
    let dissolve: Double
}

/// Stops with a message; every failure here means a broken film.
func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

let arguments = CommandLine.arguments
guard arguments.count >= 7, (arguments.count - 4) % 3 == 0, let width = Int(arguments[2]), let height = Int(arguments[3]) else {
    fail("Use: make-film PLAN WIDTH HEIGHT CODEC MEGABITS OUTPUT.mp4 [CODEC MEGABITS OUTPUT.mp4 ...]")
}

let recipes = try String(contentsOfFile: arguments[1], encoding: .utf8).split(separator: "\n").map { line -> FrameRecipe in
    let parts = line.split(separator: "\t", omittingEmptySubsequences: false).map(String.init)
    return FrameRecipe(first: parts[0], second: parts[1], phase: Float(parts[2])!,
                       dissolveInto: parts[3].isEmpty ? nil : parts[3], dissolve: Double(parts[4])!)
}

// ---------- pictures ----------

let context = CIContext(options: [.workingColorSpace: NSNull(), .outputColorSpace: NSNull(), .cacheIntermediates: false])

guard let converter = VTFrameRateConversionConfiguration(frameWidth: width, frameHeight: height, usePrecomputedFlow: false,
                                                         qualityPrioritization: .quality, revision: .revision1) else {
    fail("Frame rate conversion does not support this size.")
}

/// Creates an empty picture that the frame converter can read and write.
func emptyBuffer(_ attributes: [String: Any]) -> CVPixelBuffer {
    var buffer: CVPixelBuffer?
    var options = attributes
    options[kCVPixelBufferIOSurfacePropertiesKey as String] = [String: Any]()
    let format = (attributes[kCVPixelBufferPixelFormatTypeKey as String] as? NSNumber)?.uint32Value
        ?? (attributes[kCVPixelBufferPixelFormatTypeKey as String] as? [NSNumber])?.first?.uint32Value
        ?? kCVPixelFormatType_64RGBAHalf
    guard CVPixelBufferCreate(nil, width, height, format, options as CFDictionary, &buffer) == kCVReturnSuccess else { fail("No memory for a picture.") }
    return buffer!
}

var loaded: [String: CVPixelBuffer] = [:]

/// Loads a picture, keeping only the few that are in use.
func picture(_ path: String) -> CVPixelBuffer {
    if let known = loaded[path] { return known }
    // Values are copied as they are: the film keeps the look of the renders.
    guard let image = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.colorSpace: NSNull()]) else { fail("Cannot read \(path)") }
    let buffer = emptyBuffer(converter.sourcePixelBufferAttributes)
    context.render(image, to: buffer, bounds: CGRect(x: 0, y: 0, width: width, height: height), colorSpace: nil)
    if loaded.count > 6 { loaded.removeAll() }
    loaded[path] = buffer
    return buffer
}

// ---------- video files ----------

/// One version of the film being written.
final class FilmFile {
    let writer: AVAssetWriter
    let input: AVAssetWriterInput
    let adaptor: AVAssetWriterInputPixelBufferAdaptor

    init(codec: String, megabits: Double, path: String, width: Int, height: Int) throws {
        let isHEVC = codec == "hevc"
        let url = URL(fileURLWithPath: path)
        // The writer refuses to replace an earlier version; a missing one is fine.
        try? FileManager.default.removeItem(at: url)
        writer = try AVAssetWriter(outputURL: url, fileType: .mp4)
        // Puts the index at the start, so playback begins before the download ends.
        writer.shouldOptimizeForNetworkUse = true
        input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: isHEVC ? AVVideoCodecType.hevc : AVVideoCodecType.h264,
            AVVideoWidthKey: width, AVVideoHeightKey: height,
            AVVideoCompressionPropertiesKey: [
                AVVideoAverageBitRateKey: megabits * 1_000_000,
                AVVideoMaxKeyFrameIntervalKey: Int(framesPerSecond) * 2,
                AVVideoExpectedSourceFrameRateKey: Int(framesPerSecond),
                AVVideoProfileLevelKey: isHEVC ? kVTProfileLevel_HEVC_Main_AutoLevel as String : AVVideoProfileLevelH264HighAutoLevel,
            ] as [String: Any],
            AVVideoColorPropertiesKey: [AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
                                        AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
                                        AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2],
        ])
        input.expectsMediaDataInRealTime = false
        adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
            kCVPixelBufferWidthKey as String: width, kCVPixelBufferHeightKey as String: height,
        ])
        writer.add(input)
        guard writer.startWriting() else { fail("Cannot write \(path): \(String(describing: writer.error))") }
        writer.startSession(atSourceTime: .zero)
    }

    /// Adds a frame, waiting until the encoder has room for it.
    func append(_ frame: CVPixelBuffer, at index: Int) {
        while !input.isReadyForMoreMediaData {
            if writer.status == .failed { fail("Frame \(index): \(String(describing: writer.error))") }
            usleep(2000)
        }
        guard adaptor.append(frame, withPresentationTime: CMTime(value: Int64(index), timescale: framesPerSecond)) else {
            fail("Frame \(index): \(String(describing: writer.error))")
        }
    }

    /// Completes the file.
    func finish(frames: Int) {
        input.markAsFinished()
        writer.endSession(atSourceTime: CMTime(value: Int64(frames), timescale: framesPerSecond))
        let finished = DispatchSemaphore(value: 0)
        writer.finishWriting { finished.signal() }
        finished.wait()
        guard writer.status == .completed else { fail("Not finished: \(String(describing: writer.error))") }
    }
}

let files = try stride(from: 4, to: arguments.count, by: 3).map { position -> FilmFile in
    guard let megabits = Double(arguments[position + 1]) else { fail("Not a number: \(arguments[position + 1])") }
    return try FilmFile(codec: arguments[position], megabits: megabits, path: arguments[position + 2], width: width, height: height)
}

/// Adds one frame to the film, dissolved into another picture when asked.
func append(_ buffer: CVPixelBuffer, _ recipe: FrameRecipe, at index: Int) {
    var image = CIImage(cvPixelBuffer: buffer, options: [.colorSpace: NSNull()])
    if let other = recipe.dissolveInto {
        let target = CIImage(cvPixelBuffer: picture(other), options: [.colorSpace: NSNull()])
        image = image.applyingFilter("CIDissolveTransition", parameters: ["inputTargetImage": target, "inputTime": recipe.dissolve])
    }
    var frame: CVPixelBuffer?
    guard let pool = files[0].adaptor.pixelBufferPool, CVPixelBufferPoolCreatePixelBuffer(nil, pool, &frame) == kCVReturnSuccess else { fail("No memory for a frame.") }
    // Marks the values as video values, so the encoder does not change the colours.
    CVBufferSetAttachment(frame!, kCVImageBufferColorPrimariesKey, kCVImageBufferColorPrimaries_ITU_R_709_2, .shouldPropagate)
    CVBufferSetAttachment(frame!, kCVImageBufferTransferFunctionKey, kCVImageBufferTransferFunction_ITU_R_709_2, .shouldPropagate)
    context.render(image, to: frame!, bounds: CGRect(x: 0, y: 0, width: width, height: height), colorSpace: nil)
    for file in files { file.append(frame!, at: index) }
}

// ---------- the film ----------

let processor = VTFrameProcessor()
try processor.startSession(configuration: converter)
var index = 0
while index < recipes.count {
    autoreleasepool {
        let recipe = recipes[index]
        if recipe.phase <= 0.001 {
            append(picture(recipe.first), recipe, at: index)
            index += 1
            return
        }
        // All moments between the same two pictures are computed together.
        var last = index
        while last + 1 < recipes.count, recipes[last + 1].first == recipe.first, recipes[last + 1].phase > 0.001, last - index < 7 { last += 1 }
        let group = Array(recipes[index...last])
        let results = group.map { _ in emptyBuffer(converter.destinationPixelBufferAttributes) }
        let step = CMTime(value: 1, timescale: framesPerSecond)
        guard let from = VTFrameProcessorFrame(buffer: picture(recipe.first), presentationTimeStamp: .zero),
              let to = VTFrameProcessorFrame(buffer: picture(recipe.second), presentationTimeStamp: CMTimeMultiply(step, multiplier: 100)),
              let parameters = VTFrameRateConversionParameters(
                sourceFrame: from, nextFrame: to, opticalFlow: nil, interpolationPhase: group.map(\.phase), submissionMode: .random,
                destinationFrames: results.enumerated().map { VTFrameProcessorFrame(buffer: $1, presentationTimeStamp: CMTimeMultiply(step, multiplier: Int32($0 + 1)))! })
        else { fail("Cannot prepare frame \(index)") }
        let done = DispatchSemaphore(value: 0)
        var problem: Error?
        processor.process(parameters: parameters) { _, error in
            problem = error
            done.signal()
        }
        done.wait()
        if let problem { fail("Frame \(index): \(problem)") }
        for (offset, result) in results.enumerated() { append(result, group[offset], at: index + offset) }
        index = last + 1
    }
    if index % 300 < 8 { print("\(index)/\(recipes.count)"); fflush(stdout) }
}
processor.endSession()
for file in files { file.finish(frames: recipes.count) }
print("done \(recipes.count) frames")

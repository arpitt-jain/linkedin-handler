import AppKit
import Foundation
import Vision

let args = CommandLine.arguments
if args.count < 2 {
    FileHandle.standardError.write(Data("Usage: linkedin-handler-ocr <image-path>\n".utf8))
    exit(1)
}

let imagePath = args[1]
guard let nsImage = NSImage(contentsOfFile: imagePath) else {
    FileHandle.standardError.write(Data("Could not load image at path.\n".utf8))
    exit(2)
}

var proposedRect = NSRect(origin: .zero, size: nsImage.size)
guard let cgImage = nsImage.cgImage(forProposedRect: &proposedRect, context: nil, hints: nil) else {
    FileHandle.standardError.write(Data("Could not decode CGImage.\n".utf8))
    exit(3)
}

var recognizedLines: [String] = []
var ocrError: Error?

let request = VNRecognizeTextRequest { req, err in
    if let err = err {
        ocrError = err
        return
    }
    guard let observations = req.results as? [VNRecognizedTextObservation] else {
        return
    }
    for obs in observations {
        if let top = obs.topCandidates(1).first {
            recognizedLines.append(top.string)
        }
    }
}
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true

let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
do {
    try handler.perform([request])
    if let err = ocrError {
        FileHandle.standardError.write(Data("Vision OCR error: \(err.localizedDescription)\n".utf8))
        exit(4)
    }
    print(recognizedLines.joined(separator: "\n"))
} catch {
    FileHandle.standardError.write(Data("Vision request failed: \(error.localizedDescription)\n".utf8))
    exit(5)
}

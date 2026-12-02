// Extract label text locally. The user confirms the text before assessment.
import Foundation
import Vision
import ImageIO

let url = URL(fileURLWithPath: CommandLine.arguments[1])
do {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(url: url, options: [:])
    try handler.perform([request])
    let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first }
    let output: [String: Any] = [
        "text": lines.map { $0.string }.joined(separator: "\n"),
        "needs_review": true
    ]
    let data = try JSONSerialization.data(withJSONObject: output)
    print(String(decoding: data, as: UTF8.self))
} catch {
    fputs("Could not read ingredient photo.\n", stderr)
    exit(1)
}

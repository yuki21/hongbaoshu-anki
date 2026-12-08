import Foundation
import Vision
import ImageIO
import CoreServices

struct OCRItem: Encodable {
    let text: String
    let x: Double
    let y: Double
    let w: Double
    let h: Double
    let conf: Float
}

struct BatchEntry: Decodable {
    let id: String
    let path: String
}

func recognizeSingleImage(path: String, langCorrection: Bool = true) throws -> [OCRItem] {
    let url = URL(fileURLWithPath: path)
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let cgImage = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        throw NSError(domain: "OCRHelper", code: 1, userInfo: [NSLocalizedDescriptionKey: "Failed to load image: \(path)"])
    }

    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.usesLanguageCorrection = langCorrection

    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    try handler.perform([request])

    let observations = request.results ?? []
    var items: [OCRItem] = []
    items.reserveCapacity(observations.count)
    for obs in observations {
        guard let top = obs.topCandidates(1).first else { continue }
        let box = obs.boundingBox
        let topY = 1.0 - Double(box.origin.y) - Double(box.height)
        items.append(OCRItem(
            text: top.string,
            x: Double(box.origin.x),
            y: topY,
            w: Double(box.width),
            h: Double(box.height),
            conf: top.confidence
        ))
    }
    items.sort {
        if abs($0.y - $1.y) > 0.004 {
            return $0.y < $1.y
        }
        return $0.x < $1.x
    }
    return items
}

func runOCR(paths: [String], langCorrection: Bool = true) throws -> [String: [OCRItem]] {
    var result: [String: [OCRItem]] = [:]
    for path in paths {
        result[path] = try recognizeSingleImage(path: path, langCorrection: langCorrection)
    }
    return result
}

func runOCRBatch(manifestPath: String, outDir: String, concurrency: Int) throws {
    let manifestData = try Data(contentsOf: URL(fileURLWithPath: manifestPath))
    let entries = try JSONDecoder().decode([BatchEntry].self, from: manifestData)
    let fm = FileManager.default
    try fm.createDirectory(atPath: outDir, withIntermediateDirectories: true)

    let pending = entries.filter { entry in
        let outPath = (outDir as NSString).appendingPathComponent("\(entry.id).json")
        return !fm.fileExists(atPath: outPath)
    }
    fputs("ocr-batch: total=\(entries.count), pending=\(pending.count), concurrency=\(concurrency)\n", stderr)
    if pending.isEmpty { return }

    let sem = DispatchSemaphore(value: max(1, concurrency))
    let lock = NSLock()
    var doneCount = 0
    var errCount = 0

    let group = DispatchGroup()
    let queue = DispatchQueue(label: "ocr.batch.queue", attributes: .concurrent)

    for entry in pending {
        sem.wait()
        group.enter()
        queue.async {
            defer {
                sem.signal()
                group.leave()
            }
            autoreleasepool {
                let outPath = (outDir as NSString).appendingPathComponent("\(entry.id).json")
                let tmpPath = outPath + ".tmp"
                do {
                    let items = try recognizeSingleImage(path: entry.path, langCorrection: true)
                    let enc = JSONEncoder()
                    let data = try enc.encode(items)
                    try data.write(to: URL(fileURLWithPath: tmpPath))
                    if fm.fileExists(atPath: outPath) {
                        try fm.removeItem(atPath: outPath)
                    }
                    try fm.moveItem(atPath: tmpPath, toPath: outPath)
                } catch {
                    lock.lock()
                    errCount += 1
                    lock.unlock()
                    fputs("ERROR \(entry.id): \(error)\n", stderr)
                }
                lock.lock()
                doneCount += 1
                if doneCount % 50 == 0 || doneCount == pending.count {
                    fputs("ocr-batch progress: \(doneCount)/\(pending.count) (errors=\(errCount))\n", stderr)
                }
                lock.unlock()
            }
        }
    }
    group.wait()
}

func extractAllIPABlocks(from definition: String) -> [String] {
    var blocks: [String] = []
    let pattern = #"\|([^|\n]{1,120})\|"#
    guard let regex = try? NSRegularExpression(pattern: pattern) else { return blocks }
    let matches = regex.matches(in: definition, range: NSRange(definition.startIndex..., in: definition))
    for match in matches {
        if let range = Range(match.range(at: 1), in: definition) {
            let candidate = String(definition[range]).trimmingCharacters(in: .whitespacesAndNewlines)
            if !candidate.isEmpty && !blocks.contains(candidate) {
                blocks.append(candidate)
            }
        }
    }
    if blocks.isEmpty {
        let prefix = String(definition.prefix(300))
        if let regex = try? NSRegularExpression(pattern: #"/([^/\n]{1,60})/"#),
           let match = regex.firstMatch(in: prefix, range: NSRange(prefix.startIndex..., in: prefix)),
           let range = Range(match.range(at: 1), in: prefix) {
            let candidate = String(prefix[range]).trimmingCharacters(in: .whitespacesAndNewlines)
            if !candidate.isEmpty {
                blocks.append(candidate)
            }
        }
    }
    return blocks
}

func runIPA(words: [String], includeRaw: Bool) -> [String: String?] {
    var result: [String: String?] = [:]
    for word in words {
        let cfWord = word as CFString
        let range = CFRangeMake(0, word.utf16.count)
        if let defRef = DCSCopyTextDefinition(nil, cfWord, range) {
            let defStr = defRef.takeRetainedValue() as String
            if includeRaw {
                result[word] = String(defStr.prefix(600))
            } else {
                let blocks = extractAllIPABlocks(from: defStr)
                result[word] = blocks.isEmpty ? nil : blocks.joined(separator: " ; ")
            }
        } else {
            result[word] = nil
        }
    }
    return result
}

func main() {
    let args = Array(CommandLine.arguments.dropFirst())
    guard let subcommand = args.first else {
        fputs("Usage: ocr_helper <ocr|ocr-raw|ocr-batch|ipa|ipa-raw|ipa-file> <args...>\n", stderr)
        exit(2)
    }
    let rest = Array(args.dropFirst())
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]

    do {
        switch subcommand {
        case "ocr":
            let output = try runOCR(paths: rest, langCorrection: true)
            let data = try encoder.encode(output)
            FileHandle.standardOutput.write(data)
            print()
        case "ocr-raw":
            let output = try runOCR(paths: rest, langCorrection: false)
            let data = try encoder.encode(output)
            FileHandle.standardOutput.write(data)
            print()
        case "ocr-batch":
            guard rest.count >= 2 else {
                fputs("Usage: ocr_helper ocr-batch <manifest.json> <out_dir> [concurrency]\n", stderr)
                exit(2)
            }
            let concurrency = rest.count >= 3 ? (Int(rest[2]) ?? 6) : 6
            try runOCRBatch(manifestPath: rest[0], outDir: rest[1], concurrency: concurrency)
        case "ipa":
            let output = runIPA(words: rest, includeRaw: false)
            let data = try encoder.encode(output)
            FileHandle.standardOutput.write(data)
            print()
        case "ipa-raw":
            let output = runIPA(words: rest, includeRaw: true)
            let data = try encoder.encode(output)
            FileHandle.standardOutput.write(data)
            print()
        case "ipa-file":
            guard rest.count >= 2 else {
                fputs("Usage: ocr_helper ipa-file <words.txt> <out.json>\n", stderr)
                exit(2)
            }
            let content = try String(contentsOfFile: rest[0], encoding: .utf8)
            let words = content
                .split(whereSeparator: \.isNewline)
                .map { String($0).trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
            let output = runIPA(words: words, includeRaw: false)
            let data = try encoder.encode(output)
            try data.write(to: URL(fileURLWithPath: rest[1]))
            fputs("ipa-file: looked up \(words.count) words -> \(rest[1])\n", stderr)
        default:
            fputs("Unknown subcommand: \(subcommand)\n", stderr)
            exit(2)
        }
    } catch {
        fputs("Error: \(error)\n", stderr)
        exit(1)
    }
}

main()

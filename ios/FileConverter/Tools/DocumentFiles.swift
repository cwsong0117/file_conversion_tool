import AVFoundation
import CoreTransferable
import ImageIO
import SwiftUI
import UIKit
import UniformTypeIdentifiers

enum DocumentToolError: LocalizedError {
    case unreadable(String)
    case protectedPDF(String)
    case limit(String)
    case cannotExport

    var errorDescription: String? {
        switch self {
        case .unreadable(let name): "Could not open \(name). Check that the file is downloaded and valid."
        case .protectedPDF(let name): "\(name) is password protected. Choose an unprotected copy."
        case .limit(let message): message
        case .cannotExport: "Could not create the output file. Check that your device has free storage."
        }
    }
}

enum DocumentFiles {
    static var a4Size: CGSize { CGSize(width: 210 / 25.4 * 72, height: 297 / 25.4 * 72) }

    static func read<T>(_ url: URL, using action: (URL) throws -> T) throws -> T {
        let access = url.startAccessingSecurityScopedResource()
        defer { if access { url.stopAccessingSecurityScopedResource() } }

        var result: Result<T, Error>?
        var coordinationError: NSError?
        NSFileCoordinator().coordinate(readingItemAt: url, options: .withoutChanges, error: &coordinationError) { path in
            result = Result { try action(path) }
        }
        if let coordinationError { throw coordinationError }
        guard let result else { throw DocumentToolError.unreadable(url.lastPathComponent) }
        return try result.get()
    }

    static func withExportDirectory<T>(_ action: (URL) throws -> T) throws -> T {
        let manager = FileManager.default
        let root = manager.temporaryDirectory.appending(path: "FileConverterExports", directoryHint: .isDirectory)
        let folder = root.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        let cutoff = Date.now.addingTimeInterval(-86_400)
        if let previous = try? manager.contentsOfDirectory(at: root, includingPropertiesForKeys: [.contentModificationDateKey]) {
            for entry in previous {
                let modified = try? entry.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate
                if let modified, modified < cutoff { try? manager.removeItem(at: entry) }
            }
        }

        try manager.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.protectionKey: FileProtectionType.complete])
        do {
            return try action(folder)
        } catch {
            try? manager.removeItem(at: folder)
            throw error
        }
    }

    static func output(in folder: URL, name: String, extension fileExtension: String) -> URL {
        var stem = ""
        var availableBytes = 200
        for character in name {
            let bytes = String(character).utf8.count
            guard bytes <= availableBytes else { break }
            availableBytes -= bytes
            stem.append(character)
        }
        if stem.isEmpty { stem = "Converted file" }
        var candidate = folder.appending(path: stem).appendingPathExtension(fileExtension)
        var suffix = 2
        while FileManager.default.fileExists(atPath: candidate.path) {
            candidate = folder.appending(path: "\(stem)-\(suffix)").appendingPathExtension(fileExtension)
            suffix += 1
        }
        return candidate
    }

    static func write(_ data: Data, to url: URL) throws {
        try data.write(to: url, options: [.atomic, .completeFileProtection])
    }

    static func image(from url: URL, maxEdge: Int) -> UIImage? {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
        return image(from: source, maxEdge: maxEdge)
    }

    static func image(from data: Data, maxEdge: Int) -> UIImage? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        return image(from: source, maxEdge: maxEdge)
    }

    private static func image(from source: CGImageSource, maxEdge: Int) -> UIImage? {
        let options = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: maxEdge
        ] as CFDictionary
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options) else { return nil }
        return UIImage(cgImage: image)
    }

    static func draw(_ image: UIImage, in rect: CGRect) {
        image.draw(in: AVMakeRect(aspectRatio: image.size, insideRect: rect))
    }

    static func writeImagePDF(
        to url: URL, pageSize: CGSize = a4Size, pageCount: Int, imageAt: (Int) throws -> UIImage
    ) throws {
        let bounds = CGRect(origin: .zero, size: pageSize)
        var drawingError: Error?
        try UIGraphicsPDFRenderer(bounds: bounds).writePDF(to: url) { renderer in
            for index in 0..<pageCount {
                do {
                    try autoreleasepool {
                        let image = try imageAt(index)
                        renderer.beginPage()
                        draw(image, in: bounds.insetBy(dx: 24, dy: 24))
                    }
                } catch {
                    drawingError = error
                    return
                }
            }
        }
        if let drawingError { throw drawingError }
    }
}

struct ShareableDocument: Transferable {
    let url: URL

    var preview: SharePreview<Never, Never> { SharePreview("\(url.lastPathComponent)") }

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(exportedContentType: .pdf) { file in SentTransferredFile(file.url) }
            .exportingCondition { $0.url.pathExtension == "pdf" }
        FileRepresentation(exportedContentType: .jpeg) { file in SentTransferredFile(file.url) }
            .exportingCondition { $0.url.pathExtension == "jpg" }
        FileRepresentation(exportedContentType: .png) { file in SentTransferredFile(file.url) }
            .exportingCondition { $0.url.pathExtension == "png" }
    }
}

struct DocumentOutputs: View {
    let files: [URL]

    var body: some View {
        if !files.isEmpty {
            Section {
                if files.count > 1 {
                    ShareLink(items: files.map(ShareableDocument.init(url:)), preview: { $0.preview }) {
                        Label("Share or save all", systemImage: "square.and.arrow.up")
                    }
                }
                ForEach(files, id: \.self) { file in
                    let item = ShareableDocument(url: file)
                    ShareLink(item: item, preview: item.preview) {
                        Label(file.lastPathComponent, systemImage: "square.and.arrow.up")
                    }
                    .accessibilityHint("Share or save this file to Files")
                }
            } header: {
                Text("Output files")
            } footer: {
                Text("Use the share menu to save a copy to Files or send it to another app.")
            }
        }
    }
}

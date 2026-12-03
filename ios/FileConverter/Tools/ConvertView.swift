import SwiftUI
import UIKit
import UniformTypeIdentifiers

struct ConvertView: View {
    @State private var inputs: [URL] = []
    @State private var outputs: [URL] = []
    @State private var format: MobileConversion.Format = .jpeg
    @State private var choosingFiles = false
    @State private var converting = false
    @State private var problem: String?

    private var includesPDF: Bool { inputs.contains(where: MobileConversion.isPDF) }

    var body: some View {
        List {
            Section {
                Button { choosingFiles = true } label: {
                    Label(inputs.isEmpty ? "Choose files" : "Replace selected files", systemImage: "folder")
                }
                .disabled(converting)
                ForEach(inputs, id: \.self) { file in
                    Label(file.lastPathComponent, systemImage: MobileConversion.isPDF(file) ? "doc" : "photo")
                }
            } header: {
                Text("Source files")
            } footer: {
                Text("Choose up to 20 images or PDFs from Files. Large images are limited to 4,096 pixels per edge.")
            }

            Section {
                Picker("Output format", selection: $format) {
                    Text("JPEG").tag(MobileConversion.Format.jpeg)
                    Text("PNG").tag(MobileConversion.Format.png)
                    if !includesPDF { Text("PDF").tag(MobileConversion.Format.pdf) }
                }
                .disabled(converting)
                Button(action: convert) {
                    if converting {
                        HStack {
                            ProgressView()
                            Text("Converting…")
                        }
                    } else {
                        Label("Convert", systemImage: "arrow.triangle.2.circlepath")
                    }
                }
                .disabled(inputs.isEmpty || converting)
            } footer: {
                if format == .pdf {
                    Text("Selected images become one PDF with an image on each page. Images in the PDF are limited to 2,400 pixels per edge.")
                } else if includesPDF {
                    Text("Each PDF page becomes a separate image. A batch can contain up to 100 PDF pages.")
                }
            }
            DocumentOutputs(files: outputs)
        }
        .navigationTitle("Convert files")
        .fileImporter(isPresented: $choosingFiles, allowedContentTypes: [.image, .pdf], allowsMultipleSelection: true, onCompletion: selectFiles)
        .alert("Conversion unavailable", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK", role: .cancel) { problem = nil }
        } message: {
            Text(problem ?? "")
        }
    }

    private func selectFiles(_ result: Result<[URL], Error>) {
        do {
            let files = try result.get()
            guard files.count <= 20 else { throw DocumentToolError.limit("Choose 20 files or fewer per batch.") }
            guard !files.isEmpty else { return }
            inputs = files
            outputs = []
            if includesPDF && format == .pdf { format = .jpeg }
        } catch {
            problem = error.localizedDescription
        }
    }

    private func convert() {
        let sources = inputs
        let destination = format
        converting = true
        Task {
            defer { converting = false }
            do {
                outputs = try await Task.detached(priority: .userInitiated) {
                    try MobileConversion.run(sources, format: destination)
                }.value
            } catch {
                problem = error.localizedDescription
            }
        }
    }
}

private enum MobileConversion {
    enum Format: String, Sendable {
        case jpeg = "jpg"
        case png
        case pdf
    }

    static func isPDF(_ url: URL) -> Bool { url.pathExtension.caseInsensitiveCompare("pdf") == .orderedSame }

    static func run(_ files: [URL], format: Format) throws -> [URL] {
        try DocumentFiles.withExportDirectory { directory in
            if format == .pdf {
                let output = DocumentFiles.output(in: directory, name: "Converted images", extension: format.rawValue)
                try DocumentFiles.writeImagePDF(to: output, pageCount: files.count) { index in
                    try loadImage(files[index], maxEdge: 2_400)
                }
                return [output]
            }

            var output: [URL] = []
            var pdfPages = 0
            for file in files {
                if isPDF(file) {
                    let converted = try DocumentFiles.read(file) { path in
                        try convertPDF(path, original: file, format: format, directory: directory, remainingPages: 100 - pdfPages)
                    }
                    output += converted
                    pdfPages += converted.count
                } else {
                    let rendered = try autoreleasepool {
                        let image = try loadImage(file, maxEdge: 4_096)
                        return try writeImage(image, name: file.deletingPathExtension().lastPathComponent, format: format, directory: directory)
                    }
                    output.append(rendered)
                }
            }
            return output
        }
    }

    private static func loadImage(_ url: URL, maxEdge: Int) throws -> UIImage {
        try DocumentFiles.read(url) { readable in
            guard let image = DocumentFiles.image(from: readable, maxEdge: maxEdge) else {
                throw DocumentToolError.unreadable(url.lastPathComponent)
            }
            return image
        }
    }

    private static func convertPDF(_ path: URL, original: URL, format: Format, directory: URL, remainingPages: Int) throws -> [URL] {
        guard let pdf = CGPDFDocument(path as CFURL) else { throw DocumentToolError.unreadable(original.lastPathComponent) }
        guard !pdf.isEncrypted else { throw DocumentToolError.protectedPDF(original.lastPathComponent) }
        guard pdf.numberOfPages > 0 else { throw DocumentToolError.unreadable(original.lastPathComponent) }
        guard pdf.numberOfPages <= remainingPages else { throw DocumentToolError.limit("Choose PDFs with 100 pages or fewer in total.") }

        let name = String(original.deletingPathExtension().lastPathComponent.prefix(80))
        return try (1...pdf.numberOfPages).map { number in
            try autoreleasepool {
                guard let page = pdf.page(at: number), let image = render(page) else {
                    throw DocumentToolError.unreadable(original.lastPathComponent)
                }
                let suffix = String(format: "%03d", number)
                return try writeImage(image, name: "\(name)-page-\(suffix)", format: format, directory: directory)
            }
        }
    }

    private static func render(_ page: CGPDFPage) -> UIImage? {
        let crop = page.getBoxRect(.cropBox)
        guard crop.width.isFinite, crop.height.isFinite, crop.width > 0, crop.height > 0 else { return nil }
        let rotated = page.rotationAngle % 180 != 0
        let scale = min(2, 3_200 / max(crop.width, crop.height))
        let size = CGSize(width: max(1, ceil((rotated ? crop.height : crop.width) * scale)),
                          height: max(1, ceil((rotated ? crop.width : crop.height) * scale)))
        let bounds = CGRect(origin: .zero, size: size)
        return opaqueRenderer(size: size).image { renderer in
            let context = renderer.cgContext
            context.setFillColor(UIColor.white.cgColor)
            context.fill(bounds)
            context.translateBy(x: 0, y: size.height)
            context.scaleBy(x: 1, y: -1)
            context.concatenate(page.getDrawingTransform(.cropBox, rect: bounds, rotate: 0, preserveAspectRatio: true))
            context.clip(to: crop)
            context.drawPDFPage(page)
        }
    }

    private static func writeImage(_ image: UIImage, name: String, format: Format, directory: URL) throws -> URL {
        let data: Data?
        switch format {
        case .jpeg:
            if let alpha = image.cgImage?.alphaInfo, [.first, .last, .premultipliedFirst, .premultipliedLast].contains(alpha) {
                let bounds = CGRect(origin: .zero, size: image.size)
                let flattened = opaqueRenderer(size: image.size).image { renderer in
                    renderer.cgContext.setFillColor(UIColor.white.cgColor)
                    renderer.cgContext.fill(bounds)
                    image.draw(in: bounds)
                }
                data = flattened.jpegData(compressionQuality: 0.9)
            } else {
                data = image.jpegData(compressionQuality: 0.9)
            }
        case .png:
            data = image.pngData()
        case .pdf:
            data = nil
        }
        guard let data else { throw DocumentToolError.cannotExport }
        let output = DocumentFiles.output(in: directory, name: name, extension: format.rawValue)
        try DocumentFiles.write(data, to: output)
        return output
    }

    private static func opaqueRenderer(size: CGSize) -> UIGraphicsImageRenderer {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        return UIGraphicsImageRenderer(size: size, format: format)
    }
}

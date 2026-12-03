import AVFoundation
import PhotosUI
import SwiftUI
import UIKit

struct IDCardView: View {
    @State private var front: UIImage?
    @State private var back: UIImage?
    @State private var paper: CardLayout.Paper = .a4
    @State private var watermark = ""
    @State private var output: URL?
    @State private var saving = false
    @State private var problem: String?

    var body: some View {
        Form {
            Section {
                CardPhotoPicker(title: "Front of card", image: $front, problem: $problem)
                CardPhotoPicker(title: "Back of card", image: $back, problem: $problem)
            } footer: {
                Text("Choose straight, cropped photos of both sides. The PDF fits each photo into an 85.60 × 53.98 mm card area. Print at actual size.")
            }
            .disabled(saving)

            Section {
                Picker("Paper size", selection: $paper) {
                    Text("A4").tag(CardLayout.Paper.a4)
                    Text("US Letter").tag(CardLayout.Paper.letter)
                }
                TextField("Optional watermark", text: $watermark)
                    .textInputAutocapitalization(.sentences)
                    .onChange(of: watermark) { _, text in
                        if text.count > 80 { watermark = String(text.prefix(80)) }
                    }
            }
            .disabled(saving)

            Section {
                Button(action: save) {
                    if saving {
                        HStack {
                            ProgressView()
                            Text("Creating PDF…")
                        }
                    } else {
                        Label("Create PDF", systemImage: "doc.badge.plus")
                    }
                }
                .disabled(front == nil || back == nil || saving)
            }
            DocumentOutputs(files: output.map { [$0] } ?? [])
        }
        .navigationTitle("ID card copy")
        .alert("ID card copy unavailable", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK", role: .cancel) { problem = nil }
        } message: {
            Text(problem ?? "")
        }
    }

    private func save() {
        guard let front, let back else { return }
        let page = paper
        let text = watermark.trimmingCharacters(in: .whitespacesAndNewlines)
        saving = true
        Task {
            defer { saving = false }
            do {
                output = try await Task.detached(priority: .userInitiated) {
                    try CardLayout.export(front: front, back: back, paper: page, watermark: text)
                }.value
            } catch {
                problem = error.localizedDescription
            }
        }
    }
}

private struct CardPhotoPicker: View {
    let title: LocalizedStringKey
    @Binding var image: UIImage?
    @Binding var problem: String?
    @State private var selection: PhotosPickerItem?
    @State private var loading = false

    var body: some View {
        PhotosPicker(selection: $selection, matching: .images, preferredItemEncoding: .current) {
            HStack {
                Label(title, systemImage: "photo")
                Spacer()
                if let image {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 88, height: 56)
                        .accessibilityHidden(true)
                }
                if loading { ProgressView() }
            }
        }
        .task(id: selection) {
            guard let selection else { return }
            image = nil
            loading = true
            defer { if self.selection == selection { loading = false } }
            do {
                guard let data = try await selection.loadTransferable(type: Data.self),
                      let photo = DocumentFiles.image(from: data, maxEdge: 1_600) else {
                    throw DocumentToolError.unreadable("the selected photo")
                }
                guard !Task.isCancelled, self.selection == selection else { return }
                image = photo
            } catch {
                guard !Task.isCancelled, self.selection == selection else { return }
                problem = error.localizedDescription
            }
        }
    }
}

private enum CardLayout {
    enum Paper: Sendable {
        case a4
        case letter

        var size: CGSize {
            switch self {
            case .a4: DocumentFiles.a4Size
            case .letter: CGSize(width: 612, height: 792)
            }
        }
    }

    static func export(front: UIImage, back: UIImage, paper: Paper, watermark: String) throws -> URL {
        try DocumentFiles.withExportDirectory { directory in
            let output = DocumentFiles.output(in: directory, name: "ID card copy", extension: "pdf")
            let cardSize = CGSize(width: 85.60 / 25.4 * 72, height: 53.98 / 25.4 * 72)
            let gap: CGFloat = 36
            let bounds = CGRect(origin: .zero, size: paper.size)
            let first = CGRect(x: bounds.midX - cardSize.width / 2, y: bounds.midY - cardSize.height - gap / 2,
                               width: cardSize.width, height: cardSize.height)
            try UIGraphicsPDFRenderer(bounds: bounds).writePDF(to: output) { renderer in
                renderer.beginPage()
                draw(front, in: first, watermark: watermark, context: renderer.cgContext)
                let second = first.offsetBy(dx: 0, dy: cardSize.height + gap)
                draw(back, in: second, watermark: watermark, context: renderer.cgContext)
            }
            return output
        }
    }

    private static func draw(_ image: UIImage, in card: CGRect, watermark: String, context: CGContext) {
        let photo = AVMakeRect(aspectRatio: image.size, insideRect: card)
        image.draw(in: photo)
        guard !watermark.isEmpty else { return }
        let text = watermark as NSString
        let font = UIFont.boldSystemFont(ofSize: 13)
        let width = text.size(withAttributes: [.font: font]).width
        let fontSize = min(font.pointSize, font.pointSize * (photo.width * 0.8) / max(width, 1))
        let attributes: [NSAttributedString.Key: Any] = [
            .font: UIFont.boldSystemFont(ofSize: fontSize),
            .foregroundColor: UIColor(red: 0.64, green: 0.08, blue: 0.13, alpha: 0.65)
        ]
        let textSize = text.size(withAttributes: attributes)

        for position: CGFloat in [0.24, 0.50, 0.76] {
            context.saveGState()
            context.clip(to: photo)
            context.translateBy(x: photo.midX, y: photo.minY + photo.height * position)
            context.rotate(by: -.pi / 8)
            text.draw(at: CGPoint(x: -textSize.width / 2, y: -textSize.height / 2), withAttributes: attributes)
            context.restoreGState()
        }
    }
}

import PDFKit
import SwiftUI
import UniformTypeIdentifiers

struct PDFToolsView: View {
    @State private var document: PDFDocument?
    @State private var name = ""
    @State private var selectedPage = 0
    @State private var revision = 0
    @State private var sourceBytes = 0
    @State private var showingFiles = false
    @State private var appendingPages = false
    @State private var processing = false
    @State private var confirmingDelete = false
    @State private var addingNote = false
    @State private var draftNote = ""
    @State private var savedCopy: URL?
    @State private var problem: String?

    var body: some View {
        Group {
            if let document {
                editor(for: document)
            } else {
                ContentUnavailableView {
                    Label("Open a PDF", systemImage: "doc.text")
                } description: {
                    Text("Reorder, rotate, remove or append pages, and add sticky notes.")
                } actions: {
                    Button("Choose PDF") { choosePDF(appending: false) }
                        .buttonStyle(.borderedProminent)
                        .disabled(processing)
                }
            }
        }
        .navigationTitle("PDF editor")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if document != nil {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Open PDF", systemImage: "folder") { choosePDF(appending: false) }
                        .labelStyle(.iconOnly)
                        .disabled(processing)
                }
            }
        }
        .overlay { if processing { ProgressView().padding(24).background(.regularMaterial, in: .rect(cornerRadius: 12)) } }
        .fileImporter(isPresented: $showingFiles, allowedContentTypes: [.pdf], onCompletion: openPDF)
        .confirmationDialog("Remove this page?", isPresented: $confirmingDelete, titleVisibility: .visible) {
            Button("Remove page", role: .destructive, action: removePage)
        }
        .alert("Add sticky note", isPresented: $addingNote) {
            TextField("Note", text: $draftNote)
            Button("Add", action: addNote)
            Button("Cancel", role: .cancel) {}
        }
        .alert("PDF editor unavailable", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK", role: .cancel) { problem = nil }
        } message: {
            Text(problem ?? "")
        }
    }

    private func editor(for document: PDFDocument) -> some View {
        VStack(spacing: 0) {
            Text(name)
                .font(.subheadline)
                .lineLimit(1)
                .padding(.horizontal)
                .padding(.vertical, 8)

            PDFPagePreview(document: document, index: selectedPage)
                .id(revision)
                .frame(maxWidth: .infinity, maxHeight: .infinity)

            VStack(spacing: 12) {
                HStack {
                    Button("Previous page", systemImage: "chevron.left") { selectedPage -= 1 }
                        .labelStyle(.iconOnly)
                        .disabled(selectedPage == 0)
                    Spacer()
                    Text("Page \(selectedPage + 1) of \(document.pageCount)")
                        .monospacedDigit()
                        .font(.subheadline)
                    Spacer()
                    Button("Next page", systemImage: "chevron.right") { selectedPage += 1 }
                        .labelStyle(.iconOnly)
                        .disabled(selectedPage >= document.pageCount - 1)
                }
                .buttonStyle(.bordered)

                HStack {
                    pageMenu(for: document)
                    Spacer()
                    if let savedCopy {
                        let item = ShareableDocument(url: savedCopy)
                        ShareLink(item: item, preview: item.preview) { Label("Share or save", systemImage: "square.and.arrow.up") }
                            .buttonStyle(.borderedProminent)
                    } else {
                        Button("Create copy", systemImage: "doc.on.doc", action: export)
                            .buttonStyle(.borderedProminent)
                    }
                }
            }
            .padding()
            .disabled(processing)
        }
    }

    private func pageMenu(for document: PDFDocument) -> some View {
        Menu {
            Button("Rotate right", systemImage: "rotate.right", action: rotatePage)
            Button("Move earlier", systemImage: "arrow.up") { movePage(by: -1) }
                .disabled(selectedPage == 0)
            Button("Move later", systemImage: "arrow.down") { movePage(by: 1) }
                .disabled(selectedPage >= document.pageCount - 1)
            Button("Add sticky note", systemImage: "note.text") {
                draftNote = ""
                addingNote = true
            }
            Button("Append pages from PDF", systemImage: "doc.badge.plus") { choosePDF(appending: true) }
            Button("Remove page", systemImage: "trash", role: .destructive) { confirmingDelete = true }
                .disabled(document.pageCount < 2)
        } label: {
            Label("Page tools", systemImage: "ellipsis.circle")
        }
        .buttonStyle(.bordered)
    }

    private func choosePDF(appending: Bool) {
        appendingPages = appending
        showingFiles = true
    }

    private func openPDF(_ result: Result<URL, Error>) {
        let append = appendingPages
        let existingBytes = append ? sourceBytes : 0
        processing = true
        Task {
            defer { processing = false }
            do {
                let url = try result.get()
                let data = try await Task.detached(priority: .userInitiated) {
                    try DocumentFiles.read(url) { file in
                        let byteLimit = 100 * 1024 * 1024 - existingBytes
                        let limitError = DocumentToolError.limit("Choose source PDFs that total 100 MB or less.")
                        let size = try file.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
                        guard size <= byteLimit else { throw limitError }
                        let data = try Data(contentsOf: file)
                        guard data.count <= byteLimit else { throw limitError }
                        return data
                    }
                }.value
                guard let loaded = PDFDocument(data: data) else { throw DocumentToolError.unreadable(url.lastPathComponent) }
                guard !loaded.isEncrypted else { throw DocumentToolError.protectedPDF(url.lastPathComponent) }
                guard loaded.pageCount > 0 else { throw DocumentToolError.unreadable(url.lastPathComponent) }
                let existingCount = append ? document?.pageCount ?? 0 : 0
                guard existingCount + loaded.pageCount <= 500 else { throw DocumentToolError.limit("The editor supports up to 500 pages per PDF.") }

                if append, let document {
                    let copiedPages = try (0..<loaded.pageCount).map { index in
                        guard let page = loaded.page(at: index)?.copy() as? PDFPage else {
                            throw DocumentToolError.unreadable(url.lastPathComponent)
                        }
                        return page
                    }
                    for page in copiedPages { document.insert(page, at: document.pageCount) }
                    selectedPage = existingCount
                } else {
                    document = loaded
                    name = url.deletingPathExtension().lastPathComponent
                    selectedPage = 0
                }
                sourceBytes = existingBytes + data.count
                markUpdated()
            } catch {
                problem = error.localizedDescription
            }
        }
    }

    private func rotatePage() {
        guard let page = document?.page(at: selectedPage) else { return }
        page.rotation = (page.rotation + 90) % 360
        markUpdated()
    }

    private func movePage(by offset: Int) {
        guard let document, (0..<document.pageCount).contains(selectedPage + offset) else { return }
        document.exchangePage(at: selectedPage, withPageAt: selectedPage + offset)
        selectedPage += offset
        markUpdated()
    }

    private func removePage() {
        guard let document, document.pageCount > 1 else { return }
        document.removePage(at: selectedPage)
        selectedPage = min(selectedPage, document.pageCount - 1)
        markUpdated()
    }

    private func addNote() {
        let note = draftNote.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !note.isEmpty, let page = document?.page(at: selectedPage) else { return }
        let crop = page.bounds(for: .cropBox)
        let noteSize = min(24, crop.width, crop.height)
        guard noteSize > 0 else { return }
        let bounds = CGRect(x: crop.minX, y: crop.maxY - noteSize, width: noteSize, height: noteSize)
        let annotation = PDFAnnotation(bounds: bounds, forType: .text, withProperties: nil)
        annotation.contents = String(note.prefix(1_000))
        annotation.color = .systemYellow
        page.addAnnotation(annotation)
        markUpdated()
    }

    private func markUpdated() {
        revision += 1
        savedCopy = nil
    }

    private func export() {
        guard let document else { return }
        let title = name
        processing = true
        Task {
            defer { processing = false }
            do {
                // Run the document write on the same actor as the preview and PDFKit edits.
                await Task.yield()
                savedCopy = try DocumentFiles.withExportDirectory { folder in
                    let output = DocumentFiles.output(in: folder, name: "\(title) edited", extension: "pdf")
                    guard document.write(to: output) else { throw DocumentToolError.cannotExport }
                    return output
                }
            } catch {
                problem = error.localizedDescription
            }
        }
    }
}

private struct PDFPagePreview: UIViewRepresentable {
    let document: PDFDocument
    let index: Int

    func makeUIView(context: Context) -> PDFView {
        let view = PDFView()
        view.displayMode = .singlePage
        view.displayBox = .cropBox
        view.autoScales = true
        view.backgroundColor = .secondarySystemBackground
        view.document = document
        return view
    }

    func updateUIView(_ view: PDFView, context: Context) {
        if view.document !== document { view.document = document }
        if let page = document.page(at: index), view.currentPage !== page { view.go(to: page) }
    }
}

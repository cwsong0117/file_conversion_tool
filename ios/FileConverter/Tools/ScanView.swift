import AVFoundation
import SwiftUI
import VisionKit

struct ScanView: View {
    @State private var showingCamera = false
    @State private var saving = false
    @State private var output: URL?
    @State private var problem: String?

    var body: some View {
        List {
            Section {
                Button(action: openCamera) {
                    if saving {
                        HStack {
                            ProgressView()
                            Text("Creating PDF…")
                        }
                    } else {
                        Label("Scan documents", systemImage: "document.viewfinder")
                    }
                }
                .disabled(saving)
            } footer: {
                Text("Scan one or more pages with the camera. The pages are saved together as a PDF.")
            }
            DocumentOutputs(files: output.map { [$0] } ?? [])
        }
        .navigationTitle("Scan to PDF")
        .fullScreenCover(isPresented: $showingCamera) {
            DocumentCamera { result in
                showingCamera = false
                switch result {
                case .success(let scan?): save(scan)
                case .success(nil): break
                case .failure(let error): problem = error.localizedDescription
                }
            }
            .ignoresSafeArea()
        }
        .alert("Scanner unavailable", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK", role: .cancel) { problem = nil }
        } message: {
            Text(problem ?? "")
        }
    }

    private func openCamera() {
        guard VNDocumentCameraViewController.isSupported else {
            problem = "Document scanning requires a supported iPhone or iPad with a camera."
            return
        }
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .denied, .restricted:
            problem = "Allow camera access for File Converter in Settings to scan documents."
        default:
            showingCamera = true
        }
    }

    private func save(_ scan: VNDocumentCameraScan) {
        guard scan.pageCount > 0 else { return }
        saving = true
        Task {
            defer { saving = false }
            do {
                output = try await Task.detached(priority: .userInitiated) {
                    try DocumentFiles.withExportDirectory { directory in
                        let pdf = DocumentFiles.output(in: directory, name: "Document scan", extension: "pdf")
                        try DocumentFiles.writeImagePDF(to: pdf, pageCount: scan.pageCount) { index in
                            scan.imageOfPage(at: index)
                        }
                        return pdf
                    }
                }.value
            } catch {
                problem = error.localizedDescription
            }
        }
    }
}

private struct DocumentCamera: UIViewControllerRepresentable {
    let completion: (Result<VNDocumentCameraScan?, Error>) -> Void

    func makeUIViewController(context: Context) -> VNDocumentCameraViewController {
        let controller = VNDocumentCameraViewController()
        controller.delegate = context.coordinator
        return controller
    }

    func updateUIViewController(_ controller: VNDocumentCameraViewController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(completion: completion) }

    final class Coordinator: NSObject, VNDocumentCameraViewControllerDelegate {
        private let completion: (Result<VNDocumentCameraScan?, Error>) -> Void

        init(completion: @escaping (Result<VNDocumentCameraScan?, Error>) -> Void) { self.completion = completion }

        func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFinishWith scan: VNDocumentCameraScan) {
            completion(.success(scan))
        }

        func documentCameraViewControllerDidCancel(_ controller: VNDocumentCameraViewController) {
            completion(.success(nil))
        }

        func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFailWithError error: Error) {
            completion(.failure(error))
        }
    }
}

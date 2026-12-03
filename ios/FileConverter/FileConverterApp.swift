import SwiftUI

@main
struct FileConverterApp: App {
    @State private var adConsent = AdMobConsent()

    var body: some Scene {
        WindowGroup {
            HomeView(adConsent: adConsent)
                .tint(Color(red: 0.31, green: 0.27, blue: 0.90))
        }
    }
}

private enum Tool: String, CaseIterable, Identifiable {
    case convert, scan, idCard, pdf

    var id: Self { self }

    var title: String {
        switch self {
        case .convert: "Convert files"
        case .scan: "Scan to PDF"
        case .idCard: "ID card copy"
        case .pdf: "PDF tools"
        }
    }

    var detail: String {
        switch self {
        case .convert: "Images and PDFs"
        case .scan: "Capture pages with the camera"
        case .idCard: "Put both sides on one page"
        case .pdf: "Edit pages and save a copy"
        }
    }

    var icon: String {
        switch self {
        case .convert: "arrow.left.arrow.right"
        case .scan: "document.viewfinder"
        case .idCard: "person.text.rectangle"
        case .pdf: "doc.badge.gearshape"
        }
    }

    var color: Color {
        switch self {
        case .convert: .indigo
        case .scan: .teal
        case .idCard: .blue
        case .pdf: .purple
        }
    }
}

private struct HomeView: View {
    @Environment(\.scenePhase) private var scenePhase
    let adConsent: AdMobConsent
    @State private var path: [Tool] = []
    @State private var campaign: SponsorCampaign?
    @State private var networkBannerLoaded = false
    @State private var showingAdInformation = false
    @State private var showingPrivacyOptionsError = false

    private var adUnit: String? {
        path.isEmpty && campaign == nil ? adConsent.bannerID : nil
    }

    var body: some View {
        NavigationStack(path: $path) {
            List {
                Section {
                    ForEach(Tool.allCases) { tool in
                        NavigationLink(value: tool) {
                            toolLabel(tool)
                        }
                    }
                } header: {
                    Text("Tools")
                } footer: {
                    Label("Files are processed on this device.", systemImage: "lock.shield")
                }
            }
            .navigationTitle("File Converter")
            .navigationDestination(for: Tool.self) { tool in
                switch tool {
                case .convert: ConvertView()
                case .scan: ScanView()
                case .idCard: IDCardView()
                case .pdf: PDFToolsView()
                }
            }
            .toolbar {
                if AppLinks.privacyPolicy != nil || adConsent.privacyOptionsRequired || networkBannerLoaded {
                    ToolbarItem(placement: .topBarTrailing) { privacyMenu }
                }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if path.isEmpty, let campaign {
                    SponsorBanner(campaign: campaign)
                } else if let adUnit {
                    AdMobBanner(unitID: adUnit, loaded: $networkBannerLoaded)
                        .frame(width: 320, height: networkBannerLoaded ? 50 : 0)
                        .clipped()
                        .allowsHitTesting(networkBannerLoaded)
                        .accessibilityHidden(!networkBannerLoaded)
                        .padding(.vertical, networkBannerLoaded ? 4 : 0)
                        .frame(maxWidth: .infinity)
                        .background {
                            if networkBannerLoaded { Rectangle().fill(.regularMaterial) }
                        }
                        .overlay(alignment: .top) { if networkBannerLoaded { Divider() } }
                }
            }
        }
        .onChange(of: adUnit) { _, _ in networkBannerLoaded = false }
        .task(id: path.isEmpty && scenePhase == .active) {
            guard path.isEmpty, scenePhase == .active else { return }
            let refreshed = await SponsorCampaign.load()
            guard !Task.isCancelled else { return }
            campaign = refreshed
            if refreshed == nil { await adConsent.prepareForHome() }
        }
        .alert("About these ads", isPresented: $showingAdInformation) {
            Button("OK", role: .cancel) {}
        } message: {
            Text("File Converter requests non-personalized ads. General context, such as the app and approximate location from your internet connection, may affect the ads you see. Your files and scans are processed on this device.")
        }
        .alert("Ad privacy options unavailable", isPresented: $showingPrivacyOptionsError) {
            Button("OK", role: .cancel) {}
        } message: {
            Text("Please try again when you’re connected to the internet.")
        }
    }

    private var privacyMenu: some View {
        Menu("Advertising and privacy", systemImage: "ellipsis.circle") {
            if let privacy = AppLinks.privacyPolicy {
                Link("Privacy policy", destination: privacy)
            }
            if adConsent.privacyOptionsRequired {
                Button("Ad privacy options") {
                    Task {
                        do {
                            try await adConsent.presentPrivacyOptions()
                        } catch {
                            showingPrivacyOptionsError = true
                        }
                    }
                }
            }
            if adUnit != nil, networkBannerLoaded {
                Button("About these ads") { showingAdInformation = true }
                if let report = AppLinks.adReport { Link("Report ad", destination: report) }
            }
        }
    }

    private func toolLabel(_ tool: Tool) -> some View {
        HStack(spacing: 14) {
            Image(systemName: tool.icon)
                .font(.system(size: 19, weight: .semibold))
                .frame(width: 42, height: 42)
                .foregroundStyle(tool.color)
                .background(tool.color.opacity(0.14), in: .rect(cornerRadius: 11))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(tool.title)
                    .foregroundStyle(.primary)
                    .font(.headline)
                Text(tool.detail)
                    .foregroundStyle(.secondary)
                    .font(.subheadline)
            }
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
    }
}

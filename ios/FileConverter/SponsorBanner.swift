import Foundation
import SwiftUI

enum AppLinks {
    static let privacyPolicy = configuredURL("PrivacyPolicyURL")
    static let sponsorConfig = configuredURL("SponsorConfigURL")
    static let adReport = configuredURL("AdReportURL")

    static func httpsURL(_ value: String) -> URL? {
        guard let components = URLComponents(string: value),
              components.scheme?.lowercased() == "https",
              let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil else { return nil }
        return components.url
    }

    private static func configuredURL(_ key: String) -> URL? {
        guard let value = Bundle.main.object(forInfoDictionaryKey: key) as? String else { return nil }
        return httpsURL(value)
    }
}

struct SponsorCampaign {
    let label: String
    let url: URL
    let reportURL: URL

    private struct Configuration: Decodable {
        let enabled: Bool
        let label: String?
        let url: String?
        let reportUrl: String?
    }

    static func load() async -> SponsorCampaign? {
        guard let url = AppLinks.sponsorConfig, AppLinks.privacyPolicy != nil else { return nil }

        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false
        configuration.urlCache = nil
        configuration.timeoutIntervalForRequest = 5
        configuration.timeoutIntervalForResource = 7
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }

        do {
            let (bytes, response) = try await session.bytes(from: url)
            guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode),
                  http.url?.scheme == "https", response.expectedContentLength <= 8_192 else { return nil }

            var data = Data()
            for try await byte in bytes {
                guard data.count < 8_192 else { return nil }
                data.append(byte)
            }

            let config = try JSONDecoder().decode(Configuration.self, from: data)
            guard config.enabled,
                  let label = config.label?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !label.isEmpty, label.utf16.count <= 90,
                  let destination = config.url.flatMap(AppLinks.httpsURL),
                  let report = config.reportUrl.flatMap(AppLinks.httpsURL) ?? AppLinks.adReport else { return nil }
            return SponsorCampaign(label: label, url: destination, reportURL: report)
        } catch {
            return nil
        }
    }
}

struct SponsorBanner: View {
    let campaign: SponsorCampaign

    var body: some View {
        HStack(spacing: 12) {
            Link(destination: campaign.url) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Sponsored")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                    Text(campaign.label)
                        .font(.subheadline.weight(.semibold))
                        .lineLimit(1)
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            Link("Report ad", destination: campaign.reportURL)
                .font(.caption)
                .frame(minHeight: 44)
        }
        .padding(.horizontal, 18)
        .background(.regularMaterial, ignoresSafeAreaEdges: .bottom)
        .overlay(alignment: .top) { Divider() }
    }
}

import Foundation
import GoogleMobileAds
import Observation
import SwiftUI
import UserMessagingPlatform

private enum AdMobSettings {
    static let samplePublisher = "ca-app-pub-3940256099942544"

    static var sampleAds: Bool {
        #if DEBUG
        Bundle.main.object(forInfoDictionaryKey: "AdsTestMode") as? String == "YES"
        #else
        false
        #endif
    }

    static var bannerID: String? {
        #if DEBUG
        return sampleAds ? "\(samplePublisher)/2934735716" : nil
        #else
        guard AppLinks.privacyPolicy != nil, AppLinks.adReport != nil,
              let app = Bundle.main.object(forInfoDictionaryKey: "GADApplicationIdentifier") as? String,
              let unit = Bundle.main.object(forInfoDictionaryKey: "AdMobBannerID") as? String,
              app.range(of: #"^ca-app-pub-[0-9]{16}~[0-9]{10}$"#, options: .regularExpression) != nil,
              unit.range(of: #"^ca-app-pub-[0-9]{16}/[0-9]{10}$"#, options: .regularExpression) != nil,
              let publisher = app.split(separator: "~").first, publisher != samplePublisher,
              unit.split(separator: "/").first == publisher else { return nil }
        return unit
        #endif
    }
}

@MainActor
@Observable
final class AdMobConsent {
    private(set) var bannerID: String?
    private(set) var privacyOptionsRequired = false
    private var updateTask: Task<Bool, Never>?
    private var presentingForm = false
    private var started = false

    func prepareForHome() async {
        guard let unit = AdMobSettings.bannerID else { return }
        if AdMobSettings.sampleAds {
            allowBanner(unit)
            return
        }

        let consent = ConsentInformation.shared
        let update = updateTask ?? Task {
            do {
                try await consent.requestConsentInfoUpdate(with: RequestParameters())
                return true
            } catch {
                updateTask = nil
                return false
            }
        }
        updateTask = update

        let updated = await update.value
        privacyOptionsRequired = consent.privacyOptionsRequirementStatus == .required
        guard updated else {
            bannerID = nil
            return
        }
        guard !Task.isCancelled, !presentingForm else { return }

        if consent.consentStatus == .required {
            bannerID = nil
            do {
                let form = try await ConsentForm.load()
                guard !Task.isCancelled, !presentingForm,
                      consent.consentStatus == .required else { return }
                presentingForm = true
                defer { presentingForm = false }
                try await form.present(from: nil)
            } catch {
                return
            }
        }
        publishConsent(for: unit)
    }

    func presentPrivacyOptions() async throws {
        guard let unit = AdMobSettings.bannerID, privacyOptionsRequired, !presentingForm else { return }
        presentingForm = true
        bannerID = nil
        defer {
            presentingForm = false
            publishConsent(for: unit)
        }
        try await ConsentForm.presentPrivacyOptionsForm(from: nil)
    }

    private func publishConsent(for unit: String) {
        let consent = ConsentInformation.shared
        privacyOptionsRequired = consent.privacyOptionsRequirementStatus == .required
        if consent.canRequestAds {
            allowBanner(unit)
        } else {
            bannerID = nil
        }
    }

    private func allowBanner(_ unit: String) {
        if !started {
            started = true
            let ads = MobileAds.shared
            ads.requestConfiguration.maxAdContentRating = GADMaxAdContentRating.general
            ads.requestConfiguration.publisherPrivacyPersonalizationState = .disabled
            ads.requestConfiguration.coarseLocationCollectionEnabled = false
            ads.requestConfiguration.setPublisherFirstPartyIDEnabled(false)
            ads.start()
        }
        bannerID = unit
    }
}

struct AdMobBanner: UIViewRepresentable {
    let unitID: String
    @Binding var loaded: Bool

    func makeUIView(context: Context) -> BannerView {
        let banner = BannerView(adSize: AdSizeBanner)
        banner.adUnitID = unitID
        banner.delegate = context.coordinator
        banner.load(Request())
        return banner
    }

    func updateUIView(_ banner: BannerView, context: Context) {}

    static func dismantleUIView(_ banner: BannerView, coordinator: Coordinator) {
        banner.delegate = nil
    }

    func makeCoordinator() -> Coordinator { Coordinator(loaded: $loaded) }

    final class Coordinator: NSObject, BannerViewDelegate {
        @Binding private var loaded: Bool

        init(loaded: Binding<Bool>) { _loaded = loaded }

        func bannerViewDidReceiveAd(_ bannerView: BannerView) { loaded = true }

        func bannerView(_ bannerView: BannerView, didFailToReceiveAdWithError error: Error) { loaded = false }
    }
}

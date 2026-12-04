# Marketplace release and ad payouts

File Converter is free on iOS and Google Play, including their PDF editing tools. The marketplace builds have one small banner at the bottom of Home. An enabled direct sponsorship takes the slot first. Otherwise, AdMob can fill the slot when configured and permitted by the user's ad privacy choices. Conversion, scanning, ID copies, and PDF editing work whether a banner is available or not. The Android `offline` build has no ads or internet permission.

## Get paid for ads

1. Create or sign in to your own [AdMob account](https://admob.google.com/). Complete the **Payments** profile with the legal name and address of the person or business receiving the money. Submit the tax information Google requests and complete identity and address verification when prompted. [AdMob payout setup](https://support.google.com/admob/answer/3001017)
2. Once your finalized earnings reach the payment-method selection threshold, open **Payments → How you get paid → Add payment method**. Select an available bank or wire option and enter the receiving account details. For a Malaysian payment address, check the methods shown in your AdMob account. Google's AdSense payment table lists wire transfers for Malaysia. If a wire is available, confirm the receiving currency and any fees with your bank. [AdMob payment methods](https://support.google.com/admob/answer/2772229) · [Google country table](https://support.google.com/admob/answer/1714397)
3. Advertisers pay through Google's network and Google credits eligible ad earnings to your AdMob balance. Google finalizes earnings monthly and generally issues payouts around the 21st when your finalized balance meets the threshold and there are no payment holds. A USD payments account has a US$100 payout threshold. A balance below the threshold carries forward. Track finalized earnings and deposits in **Payments → Transactions**. [Thresholds by currency](https://support.google.com/admob/answer/2772208) · [Monthly payment cycle](https://support.google.com/admob/answer/2772140)

AdMob pays for eligible ad activity. Installs and test ads create no ad revenue. Apple and Google Play distribute the free app. Bank details belong in AdMob's payment dashboard, and the app uses only the public ad identifiers. For direct sponsorship, agree on the placement and price, invoice the sponsor yourself, and reconcile that payment separately from AdMob. [AdMob test ads](https://developers.google.com/admob/android/next-gen/test-ads) · [Direct-sold ad campaigns](https://support.google.com/admob/answer/6162747)

## Configure ads and verify the apps

1. Add an Android app and an iOS app in AdMob. Create one banner ad unit for each. Copy each AdMob app ID, which contains `~`, and the corresponding banner ad unit ID, which contains `/`. Use the IDs issued for your account in release builds. Keep ads disabled while the production values are unavailable. [Set up an AdMob app](https://support.google.com/admob/answer/9989980) · [Create a banner ad unit](https://support.google.com/admob/answer/7311346)
2. In AdMob **Privacy & messaging**, publish the messages required for the regions you serve. The apps request non-personalized AdMob ads after Google's User Messaging Platform permits an ad request. They expose ad privacy options when the SDK requires them. The iOS build uses no App Tracking Transparency prompt. If the ad setup later uses cross-app tracking, review Apple's permission and disclosure rules before enabling it. [Android consent](https://developers.google.com/admob/android/next-gen/privacy) · [iOS consent](https://developers.google.com/admob/ios/privacy) · [Apple tracking rules](https://developer.apple.com/app-store/user-privacy-and-data-use/)
3. On the public website linked from your store listings, publish the exact personalized `app-ads.txt` line from AdMob under **Apps → View all apps → app-ads.txt → How to set up app-ads.txt**. The Google entry includes `google.com, pub-<your publisher ID>, DIRECT` and may include a fourth certification field. Use the unmodified account-specific snippet. Put it at the site's root at `/app-ads.txt` and confirm it opens without signing in. In Play Console set the developer website under store listing contact details. In App Store Connect set the marketing URL. [Publish app-ads.txt](https://support.google.com/admob/answer/9363762)
4. When each app is listed, link its exact store listing in AdMob, check that `app-ads.txt` is verified, and wait for the app readiness review. Full ad serving depends on verification and approval. [App verification](https://support.google.com/admob/answer/14538460) · [AdMob readiness](https://support.google.com/admob/answer/10564477)

## Build settings

The website in [website/](../website/README.md) already has the three pages the apps need: `privacy.html` (privacy policy), `report-ad.html` (how to report an ad) and `sponsor.json` (the direct sponsor message, off until you turn it on). Once the site is online, put its address in **one setting per app**, without `https://`:

- **Android:** `WEBSITE_ADDRESS=example.com` in [android/gradle.properties](../android/gradle.properties)
- **iOS:** `WEBSITE_ADDRESS = example.com` in [ReleaseSettings.xcconfig](../ios/ReleaseSettings.xcconfig)

The apps then use `https://<address>/privacy.html`, `/report-ad.html` and `/sponsor.json`. Without an address they show no banner at all. Review the privacy policy before you publish: it describes what the apps and Google's ad SDK do, and gives the contact e-mail.

| Setting | Value |
| --- | --- |
| `WEBSITE_ADDRESS` | Your website, without `https://`; sets the three URLs below |
| `ADMOB_APP_ID` | App ID from AdMob for this platform |
| `ADMOB_BANNER_ID` | Banner ad unit ID from AdMob for this platform |
| `PRIVACY_POLICY_URL` | Public privacy policy (only to use a page other than `privacy.html`) |
| `AD_REPORT_URL` | Ad reporting page (only to use a page other than `report-ad.html`) |
| `SPONSOR_CONFIG_URL` | Direct sponsor JSON (only to use a file other than `sponsor.json`) |

- **iOS.** Enter these values in [ReleaseSettings.xcconfig](../ios/ReleaseSettings.xcconfig). Write a full URL as `https:$(URL_SLASH)$(URL_SLASH)example.com/privacy` so Xcode preserves both slashes. On a Mac, open `ios/FileConverter.xcodeproj` with Xcode 26 or later and the iOS 26 SDK or later. Resolve the Google Mobile Ads and User Messaging Platform packages, choose your signing team, and archive for App Store Connect. The bundle ID is `com.fileconversiontool.app` and the deployment target is iOS 17 or later. [Apple SDK requirements](https://developer.apple.com/news/upcoming-requirements/?id=04282026a)
- **Android.** Supply the values as Gradle properties for the `play` flavor. From `android/`, run `.\gradlew.bat bundlePlayRelease` with your `android/keystore.properties` upload signing setup. For example, use `-PADMOB_APP_ID=… -PADMOB_BANNER_ID=…`; the website pages come from `WEBSITE_ADDRESS` in `gradle.properties` (or pass `-PWEBSITE_ADDRESS=example.com`). The Google Play app ID is `com.fileconversiontool.app` and the release targets API 36. Use `.\gradlew.bat assembleOfflineRelease` for the direct-download edition. [Play signing](https://support.google.com/googleplay/android-developer/answer/9842756) · [Target API requirement](https://support.google.com/googleplay/android-developer/answer/11926878)

## Update a direct sponsor remotely

The sponsor message lives in [website/src/sponsor.json](../website/src/sponsor.json). To put up a new one, change the file, then rebuild and upload the website (`node website/build.mjs`), or edit `sponsor.json` directly in your web host's dashboard. No app update is needed: the apps read the file each time the home screen opens. The site serves it with `Cache-Control: no-cache` (see `website/src/_headers`) so changes show up right away. Keep publishing access private. Set `enabled` to `false` to remove the sponsor; eligible AdMob traffic can then use the banner slot.

```json
{
  "enabled": true,
  "label": "Example Sponsor – 10% off printing",
  "url": "https://sponsor.example/offer"
}
```

The label is plain text of up to 90 characters, shown under the word "Sponsored"; tapping it opens `url`, which must start with `https://`. The banner's **Report ad** button opens the site's `report-ad.html` unless you add a `"reportUrl"` with another HTTPS address. The banner request carries no file contents, filenames, scans, or ID images. Include ordinary request logs, SDK data use, and linked advertiser pages in the privacy policy. Manage automated ads using AdMob's built-in blocking controls and review center. A hosting dashboard is sufficient for changing a single direct banner. [AdMob Ad Review Center](https://support.google.com/admob/answer/3500242)

## Test and submit

1. Publish the privacy policy in the app and both store listings. Complete **App Privacy** in App Store Connect and **Contains ads** and **Data safety** in Play Console. Base the answers on your build, including Google's SDK data collection and sharing, even though the app processes documents on the device. Check that each ad can be reported from the app and that the ad content fits the age rating. [Apple review guidelines](https://developer.apple.com/app-store/review/guidelines/) · [Apple App Privacy](https://developer.apple.com/app-store/app-privacy-details/) · [iOS SDK disclosure](https://developers.google.com/admob/ios/privacy/data-disclosure) · [Play app declarations](https://support.google.com/googleplay/android-developer/answer/9859455) · [Android SDK disclosure](https://developers.google.com/admob/android/next-gen/privacy/play-data-disclosure)
2. Test ads before publishing. Configure the privacy and reporting URLs. On Android run `.\gradlew.bat assemblePlayDebug -PADS_TEST_MODE=true` for Google's test IDs. On iOS set `ADS_TEST_MODE = YES` for a Debug build only. Keep test mode off for release and use AdMob test devices when exercising production ad units. Check that the banner is limited to Home, behaves when consent is required or denied, and has working report and privacy links. Never click your own live ads. Demo ads and ads on registered test devices generate no earnings or payout. [Android test ads](https://developers.google.com/admob/android/next-gen/test-ads) · [iOS test ads](https://developers.google.com/admob/ios/test-ads)
3. Test a signed release on a device through TestFlight and a Play testing track. Verify that conversion, scanning, ID copy and PDF editing remain available with no network, with consent declined, and with the ad slot empty. Personal Play Console accounts created after 13 November 2023 generally need 12 testers opted in continuously for 14 days before requesting production access. Store distribution still requires developer accounts and signing. The Apple Developer Program fee is US$99 per year, or local pricing where available, and Play Console registration is US$25 one time. [TestFlight](https://developer.apple.com/testflight/) · [Apple enrollment](https://developer.apple.com/help/account/membership/program-enrollment/) · [Play enrollment](https://support.google.com/googleplay/android-developer/answer/6112435) · [Play testing](https://support.google.com/googleplay/android-developer/answer/14151465)
4. Review the [repository license](../LICENSE), dependency notices, and your distribution rights before submitting. AGPLv3 permits monetization and has obligations when distributing covered software, including how corresponding source is provided. [GNU AGPLv3](https://www.gnu.org/licenses/agpl-3.0.html)

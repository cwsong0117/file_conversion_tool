# File Conversion Tool download website

From the project root, install the website dependency and build the site. In PowerShell, use `npm.cmd` in place of `npm` if script execution is disabled.

```sh
npm ci --prefix website --omit=optional
node website/build.mjs
python -m http.server 8000 --bind 127.0.0.1 --directory website/dist
```

Open `http://localhost:8000`. The build includes the installers and checksums that exist in `dist/` and `android/release/`.

## Convert in the browser

Open **Convert online** to convert images, PDFs, CSV tables, or JSON data. The page processes files locally and creates regular browser downloads. It accepts one input group per batch. Image conversion saves the first frame of animated images. PDF text extraction uses selectable text, and PDF page images are limited to 20 pages per batch. Use the HTTP server above for PDF conversion when testing locally so the browser can load the PDF.js worker.

The build packages the pinned PDF.js library, worker, and supporting resources from the installed dependency. It includes the library and resource licenses under `vendor/pdfjs/`. The browser fetches those site assets and reads user-selected PDFs from memory.

CSV export prefixes formula-like text with an apostrophe by default, including column names. Users who need the original text can clear **Prefix formula-like text** before converting.

Build the Linux archive with `python packaging/linux/build_source.py` before building the site. See the [Linux installation guide](../docs/LINUX.md) and [marketplace release guide](../docs/MARKETPLACE_RELEASE.md) for release prerequisites.

## Installer storage

Keep small installers in the hosted static downloads folder. For larger installers, such as the Windows setup file, use object storage or a release asset host and set the version’s HTTPS `url` in `release-catalog.json`. The catalog stores the download link, version, file size, and SHA-256 checksum. A database is optional for features such as managing releases from an admin dashboard. The browser converter needs neither a database nor file storage on the server.

Update `release-catalog.json` to add versions or to set the official listing links under `channels`. The site offers only the two newest Windows installers and Android APKs: when you add one, remove the oldest. Each listing has a platform key, an HTTPS `url`, and a display `label`. Set `sha256` to the digest of the final published file for every installer hosted elsewhere. Use `bytes` for its size if the installer is absent from the build workspace.

For static Sites hosting, run `node website/build.mjs --hosted --output <staging-checkout>/dist` with a fresh staging path. Installers over the 25 MiB static file limit only appear as downloadable if a release URL is configured. Each published App Store or Google Play link should point to the actual listing. [Cloudflare static asset limit](https://developers.cloudflare.com/workers/platform/limits/#static-assets)

Keep each public binary release linked to its corresponding source and license when publishing under the project’s AGPLv3 license.

## Pages the mobile apps use

The Google Play and App Store editions read three files from this site once its address is set as
`WEBSITE_ADDRESS` in the apps (see the [marketplace release guide](../docs/MARKETPLACE_RELEASE.md#build-settings)):

* `privacy.html`: the privacy policy, also linked from every page's footer. Review it before publishing.
* `report-ad.html`: tells people how to report an inappropriate ad (by e-mail).
* `sponsor.json`: the direct sponsor message. It ships turned off (`"enabled": false`). Change it and
  upload the site again to put up a new sponsor; the apps pick it up the next time the home screen opens.

## Search engines

`robots.txt` and `sitemap.xml` in `src/` contain the live address, `https://file-conversion-tool.pages.dev`. Change both if the site moves to another address, and add new pages to `sitemap.xml`. Cloudflare Pages shows `404.html` for any missing address.

## AdMob developer website

For the mobile apps, copy your account’s `app-ads.txt` entry from AdMob to `website/src/app-ads.txt`. The site build copies that file to the root of the deployed site. Use the same public website in the Google Play developer website field and the App Store marketing URL. Confirm that `/app-ads.txt` opens without a sign-in so Google can verify it. [AdMob verification instructions](https://support.google.com/admob/answer/9363762)

## Checks before public release

Verify that the deployed HTML and `vendor/pdfjs/pdf.worker.min.mjs` responses carry the security headers defined in `src/_headers`. The converter also applies its content policy from HTML so it works on hosts that don’t support `_headers`. [Static asset headers](https://developers.cloudflare.com/workers/static-assets/headers/)

Sign and timestamp the Windows executables and installer with your publisher certificate before distributing the Windows edition publicly. Verify the signed files before recording their checksums. Keep the existing release key for Android APK updates and verify the signature and checksum of each final package. [Windows signing](https://learn.microsoft.com/en-us/windows/win32/seccrypto/using-signtool-to-sign-a-file)

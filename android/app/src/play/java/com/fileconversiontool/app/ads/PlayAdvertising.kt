package com.fileconversiontool.app.ads

import android.app.Activity
import android.os.Bundle
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.viewmodel.compose.viewModel
import com.fileconversiontool.app.BuildConfig
import com.google.android.libraries.ads.mobile.sdk.banner.AdSize
import com.google.android.libraries.ads.mobile.sdk.banner.AdView
import com.google.android.libraries.ads.mobile.sdk.banner.BannerAd
import com.google.android.libraries.ads.mobile.sdk.banner.BannerAdRequest
import com.google.android.libraries.ads.mobile.sdk.common.AdLoadCallback
import com.google.android.libraries.ads.mobile.sdk.common.LoadAdError

@Composable
internal fun HomeAdvertisement(activity: Activity, onOpenLink: (String) -> Unit) {
    if (LocalInspectionMode.current || privacyPolicyUrl == null) return
    var sponsor by remember { mutableStateOf<Sponsor?>(null) }
    var sponsorResolved by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        sponsor = fetchSponsor(BuildConfig.SPONSOR_CONFIG_URL, networkAdReportUrl)
        sponsorResolved = true
    }
    if (!sponsorResolved) return
    val directSponsor = sponsor
    if (directSponsor != null) {
        SponsorBanner(directSponsor, onOpenLink)
    } else {
        val reportUrl = networkAdReportUrl ?: return
        val consent: AdConsent = viewModel()
        if (consent.configured) NetworkBannerSlot(activity, consent, { onOpenLink(reportUrl) })
    }
}

@Composable
internal fun AdvertisingSettings(activity: Activity, onOpenLink: (String) -> Unit, onMessage: (String) -> Unit) {
    val policy = privacyPolicyUrl ?: return
    TextButton(onClick = { onOpenLink(policy) }) { Text("Privacy policy") }
    val consent: AdConsent = viewModel()
    if (consent.privacyOptionsRequired) {
        TextButton(
            onClick = { consent.showPrivacyOptions(activity, onMessage) },
            enabled = !consent.showingPrivacyOptions,
        ) { Text("Ad privacy settings") }
    }
}

@Composable
private fun SponsorBanner(sponsor: Sponsor, onOpenLink: (String) -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surfaceContainer, tonalElevation = 2.dp) {
        Row(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(
                Modifier.weight(1f).heightIn(min = 48.dp)
                    .clickable(role = Role.Button, onClick = { onOpenLink(sponsor.url) })
                    .padding(horizontal = 4.dp, vertical = 4.dp),
                verticalArrangement = Arrangement.Center,
            ) {
                Text("Sponsored", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(sponsor.label, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            TextButton(onClick = { onOpenLink(sponsor.reportUrl) }) { Text("Report ad") }
        }
    }
}

@Composable
private fun NetworkBannerSlot(activity: Activity, consent: AdConsent, onReport: () -> Unit) {
    // On very short windows, retain the full height for the Home actions.
    if (LocalConfiguration.current.screenHeightDp < 400) return
    var resumed by remember(activity) { mutableStateOf(false) }
    LifecycleResumeEffect(activity) {
        resumed = true
        onPauseOrDispose { resumed = false }
    }
    LaunchedEffect(activity, resumed, consent.step) {
        if (resumed) when (consent.step) {
            ConsentStep.UNCHECKED -> consent.requestConsentUpdate(activity)
            ConsentStep.NEEDS_FORM -> consent.resolveConsentForm(activity)
            else -> Unit
        }
    }
    if (!consent.bannerAllowed) return
    var started by remember(activity) { mutableStateOf(false) }
    LaunchedEffect(resumed) { if (resumed) started = true }
    if (!started) return

    BoxWithConstraints(
        Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)),
        contentAlignment = Alignment.BottomCenter,
    ) {
        val width = maxWidth.value.toInt().coerceAtMost(400)
        if (width >= 240) {
            val adSize = remember(activity, width) { AdSize.getCurrentOrientationAnchoredAdaptiveBannerAdSize(activity, width) }
            if (adSize.height in 1..72) CompactBanner(activity, adSize, onReport)
        }
    }
}

@Composable
private fun CompactBanner(activity: Activity, adSize: AdSize, onReport: () -> Unit) {
    val adView = remember(activity, adSize) { AdView(activity) }
    var loaded by remember(adView) { mutableStateOf(false) }
    DisposableEffect(adView) {
        var active = true
        val builder = BannerAdRequest.Builder(BuildConfig.ADMOB_BANNER_ID, adSize)
        builder.setGoogleExtrasBundle(Bundle().apply { putString("npa", "1") })
        try {
            adView.loadAd(builder.build(), object : AdLoadCallback<BannerAd> {
                override fun onAdLoaded(ad: BannerAd) {
                    activity.runOnUiThread { if (active) loaded = true }
                }

                override fun onAdFailedToLoad(adError: LoadAdError) {
                    activity.runOnUiThread {
                        if (active) {
                            active = false
                            loaded = false
                            adView.destroy()
                        }
                    }
                }
            })
        } catch (_: RuntimeException) {
            loaded = false
        }
        onDispose {
            if (active) {
                active = false
                adView.destroy()
            }
        }
    }
    if (loaded) {
        Surface(color = MaterialTheme.colorScheme.surfaceContainer, tonalElevation = 2.dp) {
            Column(Modifier.fillMaxWidth().navigationBarsPadding(), horizontalAlignment = Alignment.CenterHorizontally) {
                AndroidView(modifier = Modifier.size(adSize.width.dp, adSize.height.dp), factory = { adView })
                TextButton(onClick = onReport) { Text("Report ad", style = MaterialTheme.typography.labelSmall) }
            }
        }
    }
}

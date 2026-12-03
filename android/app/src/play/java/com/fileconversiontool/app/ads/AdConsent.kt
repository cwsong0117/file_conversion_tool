package com.fileconversiontool.app.ads

import android.app.Activity
import android.app.Application
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.fileconversiontool.app.BuildConfig
import com.google.android.libraries.ads.mobile.sdk.MobileAds
import com.google.android.libraries.ads.mobile.sdk.initialization.InitializationConfig
import com.google.android.ump.ConsentInformation
import com.google.android.ump.ConsentRequestParameters
import com.google.android.ump.UserMessagingPlatform
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal val privacyPolicyUrl = httpsAddress(BuildConfig.PRIVACY_POLICY_URL)?.toString()
internal val networkAdReportUrl = httpsAddress(BuildConfig.AD_REPORT_URL)?.toString()

internal enum class ConsentStep { UNCHECKED, CHECKING, NEEDS_FORM, SHOWING_FORM, COMPLETE }

internal class AdConsent(application: Application) : AndroidViewModel(application) {
    val configured = BuildConfig.ADMOB_APP_ID.isNotEmpty() && BuildConfig.ADMOB_BANNER_ID.isNotEmpty() &&
        privacyPolicyUrl != null && networkAdReportUrl != null

    private val consent by lazy { UserMessagingPlatform.getConsentInformation(application) }
    private var initializationStarted = false
    private var initialized by mutableStateOf(false)
    private var consentAllowsAds by mutableStateOf(false)

    var step by mutableStateOf(ConsentStep.UNCHECKED)
        private set
    var privacyOptionsRequired by mutableStateOf(configured && privacyRequired())
        private set
    var showingPrivacyOptions by mutableStateOf(false)
        private set
    val bannerAllowed get() = initialized && consentAllowsAds && !showingPrivacyOptions

    fun requestConsentUpdate(activity: Activity) {
        if (!configured || step != ConsentStep.UNCHECKED) return
        step = ConsentStep.CHECKING
        consent.requestConsentInfoUpdate(
            activity,
            ConsentRequestParameters.Builder().build(),
            {
                privacyOptionsRequired = privacyRequired()
                step = ConsentStep.NEEDS_FORM
            },
            {
                step = ConsentStep.COMPLETE
                updateEligibility()
            },
        )
    }

    fun resolveConsentForm(activity: Activity) {
        if (step != ConsentStep.NEEDS_FORM || showingPrivacyOptions) return
        step = ConsentStep.SHOWING_FORM
        UserMessagingPlatform.loadAndShowConsentFormIfRequired(activity) {
            step = ConsentStep.COMPLETE
            updateEligibility()
        }
    }

    fun showPrivacyOptions(activity: Activity, onMessage: (String) -> Unit) {
        if (!privacyOptionsRequired || showingPrivacyOptions) return
        showingPrivacyOptions = true
        UserMessagingPlatform.showPrivacyOptionsForm(activity) { error ->
            showingPrivacyOptions = false
            updateEligibility()
            if (error != null) onMessage("Ad privacy settings are temporarily unavailable")
        }
    }

    private fun privacyRequired() =
        consent.privacyOptionsRequirementStatus == ConsentInformation.PrivacyOptionsRequirementStatus.REQUIRED

    private fun updateEligibility() {
        privacyOptionsRequired = privacyRequired()
        // UMP checks the current or stored consent state, including after a network failure.
        consentAllowsAds = consent.canRequestAds()
        if (!consentAllowsAds || initializationStarted) return
        initializationStarted = true
        viewModelScope.launch {
            initialized = withContext(Dispatchers.IO) {
                try {
                    MobileAds.initialize(getApplication<Application>(), InitializationConfig.Builder(BuildConfig.ADMOB_APP_ID).build())
                    MobileAds.isInitialized
                } catch (_: RuntimeException) {
                    false
                }
            }
        }
    }
}

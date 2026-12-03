package com.fileconversiontool.app.ads

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.URI
import java.net.URISyntaxException
import javax.net.ssl.HttpsURLConnection
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject

private const val MAX_RESPONSE_BYTES = 8_192

internal data class Sponsor(val label: String, val url: String, val reportUrl: String)

internal fun httpsAddress(value: String): URI? = try {
    val uri = URI(value)
    uri.takeIf {
        it.scheme.equals("https", ignoreCase = true) && !it.host.isNullOrBlank() && it.userInfo == null &&
            (it.port == -1 || it.port in 1..65_535)
    }
} catch (_: URISyntaxException) {
    null
}

internal fun parseSponsor(body: String, reportFallback: String? = null): Sponsor? = try {
    val config = JSONObject(body)
    val label = (config.opt("label") as? String)?.trim().orEmpty()
    val url = (config.opt("url") as? String)?.let(::httpsAddress)
    val reportUrl = (config.opt("reportUrl") as? String)?.let(::httpsAddress) ?: reportFallback?.let(::httpsAddress)
    if (config.opt("enabled") == true && label.length in 1..90 && label.none(Char::isISOControl) && url != null && reportUrl != null) {
        Sponsor(label, url.toString(), reportUrl.toString())
    } else null
} catch (_: JSONException) {
    null
}

internal suspend fun fetchSponsor(configUrl: String, reportFallback: String?): Sponsor? = withContext(Dispatchers.IO) {
    val address = httpsAddress(configUrl) ?: return@withContext null
    try {
        val connection = address.toURL().openConnection() as HttpsURLConnection
        try {
            connection.connectTimeout = 4_000
            connection.readTimeout = 3_000
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            connection.setRequestProperty("User-Agent", "File Converter")
            val deadline = System.nanoTime() + 8_000_000_000L
            if (connection.responseCode != 200 || connection.contentLength > MAX_RESPONSE_BYTES) return@withContext null
            val body = ByteArrayOutputStream()
            connection.inputStream.use { input ->
                val buffer = ByteArray(1_024)
                while (true) {
                    if (System.nanoTime() > deadline) return@withContext null
                    val count = input.read(buffer)
                    if (count == -1) break
                    if (body.size() + count > MAX_RESPONSE_BYTES) return@withContext null
                    body.write(buffer, 0, count)
                }
            }
            parseSponsor(body.toString(Charsets.UTF_8.name()), reportFallback)
        } finally {
            connection.disconnect()
        }
    } catch (_: IOException) {
        null
    }
}

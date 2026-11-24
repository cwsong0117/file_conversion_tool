package com.fileconversiontool.app.ui

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.platform.LocalContext
import com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions
import com.google.mlkit.vision.documentscanner.GmsDocumentScanning
import com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult

fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

/**
 * Google's ML Kit document scanner: camera capture with automatic edge detection, cropping and
 * perspective correction (also lets the user import from the gallery). Runs inside Google Play
 * services, so the app itself needs no camera permission.
 */
@Composable
fun rememberDocumentScanner(pageLimit: Int, wantPdf: Boolean, onResult: (List<Uri>, Uri?) -> Unit, onError: (String) -> Unit): () -> Unit {
    val context = LocalContext.current
    val result by rememberUpdatedState(onResult)
    val error by rememberUpdatedState(onError)
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { res ->
        if (res.resultCode == Activity.RESULT_OK) {
            val scan = GmsDocumentScanningResult.fromActivityResultIntent(res.data)
            result(scan?.pages?.map { it.imageUri }.orEmpty(), scan?.pdf?.uri)
        }
    }
    return remember(pageLimit, wantPdf, context) {
        {
            val activity = context.findActivity()
            if (activity == null) {
                error("The scanner could not be started.")
            } else {
                val builder = GmsDocumentScannerOptions.Builder()
                    .setGalleryImportAllowed(true)
                    .setScannerMode(GmsDocumentScannerOptions.SCANNER_MODE_FULL)
                if (pageLimit > 0) builder.setPageLimit(pageLimit)
                if (wantPdf) {
                    builder.setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_JPEG, GmsDocumentScannerOptions.RESULT_FORMAT_PDF)
                } else {
                    builder.setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_JPEG)
                }
                GmsDocumentScanning.getClient(builder.build()).getStartScanIntent(activity)
                    .addOnSuccessListener { sender -> launcher.launch(IntentSenderRequest.Builder(sender).build()) }
                    .addOnFailureListener { e ->
                        error("The camera scanner is not available on this phone (it needs Google Play services). Use \"Photo\" instead. ${e.message ?: ""}".trim())
                    }
            }
        }
    }
}

package com.fileconversiontool.app.pdfedit

import android.graphics.Paint
import android.graphics.pdf.PdfDocument
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import com.tom_roush.pdfbox.cos.COSArray
import com.tom_roush.pdfbox.cos.COSDictionary
import com.tom_roush.pdfbox.cos.COSFloat
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.multipdf.LayerUtility
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationWidget
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAppearanceDictionary
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAppearanceStream
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDCheckBox
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDChoice
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDField
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDRadioButton
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDTerminalField
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDTextField
import java.io.ByteArrayOutputStream
import java.util.IdentityHashMap
import kotlin.math.max
import kotlin.math.min

enum class FieldType { TEXT, CHECKBOX, RADIO, CHOICE }

/** One place on a page where a form field is shown. [onValue] is the value that ticks this button. */
data class FormWidget(val page: Int, val box: Box, val onValue: String = "")

/** A fillable field of the opened PDF. [page] numbers refer to the opened PDF. */
data class FormField(
    val name: String,
    val type: FieldType,
    val value: String,
    val widgets: List<FormWidget>,
    val options: List<String> = emptyList(),
    val multiline: Boolean = false,
    val maxLength: Int = -1,
    val readOnly: Boolean = false,
)

object Forms {
    const val OFF = "Off"

    /** The fillable fields of [doc]. Signatures and push buttons are left alone. */
    fun read(doc: PDDocument): List<FormField> {
        val form = doc.documentCatalog.acroForm ?: return emptyList()
        val pageOfAnnotation = IdentityHashMap<COSDictionary, Int>()
        doc.pages.forEachIndexed { i, page ->
            val annots = page.cosObject.getDictionaryObject(COSName.ANNOTS) as? COSArray ?: return@forEachIndexed
            for (k in 0 until annots.size()) (annots.getObject(k) as? COSDictionary)?.let { pageOfAnnotation[it] = i }
        }
        val fields = mutableListOf<FormField>()
        for (field in form.fieldTree) {
            if (field !is PDTerminalField) continue
            runCatching { describe(doc, field, pageOfAnnotation) }.getOrNull()?.let { fields += it }
        }
        return fields
    }

    private fun describe(doc: PDDocument, field: PDTerminalField, pageOfAnnotation: IdentityHashMap<COSDictionary, Int>): FormField? {
        val exports = if (field is PDRadioButton) runCatching { field.exportValues }.getOrDefault(emptyList()) else emptyList()
        val widgets = field.widgets.mapIndexedNotNull { k, w ->
            val page = pageOfAnnotation[w.cosObject] ?: return@mapIndexedNotNull null
            val g = PageGeometry.of(doc.getPage(page))
            val r = w.rectangle ?: return@mapIndexedNotNull null
            val on = exports.getOrNull(k) ?: onState(w) ?: "Yes"
            FormWidget(page, Box(r.lowerLeftX - g.x0, g.y0 + g.height - r.upperRightY, r.upperRightX - g.x0, g.y0 + g.height - r.lowerLeftY), on)
        }
        if (widgets.isEmpty()) return null
        val name = field.fullyQualifiedName
        return when (field) {
            is PDCheckBox -> FormField(name, FieldType.CHECKBOX, if (field.isChecked) widgets.first().onValue else OFF, widgets, readOnly = field.isReadOnly)
            is PDRadioButton -> FormField(name, FieldType.RADIO, field.value.orEmpty().ifEmpty { OFF }, widgets, readOnly = field.isReadOnly)
            is PDChoice -> FormField(name, FieldType.CHOICE, field.value.firstOrNull().orEmpty(), widgets, options = field.optionsDisplayValues, readOnly = field.isReadOnly)
            is PDTextField -> FormField(name, FieldType.TEXT, field.value.orEmpty(), widgets, multiline = field.isMultiline, maxLength = field.maxLen, readOnly = field.isReadOnly)
            else -> null
        }
    }

    private fun onState(widget: PDAnnotationWidget): String? {
        val normal = widget.appearance?.normalAppearance ?: return null
        if (!normal.isSubDictionary) return null
        return normal.subDictionary.keys.firstOrNull { it.name != OFF }?.name
    }

    /** Put the user's values into the form. Text is drawn by the phone itself, so any language shows correctly. */
    fun apply(doc: PDDocument, values: Map<String, String>) {
        if (values.isEmpty()) return
        val form = doc.documentCatalog.acroForm ?: return
        for ((name, value) in values) {
            val field = form.getField(name) ?: continue
            when (field) {
                is PDCheckBox -> if (value == OFF) field.unCheck() else field.check()
                is PDRadioButton -> field.setValue(value)
                is PDTextField, is PDChoice -> setText(doc, field as PDTerminalField, value)
                else -> Unit
            }
        }
        form.needAppearances = false
    }

    private fun setText(doc: PDDocument, field: PDTerminalField, value: String) {
        // written straight into the dictionary: PDFBox's own appearance builder cannot show non-Latin text
        field.cosObject.setString(COSName.V, value)
        field.cosObject.removeItem(COSName.getPDFName("RV"))
        field.cosObject.removeItem(COSName.getPDFName("I"))
        val multiline = field is PDTextField && field.isMultiline
        for (widget in field.widgets) {
            val appearance = textAppearance(doc, widget, value, multiline, pageRotationOf(doc, widget)) ?: continue
            widget.appearance = PDAppearanceDictionary().apply { setNormalAppearance(appearance) }
        }
    }

    private fun pageRotationOf(doc: PDDocument, widget: PDAnnotationWidget): Int {
        for (page in doc.pages) {
            val annots = page.cosObject.getDictionaryObject(COSName.ANNOTS) as? COSArray ?: continue
            for (k in 0 until annots.size()) if (annots.getObject(k) === widget.cosObject) return page.rotation
        }
        return 0
    }

    /** The widget's content: [text] drawn upright (as the page is shown), imported as a form XObject. */
    private fun textAppearance(doc: PDDocument, widget: PDAnnotationWidget, text: String, multiline: Boolean, pageRotation: Int): PDAppearanceStream? {
        val rect = widget.rectangle ?: return null
        val w = rect.width
        val h = rect.height
        if (w <= 0f || h <= 0f) return null
        val s = min(10f, 4000f / max(w, h))
        val bytes = ByteArrayOutputStream().also { out ->
            val pdf = PdfDocument()
            try {
                val page = pdf.startPage(PdfDocument.PageInfo.Builder(max(1, (w * s).toInt()), max(1, (h * s).toInt()), 1).create())
                val canvas = page.canvas
                canvas.scale(s, s)
                val turn = Math.floorMod(pageRotation, 360)
                val (boxW, boxH) = if (turn % 180 == 0) w to h else h to w
                if (turn != 0) {
                    canvas.translate(w / 2f, h / 2f)
                    canvas.rotate(-turn.toFloat())
                    canvas.translate(-boxW / 2f, -boxH / 2f)
                }
                drawValue(canvas, text, boxW, boxH, multiline)
                pdf.finishPage(page)
                pdf.writeTo(out)
            } finally {
                pdf.close()
            }
        }.toByteArray()
        PDDocument.load(bytes).use { overlay ->
            val form = LayerUtility(doc).importPageAsForm(overlay, 0)
            // the drawing is s times larger than the widget; the matrix brings its box back to points
            form.cosObject.setItem(COSName.MATRIX, COSArray().apply { listOf(1f / s, 0f, 0f, 1f / s, 0f, 0f).forEach { add(COSFloat(it)) } })
            return PDAppearanceStream(form.cosObject)
        }
    }

    /**
     * The editor's picture of a field (page space): a light tint where it is, and its value. Android's PDF viewer
     * never draws form fields, so without this the editor would show empty forms.
     */
    fun drawWidget(canvas: android.graphics.Canvas, field: FormField, widget: FormWidget, value: String, pageRotation: Int) {
        val box = widget.box
        canvas.drawRect(box.x0, box.y0, box.x1, box.y1, Paint().apply { color = 0x1F1D4ED8 })
        val turn = Math.floorMod(pageRotation, 360)
        val (w, h) = if (turn % 180 == 0) box.width to box.height else box.height to box.width
        canvas.save()
        canvas.translate(box.center.x, box.center.y)
        canvas.rotate(-turn.toFloat()) // upright as the page is shown
        canvas.translate(-w / 2f, -h / 2f)
        when (field.type) {
            FieldType.CHECKBOX -> if (value != OFF) tick(canvas, w, h)
            FieldType.RADIO -> if (value == widget.onValue) {
                canvas.drawCircle(w / 2f, h / 2f, min(w, h) * 0.28f, Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF000000.toInt() })
            }
            FieldType.TEXT, FieldType.CHOICE -> drawValue(canvas, value, w, h, field.multiline)
        }
        canvas.restore()
    }

    private fun tick(canvas: android.graphics.Canvas, w: Float, h: Float) {
        val pen = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = 0xFF000000.toInt()
            style = Paint.Style.STROKE
            strokeWidth = max(1f, min(w, h) * 0.14f)
            strokeCap = Paint.Cap.ROUND
        }
        canvas.drawLine(w * 0.22f, h * 0.52f, w * 0.42f, h * 0.74f, pen)
        canvas.drawLine(w * 0.42f, h * 0.74f, w * 0.8f, h * 0.28f, pen)
    }

    /** The text of a field, drawn into a box of [width] x [height] points. */
    fun drawValue(canvas: android.graphics.Canvas, text: String, width: Float, height: Float, multiline: Boolean) {
        if (text.isEmpty()) return
        val pad = 2f
        val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF000000.toInt() }
        val inner = max(1f, width - 2 * pad)
        if (multiline) {
            paint.textSize = min(11f, max(4f, height * 0.8f))
            val layout = StaticLayout.Builder.obtain(text, 0, text.length, paint, inner.toInt().coerceAtLeast(1))
                .setAlignment(Layout.Alignment.ALIGN_NORMAL).setIncludePad(false).build()
            canvas.save()
            canvas.clipRect(0f, 0f, width, height)
            canvas.translate(pad, pad)
            layout.draw(canvas)
            canvas.restore()
        } else {
            paint.textSize = (height * 0.65f).coerceIn(4f, 14f)
            val measured = paint.measureText(text)
            if (measured > inner) paint.textSize = max(4f, paint.textSize * inner / measured)
            val baseline = height / 2f - (paint.ascent() + paint.descent()) / 2f
            canvas.save()
            canvas.clipRect(0f, 0f, width, height)
            canvas.drawText(text, pad, baseline, paint)
            canvas.restore()
        }
    }
}

/** The field and widget at [point] on a page of the opened PDF, if there is a fillable one. */
fun List<FormField>.at(page: Int, point: Pt): Pair<FormField, FormWidget>? {
    for (field in this) {
        if (field.readOnly) continue
        val widget = field.widgets.firstOrNull { it.page == page && it.box.inflate(2f).contains(point) }
        if (widget != null) return field to widget
    }
    return null
}

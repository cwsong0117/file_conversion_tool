package com.fileconversiontool.app.core

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener

/** CSV <-> JSON conversion (pure Kotlin, unit tested on the JVM). */
object DataConvert {
    private val NUMBER = Regex("^[+-]?(0|[1-9]\\d*)(\\.\\d+)?([eE][+-]?\\d+)?$")
    private val INTEGER = Regex("^[+-]?(0|[1-9]\\d*)$")

    fun sniffDelimiter(text: String): Char {
        val lines = text.lineSequence().filter { it.isNotBlank() }.take(20).toList()
        if (lines.isEmpty()) return ','
        var best = ','
        var bestScore = -1
        for (d in charArrayOf(',', ';', '\t', '|')) {
            val counts = lines.map { line -> countOutsideQuotes(line, d) }
            val first = counts.first()
            if (first == 0) continue
            val consistent = counts.count { it == first }
            val score = consistent * 100 + first
            if (score > bestScore) {
                best = d
                bestScore = score
            }
        }
        return best
    }

    private fun countOutsideQuotes(line: String, d: Char): Int {
        var quoted = false
        var n = 0
        for (ch in line) {
            if (ch == '"') quoted = !quoted else if (ch == d && !quoted) n++
        }
        return n
    }

    /** RFC 4180 parser: quoted fields, doubled quotes and line breaks inside quotes. */
    fun parseCsv(text: String, delimiter: Char = sniffDelimiter(text)): List<List<String>> {
        val rows = mutableListOf<List<String>>()
        var row = mutableListOf<String>()
        val field = StringBuilder()
        var quoted = false
        var i = 0
        val s = text.removePrefix("\uFEFF")
        while (i < s.length) {
            val ch = s[i]
            if (quoted) {
                if (ch == '"') {
                    if (i + 1 < s.length && s[i + 1] == '"') {
                        field.append('"')
                        i++
                    } else {
                        quoted = false
                    }
                } else {
                    field.append(ch)
                }
            } else {
                when (ch) {
                    '"' -> if (field.isEmpty()) quoted = true else field.append(ch)
                    delimiter -> { row.add(field.toString()); field.setLength(0) }
                    '\r' -> {}
                    '\n' -> {
                        row.add(field.toString()); field.setLength(0)
                        rows.add(row); row = mutableListOf()
                    }
                    else -> field.append(ch)
                }
            }
            i++
        }
        if (field.isNotEmpty() || row.isNotEmpty()) {
            row.add(field.toString())
            rows.add(row)
        }
        return rows.filter { r -> r.any { it.isNotEmpty() } }
    }

    fun infer(value: String): Any {
        val v = value.trim()
        if (v.isEmpty() || !NUMBER.matches(v)) return value
        return if (INTEGER.matches(v)) {
            if (v.trimStart('+', '-').length > 15) value else v.toLong()
        } else {
            v.toDoubleOrNull()?.takeIf { it.isFinite() } ?: value
        }
    }

    private fun uniqueHeaders(raw: List<String>): List<String> {
        val seen = HashMap<String, Int>()
        return raw.mapIndexed { i, h ->
            var name = h.trim().ifEmpty { "column_${i + 1}" }
            val n = seen.getOrDefault(name, 0)
            seen[name] = n + 1
            if (n > 0) name = "${name}_${n + 1}"
            name
        }
    }

    fun csvToJson(text: String): String {
        val rows = parseCsv(text)
        if (rows.isEmpty()) throw ConversionException("The CSV file does not contain any data.")
        val header = uniqueHeaders(rows.first())
        val array = JSONArray()
        for (row in rows.drop(1)) {
            val obj = JSONObject()
            header.forEachIndexed { i, h -> obj.put(h, row.getOrNull(i)?.let { infer(it) } ?: JSONObject.NULL) }
            for (j in header.size until row.size) obj.put("column_${j + 1}", infer(row[j]))
            array.put(obj)
        }
        return array.toString(2) + "\n"
    }

    private fun flatten(value: Any?, prefix: String, out: LinkedHashMap<String, String>) {
        when (value) {
            is JSONObject -> {
                if (value.length() == 0 && prefix.isNotEmpty()) out[prefix] = ""
                val keys = value.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    flatten(value.opt(k), if (prefix.isEmpty()) k else "$prefix.$k", out)
                }
            }
            is JSONArray -> {
                val simple = (0 until value.length()).all { value.opt(it) !is JSONObject && value.opt(it) !is JSONArray }
                out[prefix.ifEmpty { "value" }] = if (simple) (0 until value.length()).joinToString("; ") { scalar(value.opt(it)) } else value.toString()
            }
            else -> out[prefix.ifEmpty { "value" }] = scalar(value)
        }
    }

    private fun scalar(v: Any?): String = when (v) {
        null, JSONObject.NULL -> ""
        is Double -> if (v % 1.0 == 0.0 && kotlin.math.abs(v) < 1e15) v.toLong().toString() else v.toString()
        else -> v.toString()
    }

    fun jsonToCsv(text: String, bom: Boolean = true): String {
        val root = try {
            JSONTokener(text.trim().removePrefix("\uFEFF")).nextValue()
        } catch (e: Exception) {
            throw ConversionException("The JSON file is not valid: ${e.message}")
        }
        val records: List<Any?> = when (root) {
            is JSONArray -> (0 until root.length()).map { root.opt(it) }
            is JSONObject -> {
                val keys = root.keys().asSequence().toList()
                val list = keys.map { root.opt(it) }.firstOrNull { it is JSONArray && it.length() > 0 } as JSONArray?
                if (list != null) (0 until list.length()).map { list.opt(it) } else listOf(root)
            }
            else -> listOf(root)
        }
        val flat = records.map { rec -> LinkedHashMap<String, String>().also { flatten(rec, "", it) } }
        val header = LinkedHashSet<String>()
        flat.forEach { header.addAll(it.keys) }
        if (header.isEmpty()) throw ConversionException("The JSON file does not contain any data.")
        val sb = StringBuilder()
        if (bom) sb.append('\uFEFF')
        sb.append(header.joinToString(",") { quote(it) }).append("\r\n")
        for (rec in flat) sb.append(header.joinToString(",") { quote(rec[it] ?: "") }).append("\r\n")
        return sb.toString()
    }

    private fun quote(v: String): String =
        if (v.any { it == ',' || it == '"' || it == '\n' || it == '\r' } || v != v.trim()) "\"" + v.replace("\"", "\"\"") + "\"" else v
}

package com.fileconversiontool.app.ads

import java.io.File
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SponsorConfigTest {
    @Test
    fun sponsorNeedsEnabledFlagShortLabelAndTwoHttpsLinks() {
        val valid = """{"enabled":true,"label":"Books & stationery","url":"https://example.com/ad","reportUrl":"https://example.com/report"}"""
        assertEquals(Sponsor("Books & stationery", "https://example.com/ad", "https://example.com/report"), parseSponsor(valid))
        assertNull(parseSponsor(valid.replace("true", "false")))
        assertNull(parseSponsor(valid.replace("true", "\"true\"")))
        assertNull(parseSponsor(valid.replace("Books & stationery", "x".repeat(91))))
        assertNull(parseSponsor(valid.replace("https://example.com/ad", "http://example.com/ad")))
        assertNull(parseSponsor(valid.replace("https://example.com/report", "https://user@example.com/report")))
        assertNull(parseSponsor("""{"enabled":true,"label":"Books","url":"https://example.com/ad"}"""))
        assertNull(parseSponsor("not JSON"))
    }

    @Test
    fun publisherReportLinkIsUsedWhenSponsorOmitsItsOwn() {
        val json = """{"enabled":true,"label":"Books","url":"https://example.com/ad"}"""
        val fallback = "https://example.com/report"
        assertEquals(Sponsor("Books", "https://example.com/ad", fallback), parseSponsor(json, fallback))
        assertNull(parseSponsor(json, "http://example.com/report"))
        val withReport = """{"enabled":true,"label":"Books","url":"https://example.com/ad","reportUrl":"https://example.com/sponsor-report"}"""
        assertEquals("https://example.com/sponsor-report", parseSponsor(withReport, fallback)?.reportUrl)
    }

    @Test
    fun theWebsitesSponsorFileShipsTurnedOffAndWorksWhenTurnedOn() {
        // unit tests run in android/app; the file is published at https://<WEBSITE_ADDRESS>/sponsor.json
        val file = File("../../website/src/sponsor.json")
        assertTrue("missing ${file.absolutePath}", file.isFile)
        val text = file.readText()
        val report = "https://example.org/report-ad.html"
        assertNull("sponsor.json must stay off until a real sponsor is filled in", parseSponsor(text, report))
        val turnedOn = JSONObject(text).put("enabled", true).toString()
        val sponsor = parseSponsor(turnedOn, report)
        assertEquals(report, sponsor?.reportUrl)
        assertTrue(sponsor!!.url.startsWith("https://"))
    }
}

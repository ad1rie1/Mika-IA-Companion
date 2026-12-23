package fr.qwartz.mika.data.moi.carte

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Le fond pour conduire (ADR 0383) : tiré des calques du thème, des routes plus larges, rien qui ne serve pas à conduire. */
class DriveStyleTest {
    private fun layers(dark: Boolean): CarteStyle.Layers =
        CarteStyle.parse(File("src/main/assets/${CarteStyle.asset(dark)}").readText())!!

    private fun CarteStyle.Layers.byId(): Map<String, JsonObject> =
        layers.map { it.jsonObject }.associateBy { (it["id"] as JsonPrimitive).content }

    @Test fun `ni commerces, ni bâtiments, ni allées, mais les routes, l'eau et les villes`() {
        for (dark in listOf(false, true)) {
            val ids = DriveStyle.of(layers(dark), dark).byId().keys
            assertTrue("$ids", ids.none { it == "pois" || "buildings" in it || "address" in it || "service" in it || "_other" in it })
            for (id in listOf("roads_highway", "roads_major", "roads_minor", "roads_bridges_highway", "water", "places_locality", "roads_shields")) {
                assertTrue(id, id in ids)
            }
        }
    }

    @Test fun `les routes sont plus larges aux mêmes zooms, dans l'ordre du thème, et le reste ne change pas`() {
        for (dark in listOf(false, true)) {
            val theme = layers(dark).byId()
            val drive = DriveStyle.of(layers(dark), dark).byId()
            assertEquals(theme.keys.filter { it in drive }, drive.keys.toList())
            val before = theme.getValue("roads_major")["paint"]!!.jsonObject["line-width"]!!.jsonArray
            val after = drive.getValue("roads_major")["paint"]!!.jsonObject["line-width"]!!.jsonArray
            assertEquals(before.size, after.size)
            for (i in 3 until before.size) {
                val (a, b) = (before[i] as JsonPrimitive).content.toDouble() to (after[i] as JsonPrimitive).content.toDouble()
                assertEquals("$i", if (i % 2 == 1) a else a * 1.9, b, 1e-9) // un zoom reste un zoom, une largeur grandit
            }
            for (id in listOf("water", "roads_rail", "places_locality", "roads_shields")) assertEquals(theme[id], drive[id])
        }
    }

    @Test fun `jour et nuit n'ont pas les mêmes routes, et le style se compose comme l'autre`() {
        val color = { dark: Boolean -> DriveStyle.of(layers(dark), dark).byId().getValue("roads_highway")["paint"]!!.jsonObject["line-color"].toString() }
        assertTrue(color(false) != color(true))
        val fond = MapFond(ready = true, kind = MapFond.KIND_VECTOR, tiles = "/t/{z}/{x}/{y}", glyphs = "/g/{fontstack}/{range}.pbf", sprite = "/s")
        assertNotNull(CarteStyle.build(fond, "http://192.168.1.22:8001", DriveStyle.of(layers(false), false)))
    }
}

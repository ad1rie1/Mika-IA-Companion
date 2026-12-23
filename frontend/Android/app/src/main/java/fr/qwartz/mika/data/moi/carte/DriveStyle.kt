package fr.qwartz.mika.data.moi.carte

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.doubleOrNull

/**
 * Le même fond de carte, pour conduire (ADR 0383, la maquette validée) : des routes plus larges et plus contrastées, des
 * noms plus gros, et rien d'autre à lire — ni commerces, ni bâtiments, ni allées. Google n'admet sur la carte d'un GPS
 * que ce qui sert à conduire. Tiré des calques du thème ([CarteStyle.Layers]), jamais un second style à tenir à jour.
 */
object DriveStyle {
    /** Les couleurs des routes et de leurs noms, par thème. */
    private class Ink(val highway: String, val major: String, val minor: String, val edge: String, val name: String, val halo: String)

    private val DAY = Ink("#ffffff", "#ffffff", "#ffffff", "#b3aebd", "#33323b", "#ffffff")
    private val NIGHT = Ink("#8d8aa0", "#74718a", "#4d4b5c", "#17171c", "#e2dfec", "#1b1b21")

    private const val NAME_SIZE = 19
    private const val NAME_SPACING = 420
    private val DROPPED = Regex("^pois$|buildings|service|roads_other|_other_|_other$|roads_oneway|address")
    /** Ce qui porte « roads_ » sans être une route où l'on roule. */
    private val NOT_ROADS = Regex("rail|pier|runway|taxiway")

    fun of(layers: CarteStyle.Layers, dark: Boolean): CarteStyle.Layers {
        val ink = if (dark) NIGHT else DAY
        return CarteStyle.Layers(
            layers.flavor,
            buildJsonArray {
                for (element in layers.layers) {
                    val layer = element as? JsonObject ?: continue
                    val id = (layer["id"] as? JsonPrimitive)?.content ?: continue
                    if (DROPPED.containsMatchIn(id)) continue
                    add(
                        when {
                            !id.startsWith("roads_") || NOT_ROADS.containsMatchIn(id) -> layer
                            (layer["type"] as? JsonPrimitive)?.content == "line" -> road(layer, id, ink)
                            "labels" in id -> name(layer, ink)
                            else -> layer // les écussons : leur fond et leur texte vont ensemble
                        },
                    )
                }
            },
        )
    }

    private fun road(layer: JsonObject, id: String, ink: Ink): JsonObject {
        val casing = "casing" in id
        val paint = (layer["paint"] as? JsonObject).orEmpty().toMutableMap<String, JsonElement>()
        paint.remove("line-dasharray")
        paint["line-color"] = JsonPrimitive(
            when {
                casing -> ink.edge
                "highway" in id -> ink.highway
                "minor" in id -> ink.minor
                else -> ink.major
            },
        )
        val grow = if ("minor" in id) 1.5 else 1.9
        paint["line-width"]?.let { paint["line-width"] = widened(it, if (casing) 1.6 else grow) }
        paint["line-gap-width"]?.let { paint["line-gap-width"] = widened(it, grow) }
        return JsonObject(layer + ("paint" to JsonObject(paint)))
    }

    private fun name(layer: JsonObject, ink: Ink): JsonObject {
        val paint = (layer["paint"] as? JsonObject).orEmpty() +
            mapOf("text-color" to JsonPrimitive(ink.name), "text-halo-color" to JsonPrimitive(ink.halo), "text-halo-width" to JsonPrimitive(2))
        // carte penchée : debout, un nom reste lisible au loin ; espacé, il ne se répète pas tout du long de la route
        val layout = (layer["layout"] as? JsonObject).orEmpty() +
            mapOf("text-size" to JsonPrimitive(NAME_SIZE), "text-pitch-alignment" to JsonPrimitive("viewport"), "symbol-spacing" to JsonPrimitive(NAME_SPACING))
        return JsonObject(layer + mapOf("paint" to JsonObject(paint), "layout" to JsonObject(layout)))
    }

    /** Une largeur `["interpolate", type, ["zoom"], z, w, z, w…]` : ses largeurs multipliées, ses zooms gardés. */
    private fun widened(width: JsonElement, by: Double): JsonElement {
        if (width is JsonPrimitive) return width.doubleOrNull?.let { JsonPrimitive(it * by) } ?: width
        val parts = width as? JsonArray ?: return width
        if ((parts.firstOrNull() as? JsonPrimitive)?.content != "interpolate") return width
        return JsonArray(parts.mapIndexed { i, x -> if (i > 3 && i % 2 == 0) (x as? JsonPrimitive)?.doubleOrNull?.let { JsonPrimitive(it * by) } ?: x else x })
    }
}

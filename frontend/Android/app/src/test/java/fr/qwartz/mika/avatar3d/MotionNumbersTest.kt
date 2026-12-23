package fr.qwartz.mika.avatar3d

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.util.zip.GZIPInputStream

/** Les images d'un mouvement, lues dans les octets : les mêmes nombres que par le JSON ordinaire, au bit près. */
class MotionNumbersTest {
    private fun read(json: String) = MotionNumbers.read(json.encodeToByteArray())

    /** Ce que la lecture ordinaire en tire : un arbre, `toDouble`, `toFloat`. */
    private fun ordinary(json: String): FloatArray =
        Json.parseToJsonElement(json).jsonObject["frames"]!!.jsonArray
            .flatMap { row -> row.jsonArray.map { it.jsonPrimitive.content.toDouble().toFloat() } }
            .toFloatArray()

    @Test fun `les mouvements de l'atelier se lisent comme par le JSON ordinaire`() {
        val files = File("../../Assets/atelier/motions").listFiles { f -> f.name.endsWith(".json.gz") }.orEmpty()
        assertTrue(files.isNotEmpty())
        for (file in files) {
            val json = GZIPInputStream(file.inputStream()).use { it.readBytes() }.decodeToString()
            val read = read(json)
            assertArrayEquals(file.name, ordinary(json), read.values, 0f)
            assertEquals(file.name, read.values.size, read.rows * read.width)
            assertEquals(file.name, Json.parseToJsonElement(json).jsonObject.keys, Json.parseToJsonElement(read.rest).jsonObject.keys)
        }
    }

    @Test fun `toutes les écritures d'un nombre`() {
        val json = """{ "bones": ["frames"], "frames" : [ [0, -0.0, 1.5e-3, -2E2] ,
            [0.1234567890123456789, 98765432109876543210, -7, 3.4028235e38], [1e-50, 0.30000001192092896, 16777217, -0.0e0] ], "fps": 30 }"""
        val read = read(json)
        val expected = ordinary(json)
        assertEquals(3, read.rows)
        assertEquals(4, read.width)
        assertEquals(expected.map { it.toRawBits() }, read.values.map { it.toRawBits() })
        assertEquals("""{ "bones": ["frames"], "frames" : [], "fps": 30 }""", read.rest)
    }

    @Test fun `sans image, il ne reste que le reste`() {
        val read = read("""{"frames":[ ],"fps":30}""")
        assertEquals(0, read.rows)
        assertEquals(0, read.values.size)
        assertEquals("""{"frames":[],"fps":30}""", read.rest)
    }

    @Test fun `un fichier abîmé se refuse`() {
        val broken = listOf(
            """{"fps":30}""", """{"frames":[[1,2],[3]]}""", """{"frames":[[1,2],[3,4,5]]}""", """{"frames":[[1,2],[3,4]""",
            """{"frames":[[1,2""", """{"frames":[[1,x]]}""", """{"frames":[[1,1.2.3]]}""", """{"frames":[[1,[2]]]}""", """{"frames":[1,2]}""",
        )
        for (json in broken) assertThrows(json, IllegalArgumentException::class.java) { read(json) }
    }
}

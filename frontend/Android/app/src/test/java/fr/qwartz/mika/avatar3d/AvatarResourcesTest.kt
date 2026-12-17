package fr.qwartz.mika.avatar3d

import java.io.ByteArrayOutputStream
import java.io.FileNotFoundException
import java.io.IOException
import java.util.zip.GZIPOutputStream
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class AvatarResourcesTest {
    private val origin = "https://appassets.androidplatform.net"
    private val motion = "$origin/ext/motions/gesture_wave.json.gz"
    private val script = "$origin/avatar/mobile.js"

    @Test fun `la page seule peut être le document initial`() {
        assertEquals("$origin/avatar/index.html", AVATAR_PAGE)
        assertEquals(AvatarAsset("avatar3d/portable/index.html", "text/html"), avatarAsset("GET", AVATAR_PAGE, true))
        assertNull(avatarAsset("GET", AVATAR_PAGE, false))
        assertNull(avatarAsset("GET", script, true))
        assertNull(avatarAsset("GET", motion, true))
    }

    @Test fun `le rendu utilise les chemins du web et les assets locaux avec leur type`() {
        val mappings = mapOf(
            script to AvatarAsset("avatar3d/portable/mobile.js", "application/javascript"),
            "$origin/ext/models/mika-libre.vrm" to AvatarAsset("avatar3d/portable/mika-libre.vrm", "model/gltf-binary"),
            "$origin/ext/animations/manifest.json" to AvatarAsset("avatar3d/manifest.json", "application/json"),
            motion to AvatarAsset("avatar3d/motions/gesture_wave.json.gz", "application/json"),
            "$origin/ext/motions/chair_turn_left_45.json.gz" to AvatarAsset("avatar3d/motions/chair_turn_left_45.json.gz", "application/json"),
        )
        for ((url, asset) in mappings) assertEquals(url, asset, avatarAsset("GET", url, false))
    }

    @Test fun `les autres méthodes et les variantes de chemin ou origine sont refusées`() {
        for (method in listOf("POST", "HEAD", "OPTIONS", "PUT", "DELETE", "get", "")) {
            assertNull(avatarAsset(method, AVATAR_PAGE, true))
            assertNull(avatarAsset(method, motion, false))
        }
        val invalid = listOf(
            script.replace("https:", "http:"),
            script.replace(origin, "$origin:8443"),
            script.replace(origin, "$origin.example.org"),
            script.replace(origin, "$origin@example.org"),
            "file:///android_asset/avatar3d/portable/mobile.js",
            "content://appassets.androidplatform.net/avatar/mobile.js",
            "blob:$script",
            "$origin/avatar/mobile.js?q=1",
            "$script#fragment",
            "$origin/avatar/other.js",
            "$origin/terminal/terminal.html",
            "$origin/ext/models/default.vrm",
            "$origin/ext/motions/../manifest.json",
            "$origin/ext/motions/%2e%2e%2fgesture_wave.json.gz",
            "$origin/ext/motions/a/b.json.gz",
            "$origin/ext/motions/a\\b.json.gz",
            "$origin/ext/motions/.json.gz",
            "$origin/ext/motions/gesture_wave.json",
            "$origin/ext/motions/gesture_waveXjsonYgz",
            "$motion/extra",
        )
        for (url in invalid) assertNull(url, avatarAsset("GET", url, false))
    }

    @Test fun `le lecteur reçoit du JSON clair quelle que soit la compression dans le paquet`() {
        val route = requireNotNull(avatarAsset("GET", motion, false))
        val json = """{"name":"gesture_wave"}"""
        val packed = ByteArrayOutputStream().apply {
            GZIPOutputStream(this).use { it.write(json.toByteArray()) }
        }.toByteArray()
        val compressed = route.open { path ->
            assertEquals("avatar3d/motions/gesture_wave.json.gz", path)
            packed.inputStream()
        }
        assertEquals(json, compressed.bufferedReader().use { it.readText() })
        val plain = route.open { path ->
            if (path.endsWith(".gz")) throw FileNotFoundException()
            assertEquals("avatar3d/motions/gesture_wave.json", path)
            json.byteInputStream()
        }
        assertEquals(json, plain.bufferedReader().use { it.readText() })
    }

    @Test fun `une archive corrompue ne provoque aucune autre lecture`() {
        val route = requireNotNull(avatarAsset("GET", motion, false))
        val attempts = mutableListOf<String>()
        assertThrows(IOException::class.java) {
            route.open { path ->
                attempts.add(path)
                "invalide".byteInputStream()
            }
        }
        assertEquals(listOf(route.path), attempts)
        val model = requireNotNull(avatarAsset("GET", "$origin/ext/models/mika-libre.vrm", false))
        val bytes = byteArrayOf(0, -1, 123, 32)
        assertTrue(model.open { bytes.inputStream() }.use { it.readBytes() }.contentEquals(bytes))
    }
}

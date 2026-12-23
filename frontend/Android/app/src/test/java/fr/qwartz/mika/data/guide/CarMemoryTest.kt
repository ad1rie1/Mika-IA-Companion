package fr.qwartz.mika.data.guide

import fr.qwartz.mika.data.moi.carte.LatLon
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Ce que la voiture retient sur le téléphone, et ce qu'une autre appli lui demande (ADR 0383). */
class CarMemoryTest {
    private val table = HashMap<String, String?>()
    private var now = 1_800_000_000_000L
    private val memory = CarMemory({ table[it] }, { k, v -> table[k] = v }, { now })
    private fun stop(name: String, lat: Double, trip: String = "", id: String = "") = GuideStop(name, lat, 6.1, trip, id)

    @Test fun `les derniers endroits, le plus récent d'abord, chacun une fois`() = runBlocking {
        assertEquals(emptyList<Recent>(), memory.recents())
        memory.chose(stop("Gare", 45.90))
        memory.chose(stop("Camping", 45.86))
        now += 1000
        memory.chose(stop("Gare d'Annecy", 45.9001)) // le même endroit, à onze mètres
        assertEquals(listOf("Gare d'Annecy", "Camping"), memory.recents().map { it.stop.name })
        repeat(30) { memory.chose(stop("n° $it", 44.0 + it / 100.0)) }
        assertEquals(12, memory.recents().size)
        assertEquals("n° 29", memory.recents().first().stop.name)
    }

    @Test fun `les arrêts passés d'un voyage, un mois, et rien d'un lieu sans voyage`() = runBlocking {
        memory.passedBy(stop("Château", 45.86, "t1", "s1"))
        memory.passedBy(stop("Baie", 45.84, "t1", "s2"))
        memory.passedBy(stop("Bruges", 51.2, "t2", "s9"))
        memory.passedBy(stop("Une station", 45.8))
        assertEquals(setOf("s1", "s2"), memory.passed("t1"))
        now += 31L * 24 * 3_600_000
        assertTrue(memory.passed("t1").isEmpty())
    }

    @Test fun `une valeur illisible repart de rien`() = runBlocking {
        table["car_recents"] = "pas du JSON"
        table["car_passed"] = """{"autre":"forme"}"""
        assertTrue(memory.recents().isEmpty() && memory.passed("t1").isEmpty())
        memory.chose(stop("Gare", 45.9))
        assertEquals(1, memory.recents().size)
    }

    @Test fun `où une autre appli demande d'aller`() {
        assertEquals(GeoTarget(LatLon(45.9, 6.12), ""), GeoTarget.parse("geo:45.9,6.12"))
        assertEquals(GeoTarget(LatLon(45.9, 6.12), "Gare d'Annecy"), GeoTarget.parse("geo:0,0?q=45.9,6.12(Gare+d%27Annecy)"))
        assertEquals(GeoTarget(null, "12 rue Royale, Annecy"), GeoTarget.parse("geo:45.9,6.1?z=12&q=12%20rue%20Royale%2C%20Annecy"))
        assertEquals(GeoTarget(LatLon(48.85, 2.35), ""), GeoTarget.parse("google.navigation:q=48.85,2.35&mode=d"))
        assertEquals(GeoTarget(null, "Lyon"), GeoTarget.parse("google.navigation:q=Lyon"))
        for (bad in listOf(null, "", "geo:0,0", "geo:", "geo:95.0,6.0", "https://example.org/?q=Lyon", "tel:0450000000")) assertNull("$bad", GeoTarget.parse(bad))
        assertEquals("100% bio", GeoTarget.parse("geo:0,0?q=100% bio")!!.text) // un pour-cent mal écrit
    }
}

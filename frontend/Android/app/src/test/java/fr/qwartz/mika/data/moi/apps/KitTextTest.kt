package fr.qwartz.mika.data.moi.apps

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Ce que le kit écrit et mesure, comme le rendu du web (`apps-kit.js`) : les nombres à la française, les instants, les
 * initiales et leur teinte, le Markdown réduit, le mois d'un calendrier, les bornes et les axes d'une courbe.
 */
class KitTextTest {
    private val paris = ZoneId.of("Europe/Paris")
    private fun at(y: Int, mo: Int, d: Int, h: Int, mi: Int) = LocalDateTime.of(y, mo, d, h, mi).atZone(paris).toInstant().toEpochMilli()

    /** L'instant de la maquette : le samedi 28 novembre 2026, 10:24. */
    private val now = at(2026, 11, 28, 10, 24)

    @Test fun `un nombre à la française, deux décimales au plus (toLocaleString fr-FR)`() {
        val t = KitText.THIN
        assertEquals("1${t}234${t}567,89", KitText.number(1234567.891))
        assertEquals("2,01", KitText.number(2.005))
        assertEquals("-3", KitText.number(-3.0))
        assertEquals("31", KitText.number(31.0))
        assertEquals("0,5", KitText.number(0.5))
        assertEquals("2${t}015", KitText.number(2015.0))
        assertEquals("31 kg", KitText.shown(Scalar("31 kg")))
        assertEquals("412", KitText.shown(Scalar("412", 412.0)))
    }

    @Test fun `un instant - depuis quand, puis la date - à venir, la date et l'heure`() {
        assertEquals("à l'instant", KitText.whenText(now - 20_000, now, zone = paris))
        assertEquals("il y a 5 min", KitText.whenText(now - 5 * 60_000, now, zone = paris))
        assertEquals("il y a 3 h", KitText.whenText(now - 3 * 3_600_000, now, zone = paris))
        assertEquals("il y a 2 j", KitText.whenText(now - 2 * 86_400_000L, now, zone = paris))
        assertEquals("14 nov.", KitText.whenText(at(2026, 11, 14, 9, 0), now, zone = paris))
        assertEquals("29 nov., 08:30", KitText.whenText(at(2026, 11, 29, 8, 30), now, zone = paris))
        assertEquals("28 nov., 10:24", KitText.whenText(now, now, relative = false, zone = paris))
    }

    @Test fun `les initiales et la teinte d'un nom, celles du web`() {
        assertEquals("JR", KitText.initials("Julien Roux"))
        assertEquals("JM", KitText.initials("jean-marc"))
        assertEquals("A", KitText.initials("Adrien"))
        assertEquals("", KitText.initials(" "))
        // [...nom].reduce((x, c) => (x * 31 + c.charCodeAt(0)) >>> 0, 0) % 6
        assertEquals(js("Adrien"), KitText.avatarHue("Adrien"))
        assertEquals(js("Léa Moreau"), KitText.avatarHue("Léa Moreau"))
    }

    private fun js(name: String): Int {
        var x = 0L
        for (c in name) x = (x * 31 + c.code) % 4294967296L
        return (x % 6).toInt()
    }

    @Test fun `le Markdown réduit - gras, italique, code, liens http(s), listes, rien d'autre`() {
        val md = KitText.markdown("Il reste à **pailler** les fraisiers et à semer la *mâche* :\n- avant le premier gel ;\n- sur un sol encore tiède.\nLe détail est sur [un site](https://fr.wikipedia.org/wiki/Potager).")
        assertEquals(3, md.size)
        val first = md[0] as KitText.Md.Para
        assertEquals(
            listOf(
                KitText.Span("Il reste à "), KitText.Span("pailler", bold = true), KitText.Span(" les fraisiers et à semer la "),
                KitText.Span("mâche", italic = true), KitText.Span(" :"),
            ),
            first.spans,
        )
        assertEquals(2, (md[1] as KitText.Md.Bullets).items.size)
        val link = (md[2] as KitText.Md.Para).spans[1]
        assertEquals(KitText.Span("un site", url = "https://fr.wikipedia.org/wiki/Potager"), link)
        assertEquals(listOf(KitText.Span("x = "), KitText.Span("a*b", code = true)), KitText.inline("x = `a*b`"))
        // un lien qui n'est pas http(s), du HTML : du texte, rien d'interprété
        assertEquals(listOf(KitText.Span("[clic](javascript:alert(1)) <b>x</b>")), KitText.inline("[clic](javascript:alert(1)) <b>x</b>"))
        assertEquals(emptyList<KitText.Md>(), KitText.markdown("\n \n"))
    }

    @Test fun `un mois - les cases vides avant le 1er, ses jours, son nom`() {
        assertEquals(KitText.Month(blanks = 6, days = 30, name = "Novembre 2026"), KitText.month("2026-11"))
        assertEquals(KitText.Month(blanks = 6, days = 28, name = "Février 2026"), KitText.month("2026-02"))
        assertNull(KitText.month("2026-13"))
        assertNull(KitText.month("novembre"))
        assertEquals("2026-11-05", KitText.dayKey("2026-11", 5))
    }

    @Test fun `les bornes d'une courbe - le zéro compris, arrondies au demi-ordre de grandeur`() {
        assertEquals(0.0 to 30.0, KitText.bounds(listOf(3.0, 29.0, 24.0), null, emptyList()))
        assertEquals(0.0 to 95.0, KitText.bounds(listOf(42.0, 18.0, 92.0), true, emptyList()))
        assertEquals(10.0 to 30.0, KitText.bounds(listOf(13.0, 29.0), false, emptyList()))
        assertEquals(-5.0 to 5.0, KitText.bounds(listOf(1.0), null, listOf(-5.0, 5.0)))
        assertEquals(0.0 to 1.0, KitText.bounds(emptyList(), null, emptyList()))
        assertEquals(listOf(1.0, 4.0, 8.0), KitText.sums(listOf(Series("a", listOf(0.0, 2.0, 5.0)), Series("b", listOf(1.0, 2.0, 3.0)))))
    }

    @Test fun `les abscisses - huit au plus, et la dernière`() {
        assertEquals(listOf(0, 1, 2, 3, 4, 5), KitText.xShown(listOf("juin", "juil.", "août", "sept.", "oct.", "nov.")))
        assertEquals(listOf(0, 3, 6, 9, 12, 15, 17), KitText.xShown(List(18) { "$it" }))
        assertEquals("15 °C", KitText.axis(15.0, "°C"))
        assertEquals("47,5", KitText.axis(47.5, ""))
        assertEquals(46L, KitText.percent(11.0, 24.0))
        assertEquals(0.75, KitText.ratio(3.0, 4.0), 1e-9)
        assertEquals(1.0, KitText.ratio(9.0, null), 1e-9)
    }
}

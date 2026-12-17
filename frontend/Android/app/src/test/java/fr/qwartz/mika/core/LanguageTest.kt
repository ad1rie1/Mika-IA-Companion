package fr.qwartz.mika.core

import fr.qwartz.mika.data.moi.MoiDates
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.agenda.AgendaCalendar
import fr.qwartz.mika.data.moi.agenda.AgendaGroups
import fr.qwartz.mika.data.moi.agenda.AgendaKinds
import fr.qwartz.mika.data.moi.agenda.AgendaPerson
import fr.qwartz.mika.data.moi.agenda.PersonRow
import fr.qwartz.mika.data.moi.agenda.customOf
import fr.qwartz.mika.data.moi.agenda.peopleSummary
import fr.qwartz.mika.data.moi.agenda.responseTag
import fr.qwartz.mika.data.moi.agenda.ruleWords
import fr.qwartz.mika.data.moi.agenda.shownName
import fr.qwartz.mika.data.moi.apps.KitText
import fr.qwartz.mika.data.moi.carte.countWords
import fr.qwartz.mika.data.moi.carte.avoidWords
import fr.qwartz.mika.data.moi.carte.km
import fr.qwartz.mika.data.moi.carte.ratingWords
import fr.qwartz.mika.data.moi.carte.tripDates
import fr.qwartz.mika.data.moi.carte.tripPast
import fr.qwartz.mika.data.moi.mail.howLabel
import fr.qwartz.mika.data.moi.ofName
import fr.qwartz.mika.data.moi.phone.distanceWords
import fr.qwartz.mika.data.moi.phone.whenWords
import fr.qwartz.mika.data.moi.projects.age
import fr.qwartz.mika.data.moi.projects.moment
import fr.qwartz.mika.data.moi.projects.plural
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.servers.Who
import fr.qwartz.mika.data.moi.toFill
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.net.URL
import java.net.URLClassLoader
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.Locale

/** La langue de l'app (ADR 0380 et 0381) : celle que le serveur dit, et ce que les règles écrivent en anglais. */
class LanguageTest {
    @Test fun `une langue inconnue se lit en français, celle du téléphone ne sert qu'avant la connexion`() {
        assertEquals("en", Language.known(" EN "))
        assertEquals("fr", Language.known("de"))
        assertEquals("fr", Language.known(null))
        assertEquals("fr", Language.guessed(Locale.CANADA_FRENCH))
        assertEquals("en", Language.guessed(Locale.GERMANY))
    }

    @Test fun `en français, par défaut`() {
        assertEquals("« Vitrine »", quoted("Vitrine"))
        assertEquals("Étape : en cours", labelled("Étape", "en cours"))
        assertEquals("1 234", thousands(1234, " "))
        assertEquals("60 %", percent(60))
        assertFalse(many(0))
    }

    /**
     * Les règles en anglais. Beaucoup de libellés sont des constantes, calculées au chargement de leur classe : les
     * classes de l'app sont donc rechargées à part, la langue posée avant elles, et les cas tournent là.
     */
    @Test fun `les règles écrivent en anglais`() {
        val urls: Array<URL> = System.getProperty("java.class.path").split(File.pathSeparator).map { File(it).toURI().toURL() }.toTypedArray()
        val apart = object : URLClassLoader(urls, javaClass.classLoader) {
            override fun loadClass(name: String, resolve: Boolean): Class<*> =
                if (name.startsWith("fr.qwartz.mika.")) synchronized(this) { findLoadedClass(name) ?: findClass(name) } else super.loadClass(name, resolve)
        }
        val before = Locale.getDefault()
        try {
            (apart.loadClass(InEnglish::class.java.name).getDeclaredConstructor().newInstance() as Runnable).run()
        } finally {
            Locale.setDefault(before)
        }
        assertEquals("ici, rien n'a changé", "fr", Language.current)
    }
}

/** Les cas anglais, rejoués dans des classes à eux (voir [LanguageTest]). */
class InEnglish : Runnable {
    private val zone: ZoneId = ZoneId.of("Europe/Paris")
    private fun at(text: String): Long = LocalDateTime.parse(text).atZone(zone).toInstant().toEpochMilli()
    private val now = at("2026-11-06T14:12:00")

    override fun run() {
        Language.set(Language.ENGLISH)
        words()
        dates()
        agenda()
        others()
    }

    private fun words() {
        assertEquals("“Shop window”", quoted("Shop window"))
        assertEquals("Step: in progress", labelled("Step", "in progress"))
        assertEquals("1,234,567", thousands(1_234_567, " "))
        assertEquals("60%", percent(60))
        assertEquals("812 B", octets(812))
        assertEquals("0 projects", plural(0, "project", "projects"))
        assertEquals("1 project", plural(1, "project", "projects"))
        assertEquals("1,234,567.89", KitText.number(1234567.89))
        assertEquals("Adrien's", ofName("Adrien"))
        assertTrue(toFill("Meet at [TO COMPLETE: time]"))
        assertFalse(toFill("[check-in: 2 pm]"))
    }

    private fun dates() {
        assertEquals("Today", MoiDates.dayLabel(now, now, zone))
        assertEquals("Monday 2 November", MoiDates.dayLabel(at("2026-11-02T08:12:00"), now, zone))
        assertEquals("at 14:10", whenWords(at("2026-11-06T14:10:00"), now, zone))
        assertEquals("yesterday at 22:05", whenWords(at("2026-11-05T22:05:00"), now, zone))
        assertEquals("Monday 2 November at 08:12", whenWords(at("2026-11-02T08:12:00"), now, zone))
        assertEquals("today at 11:00", moment(at("2026-11-06T11:00:00"), now, zone))
        assertEquals("Monday 2 November at 18:40", moment(at("2026-11-02T18:40:00"), now, zone))
        assertEquals("12 min", age(now - 12 * 60_000, now, zone))
        assertEquals("14:02", ServersWords.whenWords(at("2026-11-06T14:02:00"), now, zone))
        assertEquals("yesterday 09:00", ServersWords.whenWords(at("2026-11-05T09:00:00"), now, zone))
        assertEquals("Yesterday", ServersWords.dayHead(at("2026-11-05T09:00:00"), now, zone))
        assertEquals("Sat 3 to Wed 7 April 2027", tripDates("2027-04-03", 5, now, zone))
        assertTrue(tripPast("2026-10-02", 2, now, zone))
        assertFalse(tripPast("2026-11-06", 1, now, zone))
    }

    private fun agenda() {
        assertEquals("Every 2 weeks, on Monday and Thursday", ruleWords("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH", "2026-11-02", "2026-11-06"))
        // l'unité reste un code : la règle qui part au fournisseur ne change pas avec la langue
        assertEquals("semaines", customOf("FREQ=WEEKLY", "2026-11-02").unit)
        val rows = listOf("oui", "peut", "non", "attente").map { answer ->
            val (tone, word) = responseTag(AgendaPerson(response = answer), organizer = false)
            PersonRow("Léa", "lea@x.fr", false, tone, word)
        }
        assertEquals(listOf(Tone.OK, Tone.WARN, Tone.DANGER, Tone.NEUTRAL), rows.map { it.tone })
        assertEquals("1 yes · 1 maybe · 1 no · 1 no reply", peopleSummary(rows))
        for (name in listOf("Mon agenda", "My calendar")) {
            assertEquals("Léa's calendar", shownName(AgendaCalendar(name = name, group = AgendaGroups.SHARED, kind = AgendaKinds.SYSTEM, primary = true, ownerName = "Léa Moreau")))
        }
    }

    private fun others() {
        assertEquals("5.8 km", km(5_830.0))
        assertEquals("1,388 km", km(1_388_000.0))
        assertEquals("1.3 km", distanceWords(1_300.0))
        assertEquals("4.8", ratingWords(4.8))
        assertEquals("15,235 reviews", countWords(15_235))
        assertEquals("no tolls or motorways", avoidWords(listOf("peages", "autoroutes")))
        assertEquals("archived by Mika" to "archive", howLabel("archivé"))
        assertEquals("1.3 MB", ServersWords.bytesWords(1_363_149))
        assertEquals("you", ServersWords.whoInline(Who(kind = "personne", key = "lea", name = "Léa", me = true)))
    }
}

package fr.qwartz.mika.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Tout ce que l'app écrit existe en français et en anglais (ADR 0380 et 0381). Les textes d'Android : le même nom et les
 * mêmes trous dans `res/values/` et `res/values-en/`. Ceux du Kotlin : un texte français ne s'écrit que dans
 * `either("…", "…")`, son anglais à côté ; un journal, une exception ou un commentaire ne se lisent pas à l'écran et
 * restent en français. Ce qui n'est pas un texte à lire (un code du serveur, des mots qu'on cherche) est listé avec sa
 * raison.
 */
class TranslationsTest {
    private val res = File("src/main/res")
    private val sources = File("src/main/java/fr/qwartz/mika")

    // ── Les textes d'Android ────────────────────────────────────────────

    /** Chaque texte d'un dossier : son nom (et sa quantité), ce qu'il dit ; ceux qui ne se traduisent pas laissés. */
    private fun texts(folder: String): Map<String, String> {
        val out = LinkedHashMap<String, String>()
        val builder = DocumentBuilderFactory.newInstance().newDocumentBuilder()
        for (file in File(res, folder).listFiles { f -> f.extension == "xml" }.orEmpty().sorted()) {
            val root = builder.parse(file).documentElement
            for (i in 0 until root.childNodes.length) {
                val e = root.childNodes.item(i) as? Element ?: continue
                if (e.getAttribute("translatable") == "false") continue
                val name = e.getAttribute("name")
                when (e.tagName) {
                    "string" -> out[name] = e.textContent
                    "plurals", "string-array" -> {
                        val items = e.getElementsByTagName("item")
                        for (k in 0 until items.length) (items.item(k) as Element).let { out["$name#${it.getAttribute("quantity").ifEmpty { "$k" }}"] = it.textContent }
                    }
                }
            }
        }
        return out
    }

    private val hole = Regex("%(?:\\d+\\$)?[\\d.,]*[a-zA-Z]|%%")
    private fun holes(text: String) = hole.findAll(text).map { it.value }.sorted().toList()

    @Test fun `chaque texte d'Android a son anglais, avec les mêmes trous`() {
        // « many » : les millions du français (« 1 000 000 de messages »), que l'anglais n'a pas
        val french = texts("values").filterKeys { !it.endsWith("#many") }
        val english = texts("values-en")
        assertTrue("des textes à lire", french.size > 1000)
        assertEquals("sans anglais", emptyList<String>(), (french.keys - english.keys).toList())
        assertEquals("sans français", emptyList<String>(), (english.keys - french.keys).toList())
        // une quantité peut dire « un » sans le chiffre : son français fait foi, quantité par quantité
        assertEquals("d'autres trous", emptyList<String>(), french.keys.filter { '#' !in it && holes(french.getValue(it)) != holes(english.getValue(it)) })
    }

    @Test fun `l'anglais d'Android ne garde rien du français`() {
        assertEquals(emptyList<String>(), texts("values-en").filterValues { FRENCH_SIGNS.containsMatchIn(it.replace(KEPT, "")) }.keys.toList())
    }

    // ── Les textes du Kotlin ────────────────────────────────────────────

    /** Un littéral du code : où il commence et finit, ce qu'il dit (« ¤ » à la place d'un `${…}`, d'un `$nom`), sa ligne. */
    private data class Literal(val start: Int, val end: Int, val said: String, val line: Int)

    /** Les littéraux `"…"` d'un fichier, les plus extérieurs, hors des commentaires ; ceux d'un gabarit n'en font pas partie. */
    private fun literals(t: String): List<Literal> {
        val out = mutableListOf<Literal>()

        fun string(at: Int): Pair<Int, String> {
            if (t.startsWith("\"\"\"", at)) {
                var e = t.indexOf("\"\"\"", at + 3) + 3
                while (e < t.length && t[e] == '"') e++
                return e to t.substring(at + 3, e - 3)
            }
            val said = StringBuilder()
            var k = at + 1
            while (t[k] != '"') {
                when {
                    t[k] == '\\' -> { if (t[k + 1] != 'u') said.append(t[k + 1]); k += 2 }
                    t.startsWith("\${", k) -> {
                        var depth = 0
                        k++
                        while (true) {
                            when (t[k]) {
                                '"' -> { k = string(k).first; continue }
                                '\'' -> { k = t.indexOf('\'', if (t[k + 1] == '\\') k + 3 else k + 1) + 1; continue }
                                '{' -> depth++
                                '}' -> depth--
                            }
                            k++
                            if (depth == 0) break
                        }
                        said.append(HOLE)
                    }
                    t[k] == '$' && (t[k + 1].isLetter() || t[k + 1] == '_') -> {
                        k++
                        while (t[k].isLetterOrDigit() || t[k] == '_') k++
                        said.append(HOLE)
                    }
                    else -> said.append(t[k++])
                }
            }
            return k + 1 to said.toString()
        }

        var i = 0
        while (i < t.length) {
            when {
                t.startsWith("//", i) -> i = t.indexOf('\n', i).let { if (it < 0) t.length else it }
                t.startsWith("/*", i) -> i = t.indexOf("*/", i) + 2
                t[i] == '"' -> string(i).let { (end, said) ->
                    out += Literal(i, end, said, t.substring(0, i).count { it == '\n' } + 1)
                    i = end
                }
                t[i] == '\'' -> i = t.indexOf('\'', if (t[i + 1] == '\\') i + 3 else i + 1) + 1
                else -> i++
            }
        }
        return out
    }

    private val files = sources.walkTopDown().filter { it.extension == "kt" }.sorted().toList()
    private fun pathOf(f: File) = f.relativeTo(sources).path

    /** Ce qui précède un texte qu'on ne lit pas à l'écran : un journal, une exception, une expression, une annotation. */
    private val unread = Regex("(\\blogger\\.\\w\\([^\\n]*|\\bLog\\.\\w+\\([^\\n]*|\\bthrow [^\\n]*|\\b(error|check|require|checkNotNull|requireNotNull)\\([^\\n]*|\\w*Exception\\(|Regex\\(\\s*|@\\w+\\([^\\n]*)$")

    private fun french(said: String) = FRENCH_SIGNS.containsMatchIn(said) || (' ' in said.trim() && FRENCH_WORDS.containsMatchIn(said))

    @Test fun `un texte français du Kotlin a son anglais à côté`() {
        val found = mutableListOf<String>()
        for (f in files) {
            val path = pathOf(f)
            if (path in WITHOUT_TEXT) continue
            val t = f.readText()
            var second = false
            for (l in literals(t)) {
                val before = t.substring(maxOf(0, l.start - 200), l.start)
                if (Regex("\\beither\\(\\s*$").containsMatchIn(before)) { second = true; continue }
                if (second) {
                    second = false
                    if (Regex(",\\s*$").containsMatchIn(before)) continue
                }
                if (!french(l.said) || unread.containsMatchIn(before)) continue
                if (CODES[path].orEmpty().any { it == l.said.trim() }) continue
                found += "$path:${l.line} ${l.said}"
            }
        }
        assertEquals("à écrire dans either(\"…\", \"…\")", "", found.joinToString("\n"))
    }

    @Test fun `l'anglais du Kotlin ne garde rien du français`() {
        val found = mutableListOf<String>()
        for (f in files) {
            val t = f.readText()
            var french = false
            for (l in literals(t)) {
                if (Regex("\\beither\\(\\s*$").containsMatchIn(t.substring(maxOf(0, l.start - 40), l.start))) { french = true; continue }
                if (!french) continue
                french = false
                if (Regex(",\\s*$").containsMatchIn(t.substring(maxOf(0, l.start - 20), l.start)) && FRENCH_SIGNS.containsMatchIn(l.said.replace(KEPT, ""))) found += "${pathOf(f)}:${l.line} ${l.said}"
            }
        }
        assertEquals("", found.joinToString("\n"))
    }

    @Test fun `une exception à la règle désigne encore quelque chose`() {
        assertEquals(emptyList<String>(), WITHOUT_TEXT.filterNot { File(sources, it).exists() })
        for ((path, said) in CODES) {
            val there = literals(File(sources, path).readText()).map { it.said.trim() }.toSet()
            assertEquals(path, emptyList<String>(), said.filterNot { it in there })
        }
    }

    private companion object {
        const val HOLE = '¤'

        /** Ce qui reste en français dans un texte anglais : un code du coffre, un chemin de la console, un nom. */
        val KEPT = Regex("⟦[^⟧]*⟧|Réglages|Notifications du téléphone|Carte et téléphone|Géoplateforme")
        val FRENCH_SIGNS = Regex("[éèêëàâçùûôîïœÉÈÊÀÇÔŒ«»]| [:;!?]( |$)")
        val FRENCH_WORDS = Regex("\\b(le|la|les|un|une|des|du|pas|et|ou|au|en|sur|dans|par|pour|ton|ta|tes|elle|de|à|est|ne|que|qui|ce|son|sa|ses|avec|sans)\\b", RegexOption.IGNORE_CASE)

        /** Aucun texte à lire : la phonétique du français qu'elle parle, et la table des deux langues. */
        val WITHOUT_TEXT = setOf("avatar3d/FrenchVisemes.kt", "avatar3d/SpeechBeats.kt", "core/Language.kt")

        /** Ce qui ressemble à un texte et n'en est pas un : un mot du serveur qu'on compare, une clé. */
        val CODES: Map<String, List<String>> = mapOf(
            "core/DateNames.kt" to listOf(
                "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
                "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.",
            ),
            "core/AppGraph.kt" to listOf("Mika-Android/¤ (Android ¤; ¤)"),
            "avatar3d/AvatarResources.kt" to listOf("default-src 'none'; script-src ¤; style-src 'unsafe-inline';"),
            // une commande qu'on tape, et l'émotion dont on ôte la ponctuation
            "data/chat/Strands.kt" to listOf("désarchiver"),
            "data/mind/MindLabels.kt" to listOf("!"),
            "data/moi/MoiRules.kt" to listOf("œ"),
            // le corps d'un refus de la carte à elle-même : MapLibre seul le lit
            "data/moi/carte/MapHttp.kt" to listOf("La carte ne parle qu'au serveur de Mika."),
            // ce que dit le serveur : le genre d'un fait, un geste, l'issue d'une procédure
            "data/moi/carte/FicheRules.kt" to listOf("téléphone"),
            "data/moi/mail/MailRules.kt" to listOf("archivé", "déplacé", "répondu", "supprimé"),
            "data/moi/servers/ServersRules.kt" to listOf("acceptée", "refusée", "expirée"),
            // un repère de l'écran, jamais montré
            "ui/carte/EventsTab.kt" to listOf("échec"),
            "ui/carte/ExplorerTab.kt" to listOf("échec"),
        )
    }
}

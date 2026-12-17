package fr.qwartz.mika.ui.chat

import fr.qwartz.mika.core.either
import fr.qwartz.mika.core.labelled
import fr.qwartz.mika.data.chat.MessageStatus
import fr.qwartz.mika.data.chat.Sender
import fr.qwartz.mika.data.chat.StoredMessage
import fr.qwartz.mika.ui.components.InlineMarkup
import fr.qwartz.mika.ui.components.ProMarkdown
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Ce qu'une bulle écrit et ce qu'elle dit à un lecteur d'écran. Pur, pour que les tests n'aient pas
 * besoin d'un écran : l'heure et le fuseau sont passés.
 */
object BubbleContent {
    private val TIME = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)

    /**
     * Le texte de la bulle. Un message de la personne avec des fichiers est enregistré
     * `texte [a.png, b.pdf]` (la même composition que le serveur) ; ici les fichiers ont leurs puces,
     * la bulle n'écrit que ce qui a été tapé.
     */
    fun text(m: StoredMessage): String {
        if (m.sender != Sender.USER || m.attachments.isEmpty()) return m.text
        m.matchText?.let { return it }
        val label = "[" + m.attachments.map { it.name }.filter { it.isNotEmpty() }.joinToString(", ") + "]"
        return when {
            m.text == label -> ""
            m.text.endsWith(" $label") -> m.text.removeSuffix(" $label")
            else -> m.text
        }
    }

    /** Ce qui sépare deux bulles d'une réponse de Mika : une ligne vide. */
    private val BREAK = Regex("\\n\\s*\\n")

    /**
     * Les bulles d'une réponse de Mika, dans l'ordre (une seule sans ligne vide) : le serveur garde une
     * seule réponse et sépare ses bulles par une ligne vide (ADR 0112).
     */
    fun parts(text: String): List<String> =
        text.split(BREAK).map { it.trim() }.filter { it.isNotEmpty() }.ifEmpty { listOf(text.trim()) }

    /** « 21:04 » sous la bulle. */
    fun time(ts: Long, zone: ZoneId): String = TIME.format(Instant.ofEpochMilli(ts).atZone(zone))

    /** « 21 h 04 » : ce qu'un lecteur d'écran prononce bien, contrairement à « 21:04 ». */
    fun spokenTime(ts: Long, zone: ZoneId): String {
        val t = Instant.ofEpochMilli(ts).atZone(zone)
        val minutes = t.minute.toString().padStart(2, '0')
        return either("${t.hour} h $minutes", "${t.hour}:$minutes")
    }

    /** L'état d'un message envoyé, en mots ; `null` pour une parole de Mika. */
    fun status(m: StoredMessage, read: Boolean): String? {
        if (m.sender != Sender.USER) return null
        return when {
            m.status == MessageStatus.PENDING -> either("en attente d'envoi", "waiting to be sent")
            m.status == MessageStatus.FAILED -> either("refusé — ${m.reason ?: "refusé par le serveur"}", "refused — ${m.reason ?: "refused by the server"}")
            read -> either("lu", "read")
            else -> either("envoyé", "sent")
        }
    }

    /**
     * Une bulle = un nœud pour le lecteur d'écran : « Toi, 21 h 04, envoyé : salut » ou
     * « Mika, 21 h 05 : coucou. Fichiers : liste.md ». Un message pro le dit (« mode pro »), et une réponse pro
     * relue ses outils ([tools], ADR 0116).
     */
    fun describe(m: StoredMessage, read: Boolean, zone: ZoneId, part: String? = null, tools: String? = null): String {
        val who = if (m.sender == Sender.USER) either("Toi", "You") else "Mika"
        val head = listOfNotNull(who, spokenTime(m.ts, zone), either("mode pro", "pro mode").takeIf { m.isPro }, status(m, read))
            .joinToString(", ")
        val shown = part ?: text(m)
        val body = if (m.isPro && m.sender == Sender.MIKA) ProMarkdown.plain(shown) else InlineMarkup.plain(shown)
        val files = m.attachments.map { it.name }.filter { it.isNotEmpty() }
        val tail = if (files.isEmpty()) "" else (if (body.isEmpty()) "" else ". ") + either("Fichiers : ", "Files: ") + files.joinToString(", ")
        val used = if (tools.isNullOrEmpty()) "" else either(". Outils : $tools", ". Tools: $tools")
        return labelled(head, "$body$tail$used")
    }
}

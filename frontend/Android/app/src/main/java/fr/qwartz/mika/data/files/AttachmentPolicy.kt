package fr.qwartz.mika.data.files

import fr.qwartz.mika.core.Language
import fr.qwartz.mika.core.either
import fr.qwartz.mika.core.octets
import fr.qwartz.mika.data.net.ChatFrameWriter
import fr.qwartz.mika.data.net.MikaProtocol
import java.text.NumberFormat

/**
 * Ce qu'on peut joindre, et ce qu'on dit de ce qui ne passe pas — avant que rien ne quitte le
 * téléphone : un fichier refusé ici n'atteindra jamais le serveur, aucun accusé ne le dirait.
 * Formules reprises du client web (ChatOverlay.ts `handleFiles`).
 */
object AttachmentPolicy {

    /** Le résultat d'un ajout : ce qui est retenu, et ce qu'il faut en dire. */
    data class Admission<T>(val accepted: List<T>, val notices: List<String>)

    /**
     * Ajouter des fichiers à ceux déjà joints. [sizeOf] et [nameOf] lisent un candidat ; un candidat
     * de taille négative est illisible.
     */
    fun <T> admit(alreadyAttached: Int, candidates: List<T>, nameOf: (T) -> String, sizeOf: (T) -> Long): Admission<T> {
        val notices = mutableListOf<String>()
        val room = (MikaProtocol.MAX_ATTACHMENTS - alreadyAttached).coerceAtLeast(0)
        val dropped = candidates.size - room
        if (dropped > 0) notices += tooMany(dropped)
        val accepted = mutableListOf<T>()
        for (c in candidates.take(room)) {
            val size = sizeOf(c)
            when {
                size < 0 -> notices += unreadable(nameOf(c))
                size > MikaProtocol.MAX_FILE_BYTES -> notices += tooLarge(nameOf(c), size)
                else -> accepted += c
            }
        }
        return Admission(accepted, notices)
    }

    /** « 2 fichiers ignorés : maximum 5 pièces jointes. » */
    fun tooMany(dropped: Int): String = if (dropped > 1) {
        either("$dropped fichiers ignorés : maximum ${MikaProtocol.MAX_ATTACHMENTS} pièces jointes.", "$dropped files ignored: ${MikaProtocol.MAX_ATTACHMENTS} attachments at most.")
    } else {
        either("1 fichier ignoré : maximum ${MikaProtocol.MAX_ATTACHMENTS} pièces jointes.", "1 file ignored: ${MikaProtocol.MAX_ATTACHMENTS} attachments at most.")
    }

    /** « photo.jpg ignoré : 7,2 Mo (maximum 5 Mo). » */
    fun tooLarge(name: String, size: Long): String =
        either("$name ignoré : ${formatSize(size)} (maximum ${formatSize(MikaProtocol.MAX_FILE_BYTES)}).", "$name ignored: ${formatSize(size)} (${formatSize(MikaProtocol.MAX_FILE_BYTES)} at most).")

    fun unreadable(name: String): String = either("$name illisible : non joint.", "$name unreadable: not attached.")

    /** Une photo réduite pour passer : on le dit, la personne n'enverra pas l'original. */
    fun reduced(name: String, toFitMessage: Boolean): String =
        if (toFitMessage) either("$name réduite pour tenir dans un seul message.", "$name reduced to fit in a single message.") else either("$name réduite pour tenir sous 5 Mo.", "$name reduced to stay under 5 MB.")

    /** « 312 o », « 12 Ko », « 7,2 Mo » : la taille d'une pièce jointe, sous sa puce. */
    fun humanSize(bytes: Long): String = when {
        bytes < 1024 -> octets(bytes)
        bytes < 1024 * 1024 -> either("${(bytes + 512) / 1024} Ko", "${(bytes + 512) / 1024} KB")
        else -> formatSize(bytes)
    }

    val TOO_HEAVY = either("Trop lourd pour un seul message (11 Mo de fichiers au plus) : envoie le reste à part.", "Too big for a single message (11 MB of files at most): send the rest separately.")

    /** Pourquoi ce message ne peut pas partir tel quel, ou `null` s'il le peut. */
    fun checkSend(text: String, files: List<StagedFile>): String? {
        if (text.isEmpty() && files.isEmpty()) return either("Message vide.", "Empty message.")
        if (text.length > MikaProtocol.MAX_MESSAGE_CHARS) {
            return either("Message trop long : ${MikaProtocol.MAX_MESSAGE_CHARS} caractères au plus.", "Message too long: ${MikaProtocol.MAX_MESSAGE_CHARS} characters at most.")
        }
        if (files.size > MikaProtocol.MAX_ATTACHMENTS) {
            return either("${MikaProtocol.MAX_ATTACHMENTS} pièces jointes au plus.", "${MikaProtocol.MAX_ATTACHMENTS} attachments at most.")
        }
        files.firstOrNull { it.size > MikaProtocol.MAX_FILE_BYTES }?.let { return tooLarge(it.name, it.size) }
        val total = files.sumOf { it.size }
        val frame = ChatFrameWriter.base64Length(total) + text.length * 6L + 4096
        if (total > MikaProtocol.MAX_FILES_BYTES_PER_MESSAGE || frame > MikaProtocol.MAX_FRAME_BYTES) return TOO_HEAVY
        return null
    }

    /** « 7,2 Mo » — un refus qui donne la taille dit du même coup pourquoi. */
    fun formatSize(bytes: Long): String {
        val format = NumberFormat.getNumberInstance(Language.locale).apply { maximumFractionDigits = 1 }
        return either("${format.format(bytes / (1024.0 * 1024.0))} Mo", "${format.format(bytes / (1024.0 * 1024.0))} MB")
    }

    /** La sorte d'une pièce jointe, d'après son type (`protocol.py::Attachment.kind`). */
    fun kindOf(mime: String): String = when (mime.substringBefore('/')) {
        "image" -> "image"
        "audio" -> "audio"
        else -> "file"
    }
}

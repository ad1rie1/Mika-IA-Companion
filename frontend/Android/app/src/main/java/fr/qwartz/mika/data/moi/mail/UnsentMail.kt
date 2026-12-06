package fr.qwartz.mika.data.moi.mail

import fr.qwartz.mika.ui.Route
import kotlinx.serialization.SerializationException
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** Ce qu'« Écrire » tenait, champ par champ, quand on l'a quitté sans l'envoyer. */
data class UnsentMail(
    val from: String,
    val to: List<MailPerson>,
    val cc: List<MailPerson>,
    val bcc: List<MailPerson>,
    val toText: String,
    val ccText: String,
    val bccText: String,
    val showCc: Boolean,
    val showBcc: Boolean,
    val subject: String,
    val body: String,
    val quote: Boolean,
    val carry: Boolean,
    val pieces: List<OutgoingPiece>,
    val fromDraft: String,
    val asked: Boolean,
    /** Qui signe son brouillon repris ([draftSender]) : ce qui part par lui part dans sa voix. */
    val draftFrom: String = "",
) {
    /** La forme que garde l'état sauvé de l'écran ([SavedMail]) : une pièce sans adresse de document ne s'y garde pas. */
    fun saved(): SavedMail = SavedMail(
        from, to, cc, bcc, toText, ccText, bccText, showCc, showBcc, subject, body, quote, carry,
        pieces.mapNotNull { p -> p.source?.let { SavedPiece(it, p.name, p.mime, p.size) } }, fromDraft, asked, draftFrom,
    )
}

/** Une pièce dans l'état sauvé : l'adresse de son document, son nom, son type, sa taille. */
@Serializable
data class SavedPiece(val uri: String, val name: String, val mime: String, val size: Long)

/**
 * Ce qu'« Écrire » tenait, sous la forme que garde l'état sauvé de l'écran : Android tue l'application en arrière-plan,
 * la pile d'écrans revient, et ce qui était écrit avec elle (la session, elle, n'a plus rien en mémoire). Les pièces
 * reviennent par l'adresse de leur document ([piece], `ContentResolver.savedPiece`).
 */
@Serializable
data class SavedMail(
    val from: String = "",
    val to: List<MailPerson> = emptyList(),
    val cc: List<MailPerson> = emptyList(),
    val bcc: List<MailPerson> = emptyList(),
    val toText: String = "",
    val ccText: String = "",
    val bccText: String = "",
    val showCc: Boolean = false,
    val showBcc: Boolean = false,
    val subject: String = "",
    val body: String = "",
    val quote: Boolean = true,
    val carry: Boolean = true,
    val pieces: List<SavedPiece> = emptyList(),
    val fromDraft: String = "",
    val asked: Boolean = false,
    val draftFrom: String = "",
) {
    fun unsent(piece: (SavedPiece) -> OutgoingPiece): UnsentMail = UnsentMail(
        from, to, cc, bcc, toText, ccText, bccText, showCc, showBcc, subject, body, quote, carry,
        pieces.map(piece), fromDraft, asked, draftFrom,
    )

    fun encode(): String = JSON.encodeToString(serializer(), this)

    companion object {
        private val JSON = Json { ignoreUnknownKeys = true }

        /** Illisible (une forme d'avant) : rien ne revient, plutôt qu'un écran qui tombe. */
        fun decode(text: String): SavedMail? = try {
            JSON.decodeFromString(serializer(), text)
        } catch (_: SerializationException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }
    }
}

/**
 * Les mails commencés et pas envoyés de la session, chacun sous son écriture : la route (même mode, même mail, même
 * brouillon). Un lien profond (une notification, un partage vers Mika) remplace la pile sans demander : ce qui était
 * écrit attend ici, en mémoire seulement, et revient quand on rouvre la même écriture. Effacé à l'envoi, à l'abandon
 * confirmé et à la déconnexion (`AppGraph.onWipe`).
 */
class UnsentMails {
    private val kept = HashMap<Route.MailCompose, UnsentMail>()

    /** L'écran s'en va sans que rien soit parti : ce qui est écrit attend sa route. */
    fun keep(route: Route.MailCompose, mail: UnsentMail) = synchronized(kept) { kept[route] = mail }

    /** La même écriture rouverte : ce qu'elle tenait, rendu une fois. */
    fun take(route: Route.MailCompose): UnsentMail? = synchronized(kept) { kept.remove(route) }

    /** Parti, ou abandonné : rien n'attend plus. */
    fun drop(route: Route.MailCompose) {
        synchronized(kept) { kept.remove(route) }
    }

    fun clear() = synchronized(kept) { kept.clear() }
}

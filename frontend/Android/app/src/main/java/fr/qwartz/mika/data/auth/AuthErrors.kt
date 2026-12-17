package fr.qwartz.mika.data.auth

import fr.qwartz.mika.core.either
import java.io.IOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import javax.net.ssl.SSLException

/** Une erreur de connexion, dite en français ; [retryAfterSeconds] pour un bouton à compte à rebours. */
data class AuthError(val message: String, val retryAfterSeconds: Long? = null)

/** Ce que l'écran de connexion dit d'un refus ou d'une panne — une phrase sur quoi faire, pas un code. */
object AuthErrors {
    const val DEFAULT_RETRY_AFTER_S = 60L

    val INVALID_CREDENTIALS = either("Identifiants invalides.", "Invalid credentials.")
    val OUTDATED_SERVER = either("Ce serveur ne propose pas encore la connexion par jeton — mets Mika à jour.", "This server doesn't offer token sign-in yet — update Mika.")
    val UNKNOWN_HOST = either("Serveur introuvable : vérifie l'adresse.", "Server not found: check the address.")
    val TLS_REFUSED = either("Certificat HTTPS refusé.", "HTTPS certificate refused.")
    val SESSION_EXPIRED = either("Ta session a expiré ou a été révoquée — reconnecte-toi.", "Your session has expired or was revoked — sign in again.")
    val SESSION_TO_REOPEN = either("Session à rouvrir sur cet appareil.", "Session to be reopened on this device.")

    fun forHttp(code: Int, serverError: String?, retryAfter: String?, nowMs: Long): AuthError {
        val said = serverError?.trim()?.takeIf { it.isNotEmpty() }
        return when {
            code == 401 -> AuthError(said ?: INVALID_CREDENTIALS)
            code == 400 -> AuthError(said ?: either("Requête refusée par le serveur (400).", "Request refused by the server (400)."))
            code == 403 -> AuthError(either("Le serveur a refusé la demande (403).", "The server refused the request (403)."))
            code == 404 -> AuthError(OUTDATED_SERVER)
            code == 429 -> {
                val seconds = parseRetryAfter(retryAfter, nowMs) ?: DEFAULT_RETRY_AFTER_S
                AuthError(either("Trop de tentatives. Réessaie dans $seconds s.", "Too many attempts. Try again in $seconds s."), seconds)
            }
            code in 500..599 -> AuthError(either("Erreur du serveur ($code).", "Server error ($code)."))
            else -> AuthError(either("Réponse inattendue du serveur ($code).", "Unexpected reply from the server ($code)."))
        }
    }

    fun forException(error: Throwable, hostPort: String): AuthError = when (error) {
        is UnknownHostException -> AuthError(UNKNOWN_HOST)
        is SSLException -> AuthError(TLS_REFUSED)
        is ConnectException, is SocketTimeoutException, is NoRouteToHostException -> AuthError(
            either("Le serveur ne répond pas ($hostPort). Est-il lancé et joignable depuis ce téléphone ?", "The server isn't responding ($hostPort). Is it running and reachable from this phone?"),
        )
        is IOException -> AuthError(either("Connexion impossible au serveur ($hostPort).", "Can't connect to the server ($hostPort)."))
        else -> AuthError(either("Erreur inattendue : ${error.javaClass.simpleName}.", "Unexpected error: ${error.javaClass.simpleName}."))
    }

    /** `Retry-After` : des secondes, ou une date HTTP. Au moins une seconde ; illisible → `null`. */
    fun parseRetryAfter(header: String?, nowMs: Long): Long? {
        val value = header?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        value.toLongOrNull()?.let { return it.coerceAtLeast(1) }
        return try {
            val at = ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli()
            ((at - nowMs + 999) / 1000).coerceAtLeast(1)
        } catch (_: DateTimeParseException) {
            null
        }
    }
}

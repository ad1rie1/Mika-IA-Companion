package fr.qwartz.mika.data.mind

import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.net.LinkState
import kotlin.math.ceil

/**
 * La ligne sous son nom, par priorité : un problème de lien d'abord (on ne dit pas « éveillée » de
 * quelqu'un qu'on ne joint pas), puis « en train d'écrire… », puis son sommeil, puis son humeur.
 */
object StatusLine {
    /** En dessous, l'émotion n'est pas assez marquée pour être dite. */
    const val EMOTION_MIN_INTENSITY = 0.25

    fun of(link: LinkState, typing: Boolean, mind: MindState?, nowElapsedMs: Long): String {
        linkProblem(link, nowElapsedMs)?.let { return it }
        if (typing) return either("en train d'écrire…", "typing…")
        if (mind == null) return either("en ligne", "online")
        when (mind.sleepPhase) {
            SleepPhases.LIGHT -> return either("dort", "asleep")
            SleepPhases.REM -> return either("dort · rêve", "asleep · dreaming")
            SleepPhases.DEEP -> return either("dort profondément", "in deep sleep")
        }
        val parts = mutableListOf(either("éveillée", "awake"))
        val mood = mind.mood
        if (mood != null && mood.emotion != "neutral" && mood.intensity >= EMOTION_MIN_INTENSITY) {
            parts += MindLabels.emotionLower(mood.emotion)
        }
        return parts.joinToString(" · ")
    }

    fun linkProblem(link: LinkState, nowElapsedMs: Long): String? = when (link) {
        LinkState.Online -> null
        LinkState.Connecting -> either("connexion…", "connecting…")
        LinkState.Idle -> either("hors ligne", "offline")
        LinkState.NoNetwork -> either("pas de réseau", "no network")
        LinkState.SessionExpired -> either("session expirée", "session expired")
        is LinkState.Refused -> either("connexion refusée", "connection refused")
        is LinkState.Offline -> {
            val seconds = ceil((link.retryAtElapsedMs - nowElapsedMs) / 1000.0).toLong()
            if (seconds <= 0) either("connexion…", "connecting…") else either("hors ligne · nouvel essai dans $seconds s", "offline · trying again in $seconds s")
        }
    }
}

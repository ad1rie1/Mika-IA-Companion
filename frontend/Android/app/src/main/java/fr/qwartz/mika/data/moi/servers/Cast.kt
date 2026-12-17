package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.decimal
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.time.ZoneId

/*
 * L'écran enregistré d'une session (asciicast v2, ADR 0334), rejoué par le lecteur : où en est l'écran ([CastCursor]),
 * le pas de la lecture ([CastPlay]), le fichier qu'on télécharge ([CastFiles]). Pur : l'écran lui-même (un xterm en
 * lecture seule) n'en reçoit que des étapes.
 */

/** Ce que l'écran doit faire pour arriver à un moment. */
sealed interface CastStep {
    /** Repartir d'un écran vide (on revient en arrière). */
    data object Reset : CastStep
    data class Resize(val cols: Int, val rows: Int) : CastStep
    data class Write(val text: String) : CastStep
}

/**
 * Jusqu'où l'écran a été écrit : l'événement suivant et le temps. Aller plus loin écrit la suite ; revenir en arrière
 * repart du début (comme le lecteur du web). Un curseur par écran : un écran neuf (l'écran recréé) en prend un neuf.
 */
class CastCursor(private val header: ScreenHeader) {
    private var written = 0
    private var writtenT = -1.0

    fun seek(events: List<CastEvent>, t: Double): List<CastStep> {
        val out = ArrayList<CastStep>()
        if (t < writtenT) {
            out += CastStep.Reset
            written = 0
            writtenT = -1.0
        }
        if (written == 0) out += CastStep.Resize(header.width.takeIf { it > 0 } ?: 80, header.height.takeIf { it > 0 } ?: 24)
        val text = StringBuilder()
        while (written < events.size && events[written].t <= t + 1e-6) {
            val e = events[written]
            when (e.kind) {
                "o" -> text.append(e.data)
                "r" -> {
                    if (text.isNotEmpty()) {
                        out += CastStep.Write(text.toString())
                        text.clear()
                    }
                    resizeOf(e.data)?.let { out += it }
                }
            }
            written++
        }
        if (text.isNotEmpty()) out += CastStep.Write(text.toString())
        writtenT = t
        return out
    }

    companion object {
        private val SIZE = Regex("^(\\d{1,4})x(\\d{1,4})$")

        /** Un événement `r` (`120x40`) ; `null` s'il est illisible. */
        fun resizeOf(data: String): CastStep.Resize? {
            val m = SIZE.find(data) ?: return null
            return CastStep.Resize(maxOf(2, m.groupValues[1].toInt()), maxOf(2, m.groupValues[2].toInt()))
        }
    }
}

/** Le pas de la lecture : toutes les [TICK_MS], le temps avance selon la vitesse, et saute un silence si on le veut. */
object CastPlay {
    const val TICK_MS = 100L
    /** Au plus tant de pages d'écran lues (au plus 5 000 événements chacune) : au-delà, la fin n'est pas rejouée. */
    const val MAX_PAGES = 60
    val SPEEDS = listOf(0.5, 1.0, 2.0, 4.0)

    /** Le temps suivant, et si la lecture est arrivée au bout. */
    fun next(t: Double, speed: Double, skip: Boolean, events: List<CastEvent>, duration: Double): Pair<Double, Boolean> {
        var n = t + (TICK_MS / 1000.0) * speed
        if (skip) n = maxOf(n, ServersWords.skipSilence(events, t))
        return if (n >= duration) duration to true else n to false
    }

    /** Le moment où ouvrir : la seconde demandée, l'instant d'une commande trouvée (une seconde avant), sinon la fin. */
    fun place(at: Double?, atMs: Long?, started: Long, duration: Double): Double {
        val t = when {
            at != null -> at
            atMs != null && atMs > 0 -> (atMs - started) / 1000.0 - 1
            else -> duration
        }
        return t.coerceIn(0.0, maxOf(0.0, duration))
    }

    /** « 0,5× », « 2× ». */
    fun speedWords(v: Double): String = (if (v % 1.0 == 0.0) v.toLong().toString() else decimal(v.toString())) + "×"
}

/** Ce que « Télécharger » écrit : l'asciicast tel que le serveur l'a gardé, ou, sans écran, les commandes en texte. */
object CastFiles {
    /** L'asciicast v2 : l'en-tête sur la première ligne, puis un événement par ligne. Aucune valeur injectée n'y est. */
    fun cast(header: ScreenHeader, events: List<CastEvent>, started: Long): String {
        val head = linkedMapOf<String, JsonElement>(
            "version" to JsonPrimitive(2),
            "width" to JsonPrimitive(header.width.takeIf { it > 0 } ?: 80),
            "height" to JsonPrimitive(header.height.takeIf { it > 0 } ?: 24),
            "timestamp" to JsonPrimitive(header.timestamp ?: (started / 1000)),
        )
        header.title?.takeIf { it.isNotBlank() }?.let { head["title"] = JsonPrimitive(it) }
        val lines = ArrayList<String>(events.size + 1)
        lines += JsonObject(head).toString()
        for (e in events) lines += JsonArray(listOf(JsonPrimitive(e.t), JsonPrimitive(e.kind), JsonPrimitive(e.data))).toString()
        return lines.joinToString("\n", postfix = "\n")
    }

    /** Sans écran : chaque commande, qui, son code, sa sortie (masquée par le serveur). */
    fun commands(commands: List<Command>, zone: ZoneId = ZoneId.systemDefault()): String =
        commands.joinToString("\n") { c ->
            val code = c.exitStatus?.let { " · code $it" }.orEmpty()
            "# ${ServersWords.hhmmss(c.at, zone)} · ${ServersWords.whoName(c.who)}$code\n$ ${c.text}\n${c.output}${if (c.outputCut) "\n…" else ""}\n"
        }

    fun castName(session: Int): String = "session-$session.cast"
    fun textName(session: Int): String = "session-$session.txt"
    const val CAST_MIME = "application/x-asciicast"
    const val TEXT_MIME = "text/plain"
}

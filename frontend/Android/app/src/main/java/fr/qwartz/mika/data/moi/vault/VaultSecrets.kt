package fr.qwartz.mika.data.moi.vault

import fr.qwartz.mika.core.either

/*
 * Ce que le Coffre montre d'une valeur, et combien de temps (ADR 0329), porté de `screens/coffre/secrets.ts` : une
 * valeur révélée l'est `hide_after_s` secondes (30 par défaut), puis masquée de nouveau ; un code 2FA, le temps qui lui
 * reste ; une valeur copiée quitte le presse-papier au bout du même délai ([ClipPolicy]). Chaque valeur vient
 * d'un `POST` de l'API, qui l'inscrit à l'historique ; elle ne vit qu'ici, en mémoire — ni base, ni cache, ni journal,
 * ni état sauvé.
 *
 * Purs : l'heure leur est donnée ([now]), l'écran décide quand se redessiner. Les tests les jugent sur une horloge
 * fausse.
 */

/** La clé d'une valeur montrée : l'entrée (`12`) ou la carte (`c3`, `e12`), et sa part (`secret`, `notes`,
 *  `field:4`, `version:7`). */
fun secretKey(ref: String, part: String): String = "$ref|$part"

/** Les valeurs révélées, chacune jusqu'à son échéance. */
class ShownValues(private val now: () -> Long) {
    private class Shown(val value: String, val until: Long)

    private val values = LinkedHashMap<String, Shown>()

    /** Montrer [value] [seconds] secondes (au moins une) ; une valeur déjà montrée repart pour un délai entier. */
    fun show(key: String, value: String, seconds: Int) {
        values[key] = Shown(value, now() + seconds.coerceAtLeast(1) * 1000L)
    }

    /** La valeur, tant qu'elle se montre ; échue, elle s'oublie. */
    fun get(key: String): String? {
        val s = values[key] ?: return null
        if (s.until <= now()) {
            values.remove(key)
            return null
        }
        return s.value
    }

    fun has(key: String): Boolean = get(key) != null

    /** Masquer tout de suite (le bouton « Masquer », une entrée supprimée). */
    fun hide(key: String) {
        values.remove(key)
    }

    /** Tout masquer (l'écran qu'on quitte, une autre session). */
    fun hideAll() {
        values.clear()
    }

    /** Les valeurs échues s'oublient ; rend vrai si l'une l'était (l'écran se redessine). */
    fun sweep(): Boolean {
        val t = now()
        return values.entries.removeAll { it.value.until <= t }
    }

    /** L'échéance la plus proche (ms), ou `null` : rien ne se montre. */
    fun nextExpiry(): Long? = values.values.minOfOrNull { it.until }

    val size: Int get() = values.size

    override fun toString(): String = "ShownValues(${values.keys})"
}

/** Le code 2FA montré, jusqu'à la fin de sa période (le serveur dit les secondes qui lui restent). */
data class ShownCode(val code: String, val remaining: Int, val period: Int) {
    /** Où en est l'anneau, de 1 (tout neuf) à 0. */
    val share: Float get() = (remaining.toFloat() / period.coerceAtLeast(1)).coerceIn(0f, 1f)

    override fun toString(): String = "ShownCode(•••, $remaining/$period)"
}

class TotpCodes(private val now: () -> Long) {
    private class Held(val code: String, val until: Long, val period: Int)

    private val codes = LinkedHashMap<String, Held>()

    fun set(key: String, got: TotpCode) {
        codes[key] = Held(got.code, now() + got.remaining.coerceAtLeast(0) * 1000L, got.period.takeIf { it > 0 } ?: 30)
    }

    /** Le code et ses secondes, ou `null` : jamais lu, ou échu (il s'oublie). */
    fun get(key: String): ShownCode? {
        val c = codes[key] ?: return null
        val remaining = ((c.until - now() + 999) / 1000).toInt()
        if (remaining <= 0) {
            codes.remove(key)
            return null
        }
        return ShownCode(c.code, remaining, c.period)
    }

    fun forget(key: String) {
        codes.remove(key)
    }

    fun clear() {
        codes.clear()
    }

    fun sweep(): Boolean {
        val t = now()
        return codes.entries.removeAll { it.value.until <= t }
    }

    val size: Int get() = codes.size
}

/**
 * Vider le presse-papier après une copie du Coffre ? Seulement si c'est la dernière copie que le Coffre y a mise
 * ([stamp] = [latest]). Au premier plan, Android laisse lire l'étiquette de ce qu'il tient ([currentLabel]) : une autre
 * étiquette, c'est une copie d'ailleurs, on n'y touche pas. En arrière-plan — le cas courant : on a copié ici pour
 * coller dans le navigateur — Android ne laisse rien lire (`null`) : on vide **sans pouvoir vérifier**, une copie faite
 * ailleurs entre-temps comprise. Un mot de passe oublié dans le presse-papier coûte plus qu'une copie perdue.
 */
object ClipPolicy {
    val LABEL = either("Mika · Coffre", "Mika · Vault")

    fun shouldClear(stamp: Long, latest: Long, currentLabel: String?): Boolean =
        stamp == latest && (currentLabel == null || currentLabel == LABEL)
}

/**
 * Qui demande que chaque fenêtre soit protégée des captures (FLAG_SECURE) : chaque écran du Coffre, et une carte du
 * chat révélée. Une fenêtre l'est tant qu'au moins un le demande ; [apply] pose ou retire le drapeau quand son compte
 * passe de 0 à 1 ou de 1 à 0.
 *
 * La table ne retient pas ses fenêtres : ses clés sont faibles, ce qu'elle garde pour chacune n'est qu'un compte (rien
 * qui pointe vers la fenêtre — une valeur qui la tiendrait la garderait en vie, avec son activité, après une
 * rotation), et une fenêtre qui n'a plus de demande en sort.
 */
class SecureTable<K : Any>(private val apply: (key: K, secure: Boolean) -> Unit) {
    private val counts = java.util.WeakHashMap<K, IntArray>()

    fun acquire(key: K) {
        val c = counts.getOrPut(key) { IntArray(1) }
        c[0]++
        if (c[0] == 1) apply(key, true)
    }

    fun release(key: K) {
        val c = counts[key] ?: return
        c[0]--
        if (c[0] <= 0) {
            counts.remove(key)
            apply(key, false)
        }
    }

    fun held(key: K): Boolean = (counts[key]?.get(0) ?: 0) > 0

    /** Les fenêtres qui ont encore une demande. */
    val size: Int get() = counts.size
}

package fr.qwartz.mika.data.mind

import fr.qwartz.mika.core.either

/**
 * Tous les libellés français de son état. Les noms restent anglais sur le fil (ceux de
 * `vocab/affect.py`) ; on ne les traduit qu'ici, à un seul endroit — repris de
 * `frontend/Web/src/types/emotions.ts` et de `ui/InnerLifePanel.ts` de l'ancien client 3D (tag `avant-menage`).
 */
object MindLabels {

    data class EmotionMeta(val label: String, val category: Category)

    enum class Category { NEUTRAL, POSITIVE, NEGATIVE, COMPLEX }

    /** Les 29 émotions, dans l'ordre de `emotions.ts`. */
    val EMOTIONS: Map<String, EmotionMeta> = linkedMapOf(
        "neutral" to EmotionMeta(either("Neutre", "Neutral"), Category.NEUTRAL),
        "happy" to EmotionMeta(either("Contente", "Happy"), Category.POSITIVE),
        "excited" to EmotionMeta(either("Excitée !", "Excited!"), Category.POSITIVE),
        // « tendre » : amoureuse ne se dit qu'à la console, et sort du serveur en `love` (ADR 0363)
        "love" to EmotionMeta(either("Tendre", "Tender"), Category.POSITIVE),
        "proud" to EmotionMeta(either("Fière", "Proud"), Category.POSITIVE),
        "grateful" to EmotionMeta(either("Reconnaissante", "Grateful"), Category.POSITIVE),
        "playful" to EmotionMeta(either("Joueuse", "Playful"), Category.POSITIVE),
        "amused" to EmotionMeta(either("Amusée", "Amused"), Category.POSITIVE),
        "hopeful" to EmotionMeta(either("Pleine d'espoir", "Hopeful"), Category.POSITIVE),
        "relieved" to EmotionMeta(either("Soulagée", "Relieved"), Category.POSITIVE),
        "sad" to EmotionMeta(either("Triste", "Sad"), Category.NEGATIVE),
        "angry" to EmotionMeta(either("En colère", "Angry"), Category.NEGATIVE),
        "scared" to EmotionMeta(either("Effrayée", "Scared"), Category.NEGATIVE),
        "disgusted" to EmotionMeta(either("Dégoûtée", "Disgusted"), Category.NEGATIVE),
        "frustrated" to EmotionMeta(either("Frustrée", "Frustrated"), Category.NEGATIVE),
        "lonely" to EmotionMeta(either("Seule", "Lonely"), Category.NEGATIVE),
        "anxious" to EmotionMeta(either("Anxieuse", "Anxious"), Category.NEGATIVE),
        "bored" to EmotionMeta(either("S'ennuie...", "Bored..."), Category.NEGATIVE),
        "jealous" to EmotionMeta(either("Jalouse", "Jealous"), Category.NEGATIVE),
        "surprised" to EmotionMeta(either("Surprise !", "Surprised!"), Category.COMPLEX),
        "thinking" to EmotionMeta(either("Réfléchit...", "Thinking..."), Category.COMPLEX),
        "confused" to EmotionMeta(either("Confuse", "Confused"), Category.COMPLEX),
        "embarrassed" to EmotionMeta(either("Gênée", "Embarrassed"), Category.COMPLEX),
        "nostalgic" to EmotionMeta(either("Nostalgique", "Nostalgic"), Category.COMPLEX),
        "dreamy" to EmotionMeta(either("Rêveuse", "Dreamy"), Category.COMPLEX),
        "determined" to EmotionMeta(either("Déterminée", "Determined"), Category.COMPLEX),
        "mischievous" to EmotionMeta(either("Malicieuse", "Mischievous"), Category.COMPLEX),
        "curious" to EmotionMeta(either("Curieuse", "Curious"), Category.COMPLEX),
        "melancholic" to EmotionMeta(either("Mélancolique", "Melancholic"), Category.COMPLEX),
    )

    fun isEmotionName(value: String?): Boolean = value != null && value in EMOTIONS

    private fun key(name: String?) = name.orEmpty().trim().lowercase()

    /**
     * `curious` → « Curieuse ». Un nom hors des 29 est rendu tel quel, jamais replié sur « Neutre » :
     * la valeur brute dit « cette émotion n'est pas dans la liste » au lieu de mentir.
     */
    fun emotion(name: String?): String = EMOTIONS[key(name)]?.label ?: name.orEmpty()

    /** La forme de la ligne d'état : « curieuse », « excitée », « s'ennuie », « pleine d'espoir ». */
    fun emotionLower(name: String?): String {
        val meta = EMOTIONS[key(name)] ?: return name.orEmpty()
        return meta.label.removeSuffix("...").removeSuffix(" !").trim().lowercase()
    }

    /**
     * `InnerLifePanel.ts::SLEEP_PHASE_META`, les mots de la console (`faculties/body/inspect.py::SLEEP_FR`) : le
     * sommeil léger ouvre chacun de ses cycles de la nuit, il n'écrit pas son journal.
     */
    fun sleepPhase(phase: String?): String = when (phase) {
        SleepPhases.LIGHT -> either("sommeil léger", "light sleep")
        SleepPhases.REM -> either("sommeil paradoxal (elle rêve)", "REM sleep (she's dreaming)")
        SleepPhases.DEEP -> either("sommeil profond", "deep sleep")
        else -> either("éveillée", "awake")
    }

    /** Le moment de la journée (InnerLifePanel.ts:30-38). */
    fun circadianPhase(phase: String?): String? = when (phase) {
        "morning" -> either("Matin", "Morning")
        "afternoon" -> either("Aprem", "Afternoon")
        "evening" -> either("Soir", "Evening")
        "night" -> either("Nuit", "Night")
        else -> null
    }

    /** « Soir · 21 h ». */
    fun momentOfDay(phase: String?, hour: Double?): String? {
        val label = circadianPhase(phase) ?: return null
        return if (hour == null) label else "$label · ${hour.toInt()} h"
    }

    /** Les sortes de rêve (`contracts/self_.py::DREAM_KINDS`, InnerLifePanel.ts:102-108). */
    val DREAM_TYPES: Map<String, String> = linkedMapOf(
        "associative" to either("rêve associatif", "associative dream"),
        "nightmare" to either("cauchemar léger", "mild nightmare"),
        "pleasant" to either("rêve doux", "sweet dream"),
        "mundane" to either("rêve banal", "ordinary dream"),
        "melancholic" to either("rêve mélancolique", "melancholic dream"),
        "mixed" to either("rêve mêlé", "dream of mixed feelings"),
    )

    fun dreamType(type: String?): String = DREAM_TYPES[type.orEmpty()] ?: type.orEmpty()

    /** Ses besoins, avec les mots de la console (InnerLifePanel.ts:46-50). */
    val DRIVES: Map<String, String> = linkedMapOf(
        "social" to either("Compagnie", "Company"),
        "expression" to either("S'exprimer", "To express herself"),
        "curiosity" to either("Apprendre", "To learn"),
    )

    fun drive(kind: String): String = DRIVES[kind] ?: kind

    /** La confiance du transport, en mots (`vocab/privacy.py::ChannelTrust`). */
    fun trust(trust: String?): String = when (trust) {
        "authenticated" -> either("connexion authentifiée", "authenticated connection")
        "account" -> either("compte privé", "private account")
        "public" -> either("salon public", "public room")
        "internal" -> either("interne", "internal")
        else -> trust.orEmpty()
    }

    fun closeness(value: String?): String = when (value) {
        "stranger" -> either("inconnu·e", "stranger")
        "acquaintance" -> either("connaissance", "acquaintance")
        "friend" -> either("ami·e", "friend")
        "close" -> either("proche", "close")
        else -> value.orEmpty()
    }

    fun tone(value: String?): String = when (value) {
        "direct" -> "direct"
        "gentle" -> either("doux", "gentle")
        "playful" -> either("joueur", "playful")
        "formal" -> either("formel", "formal")
        "unknown" -> "—"
        else -> value.orEmpty()
    }

    /** Le titre que le serveur donne au journal ; jamais « d'aujourd'hui », il s'écrit la nuit. */
    fun journalTitle(title: String?): String = title?.trim()?.takeIf { it.isNotEmpty() } ?: either("Son dernier journal", "Her last journal entry")
}

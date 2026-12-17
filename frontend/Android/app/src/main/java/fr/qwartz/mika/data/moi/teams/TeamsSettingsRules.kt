package fr.qwartz.mika.data.moi.teams

import fr.qwartz.mika.core.MikaJson
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.moi.ago
import fr.qwartz.mika.data.moi.settings.changes
import fr.qwartz.mika.data.moi.settings.shareWords
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject

/*
 * Les règles pures de Paramètres › Comptes Teams, portées du client web (`frontend/Web/src/screens/teams/settings.ts`) :
 * ce qu'un formulaire en envoie et les noms de ses champs, ce que l'on sait de son extension, un compte qu'on te
 * partage. Tout se teste sur la JVM.
 */

// ── Ses formulaires ─────────────────────────────────────────────────────

/** Ce qui part d'un compte Teams réglé : ce qui a changé. */
fun teamsChanges(before: TeamsValues, after: TeamsValues): JsonObject = changes(
    MikaJson.encodeToJsonElement(TeamsValues.serializer(), before).jsonObject,
    MikaJson.encodeToJsonElement(TeamsValues.serializer(), after).jsonObject,
)

val TEAMS_LABELS: Map<String, String> = mapOf(
    "label" to either("Nom affiché", "Display name"), "enabled" to either("Actif", "Active"), "display_name" to either("Ton nom", "Your name"), "tone" to either("Ton", "Tone"),
    "instructions" to either("Consignes", "Instructions"), "sign" to either("Signer ses réponses", "Sign her replies"), "signature" to "Signature",
)

// ── Les comptes Teams ───────────────────────────────────────────────────

/** Ce que l'on sait de son extension : inactif, rien reçu, ou son dernier envoi. */
fun batchWords(a: TeamsAccount, now: Long): Pair<Tone, String> = when {
    !a.enabled -> Tone.NEUTRAL to either("inactif", "off")
    a.lastBatch <= 0 -> Tone.WARN to either("rien reçu de son extension", "nothing received from its extension")
    else -> Tone.OK to either("dernier envoi ${ago(a.lastBatch, now)}", "last sent ${ago(a.lastBatch, now)}")
}

/** Un compte qu'on te partage, en une phrase. */
fun sharedAccountSentence(a: TeamsAccount): String {
    val owner = a.ownerName.ifBlank { either("Son propriétaire", "Its owner") }
    return either("$owner te l'a ouvert : ${shareWords(a.level).lowercase()}. Tu le lis dans Teams ; seul son propriétaire le règle.", "$owner opened it to you: ${shareWords(a.level).lowercase()}. You read it in Teams; only its owner can configure it.")
}

package fr.qwartz.mika.data.moi.vault

import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.net.ApprovalDecision
import fr.qwartz.mika.data.net.ServerBase
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/*
 * Ce qui garde une valeur du Coffre en chemin (ADR 0329, ses décisions du 2026-12-02), décidé sans réseau : le
 * transport qui la laisserait passer en clair, et les gestes qui la donnent à quelqu'un d'autre. Pur : il se teste.
 */

/**
 * En `http`, le Coffre refuse hors du réseau de la maison : il ne révèle, ne copie, ne montre de code, ne crée ni ne
 * change de valeur et n'importe rien — elle passerait en clair. Vers la boucle locale, une adresse du réseau local ou
 * Tailscale (dont le tunnel chiffre déjà, comme le dit l'écran de connexion), `http` suffit ; en `https`, tout marche.
 * Le serveur juge de son côté par où la requête arrive : son résumé le dit d'avance (`secure`, qui prime sur l'adresse
 * — un nom qui mène au réseau local, un mandataire), et il refuse sinon (403, `insecure_transport`) : l'app sait le
 * lire ([refusedBy]).
 */
object VaultTransport {
    /** Le mot du refus du serveur (`code` de son JSON). */
    const val INSECURE = "insecure_transport"

    /** Ce serveur laisserait-il passer une valeur en clair ? Sans session : non (rien ne part). */
    fun refused(base: ServerBase?): Boolean =
        base != null && !base.isHttps && !base.isLoopback && !base.isLan && !base.isTailscale

    /** Le même jugement, quand le serveur a dit le sien ([serverSecure], son résumé) : le sien prime. */
    fun refused(base: ServerBase?, serverSecure: Boolean?): Boolean = if (serverSecure != null) !serverSecure else refused(base)

    /** Le refus du serveur pour la même raison. */
    fun refusedBy(e: MoiError): Boolean = e.code == 403 && e.reason == INSECURE

    /**
     * Un corps d'entrée (création, modification) porte-t-il une valeur, comme le serveur le juge (`api/write.py`,
     * `VALUES`) : la valeur, une recette, les notes, la graine 2FA, des champs en plus. Retirer (une chaîne vide, faux)
     * n'en porte pas ; renommer, déplacer, régler non plus.
     */
    fun carriesValue(body: JsonObject): Boolean = VALUE_KEYS.any { k ->
        when (val v = body[k]) {
            null, JsonNull -> false
            is JsonPrimitive -> if (v.isString) v.content.isNotEmpty() else v.booleanOrNull != false
            else -> true
        }
    }

    private val VALUE_KEYS = listOf("secret", "generate", "notes", "totp", "fields")
}

/**
 * Les gestes qui donnent une valeur à quelqu'un d'autre demandent l'empreinte, comme révéler et copier (sa décision du
 * 2026-12-02) : partager une entrée ou une catégorie (un niveau non vide — retirer n'en demande pas), tendre une carte,
 * brancher un service MCP sur une entrée, et décider depuis le téléphone qu'elle passe (« Faire passer », « Partager
 * durablement ») ; ranger une entrée déjà là dans une catégorie partagée revient à la partager. Refuser n'en demande
 * jamais.
 */
object VaultGates {
    /** Partager (`utiliser`, `modifier`) ou tendre une carte ; vide : retirer. */
    fun shareNeedsUnlock(level: String): Boolean = level.isNotBlank()

    /** Ranger une entrée dans [target] (déplacer, ou changer sa catégorie) : la donner à ceux à qui elle est partagée. */
    fun moveNeedsUnlock(target: VaultCategory?): Boolean = target != null && target.shares.isNotEmpty()

    /** Changer le niveau d'un partage de [before] à [after] (vide : aucun) : seulement s'il monte (`utiliser`, puis
     *  `modifier`) — le baisser ou le retirer ne donne rien de plus. */
    fun raiseNeedsUnlock(before: String, after: String): Boolean = rank(after) > rank(before)

    private fun rank(level: String): Int = when (level) {
        VaultAccess.USE -> 1
        VaultAccess.EDIT -> 2
        else -> if (level.isBlank()) 0 else 3
    }

    /** Une décision sur une carte d'accord du chat : faire passer une entrée, ou la partager durablement. */
    fun decisionNeedsUnlock(capability: String, decision: ApprovalDecision): Boolean =
        capability == PASS && decision != ApprovalDecision.REFUSE

    const val PASS = "vault.pass"
}

/** Ce que désigne la clé d'un partage du Coffre (`entree:<n>`, `categorie:<n>`, `contracts/vault.py`). */
data class VaultResource(val category: Boolean, val id: Int) {
    companion object {
        /** La clé lue ; une autre forme : `null` (rien à ouvrir). */
        fun of(key: String): VaultResource? {
            val (sort, number) = key.split(':', limit = 2).takeIf { it.size == 2 } ?: return null
            val id = number.toIntOrNull()?.takeIf { it > 0 } ?: return null
            return when (sort) {
                "entree" -> VaultResource(false, id)
                "categorie" -> VaultResource(true, id)
                else -> null
            }
        }
    }
}

/**
 * Toutes tes entrées qu'un service MCP peut prendre (un identifiant ou une clé d'API à toi, qui a une valeur ; jamais
 * une qu'on te partage), lues page après page : au-delà de la première, une entrée se choisit aussi. Une panne se dit.
 */
suspend fun VaultApi.pickable(maxPages: Int = 50): MoiApi.Result<List<VaultEntry>> {
    val out = ArrayList<VaultEntry>()
    var offset = 0
    repeat(maxPages) {
        when (val got = entries(EntriesQuery(offset = offset))) {
            is MoiApi.Result.Failed -> return got
            is MoiApi.Result.Ok -> {
                out += got.value.items.filter { it.mine && it.hasSecret && it.kind != VaultKinds.NOTE }
                if (!got.value.more || got.value.items.isEmpty()) return MoiApi.Result.Ok(out)
                offset += got.value.items.size
            }
        }
    }
    return MoiApi.Result.Ok(out)
}

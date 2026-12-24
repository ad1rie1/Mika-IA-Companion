package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.decode
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * Serveurs par l'API par personne (`backend/docs/protocole-moi/serveurs.md`, § 17 ; ADR 0331–0334), sous le jeton du
 * téléphone : tes machines et celles qu'on te partage, leur fiche, leurs comptes (sans secret), leur clé d'hôte, leurs
 * commandes sensibles, leurs partages, les procédures, les sessions et leurs écrans enregistrés, la recherche dans les
 * commandes, les demandes d'accord de Mika, les réglages. Le terminal a son WebSocket ([Terminals]).
 *
 * Ouverte : un test JVM des écrans la remplace par une fausse, qui répond quand il veut.
 */
open class ServersApi(private val api: MoiApi) {
    // ── Lire ──

    open suspend fun summary(): MoiApi.Result<ServersSummary> = api.get(PATH, reader = ServersSummary.serializer())

    open suspend fun machine(id: Int): MoiApi.Result<MachineDetail> = api.get(machinePath(id), reader = MachineDetail.serializer())

    open suspend fun procedure(id: Int): MoiApi.Result<ProcedureReply> =
        api.get("$PATH/procedures/$id", reader = ProcedureReply.serializer())

    /** Tes sessions et celles de tes machines ([machine] 0), ou celles d'une machine ; [openOnly] : celles ouvertes. */
    open suspend fun sessions(machine: Int = 0, openOnly: Boolean = false, offset: Int = 0, limit: Int = ServerLimits.PAGE): MoiApi.Result<SessionsPage> =
        api.get(
            if (machine > 0) "${machinePath(machine)}/sessions" else "$PATH/sessions",
            mapOf(
                "ouvertes" to if (openOnly) "1" else null,
                "offset" to offset.takeIf { it > 0 }?.toString(),
                "limit" to limit.toString(),
            ),
            SessionsPage.serializer(),
        )

    open suspend fun session(id: Int): MoiApi.Result<SessionSheet> = api.get("$PATH/sessions/$id", reader = SessionSheet.serializer())

    open suspend fun screen(id: Int, offset: Int = 0): MoiApi.Result<ScreenPage> =
        api.get("$PATH/sessions/$id/ecran", mapOf("offset" to offset.takeIf { it > 0 }?.toString()), ScreenPage.serializer())

    /** Chercher dans les commandes ; un [q] vide avec une [machine] : « Ce qui s'y passe ». */
    open suspend fun commands(q: String, machine: Int = 0, offset: Int = 0, limit: Int = ServerLimits.PAGE): MoiApi.Result<CommandsPage> =
        api.get(
            "$PATH/commandes",
            mapOf(
                "q" to q.trim().take(ServerLimits.SEARCH),
                "machine" to machine.takeIf { it > 0 }?.toString(),
                "offset" to offset.takeIf { it > 0 }?.toString(),
                "limit" to limit.toString(),
            ),
            CommandsPage.serializer(),
        )

    /** Les demandes de Mika qui attendent ; [session] : celles qui passent par cette session. */
    open suspend fun accords(session: Int = 0): MoiApi.Result<AccordsList> =
        api.get("$PATH/accords", mapOf("session" to session.takeIf { it > 0 }?.toString()), AccordsList.serializer())

    open suspend fun settings(): MoiApi.Result<ServersSettings> = api.get("$PATH/reglages", reader = ServersSettings.serializer())

    /** Tes relais (ADR 0392), pour en choisir un comme route d'une machine. */
    open suspend fun relays(): MoiApi.Result<RelaysList> = api.get("$PATH/relais", reader = RelaysList.serializer())

    // ── Une machine ──

    open suspend fun createMachine(draft: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<ServersDone> =
        api.post("$PATH/machines/creer", draft, key).decode(ServersDone.serializer())

    /** Ce qui la décrit (sauf son niveau, à part) : seuls les champs donnés changent. */
    open suspend fun editMachine(id: Int, change: JsonObject): MoiApi.Result<ServersDone> =
        api.post("${machinePath(id)}/modifier", change).decode(ServersDone.serializer())

    open suspend fun setLevel(id: Int, level: String): MoiApi.Result<ServersDone> =
        api.post("${machinePath(id)}/niveau", body("level" to JsonPrimitive(level))).decode(ServersDone.serializer())

    open suspend fun deleteMachine(id: Int): MoiApi.Result<ServersDone> =
        api.post("${machinePath(id)}/supprimer").decode(ServersDone.serializer())

    // ── Ses comptes ──

    open suspend fun createAccount(machine: Int, draft: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/comptes/creer", draft, key).decode(ServersDone.serializer())

    open suspend fun editAccount(machine: Int, account: Int, change: JsonObject): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/comptes/$account/modifier", change).decode(ServersDone.serializer())

    open suspend fun deleteAccount(machine: Int, account: Int): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/comptes/$account/supprimer").decode(ServersDone.serializer())

    // ── Sa clé d'hôte, ses commandes sensibles ──

    open suspend fun confirmHostKey(machine: Int, fingerprint: String): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/cle-hote/confirmer", body("fingerprint" to JsonPrimitive(fingerprint))).decode(ServersDone.serializer())

    open suspend fun forgetHostKey(machine: Int): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/cle-hote/oublier").decode(ServersDone.serializer())

    open suspend fun addSensitive(machine: Int, pattern: String, why: String): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/sensibles/ajouter", body("pattern" to JsonPrimitive(pattern), "why" to JsonPrimitive(why))).decode(ServersDone.serializer())

    /** Une commande de la liste par défaut qui ne vaut plus sur cette machine. */
    open suspend fun removeSensitive(machine: Int, key: String): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/sensibles/retirer", body("key" to JsonPrimitive(key))).decode(ServersDone.serializer())

    /** Un ajout retiré, ou une commande par défaut rendue. */
    open suspend fun dropSensitive(machine: Int, rule: Int): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/sensibles/$rule/supprimer").decode(ServersDone.serializer())

    // ── Ses partages ──

    /** [level] vide : retirer le partage ; [account] 0 : tous ses comptes. */
    open suspend fun share(machine: Int, person: String, level: String, account: Int = 0): MoiApi.Result<ServersDone> =
        api.post(
            "${machinePath(machine)}/partager",
            body("person" to JsonPrimitive(person), "level" to JsonPrimitive(level), "account" to JsonPrimitive(account)),
        ).decode(ServersDone.serializer())

    open suspend fun unshare(machine: Int, share: Int): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/partages/$share/retirer").decode(ServersDone.serializer())

    /** « Ne plus la recevoir ». */
    open suspend fun quit(share: Int): MoiApi.Result<ServersDone> =
        api.post("$PATH/partages/$share/quitter").decode(ServersDone.serializer())

    // ── Les procédures ──

    open suspend fun createProcedure(machine: Int, draft: JsonObject, key: String? = MoiApi.newKey()): MoiApi.Result<ServersDone> =
        api.post("${machinePath(machine)}/procedures/creer", draft, key).decode(ServersDone.serializer())

    open suspend fun editProcedure(id: Int, change: JsonObject): MoiApi.Result<ServersDone> =
        api.post("$PATH/procedures/$id/modifier", change).decode(ServersDone.serializer())

    open suspend fun deleteProcedure(id: Int): MoiApi.Result<ServersDone> =
        api.post("$PATH/procedures/$id/supprimer").decode(ServersDone.serializer())

    /** « Valider », ou « Valider et lancer » ([launch]) : telle que tu l'as lue ([seen]) — changée depuis, 409. */
    open suspend fun validate(id: Int, seen: String, launch: Boolean = false, key: String? = MoiApi.newKey()): MoiApi.Result<ServersDone> =
        api.post("$PATH/procedures/$id/valider", validateBody(seen, launch), key).decode(ServersDone.serializer())

    /** Son geste est l'accord : elle part par Mika, dans une session « procédure ». */
    open suspend fun launch(id: Int, key: String? = MoiApi.newKey()): MoiApi.Result<ServersDone> =
        api.post("$PATH/procedures/$id/lancer", JsonObject(emptyMap()), key).decode(ServersDone.serializer())

    /** [dailyAt] : minutes après minuit ; `null` : à la demande seulement. */
    open suspend fun setHour(id: Int, dailyAt: Int?): MoiApi.Result<ServersDone> =
        api.post("$PATH/procedures/$id/heure", body("daily_at" to JsonPrimitive(dailyAt ?: -1))).decode(ServersDone.serializer())

    open suspend fun withdraw(id: Int): MoiApi.Result<ServersDone> =
        api.post("$PATH/procedures/$id/retirer").decode(ServersDone.serializer())

    // ── Les accords, les sessions ──

    /** [seen] : l'empreinte lue (`digest`), pour accorder ; refuser n'en envoie pas. */
    open suspend fun decide(id: Int, decision: String, seen: String): MoiApi.Result<ServersDone> =
        api.post("$PATH/accords/$id/decider", decideBody(decision, seen), "accord-$id-$decision").decode(ServersDone.serializer())

    open suspend fun closeSession(id: Int, reason: String = ""): MoiApi.Result<ServersDone> =
        api.post("$PATH/sessions/$id/fermer", if (reason.isBlank()) JsonObject(emptyMap()) else body("reason" to JsonPrimitive(reason.take(ServerLimits.REASON))))
            .decode(ServersDone.serializer())

    companion object {
        const val PATH = "/serveurs"

        /** Le WebSocket du terminal, sous `/api/moi` (`serveurs/terminal.md`). */
        const val TERMINAL_PATH = "${MoiApi.PREFIX}$PATH/terminal"

        internal fun machinePath(id: Int) = "$PATH/machines/$id"

        private fun body(vararg fields: Pair<String, JsonElement>): JsonObject = JsonObject(mapOf(*fields))

        fun validateBody(seen: String, launch: Boolean): JsonObject =
            if (launch) body("seen" to JsonPrimitive(seen), "lancer" to JsonPrimitive(true)) else body("seen" to JsonPrimitive(seen))

        fun decideBody(decision: String, seen: String): JsonObject =
            if (decision == AccordDecisions.REFUSE) body("decision" to JsonPrimitive(decision))
            else body("decision" to JsonPrimitive(decision), "seen" to JsonPrimitive(seen))

        /** Une machine à déclarer, ou ce qui change d'une machine (seuls les champs donnés : `null` n'y est pas). */
        fun machineBody(
            name: String? = null,
            key: String? = null,
            host: String? = null,
            port: Int? = null,
            purpose: String? = null,
            tags: List<String>? = null,
            routes: List<String>? = null,
            level: String? = null,
        ): JsonObject {
            val m = linkedMapOf<String, JsonElement>()
            name?.let { m["name"] = JsonPrimitive(it.trim().take(ServerLimits.NAME)) }
            key?.let { m["key"] = JsonPrimitive(it.trim().take(ServerLimits.KEY)) }
            host?.let { m["host"] = JsonPrimitive(it.trim().take(ServerLimits.HOST)) }
            port?.let { m["port"] = JsonPrimitive(it) }
            purpose?.let { m["purpose"] = JsonPrimitive(it.trim().take(ServerLimits.PURPOSE)) }
            tags?.let { t -> m["tags"] = JsonArray(t.map { JsonPrimitive(it) }) }
            routes?.let { r -> m["routes"] = JsonArray(r.map { JsonPrimitive(it) }) }
            level?.let { m["level"] = JsonPrimitive(it) }
            return JsonObject(m)
        }

        /** Un compte : son identifiant, son entrée du coffre, « réservé aux personnes » (au propriétaire seul), sa note. */
        fun accountBody(user: String? = null, entry: Int? = null, peopleOnly: Boolean? = null, note: String? = null): JsonObject {
            val m = linkedMapOf<String, JsonElement>()
            user?.let { m["user"] = JsonPrimitive(it.trim()) }
            entry?.let { m["entry"] = JsonPrimitive(it) }
            peopleOnly?.let { m["people_only"] = JsonPrimitive(it) }
            note?.let { m["note"] = JsonPrimitive(it.trim().take(ServerLimits.NOTE)) }
            return JsonObject(m)
        }

        /** Une procédure : son nom, ses commandes, son compte (0 : celui que Mika prendrait), pourquoi. */
        fun procedureBody(name: String? = null, steps: List<String>? = null, account: Int? = null, why: String? = null): JsonObject {
            val m = linkedMapOf<String, JsonElement>()
            name?.let { m["name"] = JsonPrimitive(it.trim().take(ServerLimits.NAME)) }
            steps?.let { s -> m["steps"] = JsonArray(s.map { JsonPrimitive(it.take(ServerLimits.COMMAND)) }) }
            account?.let { m["account"] = JsonPrimitive(it) }
            why?.let { m["why"] = JsonPrimitive(it.trim().take(ServerLimits.REASON)) }
            return JsonObject(m)
        }
    }
}

/** Serveurs sur l'API du téléphone. */
internal fun AppGraph.serversApi(): ServersApi = ServersApi(moi)

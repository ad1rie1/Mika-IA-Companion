package fr.qwartz.mika.data.net

import fr.qwartz.mika.core.MikaJson
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put

/**
 * Lecture et écriture des trames. Le décodage ne lève jamais : sans `type`, rien (`null`) ; un type
 * connu mais illisible devient [ServerFrame.Unknown] ; un message de l'historique ou une section de
 * l'état intérieur malformés sont écartés seuls, sans emporter la trame.
 */
object FrameCodec {
    private val json = MikaJson

    fun decode(text: String): ServerFrame? {
        val obj = try {
            json.parseToJsonElement(text) as? JsonObject
        } catch (_: IllegalArgumentException) {
            null
        } ?: return null
        val type = (obj["type"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null
        return try {
            when (type) {
                MikaProtocol.TYPE_SPEECH -> decodeSpeech(obj)
                MikaProtocol.TYPE_HISTORY -> decodeHistory(obj)
                MikaProtocol.TYPE_ACK -> json.decodeFromJsonElement(ServerFrame.Ack.serializer(), obj)
                MikaProtocol.TYPE_EMOTION_UPDATE ->
                    json.decodeFromJsonElement(ServerFrame.EmotionUpdate.serializer(), obj)
                MikaProtocol.TYPE_INNER_STATE_UPDATE -> ServerFrame.InnerStateUpdate(decodeInnerState(obj["inner_state"]))
                MikaProtocol.TYPE_PONG -> ServerFrame.Pong((obj["t"] as? JsonPrimitive)?.doubleOrNull)
                MikaProtocol.TYPE_APPROVALS -> decodeApprovals(obj)
                MikaProtocol.TYPE_APPROVAL_RESULT -> decodeApprovalResult(obj)
                MikaProtocol.TYPE_VERDICT_RESULT -> decodeVerdictResult(obj)
                MikaProtocol.TYPE_TOOL -> decodeTool(obj)
                MikaProtocol.TYPE_STRANDS -> decodeStrands(obj)
                MikaProtocol.TYPE_STRAND_RESULT -> decodeStrandResult(obj)
                MikaProtocol.TYPE_CHANGED -> decodeChanged(obj)
                else -> ServerFrame.Unknown(type)
            }
        } catch (_: IllegalArgumentException) {
            ServerFrame.Unknown(type)
        }
    }

    @Serializable
    private data class HistoryHead(
        val mode: String = MikaProtocol.MODE_CATCHUP,
        @SerialName("last_id") val lastId: Long = 0,
        val truncated: Boolean = false,
        val life: String? = null,
        val reset: Boolean = false,
        val more: Boolean = false,
    )

    /**
     * Une parole. Ses petites bulles (ADR 0119) se lisent à part : une liste cassée n'emporte pas ce qu'elle dit ; son
     * fil de travail (ADR 0164) aussi, et un identifiant invalide vaut « le fil avec elle ».
     */
    private fun decodeSpeech(obj: JsonObject): ServerFrame.Speech {
        val speech = json.decodeFromJsonElement(ServerFrame.Speech.serializer(), JsonObject(obj - K_NOTES - K_STRAND))
        val notes = if (K_NOTES in obj) messageNotes(obj[K_NOTES]) else speech.notes
        return speech.copy(notes = notes, strand = strandId(obj[K_STRAND]))
    }

    /** Un identifiant de fil de travail valide (ADR 0164), ou `null` : absent, pas une chaîne, mal formé. */
    fun strandId(element: JsonElement?): String? =
        (element as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { MikaProtocol.STRAND_ID.matches(it) }

    private fun decodeHistory(obj: JsonObject): ServerFrame.History {
        val head = json.decodeFromJsonElement(HistoryHead.serializer(), JsonObject(obj - "messages" - K_STRAND))
        val raw = obj["messages"] as? JsonArray
        val entries = raw?.mapNotNull { item ->
            try {
                // Ses outils (ADR 0116) et ses petites bulles (ADR 0119) se lisent à part : une liste cassée
                // n'emporte pas le message.
                val line = item as? JsonObject
                val entry = json.decodeFromJsonElement(
                    HistoryEntry.serializer(),
                    line?.let { JsonObject(it - K_TOOLS - K_NOTES - K_STRAND) } ?: item,
                )
                if (line == null) {
                    entry
                } else {
                    entry.copy(
                        tools = if (K_TOOLS in line) toolUses(line[K_TOOLS]) else entry.tools,
                        notes = if (K_NOTES in line) messageNotes(line[K_NOTES]) else entry.notes,
                        // son fil de travail (ADR 0164) : un identifiant invalide vaut « le fil avec elle »
                        strand = strandId(line[K_STRAND]),
                    )
                }
            } catch (_: IllegalArgumentException) {
                null
            }
        }
        return ServerFrame.History(
            head.mode, entries, head.lastId, head.truncated, head.life, head.reset,
            strand = strandId(obj[K_STRAND]), more = head.more,
        )
    }

    /**
     * La liste de ses fils de travail (ADR 0164). Sans `items` lisible, la trame est inconnue (la liste affichée ne
     * se vide pas sur une trame cassée) ; une entrée sans identifiant valide est écartée seule, un identifiant répété
     * ne compte qu'une fois ; les textes sont bornés, les nombres illisibles valent 0.
     */
    private fun decodeStrands(obj: JsonObject): ServerFrame {
        val items = obj["items"] as? JsonArray ?: return ServerFrame.Unknown(MikaProtocol.TYPE_STRANDS)
        val seen = HashSet<String>()
        val out = ArrayList<StrandInfo>()
        for (item in items) {
            if (out.size >= MikaProtocol.MAX_STRANDS) break
            val o = item as? JsonObject ?: continue
            val id = strandId(o["id"]) ?: continue
            if (!seen.add(id)) continue
            fun text(key: String, max: Int) =
                (o[key] as? JsonPrimitive)?.takeIf { it.isString }?.content?.let { clip(it, max) }.orEmpty()
            fun number(key: String): Long = (o[key] as? JsonPrimitive)?.takeIf { !it.isString }
                ?.let { it.longOrNull ?: it.doubleOrNull?.takeIf { d -> d.isFinite() }?.toLong() }
                ?.takeIf { it >= 0 } ?: 0L
            out += StrandInfo(
                id = id,
                title = text("title", MikaProtocol.MAX_STRAND_TITLE_CHARS),
                description = text("description", MikaProtocol.MAX_STRAND_DESCRIPTION_CHARS),
                archived = (o["archived"] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull == true,
                count = number("count").coerceAtMost(Int.MAX_VALUE.toLong()).toInt(),
                firstAt = number("first_at"),
                lastAt = number("last_at"),
                opener = text("opener", MikaProtocol.MAX_STRAND_OPENER_CHARS),
            )
        }
        return ServerFrame.Strands(out)
    }

    /**
     * Ce qui a changé (ADR 0308, § 2 bis), sujet par sujet. Sans liste `changes` lisible, la trame est inconnue ; une
     * entrée illisible ou d'un sujet inconnu se tait ; deux entrées d'un même sujet se réunissent (« tout le domaine »
     * l'emporte). Une trame où aucun sujet n'est connu ne dit rien (`changes` vide).
     */
    private fun decodeChanged(obj: JsonObject): ServerFrame {
        val items = obj["changes"] as? JsonArray ?: return ServerFrame.Unknown(MikaProtocol.TYPE_CHANGED)
        val out = LinkedHashMap<String, Set<String>?>()
        for (item in items) {
            val entry = item as? JsonObject ?: continue
            val topic = (entry["topic"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: continue
            if (topic !in Topics.ALL) continue
            val keys = changedKeys(topic, entry)
            if (topic !in out) {
                out[topic] = keys
            } else {
                val before = out[topic]
                out[topic] = if (before == null || keys == null) null else before + keys
            }
        }
        return ServerFrame.Changed(out)
    }

    /**
     * Ce qu'une entrée nomme, ou `null` (tout le domaine) : un sujet sans clé, une clé absente, une liste vide ou
     * illisible, un champ que le contrat ne connaît pas pour ce sujet. Les noms sont des chaînes non vides ; un
     * entier (un numéro de projet) se lit comme du texte.
     */
    private fun changedKeys(topic: String, entry: JsonObject): Set<String>? {
        val key = Topics.KEYS[topic]
        if (entry.keys.any { it != "topic" && it != key }) return null
        if (key == null) return null
        val raw = entry[key] as? JsonArray ?: return null
        if (raw.isEmpty()) return null
        val out = LinkedHashSet<String>()
        for (item in raw) {
            val p = item as? JsonPrimitive ?: return null
            val name = when {
                p.isString -> p.content.takeIf { it.isNotEmpty() }
                else -> p.longOrNull?.toString()
                    ?: p.doubleOrNull?.takeIf { it.isFinite() && it == Math.floor(it) }?.toLong()?.toString()
            } ?: return null
            out += name
        }
        return out
    }

    private fun decodeStrandResult(obj: JsonObject): ServerFrame {
        val unknown = ServerFrame.Unknown(MikaProtocol.TYPE_STRAND_RESULT)
        val id = strandId(obj["id"]) ?: return unknown
        val status = (obj["status"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return unknown
        return ServerFrame.StrandResult(id, status.take(MAX_STATUS_CHARS))
    }

    /**
     * Les petites bulles d'un de ses messages (ADR 0119, 0196) : `null` quand ce n'est pas une liste, ou qu'il n'y en a
     * aucune de connue. Seules les sortes que cette version sait montrer passent (`location`, ses notes de carte
     * `look`, `map`, `trip`, et celles du coffre `vault`, `vault_code` — un nom et une référence, jamais une valeur) ;
     * un texte qui n'est pas une chaîne vaut vide (la bulle se montre sans lieu, une note de carte vidée ne montre
     * rien), un instant illisible vaut 0 (sans heure) ; `ref` : une chaîne ou un entier, en texte
     * (autre chose, ou trop long : vide — rien à ouvrir). Une note vidée est gardée : elle remplace celle d'avant (un
     * regard oublié, un voyage supprimé). Bornées en nombre et en longueur ; ce qui se montre est validé à l'affichage.
     */
    private fun messageNotes(element: JsonElement?): List<MessageNote>? {
        val items = element as? JsonArray ?: return null
        return items.asSequence()
            .mapNotNull { item ->
                val o = item as? JsonObject ?: return@mapNotNull null
                val kind = (o["kind"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return@mapNotNull null
                if (kind !in NOTE_KINDS) return@mapNotNull null
                val text = (o["text"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim().orEmpty()
                val ref = if (kind == MikaProtocol.NOTE_LOCATION) "" else noteRef(o["ref"])
                MessageNote(kind, clip(text, MikaProtocol.MAX_NOTE_TEXT_CHARS), o["at"]?.let { timestampMs(it) } ?: 0L, ref)
            }
            .take(MikaProtocol.MAX_MESSAGE_NOTES)
            .toList()
            .ifEmpty { null }
    }

    private val NOTE_KINDS = setOf(
        MikaProtocol.NOTE_LOCATION, MikaProtocol.NOTE_LOOK, MikaProtocol.NOTE_MAP, MikaProtocol.NOTE_TRIP,
        MikaProtocol.NOTE_VAULT, MikaProtocol.NOTE_VAULT_CODE,
    )

    /** Ce qu'une note de carte ouvre : une chaîne, ou un entier, en texte ; autre chose, ou trop long : vide. */
    private fun noteRef(element: JsonElement?): String {
        val p = element as? JsonPrimitive ?: return ""
        val raw = if (p.isString) p.content.trim() else p.longOrNull?.toString().orEmpty()
        return raw.takeIf { it.length <= MikaProtocol.MAX_NOTE_REF_CHARS }.orEmpty()
    }

    /**
     * Les outils d'une ligne pro (ADR 0116) : `null` quand ce n'est pas une liste ; sinon ceux qui ont un nom (un
     * `ok` qui n'est pas un booléen vaut un échec), bornés en nombre et en longueur.
     */
    private fun toolUses(element: JsonElement?): List<ToolUse>? {
        val items = element as? JsonArray ?: return null
        return items.asSequence()
            .mapNotNull { item ->
                val o = item as? JsonObject ?: return@mapNotNull null
                val name = (o["name"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()
                    ?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
                ToolUse(clip(name, MikaProtocol.MAX_TOOL_NAME_CHARS), (o["ok"] as? JsonPrimitive)?.booleanOrNull == true)
            }
            .take(MikaProtocol.MAX_HISTORY_TOOLS)
            .toList()
    }

    /**
     * Une trame `tool` (ADR 0116). Sans épisode ni phase connue, elle est inconnue ; les textes sont lus en
     * chaînes (autre chose : vide) et coupés à [MikaProtocol.MAX_TOOL_TEXT_CHARS] ; `reply_to` est un entier
     * positif ou `null` ; `ok` un booléen ou `null`.
     */
    private fun decodeTool(obj: JsonObject): ServerFrame {
        val unknown = ServerFrame.Unknown(MikaProtocol.TYPE_TOOL)
        fun text(key: String, max: Int = MikaProtocol.MAX_TOOL_TEXT_CHARS): String =
            (obj[key] as? JsonPrimitive)?.takeIf { it.isString }?.content?.let { clip(it, max) }.orEmpty()
        val phase = text("phase", MAX_STATUS_CHARS)
        if (phase !in TOOL_PHASES) return unknown
        val episode = text("episode", MikaProtocol.MAX_TOOL_ID_CHARS).ifEmpty { return unknown }
        val duration = (obj["duration_ms"] as? JsonPrimitive)?.takeIf { !it.isString }
            ?.let { it.longOrNull ?: it.doubleOrNull?.takeIf { d -> d.isFinite() }?.toLong() }
            ?.takeIf { it >= 0 }
        return ServerFrame.Tool(
            episode = episode,
            replyTo = positiveLong(obj["reply_to"]),
            phase = phase,
            callId = text("call_id", MikaProtocol.MAX_TOOL_ID_CHARS),
            name = text("name", MikaProtocol.MAX_TOOL_NAME_CHARS),
            args = text("args"),
            ok = (obj["ok"] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull,
            result = text("result"),
            durationMs = duration,
            text = text("text"),
            outcome = text("outcome", MAX_STATUS_CHARS),
            at = obj["at"]?.let { timestampMs(it) },
            strand = strandId(obj[K_STRAND]),
        )
    }

    private val TOOL_PHASES = setOf(
        MikaProtocol.TOOL_START, MikaProtocol.TOOL_END, MikaProtocol.TOOL_NOTE, MikaProtocol.TOOL_DONE,
    )

    /**
     * La liste entière des cartes d'accord. Sans `items` lisible, la trame est inconnue (la liste
     * affichée ne se vide pas sur une trame cassée) ; une carte mal formée est écartée seule, un
     * identifiant répété ne compte qu'une fois.
     */
    private fun decodeApprovals(obj: JsonObject): ServerFrame {
        val items = obj["items"] as? JsonArray ?: return ServerFrame.Unknown(MikaProtocol.TYPE_APPROVALS)
        val seen = HashSet<Long>()
        val cards = ArrayList<ApprovalCard>()
        for (item in items) {
            if (cards.size >= MikaProtocol.MAX_APPROVAL_CARDS) break
            val card = approvalCard(item) ?: continue
            if (seen.add(card.id)) cards += card
        }
        return ServerFrame.Approvals(cards)
    }

    /**
     * Une carte, ou `null` si elle est mal formée : identifiant entier positif, empreinte hexadécimale
     * (128 au plus), titre, texte et raison de blocage en chaînes (absents : vides), échéance en
     * millisecondes ou `null`. Le titre et la raison trop longs sont coupés ; le texte aussi, mais la
     * carte est alors marquée incomplète (elle ne pourra qu'être refusée).
     */
    fun approvalCard(element: JsonElement): ApprovalCard? {
        val o = element as? JsonObject ?: return null
        val id = positiveLong(o["id"]) ?: return null
        val digest = stringField(o["digest"]) ?: return null
        if (!MikaProtocol.APPROVAL_DIGEST.matches(digest)) return null
        val title = stringField(o["title"]) ?: return null
        val text = stringField(o["text"]) ?: return null
        val blocked = stringField(o["blocked"]) ?: return null
        val expiresAt = when (val raw = o["expires_at"]) {
            null, JsonNull -> null
            else -> timestampMs(raw) ?: return null
        }
        val complete = text.length <= MikaProtocol.MAX_APPROVAL_TEXT_CHARS
        return ApprovalCard(
            id = id,
            title = clip(title, MikaProtocol.MAX_APPROVAL_TITLE_CHARS),
            text = if (complete) text else text.take(MikaProtocol.MAX_APPROVAL_TEXT_CHARS),
            digest = digest,
            blocked = clip(blocked, MikaProtocol.MAX_APPROVAL_BLOCKED_CHARS),
            expiresAt = expiresAt,
            complete = complete,
            capability = optionalText(o["capability"], MikaProtocol.MAX_APPROVAL_CAPABILITY_CHARS),
            draft = optionalText(o["draft"], MikaProtocol.MAX_APPROVAL_DRAFT_CHARS),
            choices = choicesOf(o["choices"]),
        )
    }

    /** Les décisions en plus qu'une carte propose (`["share"]`) : des mots courts ; le reste s'ignore, jamais la carte. */
    private fun choicesOf(element: JsonElement?): List<String> =
        (element as? JsonArray)?.mapNotNull { optionalText(it, MAX_CHOICE_CHARS).takeIf { c -> c.isNotEmpty() } }?.distinct()?.take(MAX_CHOICES).orEmpty()

    /**
     * Ce qu'une carte dit en plus d'elle-même (sa capacité, son brouillon) : une chaîne, sinon vide — jamais ce qui
     * l'écarte ; trop longue, vide aussi (un identifiant coupé ne désigne rien).
     */
    private fun optionalText(element: JsonElement?, max: Int): String =
        (element as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()?.takeIf { it.length <= max }.orEmpty()

    private fun decodeApprovalResult(obj: JsonObject): ServerFrame {
        val unknown = ServerFrame.Unknown(MikaProtocol.TYPE_APPROVAL_RESULT)
        val id = positiveLong(obj["id"]) ?: return unknown
        val status = (obj["status"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return unknown
        return ServerFrame.ApprovalResult(id, status.take(MAX_STATUS_CHARS))
    }

    private fun decodeVerdictResult(obj: JsonObject): ServerFrame {
        val unknown = ServerFrame.Unknown(MikaProtocol.TYPE_VERDICT_RESULT)
        val id = positiveLong(obj["message_id"]) ?: return unknown
        fun text(key: String) = (obj[key] as? JsonPrimitive)?.takeIf { it.isString }?.content
        val status = text("status") ?: return unknown
        val verdict = text("verdict").orEmpty().takeIf { it == MikaProtocol.VERDICT_OK || it == MikaProtocol.VERDICT_KO }
        return ServerFrame.VerdictResult(id, verdict.orEmpty(), text("comment").orEmpty().take(MAX_COMMENT_CHARS),
            status.take(MAX_STATUS_CHARS))
    }

    /** Un entier JSON strictement positif (jamais une chaîne, jamais un nombre à virgule). */
    private fun positiveLong(element: JsonElement?): Long? =
        (element as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.takeIf { it > 0 }

    /** Une heure en millisecondes : un entier, ou un nombre à virgule fini ; positive. */
    private fun timestampMs(element: JsonElement): Long? {
        val p = (element as? JsonPrimitive)?.takeIf { !it.isString } ?: return null
        val ms = p.longOrNull ?: p.doubleOrNull?.takeIf { it.isFinite() }?.toLong() ?: return null
        return ms.takeIf { it > 0 }
    }

    /** Absent ou `null` : vide ; une chaîne : elle ; autre chose : `null` (ce qui la porte est écarté). */
    private fun stringField(element: JsonElement?): String? = when {
        element == null || element is JsonNull -> ""
        element is JsonPrimitive && element.isString -> element.content
        else -> null
    }

    private fun clip(text: String, max: Int): String = if (text.length <= max) text else text.take(max - 1) + "…"

    /** Section par section : une section illisible est notée, jamais fatale au panneau. */
    fun decodeInnerState(element: JsonElement?): InnerState {
        val obj = element as? JsonObject ?: return InnerState()
        val malformed = mutableSetOf<String>()

        fun <T> section(key: String, serializer: KSerializer<T>): T? {
            val value = obj[key] ?: return null
            if (value is JsonNull) return null
            return try {
                json.decodeFromJsonElement(serializer, value)
            } catch (_: IllegalArgumentException) {
                malformed += key
                null
            }
        }

        return InnerState(
            sleepPhase = section(K_SLEEP_PHASE, String.serializer()),
            energy = section(K_ENERGY, Double.serializer()),
            circadian = section(K_CIRCADIAN, Circadian.serializer()),
            drives = section(K_DRIVES, MapSerializer(String.serializer(), Drive.serializer())),
            estime = section(K_ESTIME, Double.serializer()),
            personScope = section(K_PERSON_SCOPE, Boolean.serializer()),
            ruminations = section(K_RUMINATIONS, ListSerializer(Rumination.serializer())),
            todayJournal = section(K_JOURNAL, Journal.serializer()),
            lastDream = section(K_DREAM, Dream.serializer()),
            selfNarrative = section(K_NARRATIVE, SelfNarrative.serializer()),
            projects = section(K_PROJECTS, ListSerializer(ProjectSummary.serializer())),
            identity = section(K_IDENTITY, IdentityView.serializer()),
            personProfile = section(K_PROFILE, PersonProfile.serializer()),
            pendingCommitments = section(K_COMMITMENTS, ListSerializer(String.serializer())),
            malformed = malformed,
        )
    }

    // ── Trames du client : de contrôle seulement (le chat passe par ChatFrameWriter) ──

    fun sync(afterId: Long): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_SYNC)
        put("after_id", afterId)
    }.toString()

    fun ping(t: Long): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_PING)
        put("t", t)
    }.toString()

    fun presence(here: Boolean): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_PRESENCE)
        put("here", here)
    }.toString()

    /** La personne commence à écrire un message, ou cesse : le début et la fin d'une saisie, jamais une frappe. */
    fun composing(on: Boolean): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_COMPOSING)
        put("on", on)
    }.toString()

    /** Une caresse sur sa tête vient de finir, qui a duré [seconds] (ADR 0369). */
    fun gesture(gesture: String, seconds: Float): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_GESTURE)
        put("gesture", gesture)
        put("seconds", seconds)
    }.toString()

    /** « Lu jusqu'ici » : le plus grand identifiant de message que la personne a vu. */
    fun read(upTo: Long): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_READ)
        put("up_to", upTo)
    }.toString()

    /**
     * Où est la personne (« Lui dire où je suis », ADR 0119) : ses coordonnées, la précision en mètres (0 :
     * inconnue, omise), le nom du lieu (vide : omis) et l'âge de la mesure au moment où la trame part.
     */
    fun where(lat: Double, lon: Double, accuracyM: Int, label: String, ageMs: Long, ahead: Boolean = false): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_WHERE)
        put("lat", lat)
        put("lon", lon)
        if (accuracyM > 0) put("accuracy", accuracyM)
        if (label.isNotEmpty()) put("label", label.take(MikaProtocol.MAX_WHERE_LABEL_CHARS))
        put("age_ms", ageMs.coerceAtLeast(0))
        if (ahead) put("ahead", true)
    }.toString()

    /** Elle ne partage pas (ou plus) sa position : la dernière s'efface chez Mika. */
    fun whereOff(): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_WHERE)
        put("off", true)
    }.toString()

    /** Une décision sur une carte d'accord, avec l'empreinte de la carte telle qu'elle était montrée. */
    fun approval(id: Long, decision: ApprovalDecision, digest: String): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_APPROVAL)
        put("id", id)
        put("decision", decision.wire)
        put("digest", digest)
    }.toString()

    /** Un avis sur une de ses réponses (ADR 0113) : `ok`, `ko`, ou vide pour le retirer ; [comment] : ce qu'elle aurait dû dire. */
    fun verdict(messageId: Long, verdict: String, comment: String): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_VERDICT)
        put("message_id", messageId)
        put("verdict", verdict)
        put("comment", if (verdict.isEmpty()) "" else comment.trim().take(MAX_COMMENT_CHARS))
    }.toString()

    /**
     * Le réglage entier d'un de ses fils de travail (ADR 0164) : titre et description bornés comme le serveur les
     * borne (au-delà, il refuserait tout le réglage), archivé ou non.
     */
    fun strand(id: String, title: String, description: String, archived: Boolean): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_STRAND)
        put("id", id)
        put("title", title.trim().take(MikaProtocol.MAX_STRAND_TITLE_CHARS))
        put("description", description.trim().take(MikaProtocol.MAX_STRAND_DESCRIPTION_CHARS))
        put("archived", archived)
    }.toString()

    /** Les messages d'un fil de travail (ADR 0164) : les plus récents avant [before] (absent : les derniers). */
    fun strandHistory(id: String, before: Long? = null): String = buildJsonObject {
        put("type", MikaProtocol.TYPE_STRAND_HISTORY)
        put("id", id)
        if (before != null) put("before", before)
    }.toString()

    private const val MAX_STATUS_CHARS = 64
    private const val MAX_CHOICE_CHARS = 32
    private const val MAX_CHOICES = 8
    private const val K_TOOLS = "tools"
    private const val K_STRAND = "strand"
    private const val K_NOTES = "notes"
    const val MAX_COMMENT_CHARS = 2000

    const val K_SLEEP_PHASE = "sleep_phase"
    const val K_ENERGY = "energy"
    const val K_CIRCADIAN = "circadian"
    const val K_DRIVES = "drives"
    const val K_ESTIME = "estime"
    const val K_PERSON_SCOPE = "person_scope"
    const val K_RUMINATIONS = "ruminations"
    const val K_JOURNAL = "today_journal"
    const val K_DREAM = "last_dream"
    const val K_NARRATIVE = "self_narrative"
    const val K_PROJECTS = "projects"
    const val K_IDENTITY = "identity"
    const val K_PROFILE = "person_profile"
    const val K_COMMITMENTS = "pending_commitments"
}

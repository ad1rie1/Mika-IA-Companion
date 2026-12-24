package fr.qwartz.mika.data.moi.servers

import fr.qwartz.mika.core.MikaJson
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject

/*
 * Les trames du terminal (`backend/docs/protocole-moi/serveurs/terminal.md`) : ce que le téléphone envoie
 * ([TerminalOut]), ce que le serveur envoie ([TerminalIn]), lus et écrits ici, purs. Une trame illisible s'écarte
 * (`null`), jamais une exception.
 */

/** Ce que le client envoie. */
object TerminalOut {
    private fun frame(type: String, vararg fields: Pair<String, JsonElement>): String =
        JsonObject(linkedMapOf<String, JsonElement>("type" to JsonPrimitive(type)).apply { putAll(fields) }).toString()

    /** Ouvrir : la machine, un compte (0 : le seul), une route (vide : la route serveur), la taille. */
    fun open(machine: Int, account: Int, route: String, cols: Int, rows: Int): String {
        val (c, r) = ServersWords.boundedSize(cols, rows)
        val fields = mutableListOf<Pair<String, JsonElement>>("machine" to JsonPrimitive(machine))
        if (account > 0) fields += "account" to JsonPrimitive(account)
        if (route.isNotBlank()) fields += "route" to JsonPrimitive(route)
        fields += "cols" to JsonPrimitive(c)
        fields += "rows" to JsonPrimitive(r)
        return frame("open", *fields.toTypedArray())
    }

    fun hostKey(machine: Int, fingerprint: String): String =
        frame("host_key", "machine" to JsonPrimitive(machine), "fingerprint" to JsonPrimitive(fingerprint))

    fun input(data: String): String = frame("input", "data" to JsonPrimitive(data))

    fun resize(cols: Int, rows: Int): String {
        val (c, r) = ServersWords.boundedSize(cols, rows)
        return frame("resize", "cols" to JsonPrimitive(c), "rows" to JsonPrimitive(r))
    }

    fun entries(): String = frame("entries")

    fun inject(entry: Int): String = frame("inject", "entry" to JsonPrimitive(entry))

    fun mika(cut: Boolean): String = frame("mika", "cut" to JsonPrimitive(cut))

    fun close(): String = frame("close")
}

@Serializable
data class MikaOnSession(val level: String = "", @SerialName("level_label") val levelLabel: String = "", val cut: Boolean = false)

@Serializable
data class InjectEntry(
    val id: Int = 0,
    val name: String = "",
    val kind: String = "",
    @SerialName("kind_label") val kindLabel: String = "",
    val login: String = "",
    val mine: Boolean = false,
    val owner: String = "",
)

@Serializable
data class PanelLine(
    val session: Int = 0,
    val machine: Int = 0,
    val command: Int = 0,
    val text: String = "",
    val done: Boolean = false,
    @SerialName("exit_status") val exitStatus: Int? = null,
    val output: String = "",
    /** `trente` : pendant les 30 min accordées ; `carte`, `procedure`. */
    val grant: String = "",
)

/** Ce que le serveur envoie. */
sealed interface TerminalIn {
    @Serializable
    data class HostKeyAsk(
        val machine: Int = 0,
        val state: String = "",
        @SerialName("state_label") val stateLabel: String = "",
        val algorithm: String = "",
        val fingerprint: String = "",
        val expected: String = "",
        @SerialName("can_confirm") val canConfirm: Boolean = false,
        val owner: KeyName = KeyName(),
    ) : TerminalIn

    @Serializable
    data class Ready(
        val session: Int = 0,
        val machine: Int = 0,
        val account: IdUser = IdUser(),
        val route: String = "",
        val via: IdName? = null,
        /** Le relais par où passe la session (ADR 0392). */
        val relay: IdName? = null,
        val cols: Int = 0,
        val rows: Int = 0,
        @SerialName("host_key") val hostKey: HostKey? = null,
        val mika: MikaOnSession = MikaOnSession(),
    ) : TerminalIn

    data class Output(val data: String) : TerminalIn

    @Serializable
    data class Entries(val items: List<InjectEntry> = emptyList()) : TerminalIn

    @Serializable
    data class Injected(val entry: Int = 0, val name: String = "") : TerminalIn

    @Serializable
    data class Panel(val line: PanelLine = PanelLine()) : TerminalIn

    @Serializable
    data class Accords(val items: List<Accord> = emptyList()) : TerminalIn

    @Serializable
    data class Mika(val level: String = "", @SerialName("level_label") val levelLabel: String = "", val cut: Boolean = false) : TerminalIn

    @Serializable
    data class Error(val code: String = "", val message: String = "") : TerminalIn

    @Serializable
    data class Closed(
        val session: Int = 0,
        val reason: String = "",
        val by: KeyName? = null,
        @SerialName("exit_status") val exitStatus: Int? = null,
    ) : TerminalIn

    companion object {
        /** Une trame reçue, lisible — ou `null`. */
        fun parse(text: String): TerminalIn? {
            val o = try {
                MikaJson.parseToJsonElement(text).jsonObject
            } catch (_: SerializationException) {
                return null
            } catch (_: IllegalArgumentException) {
                return null
            }
            val type = (o["type"] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull ?: return null
            return try {
                when (type) {
                    "host_key" -> MikaJson.decodeFromJsonElement(HostKeyAsk.serializer(), o)
                    "ready" -> MikaJson.decodeFromJsonElement(Ready.serializer(), o)
                    "output" -> Output((o["data"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null)
                    "entries" -> MikaJson.decodeFromJsonElement(Entries.serializer(), o)
                    "injected" -> MikaJson.decodeFromJsonElement(Injected.serializer(), o)
                    "panel" -> MikaJson.decodeFromJsonElement(Panel.serializer(), o)
                    "accords" -> MikaJson.decodeFromJsonElement(Accords.serializer(), o)
                    "mika" -> MikaJson.decodeFromJsonElement(Mika.serializer(), o)
                    "error" -> MikaJson.decodeFromJsonElement(Error.serializer(), o)
                    "closed" -> MikaJson.decodeFromJsonElement(Closed.serializer(), o)
                    else -> null
                }
            } catch (_: SerializationException) {
                null
            } catch (_: IllegalArgumentException) {
                null
            }
        }
    }
}

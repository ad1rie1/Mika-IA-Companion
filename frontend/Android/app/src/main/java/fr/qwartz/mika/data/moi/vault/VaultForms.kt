package fr.qwartz.mika.data.moi.vault

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/*
 * Ce que les formulaires du Coffre envoient (ADR 0329), portés de `frontend/Web/src/screens/coffre/form.ts` et
 * `dialogs.ts` sans changer leurs règles : une entrée neuve, une modification (seulement ce qui change ; ce qui règle
 * l'entrée, seulement à son propriétaire), une catégorie, le plan d'un import. Pur : il se teste.
 *
 * Une valeur tapée (le mot de passe, une note, la graine 2FA, un champ scellé) ne vit que dans [EntryForm], en mémoire,
 * le temps du formulaire : jamais dans un état sauvé qui survivrait au processus.
 */

/** Un champ en plus du formulaire ; [id] : un champ déjà là (en modifiant) ; [value] `null` : il garde la sienne. */
data class FieldRow(val id: Int = 0, val name: String = "", val value: String? = "", val sealed: Boolean = false) {
    override fun toString(): String = "FieldRow($id, $name, ${if (value == null) "inchangé" else "•••"}, sealed=$sealed)"
}

/** « Comme la catégorie » : le niveau propre de l'entrée est vide. */
const val LEVEL_AS_CATEGORY = "cat"

/** Ce que le formulaire d'une entrée tient au moment d'enregistrer. */
data class EntryForm(
    val kind: String = VaultKinds.LOGIN,
    val name: String = "",
    val key: String = "",
    val category: Int = 0,
    val login: String = "",
    /** La valeur (le mot de passe, la clé, le texte d'une note) ; vide : elle ne change pas (en modifiant). */
    val secret: String = "",
    val sites: String = "",
    /** Vide : les notes ne changent pas (en modifiant) ; [dropNotes] les retire. */
    val notes: String = "",
    val dropNotes: Boolean = false,
    val totp: String = "",
    val dropTotp: Boolean = false,
    val fields: List<FieldRow> = emptyList(),
    /** [LEVEL_AS_CATEGORY] : celui de sa catégorie. */
    val level: String = LEVEL_AS_CATEGORY,
) {
    override fun toString(): String = "EntryForm($kind, $name, cat=$category, level=$level)"

    companion object {
        /** Le formulaire d'une entrée qu'on modifie : ce que la fiche montre ; ce qui est scellé reste vide. */
        fun of(x: VaultEntry): EntryForm = EntryForm(
            kind = x.kind,
            name = x.name,
            key = x.key,
            category = x.category,
            login = x.login,
            sites = x.sites.joinToString(", "),
            fields = x.fields.map { FieldRow(it.id, it.name, if (it.sealed) null else it.value, it.sealed) },
            level = x.levelOwn.ifBlank { LEVEL_AS_CATEGORY },
        )
    }
}

object VaultForms {
    private fun put(m: MutableMap<String, JsonElement>, k: String, v: String) {
        m[k] = JsonPrimitive(v)
    }

    private fun fieldsJson(rows: List<FieldRow>, keepIds: Boolean): JsonArray = JsonArray(
        rows.map { f ->
            val m = linkedMapOf<String, JsonElement>()
            if (keepIds && f.id > 0) m["id"] = JsonPrimitive(f.id)
            m["name"] = JsonPrimitive(f.name.trim())
            if (f.value != null) m["value"] = JsonPrimitive(f.value)
            m["sealed"] = JsonPrimitive(f.sealed)
            JsonObject(m)
        },
    )

    /** Ce qu'une entrée neuve envoie. */
    fun draft(s: EntryForm): JsonObject {
        val m = linkedMapOf<String, JsonElement>()
        put(m, "kind", s.kind)
        put(m, "name", s.name.trim())
        m["category"] = JsonPrimitive(s.category)
        if (s.key.isNotBlank()) put(m, "key", s.key.trim().lowercase())
        if (s.kind == VaultKinds.LOGIN && s.login.isNotBlank()) put(m, "login", s.login.trim())
        if (s.secret.isNotEmpty()) put(m, "secret", s.secret)
        if (s.kind != VaultKinds.NOTE) {
            val sites = VaultWords.parseSites(s.sites)
            if (sites.isNotEmpty()) m["sites"] = JsonArray(sites.map(::JsonPrimitive))
        }
        if (s.kind != VaultKinds.NOTE && s.notes.isNotBlank()) put(m, "notes", s.notes)
        if (s.kind == VaultKinds.LOGIN && s.totp.isNotBlank()) put(m, "totp", s.totp.trim())
        val fields = s.fields.filter { it.name.isNotBlank() && s.kind != VaultKinds.NOTE }
        if (fields.isNotEmpty()) m["fields"] = fieldsJson(fields.map { it.copy(value = it.value ?: "") }, keepIds = false)
        if (s.level != LEVEL_AS_CATEGORY) put(m, "level", s.level)
        return JsonObject(m)
    }

    private fun sig(rows: List<FieldRow>): List<List<Any?>> = rows.map { listOf(it.id, it.name.trim(), it.sealed, it.value) }

    /**
     * Ce qu'une modification envoie : seulement ce qui a changé. Ce qui règle l'entrée (la clé pour le code, la
     * catégorie, les sites, le niveau de Mika) ne part que pour son propriétaire ([owner]) : un partage « Modifier » ne
     * change que son contenu.
     */
    fun change(before: VaultEntry, s: EntryForm, owner: Boolean): JsonObject {
        val m = linkedMapOf<String, JsonElement>()
        if (s.name.trim() != before.name) put(m, "name", s.name.trim())
        if (before.kind == VaultKinds.LOGIN && s.login.trim() != before.login) put(m, "login", s.login.trim())
        // une clé SSH ne se tape pas : sa clé privée ne part jamais d'un formulaire
        if (s.secret.isNotEmpty() && before.kind != VaultKinds.SSH) put(m, "secret", s.secret)
        if (before.kind != VaultKinds.NOTE) {
            if (s.dropNotes) put(m, "notes", "") else if (s.notes.isNotBlank()) put(m, "notes", s.notes)
        }
        if (before.kind == VaultKinds.LOGIN) {
            if (s.dropTotp) put(m, "totp", "") else if (s.totp.isNotBlank()) put(m, "totp", s.totp.trim())
        }
        val kept = before.fields.map { FieldRow(it.id, it.name, if (it.sealed) null else it.value, it.sealed) }
        val fields = s.fields.filter { it.name.isNotBlank() }.map { it.copy(name = it.name.trim()) }
        if (before.kind != VaultKinds.NOTE && sig(fields) != sig(kept)) m["fields"] = fieldsJson(fields, keepIds = true)
        if (owner) {
            if (s.key.trim().lowercase() != before.key) put(m, "key", s.key.trim().lowercase())
            if (s.category != before.category) m["category"] = JsonPrimitive(s.category)
            if (before.kind != VaultKinds.NOTE && before.kind != VaultKinds.SSH && VaultWords.parseSites(s.sites) != before.sites) {
                m["sites"] = JsonArray(VaultWords.parseSites(s.sites).map(::JsonPrimitive))
            }
            val level = if (s.level == LEVEL_AS_CATEGORY) "" else s.level
            if (level != before.levelOwn) put(m, "level", level)
        }
        return JsonObject(m)
    }

    /** Une catégorie : son nom, son icône, sa couleur, ce que Mika fait de ses entrées ; en la réglant, ce qui change. */
    fun category(name: String, icon: String, color: String, level: String, before: VaultCategory? = null): JsonObject {
        val m = linkedMapOf<String, JsonElement>()
        if (before == null || name.trim() != before.name) put(m, "name", name.trim())
        if (before == null || icon != before.icon) put(m, "icon", icon)
        if (before == null || color != before.color) put(m, "color", color)
        if (before == null || level != before.level) put(m, "level", level)
        return JsonObject(m)
    }

    // ── L'import ──

    /** Le choix d'un groupe : une de tes catégories (`cat:<n>`), une neuve (`new`), hors catégorie (`none`), rien
     *  (`skip`). */
    object GroupChoice {
        const val NEW = "new"
        const val NONE = "none"
        const val SKIP = "skip"
        fun category(id: Int) = "cat:$id"
        fun categoryOf(choice: String): Int? = choice.removePrefix("cat:").takeIf { choice.startsWith("cat:") }?.toIntOrNull()?.takeIf { it > 0 }
    }

    /** Ce que le serveur suggère pour un groupe : une de tes catégories au même nom, sinon une neuve. */
    fun defaultChoice(g: ImportGroup): String = when {
        g.suggestion.create != null -> GroupChoice.NEW
        g.suggestion.category > 0 -> GroupChoice.category(g.suggestion.category)
        else -> GroupChoice.NONE
    }

    /** Le nom d'une catégorie neuve née d'un groupe : son dernier morceau (`Internet/Jeux` → `Jeux`). */
    fun newCategoryName(g: ImportGroup): String = g.suggestion.create?.takeIf { it.isNotBlank() } ?: g.name.split("/").last().ifBlank { g.name }

    /**
     * Le plan que l'écran envoie : chaque groupe vers une de tes catégories, une neuve, nulle part — « hors catégorie »
     * ne nomme pas le groupe ; le sort des doublons (`montrer`, `ignorer`, `garder`) ; ce que Mika fait de ce qui
     * arrive (invisible par défaut).
     */
    fun importPlan(preview: ImportPreview, choices: Map<String, String>, duplicates: String, level: String): JsonObject {
        val groups = linkedMapOf<String, JsonElement>()
        for (g in preview.groups) {
            val c = choices[g.name] ?: defaultChoice(g)
            val cat = GroupChoice.categoryOf(c)
            when {
                c == GroupChoice.SKIP -> groups[g.name] = JsonObject(mapOf("skip" to JsonPrimitive(true)))
                c == GroupChoice.NEW -> groups[g.name] = JsonObject(mapOf("create" to JsonPrimitive(newCategoryName(g))))
                cat != null -> groups[g.name] = JsonObject(mapOf("category" to JsonPrimitive(cat)))
            }
        }
        return JsonObject(mapOf("groups" to JsonObject(groups), "duplicates" to JsonPrimitive(duplicates), "level" to JsonPrimitive(level)))
    }

    /** Combien d'entrées l'import créera, d'après les choix. */
    fun importCount(preview: ImportPreview, choices: Map<String, String>, duplicates: String): Int {
        val skipped = preview.groups.filter { (choices[it.name] ?: defaultChoice(it)) == GroupChoice.SKIP }.sumOf { it.count }
        val twins = if (duplicates == DUPLICATES_IGNORE) preview.duplicates.size else 0
        return (preview.total - skipped - twins).coerceAtLeast(0)
    }

    const val DUPLICATES_SHOW = "montrer"
    const val DUPLICATES_IGNORE = "ignorer"
    const val DUPLICATES_KEEP = "garder"
}

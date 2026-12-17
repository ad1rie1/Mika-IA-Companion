package fr.qwartz.mika.ui.vault

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.SendKey
import fr.qwartz.mika.data.moi.vault.EntryForm
import fr.qwartz.mika.data.moi.vault.FieldRow
import fr.qwartz.mika.data.moi.vault.Recipe
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultForms
import fr.qwartz.mika.data.moi.vault.VaultGates
import fr.qwartz.mika.data.moi.vault.VaultLimits
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultTransport
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.launch

/** Ce que le formulaire lit avant de s'ouvrir : le résumé (les catégories), l'entrée qu'on modifie. */
data class FormReady(val summary: VaultSummary, val entry: VaultEntry?)

/**
 * Créer ou modifier une entrée (`Route.VaultForm`), en plein écran : la sorte (en créant), le nom, la catégorie,
 * l'identifiant, la valeur et le générateur, les sites, le code 2FA, les notes, les champs en plus, « Pour Mika » et sa
 * clé dans le code. Une modification n'envoie que ce qui change ([VaultForms.change]) ; ce qui règle l'entrée reste à
 * son propriétaire. « Changer le mot de passe » ouvre le formulaire avec un mot de passe neuf déjà tiré sur le serveur.
 *
 * Ce qu'on tape ne vit qu'ici, en mémoire : ni état sauvé, ni brouillon gardé. Une création porte sa clé d'envoi
 * ([SendKey]) : un double appui ne la crée qu'une fois. En `http` hors de la maison, rien qui porte une valeur ne part
 * ([VaultTransport]) : ni la valeur, ni les notes, ni la graine 2FA, ni un champ scellé — et rien ne se tire.
 */
class VaultFormViewModel(val deps: VaultDeps) : ViewModel() {
    private val api = deps.api
    private val notices = Channel<VaultSaid>(Channel.BUFFERED)
    private val finished = Channel<Int>(Channel.CONFLATED)

    val said: Flow<VaultSaid> = notices.receiveAsFlow()

    /** Enregistrée : le numéro de l'entrée (créée : sa fiche remplace le formulaire). */
    val done: Flow<Int> = finished.receiveAsFlow()

    var ready by mutableStateOf<Load<FormReady>>(Load.Loading)
        private set
    var form by mutableStateOf(EntryForm())
        private set
    var errors by mutableStateOf<Map<String, String>>(emptyMap())
        private set
    var saving by mutableStateOf(false)
        private set
    /** Une valeur neuve déjà tirée (« Changer le mot de passe ») : elle se montre en clair. */
    var drawn by mutableStateOf(false)
        private set

    private var opened: Route.VaultForm? = null

    /** Une valeur passerait en clair ici (`http` hors de la maison) : la page le dit, rien qui en porte une ne part. */
    val insecure: Boolean get() = deps.insecure(ready.valueOrNull?.summary)
    private val createKey = SendKey()

    fun open(r: Route.VaultForm) {
        if (opened == r) return
        opened = r
        ready = Load.Loading
        errors = emptyMap()
        drawn = false
        viewModelScope.launch { read(r) }
    }

    fun retry() {
        val r = opened ?: return
        ready = Load.Loading
        viewModelScope.launch { read(r) }
    }

    private suspend fun read(r: Route.VaultForm) {
        val s = when (val got = api.summary()) {
            is MoiApi.Result.Ok -> got.value
            is MoiApi.Result.Failed -> {
                ready = Load.Failed(got.error)
                return
            }
        }
        var x: VaultEntry? = null
        if (r.id > 0) {
            when (val got = api.entry(r.id)) {
                is MoiApi.Result.Ok -> x = got.value
                is MoiApi.Result.Failed -> {
                    ready = Load.Failed(got.error)
                    return
                }
            }
        }
        form = if (x != null) {
            EntryForm.of(x)
        } else {
            val cat = r.category.takeIf { c -> c == 0 || s.categories.any { it.id == c } } ?: s.categories.firstOrNull()?.id ?: 0
            EntryForm(category = cat)
        }
        if (r.generate && !deps.insecure(s)) {
            (api.generate(Recipe()) as? MoiApi.Result.Ok)?.let {
                form = form.copy(secret = it.value.value)
                drawn = true
            }
        }
        ready = Load.Ready(FormReady(s, x))
    }

    fun edit(change: (EntryForm) -> EntryForm) {
        val before = form
        form = change(before)
        if (form.name != before.name) errors = errors - "name"
        if (form.key != before.key) errors = errors - "key"
        if (form.sites != before.sites) errors = errors - "sites"
        if (form.totp != before.totp) errors = errors - "totp"
        if (form.secret != before.secret) errors = errors - "secret"
        if (form.login != before.login) errors = errors - "login"
    }

    /** Une valeur posée par le générateur : elle se montre en clair, comme celle que « Changer » a tirée. */
    fun use(generated: String) {
        form = form.copy(secret = generated)
        drawn = true
        errors = errors - "secret"
    }

    fun addField() {
        if (form.fields.size >= VaultLimits.FIELDS) return
        form = form.copy(fields = form.fields + FieldRow())
    }

    fun editField(i: Int, change: (FieldRow) -> FieldRow) {
        form = form.copy(fields = form.fields.mapIndexed { n, f -> if (n == i) change(f) else f })
    }

    fun dropField(i: Int) {
        form = form.copy(fields = form.fields.filterIndexed { n, _ -> n != i })
    }

    /** Ce qu'il enverrait, ou `null` : rien n'a changé (une modification). */
    val dirty: Boolean
        get() {
            val r = ready.valueOrNull ?: return false
            val x = r.entry ?: return true
            return VaultForms.change(x, form, x.mine).isNotEmpty()
        }

    /** Enregistrer ; une entrée déjà là rangée dans une catégorie partagée revient à la partager : l'empreinte d'abord
     *  ([gate], [VaultGates.moveNeedsUnlock]). */
    fun save(gate: Gate) {
        if (saving) return
        val r = ready.valueOrNull ?: return
        val f = form
        if (f.name.isBlank()) {
            errors = mapOf("name" to NAME_REQUIRED)
            return
        }
        val x = r.entry
        if (x != null) {
            val change = VaultForms.change(x, f, x.mine)
            if (change.isEmpty()) {
                finished.trySend(x.id)
                return
            }
            if (insecure && VaultTransport.carriesValue(change)) {
                notices.trySend(VaultSaid.Insecure)
                return
            }
            val into = r.summary.categories.firstOrNull { it.id == f.category }.takeIf { "category" in change }
            saving = true
            viewModelScope.launch {
                if (VaultGates.moveNeedsUnlock(into) && !passes(gate)) {
                    saving = false
                    return@launch
                }
                when (val got = api.edit(x.id, change)) {
                    is MoiApi.Result.Ok -> {
                        notices.trySend(VaultSaid.Text(got.value.message))
                        finished.trySend(x.id)
                    }
                    is MoiApi.Result.Failed -> refused(got.error)
                }
                saving = false
            }
            return
        }
        val draft = VaultForms.draft(f)
        if (insecure && VaultTransport.carriesValue(draft)) {
            notices.trySend(VaultSaid.Insecure)
            return
        }
        val key = createKey.of(draft)
        saving = true
        viewModelScope.launch {
            val got = api.create(draft, key)
            createKey.settled(got is MoiApi.Result.Failed && got.error.network)
            when (got) {
                is MoiApi.Result.Ok -> {
                    notices.trySend(VaultSaid.Text(got.value.message))
                    finished.trySend(got.value.entry?.id ?: 0)
                }
                is MoiApi.Result.Failed -> refused(got.error)
            }
            saving = false
        }
    }

    private suspend fun passes(gate: Gate): Boolean = when (val u = gate()) {
        UnlockResult.Ok -> true
        UnlockResult.Canceled -> false
        UnlockResult.NoLock -> {
            notices.trySend(VaultSaid.NoLock)
            false
        }
        is UnlockResult.Failed -> {
            notices.trySend(VaultSaid.UnlockFailed(u.message))
            false
        }
    }

    /** Un refus du serveur : sous son champ quand il en nomme un, sinon en toast. */
    private fun refused(e: MoiError) {
        if (e.fields.isNotEmpty()) errors = e.fields
        notices.trySend(VaultSaid.of(e))
    }

    /** Le formulaire quitté (pas une rotation) : ce qu'on y avait tapé s'efface de la mémoire. */
    fun clear() {
        opened = null
        form = EntryForm()
        drawn = false
        errors = emptyMap()
        ready = Load.Loading
    }

    override fun onCleared() {
        form = EntryForm()
    }

    companion object {
        val NAME_REQUIRED = either("Un nom, pour la retrouver.", "A name, to find it again.")
    }
}

package fr.qwartz.mika.ui.vault

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import fr.qwartz.mika.R
import fr.qwartz.mika.data.approvals.ApprovalView
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.firstName
import fr.qwartz.mika.data.moi.ofName
import fr.qwartz.mika.data.moi.vault.OpenActions
import fr.qwartz.mika.data.moi.vault.OpenPart
import fr.qwartz.mika.data.moi.vault.ShownCode
import fr.qwartz.mika.data.moi.vault.ShownValues
import fr.qwartz.mika.data.moi.vault.TotpCodes
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultGates
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultNote
import fr.qwartz.mika.data.moi.vault.VaultNotes
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultTarget
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.data.moi.vault.secretKey
import fr.qwartz.mika.data.net.ApprovalDecision
import fr.qwartz.mika.data.net.MikaProtocol
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.rememberNow
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/*
 * Le Coffre dans le chat (ADR 0329 ; la maquette validée `ecrans/coffre-ailleurs.js`) :
 *
 * - les notes `vault` et `vault_code` d'une de ses paroles deviennent la carte « mot de passe » (l'identifiant,
 *   Révéler, Copier, « Coffre ») et la carte du code 2FA (le code, l'anneau, Copier). La note ne porte que le nom de
 *   l'entrée et sa référence (`e<n>`, `c<n>`) : ce que la carte montre se lit par `GET …/coffre/cartes/<ref>`, et une
 *   valeur ne sort que par un `POST` — l'empreinte d'abord —, inscrit à l'historique de l'entrée. Mika n'en voit rien ;
 * - les cartes d'accord du coffre (`vault.pass`, `vault.link`, `vault.use`) arrivent avec les autres, et se décident par
 *   leurs seuls boutons ; « Tout accepter » ne les prend jamais (`ChatTray`). Faire passer une entrée, ou la partager
 *   durablement, demande l'empreinte ([VaultChatModel.decide]).
 *
 * Une carte révélée ferme la fenêtre aux captures tant qu'elle montre quelque chose ([VaultChatModel.showing]). Une
 * carte de 24 h qu'on te tend arrive de même, par une parole de Mika : sa note `vault` porte `c<n>`.
 */

/** Les capacités du coffre qu'une carte d'accord peut demander : elles se décident une à une, jamais en lot. */
val VAULT_CAPABILITIES = setOf("vault.pass", "vault.link", "vault.use", "vault.store")

/**
 * Les cartes du coffre du chat : lues à la demande (une par référence), relues quand le direct dit `coffre` ; leurs
 * gestes — révéler (`hide_after_s`), copier (le presse-papier se vide au même délai), le code 2FA (le temps qui lui
 * reste). Les valeurs ne vivent qu'ici, en mémoire ; le chat quitté les efface ([hideAll]), et une réponse arrivée après
 * ne se montre pas. En `http` hors de la maison, rien ne s'ouvre ([VaultDeps.insecure]).
 */
class VaultChatModel(private val deps: VaultDeps) : ViewModel() {
    private val api = deps.api
    private val cards = mutableStateMapOf<String, Load<VaultEntry>>()
    private val shown = ShownValues(deps.clock)
    private val codes = TotpCodes(deps.clock)
    /** Ce qui se montre : change à chaque [hideAll] ; une valeur arrivée après ne se montre pas. */
    private var epoch = 0
    /** Le délai du serveur (`hide_after_s`), lu une fois, ou appris d'une ouverture. */
    private var hideAfter: Int? = null
    /** Le résumé du serveur, une fois lu : ce qu'il dit du transport (`secure`). */
    private var summary: VaultSummary? = null
    var version by mutableIntStateOf(0)
        private set
    /** Ce qu'un geste a dit (en toast, par l'écran). */
    var said by mutableStateOf<VaultSaid?>(null)
        private set

    fun saidShown() {
        said = null
    }

    /** Une carte montre une valeur ou un code : la fenêtre refuse les captures. */
    val showing: Boolean
        get() {
            version
            return shown.size > 0 || codes.size > 0
        }

    fun card(ref: String): Load<VaultEntry> = cards[ref] ?: Load.Loading

    /** Lire la carte [ref] si on ne l'a pas encore (la carte qui paraît dans le fil). */
    fun ensure(ref: String) {
        if (ref.isBlank() || ref in cards) return
        cards[ref] = Load.Loading
        viewModelScope.launch { read(ref) }
    }

    private suspend fun read(ref: String) {
        when (val got = api.card(ref)) {
            is MoiApi.Result.Ok -> cards[ref] = Load.Ready(got.value)
            is MoiApi.Result.Failed -> cards[ref] = Load.Failed(got.error)
        }
    }

    /** Le direct (`coffre`) : chaque carte lue se relit (une carte retirée, échue, une entrée changée). */
    suspend fun onLive(s: LiveSignal) {
        if (!s.touches(Topics.VAULT)) return
        for (ref in cards.keys.toList()) read(ref)
    }

    fun shownValue(ref: String): String? {
        version
        return shown.get(secretKey(ref, "secret"))
    }

    fun shownCode(ref: String): ShownCode? {
        version
        return codes.get(ref)
    }

    private fun expireIn(ms: Long) {
        viewModelScope.launch {
            delay(ms + 50)
            if (shown.sweep() or codes.sweep()) version++
        }
    }

    /** Le délai du presse-papier et d'une valeur montrée : celui du serveur, lu au premier besoin (30 s sans lui). */
    private suspend fun hideAfterS(): Int {
        hideAfter?.let { return it }
        val s = (api.summary() as? MoiApi.Result.Ok)?.value ?: return 30
        summary = s
        return (s.hideAfterS.takeIf { it > 0 } ?: 30).also { hideAfter = it }
    }

    /** En `http` hors de la maison : rien ne s'ouvre ici, et le chat le dit. */
    private fun refusedHere(): Boolean {
        if (!deps.insecure(summary)) return false
        said = VaultSaid.Insecure
        return true
    }

    private suspend fun passes(gate: Gate): Boolean = when (val r = gate()) {
        UnlockResult.Ok -> true
        UnlockResult.Canceled -> false
        UnlockResult.NoLock -> {
            said = VaultSaid.NoLock
            false
        }
        is UnlockResult.Failed -> {
            said = VaultSaid.UnlockFailed(r.message)
            false
        }
    }

    fun reveal(ref: String, gate: Gate) {
        val key = secretKey(ref, "secret")
        if (shown.has(key)) {
            shown.hide(key)
            version++
            return
        }
        if (refusedHere()) return
        val seen = epoch
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = api.revealCard(ref, OpenPart.Secret, OpenActions.REVEALED)) {
                is MoiApi.Result.Ok -> {
                    val s = got.value.hideAfterS.coerceAtLeast(1)
                    hideAfter = s
                    // le chat quitté avant la réponse : rien ne se remontre au retour
                    if (seen != epoch) return@launch
                    shown.show(key, got.value.value, s)
                    version++
                    expireIn(s * 1000L)
                    said = VaultSaid.Revealed(s)
                }
                is MoiApi.Result.Failed -> said = VaultSaid.of(got.error)
            }
        }
    }

    fun copy(ref: String, gate: Gate) {
        if (refusedHere()) return
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = api.revealCard(ref, OpenPart.Secret, OpenActions.COPIED)) {
                is MoiApi.Result.Ok -> {
                    val s = got.value.hideAfterS.coerceAtLeast(1)
                    hideAfter = s
                    deps.clipboard.copy(got.value.value, s)
                    said = VaultSaid.Copied(s)
                }
                is MoiApi.Result.Failed -> said = VaultSaid.of(got.error)
            }
        }
    }

    /** L'identifiant (déjà sur la carte : sans empreinte) ; le presse-papier se vide au délai du serveur. */
    fun copyLogin(login: String) {
        if (login.isBlank()) return
        viewModelScope.launch {
            val s = hideAfterS()
            deps.clipboard.copy(login, s)
            said = VaultSaid.LoginCopied(s)
        }
    }

    fun showCode(ref: String, gate: Gate, copy: Boolean = false) {
        if (refusedHere()) return
        val seen = epoch
        viewModelScope.launch {
            if (!passes(gate)) return@launch
            when (val got = api.cardCode(ref)) {
                is MoiApi.Result.Ok -> {
                    if (seen == epoch) {
                        codes.set(ref, got.value)
                        version++
                        expireIn(got.value.remaining * 1000L)
                    }
                    if (copy) {
                        val s = hideAfterS()
                        deps.clipboard.copy(got.value.code, s)
                        said = VaultSaid.CodeCopied(s)
                    }
                }
                is MoiApi.Result.Failed -> said = VaultSaid.of(got.error)
            }
        }
    }

    /**
     * Décider une carte d'accord ([send] : la trame `approval`) : faire passer une entrée, ou la partager durablement,
     * demande l'empreinte d'abord ([VaultGates]) ; refuser, et toute autre carte, partent tels quels.
     */
    fun decide(card: ApprovalView, decision: ApprovalDecision, gate: Gate, send: (ApprovalView, ApprovalDecision) -> Unit) {
        if (!VaultGates.decisionNeedsUnlock(card.capability, decision)) {
            send(card, decision)
            return
        }
        viewModelScope.launch { if (passes(gate)) send(card, decision) }
    }

    /** Tout masquer (le chat qu'on quitte) : une valeur demandée avant et arrivée après ne se montrera pas. */
    fun hideAll() {
        epoch++
        shown.hideAll()
        codes.clear()
        version++
    }

    override fun onCleared() {
        shown.hideAll()
        codes.clear()
    }
}

/** La ligne au-dessus de sa bulle : « Mika t'a passé « Wi-Fi maison » du Coffre » ; elle mène à la carte. */
@Composable
fun VaultNoteLine(note: VaultNote, onOpen: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 2.dp)) {
        Surface(
            onClick = onOpen,
            enabled = note.ref.isNotBlank(),
            shape = RoundedCornerShape(10.dp),
            color = mika.soft,
            border = BorderStroke(1.dp, mika.line),
        ) {
            Row(Modifier.padding(horizontal = 8.dp, vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                MIcon(R.drawable.ic_m_key, null, size = 13.dp, tint = mika.accent)
                Spacer(Modifier.width(5.dp))
                Text(VaultNotes.line(note), style = MaterialTheme.typography.labelSmall, color = mika.accent)
            }
        }
    }
}

/** Où mène « Coffre » d'une carte du chat. */
fun vaultRoute(target: VaultTarget): Route = when (target) {
    is VaultTarget.Entry -> Route.VaultEntry(id = target.id)
    is VaultTarget.Card -> Route.VaultEntry(card = target.ref, view = "recus")
}

/**
 * La carte d'une note du coffre (`.cf-carte`) : la carte « mot de passe » (l'identifiant, la valeur cachée, Révéler,
 * Copier) ou celle du code 2FA (le code et son anneau, Copier). Toi seul peux l'ouvrir : sa valeur vient de l'API, à
 * ta session, après l'empreinte.
 */
@Composable
fun VaultChatCard(vm: VaultChatModel, note: VaultNote, gate: Gate, onOpen: (Route) -> Unit) {
    if (note.ref.isBlank()) return
    LaunchedEffect(note.ref) { vm.ensure(note.ref) }
    val load = vm.card(note.ref)
    val x = load.valueOrNull
    val now = rememberNow(1_000L)
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, mika.line),
        modifier = Modifier.widthIn(max = 292.dp).fillMaxWidth(),
    ) {
        Column {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                if (x != null) EntryAvatar(x, 34.dp) else MIcon(R.drawable.ic_m_key, null, tint = mika.accent)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    val name = x?.name ?: note.text.ifBlank { stringResource(R.string.vault_chat_an_entry) }
                    Text(
                        if (note.code) stringResource(R.string.vault_chat_code_title, name) else name,
                        style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, modifier = Modifier.semantics { heading() },
                    )
                    Text(cardSub(x, note, now), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
            when (load) {
                Load.Loading -> CardMessage(stringResource(R.string.vault_chat_reading))
                is Load.Failed -> CardMessage(stringResource(if (load.error.code == 404 || load.error.code == 403) R.string.vault_chat_gone else R.string.vault_chat_unreadable))
                is Load.Ready -> {
                    val e = load.value
                    if (note.code) {
                        val code = vm.shownCode(note.ref)
                        CardRow(stringResource(R.string.vault_chat_code), actions = {
                            if (code != null) TotpRing(code.share, code.remaining)
                            if (e.can.code) IconButton(onClick = { vm.showCode(note.ref, gate, copy = true) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_code)) }
                        }) {
                            if (code != null) TotpText(code.code, big = false)
                            else FilledTonalButton(onClick = { vm.showCode(note.ref, gate) }, enabled = e.can.code) { Text(stringResource(R.string.vault_show_code)) }
                        }
                    } else {
                        if (e.kind == VaultKinds.LOGIN && e.login.isNotBlank()) {
                            CardRow(stringResource(R.string.vault_login), actions = {
                                IconButton(onClick = { vm.copyLogin(e.login) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy_login)) }
                            }) { Text(e.login, style = MaterialTheme.typography.bodyMedium) }
                        }
                        if (e.hasSecret && e.can.reveal) {
                            val v = vm.shownValue(note.ref)
                            CardRow(VaultWords.valueLabel(e.kind), actions = {
                                IconButton(onClick = { vm.reveal(note.ref, gate) }) { MIcon(if (v != null) R.drawable.ic_m_eye_off else R.drawable.ic_m_eye, stringResource(if (v != null) R.string.vault_hide else R.string.vault_reveal)) }
                                IconButton(onClick = { vm.copy(note.ref, gate) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.vault_copy)) }
                            }) {
                                if (v != null) Text(colored(v), fontFamily = FontFamily.Monospace, fontSize = 15.sp)
                                else Text(DOTS, fontFamily = FontFamily.Monospace, fontSize = 15.sp, letterSpacing = 2.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
            Row(Modifier.padding(start = 12.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                MIcon(R.drawable.ic_m_lock, null, size = 12.dp, tint = states.ok)
                Spacer(Modifier.width(6.dp))
                Text(
                    stringResource(if (note.code) R.string.vault_chat_code_foot else R.string.vault_chat_foot),
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f),
                )
                if (x != null) TextButton(onClick = { onOpen(vaultRoute(VaultNotes.target(x, note.ref))) }) { Text(stringResource(R.string.nav_vault)) }
            }
        }
    }
}

@Composable
private fun cardSub(x: VaultEntry?, note: VaultNote, now: Long): String {
    val passed = stringResource(R.string.vault_chat_passed)
    if (x == null) return passed
    val whose = when {
        note.code && x.login.isNotBlank() -> x.login
        x.mine -> x.categoryName.ifBlank { VaultWords.kindLabel(x.kind) }
        else -> {
            val who = firstName(x.ownerName)
            val card = x.card
            listOfNotNull(if (who.isNotBlank()) ofName(who) else null, card?.let { VaultWords.expiresWords(it.expires, now) }).joinToString(" · ")
        }
    }
    return listOf(whose, passed).filter { it.isNotBlank() }.joinToString(" · ")
}

@Composable
private fun CardMessage(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(12.dp))
}

@Composable
private fun CardRow(label: String, actions: @Composable () -> Unit, value: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).padding(start = 12.dp, end = 4.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            value()
        }
        Row(verticalAlignment = Alignment.CenterVertically) { actions() }
    }
}

// ── Les cartes d'accord du coffre ───────────────────────────────────────

/**
 * Une carte d'accord du coffre, dans la forme de la maquette : la clé (une app pour `vault.link`), le titre que le
 * serveur écrit, ce qui partira replié. Faire passer : Refuser · Partager durablement · « Faire passer · 24 h » (dessous,
 * pleine largeur : trois boutons ne tiennent pas sur une ligne) ; « Partager durablement » envoie la décision `share`
 * (la partager, Utiliser, au lieu de la carte ; seulement si la carte le propose, `choices`), « Faire passer »
 * `accept` — l'empreinte d'abord, pour l'un comme pour l'autre. Une app : Refuser · Accepter ; un usage : Refuser ·
 * Accepter cette fois. Seuls ces boutons décident.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun VaultApprovalCard(card: ApprovalView, cardHours: Int, onDecide: (ApprovalView, ApprovalDecision) -> Unit) {
    val pink = mika
    val scheme = MaterialTheme.colorScheme
    var open by rememberSaveable(card.id) { mutableStateOf(false) }
    val link = card.capability == "vault.link"
    val pass = card.capability == "vault.pass"
    Surface(shape = RoundedCornerShape(16.dp), color = pink.soft, border = BorderStroke(1.dp, pink.line), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                MIcon(if (link) R.drawable.ic_m_apps else R.drawable.ic_m_key, null, size = 20.dp, tint = pink.accent)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(card.title, style = MaterialTheme.typography.titleSmall, modifier = Modifier.semantics { heading() })
                    val meta = listOfNotNull(
                        stringResource(if (link) R.string.vault_ap_first else R.string.approval_heading),
                        card.expiry,
                    ).joinToString(" · ")
                    Text(meta, style = MaterialTheme.typography.labelSmall, color = if (card.expired) scheme.error else scheme.onSurfaceVariant)
                }
            }
            Row(
                Modifier.padding(start = 30.dp).clickable { open = !open }.padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                MIcon(if (open) R.drawable.ic_m_chev_down else R.drawable.ic_m_chev_right, null, size = 14.dp, tint = pink.accent)
                Spacer(Modifier.width(4.dp))
                Text(stringResource(if (link) R.string.vault_ap_means else R.string.vault_ap_leaves), style = MaterialTheme.typography.labelMedium, color = pink.accent)
            }
            if (open) {
                Column(Modifier.padding(start = 30.dp)) {
                    if (card.text.isNotBlank()) Text(card.text, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
                    Text(stringResource(R.string.vault_ap_buttons_only), style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant)
                }
            }
            card.blocked?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = scheme.error) }
            card.hint?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(onClick = { onDecide(card, ApprovalDecision.REFUSE) }, enabled = card.canRefuse) { Text(stringResource(R.string.approval_refuse)) }
                // seulement si la carte le propose (`choices`) : un serveur qui ne le connaît pas répondrait `invalid`
                if (pass) TextButton(onClick = { onDecide(card, ApprovalDecision.SHARE) }, enabled = card.canAccept && MikaProtocol.DECISION_SHARE in card.choices) { Text(stringResource(R.string.vault_ap_share_durably)) }
                if (pass) {
                    Button(onClick = { onDecide(card, ApprovalDecision.ACCEPT) }, enabled = card.canAccept, modifier = Modifier.fillMaxWidth()) {
                        MIcon(R.drawable.ic_m_clock, null, size = 16.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.vault_ap_pass, cardHours))
                    }
                } else {
                    Button(onClick = { onDecide(card, ApprovalDecision.ACCEPT) }, enabled = card.canAccept) {
                        MIcon(R.drawable.ic_m_check, null, size = 16.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(if (card.capability == "vault.use") R.string.vault_ap_accept_once else R.string.approval_accept))
                    }
                }
            }
        }
    }
}

package fr.qwartz.mika.ui.vault

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalBottomSheetProperties
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.SecureFlagPolicy
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.vault.Generated
import fr.qwartz.mika.data.moi.vault.Recipe
import fr.qwartz.mika.data.moi.vault.VaultPerson
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.ui.components.ChoiceSeg
import fr.qwartz.mika.ui.components.SetSwitch
import fr.qwartz.mika.ui.shell.ListHead
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.shell.PersonAvatar
import fr.qwartz.mika.ui.shell.said
import kotlinx.coroutines.delay

/** Les feuilles qui portent une valeur refusent les captures d'elles-mêmes, quoi que fasse la fenêtre dessous. */
@OptIn(ExperimentalMaterial3Api::class)
internal val SECURE_SHEET = ModalBottomSheetProperties(securePolicy = SecureFlagPolicy.SecureOn)

/**
 * Générer un mot de passe (une feuille) : des caractères (la longueur, majuscules, chiffres, symboles) ou une phrase de
 * passe (le nombre de mots). Chaque réglage tire une valeur neuve **sur le serveur** (`GET …/generer` : rien n'en est
 * gardé), sa force avec. « Copier » la copie (marquée sensible, le presse-papier se vide après 30 s) ; « Utiliser » la
 * pose dans le formulaire qui l'a ouverte ([onUse]). La valeur ne vit que dans cette feuille, en mémoire. En `http`
 * hors de la maison, rien ne se tire : elle arriverait en clair ([VaultDeps.insecure]).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun GeneratorSheet(deps: VaultDeps, summary: VaultSummary?, onUse: ((String) -> Unit)?, onDismiss: () -> Unit) {
    val shell = LocalShell.current
    val bounds = summary?.generator
    val lengthRange = (bounds?.length?.getOrNull(0) ?: 8)..(bounds?.length?.getOrNull(1) ?: 64)
    val wordsRange = (bounds?.words?.getOrNull(0) ?: 3)..(bounds?.words?.getOrNull(1) ?: 10)
    val hide = summary?.hideAfterS ?: 30
    val copiedText = stringResource(R.string.vault_generated_copied, hide)
    var recipe by remember { mutableStateOf(Recipe()) }
    var again by remember { mutableIntStateOf(0) }
    var got by remember { mutableStateOf<Generated?>(null) }
    var error by remember { mutableStateOf("") }
    val insecure = deps.insecure(summary)
    val insecureText = stringResource(R.string.vault_insecure)
    LaunchedEffect(recipe, again) {
        if (insecure) {
            error = insecureText
            return@LaunchedEffect
        }
        delay(120) // un curseur qu'on glisse ne tire pas une valeur par pas
        when (val r = deps.api.generate(recipe)) {
            is MoiApi.Result.Ok -> {
                got = r.value
                error = ""
            }
            is MoiApi.Result.Failed -> error = r.error.said
        }
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), properties = SECURE_SHEET) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(stringResource(R.string.vault_generate_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(start = 4.dp))
            ChoiceSeg(
                listOf(Recipe.CHARACTERS to stringResource(R.string.vault_generate_chars), Recipe.PASSPHRASE to stringResource(R.string.vault_generate_phrase)),
                recipe.kind,
                { recipe = recipe.copy(kind = it) },
                Modifier.padding(horizontal = 0.dp),
            )
            Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surface, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant), modifier = Modifier.fillMaxWidth()) {
                Box(Modifier.heightIn(min = 58.dp).padding(horizontal = 12.dp, vertical = 16.dp), contentAlignment = Alignment.Center) {
                    val v = got?.value
                    if (v != null) {
                        Text(colored(v), fontFamily = FontFamily.Monospace, fontSize = 18.sp, lineHeight = 26.sp, textAlign = TextAlign.Center)
                    } else {
                        Text(error.ifBlank { "…" }, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            val st = got?.strength?.let(VaultWords::strength)
            if (st != null) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
                    StrengthBar(st.tone, st.percent)
                    Spacer(Modifier.width(8.dp))
                    val what = if (recipe.kind == Recipe.PASSPHRASE) pluralStringResource(R.plurals.vault_generate_words_n, recipe.words, recipe.words) else pluralStringResource(R.plurals.vault_generate_chars_n, recipe.length, recipe.length)
                    Text("${st.label} · $what", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            if (recipe.kind == Recipe.CHARACTERS) {
                Text(stringResource(R.string.vault_generate_length, recipe.length), style = MaterialTheme.typography.bodyMedium)
                Slider(
                    value = recipe.length.toFloat(),
                    onValueChange = { recipe = recipe.copy(length = it.toInt().coerceIn(lengthRange)) },
                    valueRange = lengthRange.first.toFloat()..lengthRange.last.toFloat(),
                )
                FlatGroup {
                    SetSwitch(stringResource(R.string.vault_generate_upper), "", recipe.upper, { recipe = recipe.copy(upper = it) })
                    SetSwitch(stringResource(R.string.vault_generate_digits), "", recipe.digits, { recipe = recipe.copy(digits = it) })
                    SetSwitch(stringResource(R.string.vault_generate_symbols), "", recipe.symbols, { recipe = recipe.copy(symbols = it) })
                }
            } else {
                Text(stringResource(R.string.vault_generate_words, recipe.words), style = MaterialTheme.typography.bodyMedium)
                Slider(
                    value = recipe.words.toFloat(),
                    onValueChange = { recipe = recipe.copy(words = it.toInt().coerceIn(wordsRange)) },
                    valueRange = wordsRange.first.toFloat()..wordsRange.last.toFloat(),
                )
            }
            Text(stringResource(R.string.vault_generate_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Row(verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = { again++ }) {
                    MIcon(R.drawable.ic_m_refresh, null, size = 18.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.vault_generate_again))
                }
                Spacer(Modifier.weight(1f))
                val v = got?.value
                if (onUse == null) {
                    FilledTonalButton(onClick = {
                        if (v != null) {
                            deps.clipboard.copy(v, hide)
                            shell.toast(copiedText)
                        }
                    }, enabled = v != null) {
                        MIcon(R.drawable.ic_m_copy, null, size = 18.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.vault_copy))
                    }
                } else {
                    TextButton(onClick = {
                        if (v != null) {
                            deps.clipboard.copy(v, hide)
                            shell.toast(copiedText)
                        }
                    }, enabled = v != null) {
                        MIcon(R.drawable.ic_m_copy, null, size = 18.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.vault_copy))
                    }
                    Button(onClick = { if (v != null) onUse(v) }, enabled = v != null) { Text(stringResource(R.string.vault_generate_use)) }
                }
            }
        }
    }
}

/** Partager ou faire passer une entrée : avec qui (les personnes qui ont un compte), et comment — une carte de 24 h,
 *  Utiliser, Modifier. [pass] : « Faire passer », la carte d'abord. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ShareSheet(
    name: String,
    people: List<VaultPerson>,
    cardHours: Int,
    pass: Boolean,
    onDismiss: () -> Unit,
    onShare: (person: String, how: String) -> Unit,
) {
    var who by remember { mutableStateOf(people.firstOrNull()?.person.orEmpty()) }
    var how by remember { mutableStateOf(if (pass) HOW_CARD else fr.qwartz.mika.data.moi.vault.VaultAccess.USE) }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(
                stringResource(if (pass) R.string.vault_pass_title else R.string.vault_share_title, name),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.padding(horizontal = 24.dp),
            )
            ListHead(stringResource(R.string.vault_share_with))
            if (people.isEmpty()) {
                Text(stringResource(R.string.vault_share_nobody), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 24.dp))
            }
            for (p in people) {
                RadioLine(p.person == who, { who = p.person }, lead = { PersonAvatar(p.name, p.person) }, title = p.name, sub = stringResource(R.string.vault_share_has_account))
            }
            Text(stringResource(R.string.vault_share_only_accounts), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            ListHead(stringResource(R.string.vault_share_how))
            for ((k, icon, title, sub) in listOf(
                Quad(HOW_CARD, R.drawable.ic_m_clock, stringResource(R.string.vault_share_card, cardHours), stringResource(R.string.vault_share_card_sub, cardHours)),
                Quad(fr.qwartz.mika.data.moi.vault.VaultAccess.USE, R.drawable.ic_m_users, stringResource(R.string.vault_share_use), stringResource(R.string.vault_share_use_sub)),
                Quad(fr.qwartz.mika.data.moi.vault.VaultAccess.EDIT, R.drawable.ic_m_pen, stringResource(R.string.vault_share_edit), stringResource(R.string.vault_share_edit_sub)),
            )) {
                RadioLine(how == k, { how = k }, lead = { MIcon(icon, null, tint = MaterialTheme.colorScheme.onSurfaceVariant) }, title = title, sub = sub)
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.End) {
                TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) }
                Spacer(Modifier.width(8.dp))
                Button(onClick = { onShare(who, how) }, enabled = who.isNotBlank()) {
                    Text(stringResource(if (how == HOW_CARD) R.string.vault_pass_go else R.string.vault_share_go))
                }
            }
        }
    }
}

/** « Une carte de 24 h » dans la feuille Partager. */
internal const val HOW_CARD = "carte"

internal data class Quad<A, B, C, D>(val a: A, val b: B, val c: C, val d: D)

/** Une ligne à cocher d'une feuille : ce qui la mène, son nom, ce qu'elle dit, et sa case ronde au bout. */
@Composable
internal fun RadioLine(selected: Boolean, onClick: () -> Unit, lead: @Composable () -> Unit, title: String, sub: String = "") {
    Row(
        Modifier.fillMaxWidth().selectable(selected = selected, role = Role.RadioButton, onClick = onClick).padding(horizontal = 24.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(40.dp), contentAlignment = Alignment.Center) { lead() }
        Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        RadioButton(selected = selected, onClick = null)
    }
}

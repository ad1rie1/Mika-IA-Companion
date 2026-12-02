package fr.qwartz.mika.ui.tools

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.tools.VAULT_BEARER
import fr.qwartz.mika.data.moi.tools.VAULT_TOKEN_HEADER
import fr.qwartz.mika.data.moi.tools.vaultHeaderOf
import fr.qwartz.mika.data.moi.tools.vaultHeaderProblem
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultKinds
import fr.qwartz.mika.data.moi.vault.VaultWords
import fr.qwartz.mika.data.moi.vault.pickable
import fr.qwartz.mika.data.moi.vault.vaultApi
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.ActionButton
import fr.qwartz.mika.ui.components.ChoiceSeg
import fr.qwartz.mika.ui.components.FieldError
import fr.qwartz.mika.ui.components.SetField
import fr.qwartz.mika.ui.components.SetGroup
import fr.qwartz.mika.ui.components.SetHead
import fr.qwartz.mika.ui.components.SetItem
import fr.qwartz.mika.ui.components.SetNote
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.Load
import fr.qwartz.mika.ui.vault.EntryAvatar
import fr.qwartz.mika.ui.vault.EntryRow
import fr.qwartz.mika.ui.vault.Gate
import fr.qwartz.mika.ui.vault.SECURE_SHEET
import fr.qwartz.mika.ui.vault.rememberUnlock

/**
 * Paramètres › Services MCP › un service : « Authentification », son jeton collé ici ou **pris dans le Coffre** (ADR
 * 0329, la maquette validée `ecrans/coffre-ailleurs.js`). Pris dans le Coffre, le service lit l'entrée à chaque
 * connexion, quel que soit le niveau de Mika (c'est toi qui l'as branché) ; il figure dans les Partages de l'entrée, et
 * chaque connexion dans son historique. Le jeton : l'en-tête `Authorization`, précédé de `Bearer ` ; ou un en-tête nommé
 * (`X-Api-Key`). L'entrée se choisit parmi les tiennes (jamais une qu'on te partage) ; aucune valeur ne passe ici.
 * Brancher le service sur une entrée donne sa valeur ailleurs : l'empreinte d'abord.
 */
@Composable
internal fun VaultAuth(vm: ServiceViewModel) {
    val shell = LocalShell.current
    var choosing by remember { mutableStateOf(false) }
    val unlock = rememberUnlock()
    val giveTitle = stringResource(R.string.vault_unlock_give_title)
    val res = LocalResources.current
    val gate: (VaultEntry) -> Gate = { e -> { unlock.ask(giveTitle, res.getString(R.string.vault_unlock_service, vm.name, e.name)) } }
    val first = vm.vault.firstOrNull { it.target.startsWith("entete:") }
    val header = first?.let { vaultHeaderOf(it.target) } ?: VAULT_TOKEN_HEADER
    var named by remember(first?.target) { mutableStateOf(first != null && !(header == VAULT_TOKEN_HEADER && first.prefix == VAULT_BEARER)) }
    var headerName by remember(first?.target) { mutableStateOf(if (named) header else "X-Api-Key") }
    SetHead(stringResource(R.string.settings_service_auth))
    SetGroup {
        ChoiceSeg(
            listOf("colle" to stringResource(R.string.settings_service_auth_pasted), "coffre" to stringResource(R.string.settings_service_auth_vault)),
            if (vm.vaultMode) "coffre" else "colle",
            { vm.useVault(it == "coffre") },
        )
        if (vm.vaultMode) {
            ChoiceSeg(
                listOf("jeton" to stringResource(R.string.settings_service_auth_token), "entete" to stringResource(R.string.settings_service_auth_header)),
                if (named) "entete" else "jeton",
                {
                    named = it == "entete"
                    if (!named) vm.vaultTarget(VAULT_TOKEN_HEADER, VAULT_BEARER) else if (vaultHeaderProblem(headerName).isEmpty()) vm.vaultTarget(headerName, "")
                },
            )
            if (named) {
                SetField(
                    stringResource(R.string.settings_service_auth_header_name), headerName, {
                        headerName = it.take(64)
                        if (vaultHeaderProblem(headerName).isEmpty()) vm.vaultTarget(headerName, "")
                    },
                    mono = true, error = vaultHeaderProblem(headerName).ifEmpty { null },
                )
            }
            if (first != null) {
                SetItem(
                    null,
                    first.name.ifBlank { stringResource(R.string.settings_service_auth_entry_n, first.entry) },
                    if (first.ok) stringResource(R.string.settings_service_auth_open) else stringResource(R.string.settings_service_auth_broken),
                    onClick = { shell.navigate(Route.VaultEntry(id = first.entry)) },
                    lead = { EntryAvatar(VaultEntry(id = first.entry, name = first.name.ifBlank { "?" }, kind = VaultKinds.KEY, categoryColor = "ardoise"), 40.dp) },
                )
            }
            Row(Modifier.padding(horizontal = 14.dp, vertical = 6.dp)) {
                ActionButton(
                    stringResource(if (first == null) R.string.settings_service_auth_choose else R.string.settings_service_auth_other),
                    R.drawable.ic_m_refresh,
                    { choosing = true },
                )
            }
            vm.errors["vault"]?.let { FieldError(it, Modifier.padding(start = 14.dp, end = 14.dp, bottom = 8.dp)) }
        }
    }
    if (vm.vaultMode) SetNote(stringResource(R.string.settings_service_auth_note))
    if (choosing) {
        EntryChooser(first?.entry ?: 0, onDismiss = { choosing = false }) { e ->
            choosing = false
            if (named && vaultHeaderProblem(headerName).isEmpty()) vm.pickVault(e.id, e.name, headerName, "", gate(e)) else vm.pickVault(e.id, e.name, VAULT_TOKEN_HEADER, VAULT_BEARER, gate(e))
        }
    }
}

/**
 * Une entrée de ton coffre (un identifiant ou une clé d'API, qui a une valeur) : jamais une qu'on te partage. Toutes,
 * page après page ; la feuille liste noms et identifiants, comme la liste du Coffre : elle refuse les captures. Une
 * panne se dit (pas « aucune entrée »).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun EntryChooser(current: Int, onDismiss: () -> Unit, onPick: (VaultEntry) -> Unit) {
    val graph = LocalShell.current.graph
    var attempt by remember { mutableIntStateOf(0) }
    val entries by produceState<Load<List<VaultEntry>>>(Load.Loading, attempt) {
        value = Load.Loading
        value = Load.of(graph.vaultApi().pickable())
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), properties = SECURE_SHEET) {
        Column(Modifier.verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 12.dp)) {
            Text(stringResource(R.string.settings_service_auth_sheet), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            when (val list = entries) {
                Load.Loading -> Row(Modifier.fillMaxWidth().padding(24.dp), verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.padding(end = 12.dp))
                }
                is Load.Failed -> Column(Modifier.padding(24.dp)) {
                    Text(list.error.message, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
                    TextButton(onClick = { attempt++ }) { Text(stringResource(R.string.retry)) }
                }
                is Load.Ready -> if (list.value.isEmpty()) {
                    Text(stringResource(R.string.settings_service_auth_none), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(24.dp))
                } else {
                    for (e in list.value) {
                        EntryRow(e, if (e.id == current) stringResource(R.string.settings_service_auth_current) else VaultWords.subtitle(e)) { onPick(e) }
                    }
                }
            }
            Spacer(Modifier.width(1.dp))
        }
    }
}

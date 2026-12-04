package fr.qwartz.mika.ui.vault

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.AssistChip
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.components.SetDivider
import fr.qwartz.mika.ui.servers.MachineTabs
import fr.qwartz.mika.ui.servers.rememberCopy
import fr.qwartz.mika.ui.servers.rememberServersSettings
import fr.qwartz.mika.ui.shell.LocalShell
import fr.qwartz.mika.ui.shell.MIcon

/*
 * La sorte « Clé SSH » au coffre (ADR 0332 ; la maquette validée `ecrans/serveurs-ailleurs.js`) : la clé publique en
 * entier et son empreinte, chacune avec Copier ; la clé privée scellée — ni Révéler ni Copier, personne ne la voit ; sa
 * phrase de passe ; les machines qui s'en servent (lues de Paramètres › Serveurs, `ssh_keys[].used_by`), qui s'ouvrent.
 */

/** Les rangées d'une clé SSH dans la fiche d'une entrée, à la place de sa valeur et de ses sites. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun SshKeyRows(x: VaultEntry) {
    val shell = LocalShell.current
    val copy = rememberCopy()
    val ssh = x.ssh
    val pubLabel = stringResource(R.string.vault_ssh_public)
    val fpLabel = stringResource(R.string.vault_ssh_fingerprint)
    val copiedPub = stringResource(R.string.sv_public_key_copied)
    val copiedFp = stringResource(R.string.sv_fingerprint_copied)
    if (ssh != null && ssh.publicKey.isNotBlank()) {
        ValueRow(pubLabel, actions = {
            IconButton(onClick = { copy(ssh.publicKey.trim(), copiedPub) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.sv_copy_public_key)) }
        }) {
            Text(ServersWords.clean(ssh.publicKey.trim()), fontFamily = FontFamily.Monospace, fontSize = 12.sp)
        }
        SetDivider()
    }
    if (ssh != null && ssh.fingerprint.isNotBlank()) {
        ValueRow(fpLabel, actions = {
            IconButton(onClick = { copy(ssh.fingerprint, copiedFp) }) { MIcon(R.drawable.ic_m_copy, stringResource(R.string.sv_copy_fingerprint)) }
        }) {
            Text(ServersWords.clean(ssh.fingerprint), fontFamily = FontFamily.Monospace, fontSize = 13.sp)
            val type = ServersWords.sshTypeWords(ssh.type.ifBlank { ssh.publicKey.trim().substringBefore(' ') })
            if (type.isNotEmpty()) Text(type, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        SetDivider()
    }
    ValueRow(stringResource(R.string.vault_ssh_private)) {
        Row(verticalAlignment = Alignment.Top) {
            MIcon(R.drawable.ic_m_lock, null, size = 14.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
            Spacer(Modifier.width(6.dp))
            Text(stringResource(R.string.vault_ssh_sealed), style = MaterialTheme.typography.bodyMedium)
        }
    }
    SetDivider()
    ValueRow(stringResource(R.string.vault_ssh_passphrase)) {
        Text(
            stringResource(if (ssh?.hasPassphrase == true) R.string.vault_ssh_passphrase_yes else R.string.vault_ssh_passphrase_no),
            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
    if (x.login.isNotBlank()) {
        SetDivider()
        ValueRow(stringResource(R.string.vault_ssh_account)) { Text(ServersWords.clean(x.login), fontFamily = FontFamily.Monospace) }
    }
    // les machines qui s'en servent : seulement de tes clés (Paramètres › Serveurs ne liste que les tiennes)
    if (x.mine) {
        val settings = rememberServersSettings(shell.graph).settings.valueOrNull
        val uses = settings?.sshKeys?.firstOrNull { it.entry == x.id }?.usedBy
        if (settings != null) {
            SetDivider()
            ValueRow(stringResource(R.string.vault_ssh_machines)) {
                if (uses.isNullOrEmpty()) {
                    Text(stringResource(R.string.vault_ssh_machines_none), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        for (u in uses) {
                            AssistChip(
                                onClick = { shell.navigate(Route.ServerMachine(u.machine.id, MachineTabs.ACCESS)) },
                                label = { Text(ServersWords.clean(u.machine.name) + " · " + ServersWords.clean(u.account.user)) },
                                leadingIcon = { MIcon(R.drawable.ic_m_server, null, size = 16.dp) },
                            )
                        }
                    }
                }
            }
        }
    }
}

/** Sous le bandeau de la catégorie « Serveurs » : une clé ne se tape pas, elle se génère ou s'importe. */
@Composable
internal fun ServersCategoryKeys(secure: Boolean?, onGenerate: () -> Unit, onImport: () -> Unit) {
    Column(Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilledTonalButton(onClick = onGenerate) {
                MIcon(R.drawable.ic_m_key, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_key_generate))
            }
            TextButton(onClick = onImport, enabled = secure != false) {
                MIcon(R.drawable.ic_m_upload, null, size = 18.dp)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.sv_set_import))
            }
        }
        Text(stringResource(R.string.vault_servers_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
    }
}

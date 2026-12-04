package fr.qwartz.mika.ui.servers

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import fr.qwartz.mika.R
import fr.qwartz.mika.data.approvals.ApprovalView
import fr.qwartz.mika.data.moi.servers.BASTION_RUN
import fr.qwartz.mika.data.moi.servers.BASTION_SENSITIVE
import fr.qwartz.mika.data.moi.servers.ServersWords
import fr.qwartz.mika.data.net.ApprovalDecision
import fr.qwartz.mika.data.net.MikaProtocol
import fr.qwartz.mika.ui.shell.MIcon
import fr.qwartz.mika.ui.theme.mika
import fr.qwartz.mika.ui.theme.states

/**
 * La carte d'une demande du bastion dans le chat (`bastion.run`, `bastion.sensitive` ; ADR 0333, la maquette validée
 * `ecrans/serveurs-ailleurs.js`) : ce qu'elle voudrait lancer et où, tel que le serveur l'écrit, la commande en code ;
 * Refuser · Accorder 30 min (seulement si la trame le propose, `choices`, et jamais pour une commande sensible) ·
 * Accorder, le geste principal dessous comme le Coffre. Une commande sensible n'a que Refuser et Accorder, et le dit
 * d'une ligne ambre. « Tout accepter » ne la décide jamais (`ChatTray.oneByOne`) ; la même carte est dans le terminal.
 */
@Composable
fun BastionApprovalCard(card: ApprovalView, onDecide: (ApprovalView, ApprovalDecision) -> Unit) {
    val pink = mika
    val scheme = MaterialTheme.colorScheme
    val sensitive = card.capability == BASTION_SENSITIVE
    val thirty = card.capability == BASTION_RUN && MikaProtocol.DECISION_TRENTE in card.choices
    var open by rememberSaveable(card.id) { mutableStateOf(false) }
    // la première ligne dit où et sous quel compte ; le reste est ce qui partirait, tel quel
    val (head, body) = ServersWords.accordParts(card.text)
    Surface(shape = RoundedCornerShape(16.dp), color = pink.soft, border = BorderStroke(1.dp, if (sensitive) states.warn else pink.line), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                MIcon(if (sensitive) R.drawable.ic_m_alert else R.drawable.ic_m_terminal, null, size = 20.dp, tint = if (sensitive) states.warn else pink.accent)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(ServersWords.clean(card.title), style = MaterialTheme.typography.titleSmall, modifier = Modifier.semantics { heading() })
                    val meta = listOfNotNull(head.takeIf { it.isNotEmpty() }, card.expiry).joinToString(" · ")
                    if (meta.isNotEmpty()) Text(meta, style = MaterialTheme.typography.labelSmall, color = if (card.expired) scheme.error else scheme.onSurfaceVariant)
                }
            }
            if (body.isNotEmpty()) CodeBlock(body, maxLines = 12)
            if (sensitive) {
                Row(verticalAlignment = Alignment.Top) {
                    MIcon(R.drawable.ic_m_shield, null, size = 14.dp, tint = states.warn, modifier = Modifier.padding(top = 2.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_chat_sensitive), style = MaterialTheme.typography.bodySmall)
                }
            }
            Row(Modifier.clickable { open = !open }.padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                MIcon(if (open) R.drawable.ic_m_chev_down else R.drawable.ic_m_chev_right, null, size = 14.dp, tint = pink.accent)
                Spacer(Modifier.width(4.dp))
                Text(stringResource(R.string.sv_chat_how), style = MaterialTheme.typography.labelMedium, color = pink.accent)
            }
            if (open) {
                Text(
                    stringResource(if (sensitive) R.string.sv_chat_help_sensitive else if (thirty) R.string.sv_chat_help_thirty else R.string.sv_chat_help) +
                        " " + stringResource(R.string.sv_chat_buttons_only),
                    style = MaterialTheme.typography.bodySmall, color = scheme.onSurfaceVariant,
                )
            }
            card.blocked?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = scheme.error) }
            card.hint?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
            if (sensitive) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { onDecide(card, ApprovalDecision.REFUSE) }, enabled = card.canRefuse) { Text(stringResource(R.string.sv_refuse)) }
                    Spacer(Modifier.width(6.dp))
                    Button(onClick = { onDecide(card, ApprovalDecision.ACCEPT) }, enabled = card.canAccept) {
                        MIcon(R.drawable.ic_m_check, null, size = 16.dp)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.sv_accord_accept))
                    }
                }
            } else {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { onDecide(card, ApprovalDecision.REFUSE) }, enabled = card.canRefuse) { Text(stringResource(R.string.sv_refuse)) }
                    if (thirty) {
                        Spacer(Modifier.width(6.dp))
                        OutlinedButton(onClick = { onDecide(card, ApprovalDecision.TRENTE) }, enabled = card.canAccept) {
                            MIcon(R.drawable.ic_m_clock, null, size = 16.dp)
                            Spacer(Modifier.width(6.dp))
                            Text(stringResource(R.string.sv_accord_thirty))
                        }
                    }
                }
                Button(onClick = { onDecide(card, ApprovalDecision.ACCEPT) }, enabled = card.canAccept, modifier = Modifier.fillMaxWidth()) {
                    MIcon(R.drawable.ic_m_check, null, size = 16.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.sv_accord_accept))
                }
            }
        }
    }
}

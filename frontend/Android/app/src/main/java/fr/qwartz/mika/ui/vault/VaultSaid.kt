package fr.qwartz.mika.ui.vault

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.vault.VaultTransport
import fr.qwartz.mika.ui.shell.said

/**
 * Ce qu'un geste du Coffre dit, en toast (le modèle le dit, l'écran le met en mots de `strings_coffre.xml`) : un mot du
 * serveur, une valeur révélée ou copiée et quand elle s'efface, l'empreinte qu'il faut, un serveur en `http` hors de la
 * maison.
 */
sealed interface VaultSaid {
    data class Text(val text: String) : VaultSaid
    data class Revealed(val seconds: Int) : VaultSaid
    data class Copied(val seconds: Int) : VaultSaid
    data class CodeCopied(val seconds: Int) : VaultSaid
    data class LoginCopied(val seconds: Int) : VaultSaid
    /** Ni empreinte ni code sur ce téléphone : rien ne s'ouvre ici. */
    data object NoLock : VaultSaid
    data class UnlockFailed(val message: String) : VaultSaid
    /** En `http` hors de la maison : aucune valeur ne s'ouvre, ne se change ni ne s'importe ici (l'app le sait, ou le
     *  serveur l'a refusé : 403 `insecure_transport`). */
    data object Insecure : VaultSaid

    companion object {
        fun of(e: MoiError): VaultSaid = if (VaultTransport.refusedBy(e)) Insecure else Text(e.said)
    }
}

/** Les mots d'un [VaultSaid]. */
internal fun Context.words(s: VaultSaid): String = when (s) {
    is VaultSaid.Text -> s.text
    is VaultSaid.Revealed -> getString(R.string.vault_revealed, s.seconds)
    is VaultSaid.Copied -> getString(R.string.vault_copied, s.seconds)
    is VaultSaid.CodeCopied -> getString(R.string.vault_code_copied, s.seconds)
    is VaultSaid.LoginCopied -> getString(R.string.vault_login_copied, s.seconds)
    VaultSaid.NoLock -> getString(R.string.vault_no_lock)
    is VaultSaid.UnlockFailed -> s.message.ifBlank { getString(R.string.vault_unlock_failed) }
    VaultSaid.Insecure -> getString(R.string.vault_insecure)
}

@Composable
internal fun rememberVaultWords(): (VaultSaid) -> String {
    val context = LocalContext.current
    return remember(context) { { s: VaultSaid -> context.words(s) } }
}

/** Le titre et la ligne de l'invite du système, selon ce qu'on ouvre. */
internal data class UnlockAsk(val title: String, val subtitle: String)

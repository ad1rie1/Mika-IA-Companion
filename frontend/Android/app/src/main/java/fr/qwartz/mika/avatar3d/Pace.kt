package fr.qwartz.mika.avatar3d

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.PowerManager
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat

/**
 * Combien de fois par seconde Mika se redessine. C'est ce que coûte le chat ouvert : chaque image refait son corps, ses
 * cheveux, le rendu, puis la composition de l'écran. Elle n'a toutes ses images que quand elle bouge pour de bon ; le
 * reste du temps elle respire, et ses mouvements eux-mêmes sont enregistrés à 30 images par seconde.
 */
internal object Pace {
    /** Un geste, une parole, une caresse. */
    const val FULL = 60

    /** Elle attend, elle regarde, elle respire. */
    const val CALM = 30

    /** Elle dort, on ne la voit qu'à peine, ou la batterie s'épuise. */
    const val SLOW = 15

    /**
     * [lively] : elle bouge pour de bon ([AvatarController.lively]) ; [dimmed] : sa fenêtre est rangée contre le bord ;
     * [saving] : l'économiseur de batterie d'Android est actif.
     */
    fun fps(lively: Boolean, asleep: Boolean, dimmed: Boolean, saving: Boolean): Int = when {
        dimmed -> SLOW
        saving -> if (lively) CALM else SLOW
        lively -> FULL
        asleep -> SLOW
        else -> CALM
    }

    /**
     * L'attente avant de redemander l'écran (ms) : de quoi tomber sur le battement voulu, sans être réveillé par ceux
     * d'avant. Un peu court exprès : le battement se demande quelques millisecondes à l'avance.
     */
    fun waitMs(fps: Int): Long = (1_000L / fps - 7).coerceAtLeast(0)
}

/** L'économiseur de batterie d'Android est-il actif ? Suivi tant que l'écran est là. */
@Composable
internal fun rememberPowerSaving(): Boolean {
    val context = LocalContext.current.applicationContext
    val power = remember(context) { context.getSystemService(PowerManager::class.java) }
    var saving by remember { mutableStateOf(power?.isPowerSaveMode == true) }
    DisposableEffect(context) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                saving = power?.isPowerSaveMode == true
            }
        }
        val filter = IntentFilter(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED)
        ContextCompat.registerReceiver(context, receiver, filter, ContextCompat.RECEIVER_NOT_EXPORTED)
        saving = power?.isPowerSaveMode == true
        onDispose { context.unregisterReceiver(receiver) }
    }
    return saving
}

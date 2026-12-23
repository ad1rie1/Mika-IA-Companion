package fr.qwartz.mika.car

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.os.IBinder
import androidx.car.app.model.CarColor
import androidx.car.app.notification.CarAppExtender
import androidx.car.app.notification.CarPendingIntent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.PendingIntentCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import fr.qwartz.mika.MainActivity
import fr.qwartz.mika.R
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.Language
import fr.qwartz.mika.core.either
import fr.qwartz.mika.graph
import fr.qwartz.mika.data.guide.GuideState
import fr.qwartz.mika.data.guide.Trouble
import fr.qwartz.mika.data.guide.signs
import fr.qwartz.mika.service.MessageNotifier
import fr.qwartz.mika.service.NotificationChannels
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.takeWhile
import kotlinx.coroutines.launch

/**
 * Le guidage quand sa carte n'est pas à l'écran (ADR 0383) : un service au premier plan garde la position (Android la
 * retire à une app cachée), et sa notification dit la prochaine manœuvre — dans la voiture, elle se montre par-dessus la
 * musique quand on s'en approche. Il ne vit que le temps d'un guidage. Refusé par Android, on guide sans lui, tant que
 * la carte reste à l'écran.
 */
class GuideService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var shown: Turn? = null

    override fun attachBaseContext(newBase: Context) = super.attachBaseContext(Language.wrap(newBase))

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val now = graph.guide.state.value
        if (intent?.action == ACTION_STOP) graph.guide.stop()
        if (!enter(turn(now as? GuideState.Guiding))) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (shown == null) scope.launch {
            graph.guide.state.takeWhile { it is GuideState.Guiding }.collect { show(turn(it as GuideState.Guiding)) }
            stopSelf() // arrêté, arrivé, ou la voiture débranchée
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private fun enter(turn: Turn): Boolean = try {
        ServiceCompat.startForeground(this, NotificationChannels.ID_GUIDE, build(turn, alert = false), ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        true
    } catch (e: IllegalStateException) {
        graph.logger.w(TAG, "guidage sans service au premier plan", e)
        false
    } catch (e: SecurityException) {
        graph.logger.w(TAG, "guidage sans service au premier plan", e)
        false
    }

    /** Ce que la notification dit : elle ne se refait que si cela change. */
    private data class Turn(val icon: Int, val title: String, val text: String, val near: Boolean, val at: Int)

    private fun turn(s: GuideState.Guiding?): Turn {
        val p = s?.progress
        val next = p?.next?.let(s.route.maneuvers::getOrNull)
        val to = s?.destination?.name.orEmpty()
        val at = p?.let { CarWords.clock(graph.clock.wallMs() + (it.leftS * 1000).toLong()) }
        val left = if (at == null) "" else either("Arrivée $at", "Arrival $at")
        val foot = listOf(to, left).filter { it.isNotBlank() }.joinToString(" · ")
        if (s == null || next == null || s.trouble != null) {
            val title = when (s?.trouble) {
                Trouble.NO_NETWORK -> either("Pas de réseau", "No network")
                Trouble.BUSY -> either("Mika ne répond pas", "Mika isn't answering")
                Trouble.NO_ROUTE -> either("Pas de trajet d'ici", "No route from here")
                Trouble.RECALCULATING -> either("Nouveau trajet…", "Rerouting…")
                null -> either("Mika te guide", "Mika is guiding you")
            }
            return Turn(R.drawable.ic_v_tout_droit, title, foot, near = false, at = -1)
        }
        val (n, unit) = CarWords.distance(p.nextM)
        val far = if (unit == CarWords.CarUnit.M) "${n.toInt()} m" else String.format(Language.locale, if (unit == CarWords.CarUnit.KM_TENTH) "%.1f km" else "%.0f km", n)
        val where = next.step.signs().toList().filter { it.isNotBlank() }.joinToString(" · ").ifBlank { next.step.text.trimEnd('.') }
        return Turn(CarManeuver.of(next.step).icon, "$far · $where", foot, near = p.nextM < NEAR_M, at = p.next)
    }

    private fun show(turn: Turn) {
        val was = shown
        if (turn == was) return
        shown = turn
        // une seule alerte par manœuvre, en s'en approchant
        val alert = turn.near && (was == null || !was.near || was.at != turn.at)
        MessageNotifier.show(this, NotificationChannels.ID_GUIDE, build(turn, alert))
    }

    private fun build(turn: Turn, alert: Boolean): Notification {
        val open = PendingIntentCompat.getActivity(
            this, REQ_OPEN,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT, false,
        )
        val stop = PendingIntentCompat.getService(
            this, REQ_STOP, Intent(this, GuideService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_UPDATE_CURRENT, false,
        )
        val car = CarAppExtender.Builder()
            .setContentTitle(turn.title)
            .setContentText(turn.text)
            .setSmallIcon(turn.icon)
            .setColor(CarColor.createCustom(SIGN, SIGN))
            .setContentIntent(CarPendingIntent.getCarApp(this, REQ_CAR, Intent(Intent.ACTION_VIEW).setComponent(ComponentName(this, MikaCarService::class.java)), 0))
            .setImportance(if (turn.near) NotificationManagerCompat.IMPORTANCE_HIGH else NotificationManagerCompat.IMPORTANCE_LOW)
        CarKit.drawn(this, turn.icon, Color.WHITE)?.let(car::setLargeIcon)
        return NotificationCompat.Builder(this, NotificationChannels.GUIDE)
            .setSmallIcon(turn.icon)
            .setContentTitle(turn.title)
            .setContentText(turn.text)
            .setOngoing(true)
            .setOnlyAlertOnce(!alert)
            .setShowWhen(false)
            .setCategory(NotificationCompat.CATEGORY_NAVIGATION)
            .setContentIntent(open)
            .addAction(R.drawable.ic_m_x, either("Arrêter", "Stop"), stop)
            .extend(car.build())
            .build()
    }

    companion object {
        private const val TAG = "GuideService"
        private const val ACTION_STOP = "fr.qwartz.mika.guide.STOP"
        private const val NEAR_M = 400.0
        private const val SIGN = 0xFF372FB8.toInt()
        private const val REQ_OPEN = 7301
        private const val REQ_STOP = 7302
        private const val REQ_CAR = 7303

        internal fun start(graph: AppGraph) {
            if (!graph.driveLocation.permitted) return // Android n'admet ce service qu'à qui lit la position
            val context = graph.context
            try {
                ContextCompat.startForegroundService(context, Intent(context, GuideService::class.java))
            } catch (e: IllegalStateException) {
                graph.logger.w(TAG, "guidage sans service au premier plan", e) // refusé depuis l'arrière-plan (Android 12+)
            }
        }
    }
}

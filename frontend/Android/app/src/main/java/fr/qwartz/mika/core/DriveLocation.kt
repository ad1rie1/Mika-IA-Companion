package fr.qwartz.mika.core

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.core.location.LocationListenerCompat
import androidx.core.location.LocationManagerCompat
import androidx.core.location.LocationRequestCompat
import fr.qwartz.mika.data.guide.DriveFix
import fr.qwartz.mika.data.moi.carte.LatLon
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.shareIn
import kotlinx.coroutines.flow.update

/**
 * La position en conduisant (ADR 0383) : une mesure par seconde, au GPS, tant que quelqu'un l'écoute — la carte à l'écran
 * de la voiture, ou le guidage. Elle ne sert qu'à cela, sur ce téléphone : « Lui dire où je suis » a la sienne
 * ([LocationMonitor], ADR 0119), et n'en apprend rien.
 */
class DriveLocation(context: Context, scope: CoroutineScope, private val logger: Logger = Logger.NONE) {
    private val context = context.applicationContext
    private val manager: LocationManager? = this.context.getSystemService(LocationManager::class.java)
    private val asked = MutableStateFlow(0)

    /** Les mesures, partagées ; la dernière d'abord. Sans l'autorisation précise : rien, jusqu'à [permissionChanged]. */
    @OptIn(ExperimentalCoroutinesApi::class)
    val fixes: SharedFlow<DriveFix> = asked.flatMapLatest { locations() }
        .shareIn(scope, SharingStarted.WhileSubscribed(stopTimeoutMillis = 3_000, replayExpirationMillis = 0), replay = 1)

    val permitted: Boolean
        get() = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED

    fun permissionChanged() = asked.update { it + 1 }

    private fun locations(): Flow<DriveFix> = callbackFlow {
        val lm = manager
        val provider = lm?.let(::provider)
        if (lm != null && provider != null && permitted) {
            val listener = LocationListenerCompat { trySend(it.fix()) }
            try {
                lm.getLastKnownLocation(provider)?.takeIf { ageMs(it) < LAST_KNOWN_MS }?.let { trySend(it.fix()) }
                LocationManagerCompat.requestLocationUpdates(lm, provider, REQUEST, ContextCompat.getMainExecutor(context), listener)
            } catch (e: SecurityException) {
                logger.w(TAG, "position refusée", e) // retirée entre la vérification et la demande
            } catch (e: IllegalArgumentException) {
                logger.w(TAG, "fournisseur $provider indisponible", e)
            }
            awaitClose {
                try {
                    LocationManagerCompat.removeUpdates(lm, listener)
                } catch (_: SecurityException) {
                    // retirée entre-temps : plus rien n'arrive de toute façon
                }
            }
        } else {
            awaitClose()
        }
    }

    private fun provider(lm: LocationManager): String? = when {
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && lm.hasProvider(LocationManager.FUSED_PROVIDER) -> LocationManager.FUSED_PROVIDER
        LocationManager.GPS_PROVIDER in lm.allProviders -> LocationManager.GPS_PROVIDER
        else -> null
    }

    private fun ageMs(l: Location): Long = android.os.SystemClock.elapsedRealtime() - l.elapsedRealtimeNanos / 1_000_000

    private fun Location.fix() = DriveFix(
        at = LatLon(latitude, longitude),
        accuracyM = if (hasAccuracy()) accuracy.toDouble() else UNKNOWN_ACCURACY_M,
        speedMps = if (hasSpeed()) speed.toDouble() else null,
        bearing = if (hasBearing()) bearing.toDouble() else null,
        elapsedMs = elapsedRealtimeNanos / 1_000_000,
    )

    private companion object {
        const val TAG = "DriveLocation"
        const val EVERY_MS = 1_000L
        const val LAST_KNOWN_MS = 2 * 60_000L
        const val UNKNOWN_ACCURACY_M = 50.0
        val REQUEST: LocationRequestCompat = LocationRequestCompat.Builder(EVERY_MS)
            .setQuality(LocationRequestCompat.QUALITY_HIGH_ACCURACY)
            .setMinUpdateIntervalMillis(EVERY_MS / 2)
            .setMinUpdateDistanceMeters(0f)
            .build()
    }
}

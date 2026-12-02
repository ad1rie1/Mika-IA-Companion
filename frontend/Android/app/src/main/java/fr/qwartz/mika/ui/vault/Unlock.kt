package fr.qwartz.mika.ui.vault

import android.app.KeyguardManager
import android.content.Context
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume

/**
 * Révéler et copier demandent l'empreinte ou le code du téléphone (ADR 0329, la décision de l'utilisateur) : chaque
 * ouverture d'une valeur — la valeur, les notes, un champ scellé, une ancienne version, le code 2FA, une carte du chat
 * —, avant le `POST` de l'API qui l'inscrit à l'historique. Pas de délai de grâce : chaque geste redemande.
 */
fun interface Unlock {
    suspend fun ask(title: String, subtitle: String): UnlockResult
}

/** Ce qu'a donné la demande : passé, annulé par la personne, pas de verrouillage d'écran, ou un refus en mots. */
sealed interface UnlockResult {
    data object Ok : UnlockResult
    data object Canceled : UnlockResult
    data object NoLock : UnlockResult
    data class Failed(val message: String) : UnlockResult
}

/**
 * L'invite du système (`android.hardware.biometrics.BiometricPrompt`, sans bibliothèque de plus) : l'empreinte ou le
 * visage, et le code, le schéma ou le mot de passe de l'appareil en repli. Un téléphone sans verrouillage d'écran n'a
 * rien à demander : [UnlockResult.NoLock], et l'écran ne révèle rien (pose un verrouillage, ou passe par le web).
 *
 * Android 11 et plus : `BIOMETRIC_WEAK | DEVICE_CREDENTIAL` ; Android 10 : `setDeviceCredentialAllowed(true)` (la seule
 * façon d'y offrir le code en repli).
 */
class DeviceUnlock(private val context: Context) : Unlock {
    override suspend fun ask(title: String, subtitle: String): UnlockResult {
        val keyguard = context.getSystemService(KeyguardManager::class.java)
        if (keyguard?.isDeviceSecure != true) return UnlockResult.NoLock
        return suspendCancellableCoroutine { cont ->
            val cancel = CancellationSignal()
            cont.invokeOnCancellation { cancel.cancel() }
            val builder = BiometricPrompt.Builder(context).setTitle(title).setSubtitle(subtitle)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                builder.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK or BiometricManager.Authenticators.DEVICE_CREDENTIAL)
            } else {
                @Suppress("DEPRECATION")
                builder.setDeviceCredentialAllowed(true)
            }
            val callback = object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    if (cont.isActive) cont.resume(UnlockResult.Ok)
                }

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                    if (!cont.isActive) return
                    cont.resume(
                        when (errorCode) {
                            BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED, BiometricPrompt.BIOMETRIC_ERROR_CANCELED -> UnlockResult.Canceled
                            BiometricPrompt.BIOMETRIC_ERROR_NO_DEVICE_CREDENTIAL -> UnlockResult.NoLock
                            else -> UnlockResult.Failed(errString.toString())
                        },
                    )
                }
                // un essai raté (un doigt mal posé) : l'invite reste ouverte, rien à faire ici
            }
            try {
                builder.build().authenticate(cancel, context.mainExecutor, callback)
            } catch (e: IllegalArgumentException) {
                if (cont.isActive) cont.resume(UnlockResult.Failed(e.message.orEmpty()))
            } catch (e: SecurityException) {
                if (cont.isActive) cont.resume(UnlockResult.Failed(e.message.orEmpty()))
            }
        }
    }
}

/** L'invite que les écrans du Coffre demandent : celle du système ; un test d'écran en pose une à lui. */
val LocalUnlock = staticCompositionLocalOf<Unlock?> { null }

/** L'invite de cet écran : celle que pose [LocalUnlock], sinon celle du système, sur l'activité qui le montre. */
@Composable
internal fun rememberUnlock(): Unlock {
    val given = LocalUnlock.current
    val context = LocalContext.current
    return given ?: remember(context) { DeviceUnlock(context.findActivity() ?: context) }
}

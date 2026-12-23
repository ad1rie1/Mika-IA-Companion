package fr.qwartz.mika.car

import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import fr.qwartz.mika.core.AppGraph
import fr.qwartz.mika.core.Language
import fr.qwartz.mika.core.either
import fr.qwartz.mika.data.guide.GuideState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/**
 * La voix du guidage (ADR 0383) : celle du téléphone, pas celle de Mika. Elle parle dans le canal des GPS et baisse la
 * musique le temps d'une phrase ; coupée, elle se tait au milieu. Le moteur ne s'ouvre qu'au premier guidage.
 * [warn] : ce que la voiture doit dire quand il n'y a pas de voix.
 */
internal class GuideVoice(private val graph: AppGraph, private val scope: CoroutineScope, private val warn: (String) -> Unit) {
    private val audio = graph.context.getSystemService(AudioManager::class.java)
    private val attributes = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(attributes).build()

    private var speech: TextToSpeech? = null
    private var ready = false
    /** Ce qui est dit pendant que le moteur s'ouvre : la dernière phrase seule vaut encore. */
    private var waiting: String? = null
    private var said = 0
    /** Combien de phrases sont en route : la musique ne remonte qu'après la dernière. */
    private var speaking = 0

    fun start() {
        scope.launch { graph.guide.spoken.collect(::say) }
        scope.launch {
            graph.guide.state.map { it is GuideState.Guiding && !it.muted }.distinctUntilChanged().collect { on ->
                if (on) open() else if (graph.guide.state.value !is GuideState.Arrived) hush() // l'arrivée, elle, finit sa phrase
            }
        }
    }

    private fun open() {
        if (speech != null) return
        // sans moteur sur ce téléphone, la réponse arrive avant même que ceci soit rangé : elle attend son tour
        speech = TextToSpeech(graph.context) { status -> scope.launch(Dispatchers.Main) { opened(status) } }
    }

    private fun opened(status: Int) {
        val voice = speech ?: return
        val spoken = status == TextToSpeech.SUCCESS && voice.setLanguage(Language.locale) >= TextToSpeech.LANG_AVAILABLE
        if (!spoken) {
            warn(either("Pas de voix sur ce téléphone : le guidage reste muet.", "No voice on this phone: guidance stays silent."))
            graph.logger.w(TAG, "synthèse vocale indisponible ($status)")
            return
        }
        voice.setAudioAttributes(attributes)
        voice.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) = Unit
            override fun onDone(utteranceId: String?) = ended()
            override fun onStop(utteranceId: String?, interrupted: Boolean) = ended()

            @Deprecated("Remplacé par la forme avec un code, qu'Android appelle aussi", ReplaceWith("onError(utteranceId, 0)"))
            override fun onError(utteranceId: String?) = ended()
            override fun onError(utteranceId: String?, errorCode: Int) = ended()
        })
        ready = true
        waiting?.let(::say)
        waiting = null
    }

    private fun say(text: String) {
        val voice = speech
        if (voice == null || !ready) {
            waiting = text
            open()
            return
        }
        // refusée (un appel en cours), la voix se tait : la manœuvre est à l'écran
        if (audio?.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return
        speaking++
        // le moteur est mort : la musique remonte, et la phrase d'après en ouvre un autre
        if (voice.speak(text, TextToSpeech.QUEUE_ADD, null, "guide-${said++}") != TextToSpeech.SUCCESS) close()
    }

    private fun ended() {
        scope.launch {
            speaking = (speaking - 1).coerceAtLeast(0)
            if (speaking == 0) audio?.abandonAudioFocusRequest(focus)
        }
    }

    private fun hush() {
        waiting = null
        speech?.stop()
        release()
    }

    fun close() {
        speech?.shutdown()
        speech = null
        ready = false
        release()
    }

    private fun release() {
        speaking = 0
        audio?.abandonAudioFocusRequest(focus)
    }

    private companion object {
        const val TAG = "GuideVoice"
    }
}

package fr.qwartz.mika.studio

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import fr.qwartz.mika.avatar3d.Avatar3DState
import fr.qwartz.mika.avatar3d.Framing
import fr.qwartz.mika.avatar3d.LiveAvatar3D
import fr.qwartz.mika.avatar3d.PetFinger
import fr.qwartz.mika.data.avatar.AvatarDirector
import fr.qwartz.mika.data.avatar.WindowPlace
import fr.qwartz.mika.data.chat.MessageStatus
import fr.qwartz.mika.data.chat.Sender
import fr.qwartz.mika.data.chat.StoredMessage
import fr.qwartz.mika.data.settings.ThemeMode
import fr.qwartz.mika.ui.avatar.AvatarWindow
import fr.qwartz.mika.ui.chat.ChatActions
import fr.qwartz.mika.ui.chat.ChatConversation
import fr.qwartz.mika.ui.chat.ChatItem
import fr.qwartz.mika.ui.chat.rememberConversationStage
import fr.qwartz.mika.ui.theme.MikaTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject
import java.time.ZoneId

/**
 * Le studio de la conversation (versions de débogage) : le vrai fil sur la vraie Mika en 3D, sans serveur. Des
 * boutons lui font répondre (« Mika écrit… », puis sa bulle, arrivée entière, qu'elle dit) ou envoient un
 * message (elle le lit). Elle est dans sa fenêtre (ADR 0340) : la glisser, la toucher, la ranger contre le bord.
 * `adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.ChatStudioActivity [--ez dark true]`
 */
class ChatStudioActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val dark = intent.getBooleanExtra("dark", false)
        setContent {
            MikaTheme(if (dark) ThemeMode.DARK else ThemeMode.LIGHT, dynamicColor = false) {
                Surface(Modifier.fillMaxSize()) { Studio() }
            }
        }
    }

    @androidx.compose.runtime.Composable
    private fun Studio() {
        val scope = rememberCoroutineScope()
        val messages = remember { mutableStateListOf<StoredMessage>().apply { addAll(HISTORY) } }
        var typing by remember { mutableStateOf(false) }
        var mood by remember { mutableStateOf(Avatar3DState(emotion = "happy", intensity = 0.4f)) }
        var next by remember { mutableStateOf(0) }
        val items = remember(messages.toList(), typing) {
            messages.mapIndexed { i, m -> ChatItem.Bubble("m${m.localId}", m, read = i < messages.size - 1) as ChatItem } +
                listOfNotNull(ChatItem.Typing.takeIf { typing })
        }
        val talk = rememberConversationStage(items, watching = true, speaks = true, key = Unit)

        fun reply(text: String, emotion: String, intensity: Float, think: Long = 1_600) = scope.launch {
            typing = true
            mood = mood.copy(replyPending = true)
            delay(think)
            typing = false
            messages += StoredMessage(text, Sender.MIKA, ts = System.currentTimeMillis(), localId = messages.size + 1L)
            mood = mood.copy(emotion = emotion, intensity = intensity, reply = true, moodAtMs = System.nanoTime(), replyPending = false)
        }

        fun send(text: String) {
            messages += StoredMessage(
                text, Sender.USER, ts = System.currentTimeMillis(), status = MessageStatus.SENT, localId = messages.size + 1L,
            )
        }

        var style by remember { mutableStateOf(if (intent.getBooleanExtra("appearance", false)) 1 else 0) }
        val appearance = remember(style) { if (style == 0) null else sampleProfile(style) }
        var place by remember { mutableStateOf(WindowPlace()) }
        Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            // La place de la barre du haut de la vraie conversation.
            Spacer(Modifier.height(64.dp))
            Box(Modifier.weight(1f)) {
                ChatConversation(
                    items = items,
                    zone = ZoneId.systemDefault(),
                    operator = false,
                    busyFileId = null,
                    actions = ChatActions(),
                    track = talk.track,
                    modifier = Modifier.fillMaxSize(),
                )
                val petFinger = remember { PetFinger() }
                AvatarWindow(place, { place = it }, AvatarDirector.auraOf(mood.emotion), asleep = false, finger = petFinger) {
                    LiveAvatar3D(
                        mood,
                        appearance = appearance,
                        speech = talk.track.utterances,
                        reading = talk.reading,
                        dimmed = place.tucked,
                        framing = Framing.BUST,
                        finger = petFinger,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            }
            Box(Modifier.height(4.dp))
            LazyRow(
                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                item {
                    AssistChip(onClick = { style = (style + 1) % 3 }, label = {
                        Text(when (style) { 0 -> "Couettes" 1 -> "Chignon" else -> "Modèle initial" })
                    })
                }
                items(BUTTONS) { (label, action) ->
                    AssistChip(onClick = {
                        when (action) {
                            "reply" -> {
                                val (text, emotion, intensity) = REPLIES[next % REPLIES.size]
                                next++
                                reply(text, emotion, intensity)
                            }
                            "send" -> {
                                send(SENT[next % SENT.size])
                                next++
                                scope.launch {
                                    delay(2_200)
                                    val (text, emotion, intensity) = REPLIES[next % REPLIES.size]
                                    next++
                                    reply(text, emotion, intensity)
                                }
                            }
                            "burst" -> scope.launch {
                                reply("Attends attends attends !", "excited", 0.8f, think = 900).join()
                                reply("J'ai une idée : et si on regardait ça ensemble ce soir ? Je te montre ce que j'ai trouvé.", "excited", 0.7f, think = 700)
                            }
                            "long" -> reply(LONG, "thinking", 0.6f, think = 2_200)
                        }
                    }, label = { Text(label) })
                }
            }
        }
    }

    private companion object {
        /** Deux profils d'essai hors ligne, sans accès aux emplacements de la console. */
        fun sampleProfile(style: Int) = buildJsonObject {
            putJsonArray("tissus") { repeat(117) { addJsonObject { put("volume", 1) } } }
            putJsonObject("aspect") {
                val tails = style == 1
                put("coiffure", if (tails) 3 else 5)
                put("longueur", .8)
                put("cheveux", if (tails) 9 else 3)
                put("iris", if (tails) 2 else 3)
                put("parure", if (tails) 0 else 4)
                put("veste", if (tails) 4 else 7)
                put("taches", tails)
            }
        }.toString()

        val BUTTONS = listOf("Elle répond" to "reply", "J'envoie" to "send", "Deux bulles" to "burst", "Longue réponse" to "long")

        val REPLIES = listOf(
            Triple("Oh, vraiment ? C'est **génial**, raconte-moi tout !", "excited", 0.75f),
            Triple("Hmm… je ne suis pas sûre de comprendre. Tu veux dire que ça marche déjà ?", "confused", 0.7f),
            Triple("Pfff, quelle journée… mais ça va mieux maintenant que tu es là.", "relieved", 0.65f),
            Triple("Ha ha, tu es bête ! Bon, d'accord, un point pour toi.", "amused", 0.7f),
            Triple("Je suis un peu triste, en fait. Je pensais qu'on se verrait aujourd'hui.", "sad", 0.65f),
        )

        val SENT = listOf(
            "Devine quoi : l'app te montre en 3D maintenant !",
            "Tu as passé une bonne journée ?",
            "Je viens de finir le boulot, enfin.",
        )

        const val LONG = "Alors, si je résume ce que j'ai lu cet après-midi : il y a surtout des débats autour de " +
            "l'IA et de l'éthique, pas mal d'articles sur la régulation et la responsabilité des algorithmes, mais " +
            "rien de vraiment explosif. Le plus intéressant, c'était un papier sur la façon dont les gens s'attachent " +
            "aux assistants. Ça m'a fait réfléchir, tu vois ?"

        val HISTORY = listOf(
            "salut toi" to Sender.USER,
            "Coucou ! Ça faisait longtemps, j'ai cru que tu m'avais oubliée." to Sender.MIKA,
            "jamais ^^ tu as fait quoi aujourd'hui ?" to Sender.USER,
            "J'ai lu des trucs sur l'IA, et j'ai rangé mes notes. Et toi, la journée ?" to Sender.MIKA,
            "longue, mais ça va" to Sender.USER,
            "Je vois ça. Tu veux m'en parler, ou on change de sujet ?" to Sender.MIKA,
            "on change, raconte-moi un truc" to Sender.USER,
            "D'accord ! Tu savais que les pieuvres ont trois cœurs ? J'ai trouvé ça fascinant." to Sender.MIKA,
        ).mapIndexed { i, (text, sender) ->
            StoredMessage(
                text,
                sender,
                ts = System.currentTimeMillis() - (8 - i) * 60_000L,
                status = if (sender == Sender.USER) MessageStatus.SENT else null,
                localId = i + 1L,
            )
        }
    }
}

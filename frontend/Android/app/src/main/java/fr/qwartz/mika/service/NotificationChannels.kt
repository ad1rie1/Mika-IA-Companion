package fr.qwartz.mika.service

import android.content.Context
import androidx.core.app.NotificationChannelCompat
import androidx.core.app.NotificationManagerCompat
import fr.qwartz.mika.R

/** Les canaux de l'app, créés au démarrage (recréer un canal existant ne change rien). */
object NotificationChannels {
    const val MESSAGES = "messages"
    const val CONNECTION = "connection"
    /** Les réponses que Mika propose pour WhatsApp ou Messages (ADR 0120) : c'est là que la personne autorise. */
    const val PHONE_DRAFTS = "phone_drafts"
    /**
     * L'Agenda (ADR 0309) : une invitation qui attend ta réponse, un ajout que Mika propose. Un seul canal (pas de
     * « Rappels » à part : son rappel d'un rendez-vous est un message d'elle, déjà notifié par [MESSAGES]).
     */
    const val AGENDA = "agenda"
    /** Le guidage dans la voiture (ADR 0383) : la prochaine manœuvre, le temps du trajet. */
    const val GUIDE = "guide"

    /** Les identifiants des notifications : une seule conversation, une seule notification de messages. */
    const val ID_CONNECTION = 1
    const val ID_MESSAGES = 2
    const val ID_GUIDE = 3

    fun create(context: Context) {
        val manager = NotificationManagerCompat.from(context)
        manager.createNotificationChannelsCompat(
            listOf(
                NotificationChannelCompat.Builder(MESSAGES, NotificationManagerCompat.IMPORTANCE_HIGH)
                    .setName(context.getString(R.string.channel_messages_name))
                    .setDescription(context.getString(R.string.channel_messages_desc))
                    .build(),
                // Haute : une proposition attend un geste, et elle expire (2 h).
                NotificationChannelCompat.Builder(PHONE_DRAFTS, NotificationManagerCompat.IMPORTANCE_HIGH)
                    .setName(context.getString(R.string.channel_phone_drafts_name))
                    .setDescription(context.getString(R.string.channel_phone_drafts_desc))
                    .build(),
                // Par défaut : une invitation, une proposition attendent ta décision, sans l'urgence d'un message.
                NotificationChannelCompat.Builder(AGENDA, NotificationManagerCompat.IMPORTANCE_DEFAULT)
                    .setName(context.getString(R.string.channel_agenda_name))
                    .setDescription(context.getString(R.string.channel_agenda_desc))
                    .build(),
                // Basse : sur le téléphone, elle se lit sans se faire entendre ; la voiture a sa propre importance.
                NotificationChannelCompat.Builder(GUIDE, NotificationManagerCompat.IMPORTANCE_LOW)
                    .setName(context.getString(R.string.channel_guide_name))
                    .setDescription(context.getString(R.string.channel_guide_desc))
                    .setShowBadge(false)
                    .build(),
                // Minimale : présente dans le volet, jamais dans la barre d'état ni sonore.
                NotificationChannelCompat.Builder(CONNECTION, NotificationManagerCompat.IMPORTANCE_MIN)
                    .setName(context.getString(R.string.channel_connection_name))
                    .setDescription(context.getString(R.string.channel_connection_desc))
                    .setShowBadge(false)
                    .build(),
            ),
        )
    }
}

package fr.qwartz.mika.ui.chat

import fr.qwartz.mika.data.chat.Sender
import fr.qwartz.mika.data.chat.StoredMessage
import fr.qwartz.mika.data.net.MessageNote
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

/**
 * Ses notes du coffre dans le fil (ADR 0329) : la ligne « Mika t'a passé … » juste avant sa réponse, la carte sous sa
 * dernière bulle ; une note sans référence (une carte échue) garde sa ligne mais n'a pas de carte. Rien d'autre qu'un
 * nom et une référence ne passe par le fil.
 */
class VaultChatItemsTest {
    private val zone = ZoneId.of("Europe/Paris")
    private val now = 1_790_600_000_000L

    @Test fun `la ligne avant sa réponse, la carte après ses bulles, une carte échue sans carte`() {
        val her = StoredMessage(
            "tiens\n\nil ne l'a pas dans ses partages",
            Sender.MIKA,
            now - 60_000,
            id = 12,
            notes = listOf(
                MessageNote("vault", "Wi-Fi maison", now - 60_000, "e4"),
                MessageNote("vault_code", "GitHub", now - 60_000, "e17"),
                MessageNote("vault", "Netflix", now - 60_000, ""),
            ),
        )
        val items = ChatItems.build(listOf(her), nowMs = now, zone = zone)
        val kinds = items.map { it::class.simpleName }
        val firstBubble = kinds.indexOf("Bubble")
        val lines = items.filterIsInstance<ChatItem.VaultLine>()
        val cards = items.filterIsInstance<ChatItem.VaultCard>()
        assertEquals(3, lines.size)
        assertTrue("les lignes avant sa réponse", items.indexOf(lines.last()) < firstBubble)
        assertEquals(listOf("e4", "e17"), cards.map { it.note.ref })
        val lastBubble = items.indexOfLast { it is ChatItem.Bubble }
        assertTrue("les cartes après sa dernière bulle", items.indexOf(cards.first()) > lastBubble)
        assertEquals((items[lastBubble] as ChatItem.Bubble).key, cards.first().after)
        assertEquals(items.size, items.map { it.key }.toSet().size)
    }
}

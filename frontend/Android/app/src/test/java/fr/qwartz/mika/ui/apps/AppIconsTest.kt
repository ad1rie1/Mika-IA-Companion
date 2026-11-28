package fr.qwartz.mika.ui.apps

import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.apps.KitSets
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.File

/**
 * Les icônes qu'une app peut nommer (ADR 0322) : les 135 du jeu fermé, chacune avec son vecteur, tiré du sprite de la
 * maquette (`tools/icones.py`) ; un nom inconnu n'en a pas (l'écran s'en passe).
 */
class AppIconsTest {
    @Test fun `chaque icône du jeu fermé a son vecteur, et rien d'autre`() {
        assertEquals(KitSets.ICONS, AppIcons.names)
        for (name in KitSets.ICONS) {
            val id = AppIcons.of(name)
            assertNotNull(name, id)
            val file = File("src/main/res/drawable/ic_m_${name.replace('-', '_')}.xml")
            assertNotNull("$name : ${file.path}", file.takeIf { it.exists() })
        }
        assertEquals(R.drawable.ic_m_cart, AppIcons.of("cart"))
        assertNull(AppIcons.of("hologram"))
    }

    @Test fun `le sprite de la maquette porte le jeu entier (la source des vecteurs)`() {
        val sprite = File("../maquette/index.html").readText()
        val symbols = Regex("""<symbol id="i-([a-z0-9-]+)"""").findAll(sprite).map { it.groupValues[1] }.toSet()
        assertEquals(emptySet<String>(), KitSets.ICONS - symbols)
    }
}

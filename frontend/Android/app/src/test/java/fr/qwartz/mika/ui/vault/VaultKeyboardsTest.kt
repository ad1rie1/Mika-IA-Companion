package fr.qwartz.mika.ui.vault

import androidx.compose.ui.text.input.KeyboardType
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Le clavier des champs scellés tapés en clair (ADR 0329) : le texte d'une note sécurisée et les notes d'une entrée se
 * tapent avec le clavier d'un mot de passe, sans correction — un clavier n'apprend pas ce qu'on tape dans un champ
 * `password`, alors qu'il garde les mots d'un texte ordinaire dans son dictionnaire. La règle, puis le formulaire qui la
 * prend pour ces deux champs (lu sans ses commentaires).
 */
class VaultKeyboardsTest {
    @Test fun `un champ scellé prend le clavier d'un mot de passe, sans correction`() {
        assertEquals(KeyboardType.Password, VaultKeyboards.SEALED.keyboardType)
        assertEquals(false, VaultKeyboards.SEALED.autoCorrectEnabled)
        assertEquals(VaultKeyboards.SEALED, VaultKeyboards.of(sealed = true))
        // un champ ordinaire garde le sien
        assertEquals(KeyboardType.Text, VaultKeyboards.of(sealed = false).keyboardType)
        assertEquals(KeyboardType.Uri, VaultKeyboards.of(sealed = false, keyboard = KeyboardType.Uri, correct = false).keyboardType)
    }

    @Test fun `le formulaire scelle le texte d'une note et les notes`() {
        val code = source("ui/vault/VaultFormScreen.kt").lines().filterNot { it.trimStart().startsWith("//") }.joinToString("\n")
        for (label in listOf("R.string.vault_note)", "R.string.vault_notes)")) {
            val at = code.indexOf(label)
            assertTrue("$label est dans le formulaire", at >= 0)
            val call = callAround(code, at)
            assertTrue("le champ $label est scellé : $call", call.startsWith("Field(") && Regex("""\bsealed\s*=\s*true\b""").containsMatchIn(call))
        }
    }

    /** L'appel `Field(…)` qui contient [at] : de son nom à sa parenthèse fermante. */
    private fun callAround(code: String, at: Int): String {
        val start = code.lastIndexOf("Field(", at)
        assertTrue(start >= 0)
        assertFalse("le champ du formulaire, pas un OutlinedTextField", start > 0 && code[start - 1].isLetterOrDigit())
        var depth = 0
        var i = start + "Field".length
        while (i < code.length) {
            when (code[i]) {
                '(' -> depth++
                ')' -> {
                    depth--
                    if (depth == 0) return code.substring(start, i + 1)
                }
            }
            i++
        }
        return code.substring(start)
    }

    private fun source(path: String): String {
        val root = listOf(File("src/main/java/fr/qwartz/mika"), File("app/src/main/java/fr/qwartz/mika")).firstOrNull { it.isDirectory }
            ?: error("Le code de l'app est introuvable depuis ${File(".").absolutePath}")
        return File(root, path).readText()
    }
}

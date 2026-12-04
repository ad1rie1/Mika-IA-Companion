package fr.qwartz.mika.data.moi.servers

/*
 * Ce que tape le terminal du téléphone, en octets pour le shell (une séquence xterm), pur. La barre de touches de la
 * maquette validée (`serveurs-terminal.js`, comme Termux) : Échap, Tab, Ctrl et Alt (qui restent appuyés pour la touche
 * suivante), ~, |, /, -, :, les flèches ; un appui long sur une flèche donne Début, Fin, Page préc. et Page suiv.
 */

/** Une touche spéciale, de la barre ou d'un clavier physique. */
enum class TermKey { ESC, TAB, ENTER, BACKSPACE, DELETE, UP, DOWN, LEFT, RIGHT, HOME, END, PAGE_UP, PAGE_DOWN, INSERT }

/** Ctrl et Alt, appuyés pour la touche suivante. */
data class TermMods(val ctrl: Boolean = false, val alt: Boolean = false) {
    val any: Boolean get() = ctrl || alt

    companion object {
        val NONE = TermMods()
    }
}

object TerminalKeys {
    private const val ESC = "\u001b"

    /** Une touche spéciale ; [appCursor] : le shell a demandé le mode « curseur d'application » (vim, less…). */
    fun key(k: TermKey, mods: TermMods = TermMods.NONE, appCursor: Boolean = false): String {
        val m = modifier(mods)
        val base = when (k) {
            TermKey.ESC -> ESC
            TermKey.TAB -> "\t"
            TermKey.ENTER -> "\r"
            TermKey.BACKSPACE -> "\u007f"
            TermKey.DELETE -> "$ESC[3~"
            TermKey.INSERT -> "$ESC[2~"
            TermKey.PAGE_UP -> if (m == 1) "$ESC[5~" else "$ESC[5;${m}~"
            TermKey.PAGE_DOWN -> if (m == 1) "$ESC[6~" else "$ESC[6;${m}~"
            TermKey.UP -> cursor('A', m, appCursor)
            TermKey.DOWN -> cursor('B', m, appCursor)
            TermKey.RIGHT -> cursor('C', m, appCursor)
            TermKey.LEFT -> cursor('D', m, appCursor)
            TermKey.HOME -> cursor('H', m, appCursor)
            TermKey.END -> cursor('F', m, appCursor)
        }
        // Alt sur une touche sans séquence propre : Échap devant (Alt + Tab, Alt + Entrée…)
        return if (mods.alt && k in PLAIN) ESC + base else base
    }

    private val PLAIN = setOf(TermKey.ESC, TermKey.TAB, TermKey.ENTER, TermKey.BACKSPACE)

    /** Le paramètre xterm des modificateurs : 1 sans, 3 Alt, 5 Ctrl, 7 les deux. */
    private fun modifier(mods: TermMods): Int = 1 + (if (mods.alt) 2 else 0) + (if (mods.ctrl) 4 else 0)

    private fun cursor(letter: Char, m: Int, appCursor: Boolean): String = when {
        m != 1 -> "$ESC[1;$m$letter"
        appCursor -> "${ESC}O$letter"
        else -> "$ESC[$letter"
    }

    /**
     * Du texte tapé : Entrée devient un retour chariot ; [mods] ne valent que pour son premier caractère — Ctrl en fait
     * un caractère de contrôle (Ctrl + C : 0x03), Alt le précède d'Échap.
     */
    fun text(s: String, mods: TermMods = TermMods.NONE): String {
        if (s.isEmpty()) return s
        val typed = s.replace("\r\n", "\r").replace('\n', '\r')
        if (!mods.any) return typed
        val first = typed.codePointAt(0)
        val rest = typed.substring(Character.charCount(first))
        val head = if (mods.ctrl) control(first) ?: String(Character.toChars(first)) else String(Character.toChars(first))
        return (if (mods.alt) ESC else "") + head + rest
    }

    /** Le caractère de contrôle de Ctrl + [c], comme xterm ; `null` : Ctrl n'y change rien. */
    fun control(c: Int): String? {
        val ch = when (c) {
            in 'a'.code..'z'.code -> c - 'a'.code + 1
            in 'A'.code..'Z'.code -> c - 'A'.code + 1
            ' '.code, '@'.code, '2'.code -> 0
            '['.code, '3'.code -> 27
            '\\'.code, '4'.code -> 28
            ']'.code, '5'.code -> 29
            '^'.code, '6'.code, '~'.code -> 30
            '_'.code, '7'.code, '-'.code -> 31
            '?'.code, '8'.code -> 127
            else -> return null
        }
        return ch.toChar().toString()
    }

    /** Ce que donne l'appui long sur une flèche : Page préc., Page suiv., Début, Fin. */
    fun long(k: TermKey): TermKey? = when (k) {
        TermKey.UP -> TermKey.PAGE_UP
        TermKey.DOWN -> TermKey.PAGE_DOWN
        TermKey.LEFT -> TermKey.HOME
        TermKey.RIGHT -> TermKey.END
        else -> null
    }
}

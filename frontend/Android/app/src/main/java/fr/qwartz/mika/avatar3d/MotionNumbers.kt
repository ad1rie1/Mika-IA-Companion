package fr.qwartz.mika.avatar3d

/**
 * Les images d'un mouvement (`"frames": [[…], […]]`), lues dans les octets du fichier. Elles en font 99 % : passées par un
 * arbre JSON, les 21 Mo des mouvements faisaient des millions d'objets, un demi-gigaoctet à ramasser pendant que le chat
 * s'ouvre. Le reste du fichier, court, est rendu tel quel dans [rest] (avec `"frames": []`).
 *
 * Un nombre lu ici est le même que par `String.toDouble().toFloat()`, au bit près : une mantisse et une puissance de dix
 * toutes deux exactes en double, sinon le chemin ordinaire.
 */
internal class MotionNumbers private constructor(
    /** Les nombres de toutes les images, bout à bout : [rows] images de [width] nombres. */
    val values: FloatArray,
    val rows: Int,
    val width: Int,
    val rest: String,
) {
    /**
     * Une place dans le fichier, qui avance d'une image ou d'un nombre à la fois. De petites fonctions, appelées souvent :
     * une seule grande boucle resterait interprétée dans une version de débogage, et y prendrait plusieurs secondes.
     */
    private class Cursor(private val b: ByteArray, var at: Int) {
        /** La prochaine chose qui n'est ni un blanc ni une virgule. */
        fun next(): Char {
            while (at < b.size && (b[at] <= SPACE || b[at] == COMMA)) at++
            require(at < b.size) { "des images sans fin" }
            return b[at].toInt().toChar()
        }

        /** Passe l'image ouverte ici ; rend combien de virgules elle a. */
        fun skipRow(): Int {
            var i = at + 1
            var commas = 0
            while (i < b.size && b[i] != CLOSE) {
                require(b[i] != OPEN) { "une image dans une image" }
                if (b[i] == COMMA) commas++
                i++
            }
            at = i + 1
            return commas
        }

        fun row(out: FloatArray, from: Int, width: Int) {
            require(next() == '[') { "une image attendue" }
            at++
            for (k in 0 until width) out[from + k] = number()
            require(next() == ']') { "des images qui n'ont pas toutes la même taille" }
            at++
        }

        private fun number(): Float {
            next()
            val start = at
            val negative = b[start] == MINUS
            val first = if (negative) start + 1 else start
            var i = first
            var mantissa = 0L
            var digits = 0
            var scale = 0
            var point = false
            while (i < b.size) {
                val d = b[i] - ZERO
                if (d in 0..9) {
                    mantissa = mantissa * 10 + d
                    if (mantissa != 0L) digits++
                    if (point) scale++
                } else if (b[i] == POINT && !point) {
                    point = true
                } else {
                    break
                }
                i++
            }
            at = i
            if (ends(i) && i > first && digits <= 17 && mantissa <= EXACT && scale < POW10.size) {
                val v = mantissa.toDouble() / POW10[scale]
                return (if (negative) -v else v).toFloat()
            }
            // un exposant, trop de chiffres : la lecture ordinaire (qui refuse ce qui n'est pas un nombre)
            while (!ends(at)) at++
            return b.decodeToString(start, at).toDouble().toFloat()
        }

        private fun ends(i: Int) = i >= b.size || b[i] == COMMA || b[i] == CLOSE || b[i] <= SPACE
    }

    companion object {
        private val KEY = "\"frames\"".encodeToByteArray()
        private const val SPACE = ' '.code.toByte()
        private const val COMMA = ','.code.toByte()
        private const val OPEN = '['.code.toByte()
        private const val CLOSE = ']'.code.toByte()
        private const val MINUS = '-'.code.toByte()
        private const val POINT = '.'.code.toByte()
        private const val ZERO = '0'.code.toByte()

        /** Au-delà, un entier n'est plus exact en double. */
        private const val EXACT = 1L shl 53

        /** Les puissances de dix exactes en double. */
        private val POW10 = DoubleArray(23).also { p ->
            p[0] = 1.0
            for (i in 1 until p.size) p[i] = p[i - 1] * 10.0
        }

        fun read(json: ByteArray): MotionNumbers {
            val open = framesStart(json)
            // Compter d'abord : le tableau a sa taille du premier coup, sans se recopier en grandissant.
            val cursor = Cursor(json, open + 1)
            var rows = 0
            var width = 0
            while (cursor.next() != ']') {
                val commas = cursor.skipRow()
                if (rows++ == 0) width = commas + 1
            }
            val end = cursor.at
            val values = FloatArray(rows * width)
            cursor.at = open + 1
            for (r in 0 until rows) cursor.row(values, r * width, width)
            val rest = json.decodeToString(0, open) + "[]" + json.decodeToString(end + 1, json.size)
            return MotionNumbers(values, rows, width, rest)
        }

        /** Le crochet qui ouvre les images. Entre guillemets et suivi de « : », `frames` ne peut être que la clé. */
        private fun framesStart(b: ByteArray): Int {
            for (i in 0..b.size - KEY.size) {
                if (b[i] != KEY[0] || !KEY.indices.all { b[i + it] == KEY[it] }) continue
                val colon = blanks(b, i + KEY.size)
                if (colon >= b.size || b[colon] != ':'.code.toByte()) continue
                val open = blanks(b, colon + 1)
                if (open < b.size && b[open] == OPEN) return open
            }
            throw IllegalArgumentException("un mouvement sans images")
        }

        private fun blanks(b: ByteArray, from: Int): Int {
            var i = from
            while (i < b.size && b[i] <= SPACE) i++
            return i
        }
    }
}

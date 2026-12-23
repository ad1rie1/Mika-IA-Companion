package fr.qwartz.mika.car

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.text.Spannable
import android.text.SpannableString
import androidx.annotation.DrawableRes
import androidx.car.app.CarContext
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarColor
import androidx.car.app.model.CarIcon
import androidx.car.app.model.ForegroundCarColorSpan
import androidx.car.app.model.Header
import androidx.car.app.model.ItemList
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.MessageTemplate
import androidx.car.app.model.OnClickListener
import androidx.car.app.model.Pane
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.ParkedOnlyOnClickListener
import androidx.car.app.model.Row
import androidx.car.app.model.SectionedItemList
import androidx.car.app.model.Template
import androidx.car.app.navigation.model.MapController
import androidx.car.app.navigation.model.MapWithContentTemplate
import androidx.core.content.ContextCompat
import androidx.core.graphics.createBitmap
import androidx.core.graphics.drawable.IconCompat
import fr.qwartz.mika.core.either

/** La pastille d'une ligne : un dessin, ou le numéro de son épingle sur la carte. [hers] : ce qui vient d'elle, en rose. */
internal data class Chip(val glyph: CarGlyph? = null, val number: Int = 0, val hers: Boolean = false)

/** Une ligne d'une liste, qu'on touche. */
internal class CarLine(val chip: Chip, val title: String, val text: List<Bit> = emptyList(), val onTap: () -> Unit)

/** Un bouton sous un volet ; [main] : celui qu'on veut le plus souvent, plein ; [parked] : à l'arrêt seulement. */
internal class CarButton(
    val label: String,
    val main: Boolean = false,
    val icon: CarGlyph? = null,
    val parked: Boolean = false,
    val onTap: () -> Unit,
)

/**
 * Les gabarits de la voiture (ADR 0383), montés d'une seule façon : l'hôte dessine les listes, les volets et les boutons ;
 * nous n'y mettons que des mots, des pastilles aux couleurs de Mika, et des gestes. Ses bornes sont les siennes (deux
 * lignes par ligne, quatre lignes et deux boutons par volet, quatre boutons par bande) : au-delà, il refuse l'écran.
 */
internal class CarKit(private val car: CarContext) {
    private val chips = HashMap<Pair<Chip, Boolean>, CarIcon>()

    // ── Des dessins ─────────────────────────────────────────────────────

    fun icon(@DrawableRes res: Int, tint: CarColor = CarColor.DEFAULT): CarIcon =
        CarIcon.Builder(IconCompat.createWithResource(car, res)).setTint(tint).build()

    /** Une pastille ronde, dessinée ici : l'hôte n'en a pas de ronde à numéro. Une par sorte et par thème. */
    private fun chip(chip: Chip): CarIcon = chips.getOrPut(chip to car.isDarkMode) {
        val dark = car.isDarkMode
        val bitmap = createBitmap(CHIP_PX, CHIP_PX)
        val canvas = Canvas(bitmap)
        val c = CHIP_PX / 2f
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        val accent = CarInk.of(dark).map.let { if (chip.hers) it.mika else it.accent }
        paint.color = if (chip.number > 0) accent else soft(chip.hers, dark)
        canvas.drawCircle(c, c, c - 1, paint)
        if (chip.number > 0) {
            paint.color = CarInk.of(dark).map.let { if (chip.hers) it.onMika else it.onAccent }
            paint.typeface = Typeface.DEFAULT_BOLD
            paint.textAlign = Paint.Align.CENTER
            paint.textSize = CHIP_PX * if (chip.number > 9) 0.4f else 0.46f
            canvas.drawText("${chip.number}", c, c - (paint.descent() + paint.ascent()) / 2, paint)
        } else {
            chip.glyph?.let { glyph -> draw(canvas, glyph, accent) }
        }
        CarIcon.Builder(IconCompat.createWithBitmap(bitmap)).build()
    }

    private fun draw(canvas: Canvas, glyph: CarGlyph, color: Int) {
        val drawable = ContextCompat.getDrawable(car, glyph.res)?.mutate() ?: return
        val pad = (CHIP_PX * 0.25f).toInt()
        drawable.setTint(color)
        drawable.setBounds(pad, pad, CHIP_PX - pad, CHIP_PX - pad)
        drawable.draw(canvas)
    }

    private fun soft(hers: Boolean, dark: Boolean): Int = when {
        hers -> if (dark) 0xFF45202F.toInt() else 0xFFFFE4EC.toInt()
        else -> if (dark) 0xFF2C2B34.toInt() else 0xFFECEBF6.toInt()
    }

    private fun toned(bits: List<Bit>): CharSequence {
        val text = SpannableString(bits.joinToString("") { it.text })
        var at = 0
        for (bit in bits) {
            val color = when (bit.tone) {
                CarTone.PLAIN -> null
                CarTone.OK -> CarColor.GREEN
                CarTone.NO -> CarColor.RED
                CarTone.HERS -> HERS
            }
            if (color != null) text.setSpan(ForegroundCarColorSpan.create(color), at, at + bit.text.length, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE)
            at += bit.text.length
        }
        return text
    }

    // ── Des listes, des volets ──────────────────────────────────────────

    private fun header(title: String, root: Boolean): Header =
        Header.Builder().setTitle(title).setStartHeaderAction(if (root) Action.APP_ICON else Action.BACK).build()

    private fun row(line: CarLine): Row = Row.Builder()
        .setTitle(line.title.ifBlank { "—" })
        .setImage(chip(line.chip), Row.IMAGE_TYPE_SMALL)
        .setBrowsable(true)
        .setOnClickListener { line.onTap() }
        .apply { if (line.text.any { it.text.isNotBlank() }) addText(toned(line.text)) }
        .build()

    private fun items(lines: List<CarLine>): ItemList = ItemList.Builder().apply { lines.forEach { addItem(row(it)) } }.build()

    /** Une liste ; [lines] `null` : elle se lit encore ; vide : [empty] dit pourquoi. */
    fun list(title: String, lines: List<CarLine>?, empty: String = "", root: Boolean = false): ListTemplate {
        val builder = ListTemplate.Builder().setHeader(header(title, root))
        if (lines == null) return builder.setLoading(true).build()
        return builder.setSingleList(if (lines.isEmpty()) ItemList.Builder().setNoItemsMessage(empty).build() else items(lines)).build()
    }

    /** Une liste en parties, chacune sous son titre ; une partie vide n'y est pas. */
    fun sections(title: String, parts: List<Pair<String, List<CarLine>>>?, empty: String): ListTemplate {
        val shown = parts?.filter { it.second.isNotEmpty() }
        if (shown.isNullOrEmpty()) return list(title, shown?.flatMap { it.second }, empty)
        if (shown.size == 1) return list(title, shown[0].second)
        val builder = ListTemplate.Builder().setHeader(header(title, root = false))
        for ((head, lines) in shown) builder.addSectionedList(SectionedItemList.create(items(lines), head.ifBlank { title }))
        return builder.build()
    }

    /** Un volet : ce qu'on sait d'une chose, et quoi en faire ; [facts] `null` : il se lit encore. */
    fun pane(title: String, facts: List<Pair<Chip, CarFact>>?, buttons: List<CarButton>, root: Boolean = false): PaneTemplate {
        val pane = Pane.Builder()
        if (facts == null) {
            pane.setLoading(true)
        } else {
            for ((chip, fact) in facts.take(PANE_ROWS)) {
                pane.addRow(
                    Row.Builder().setTitle(fact.title.ifBlank { "—" }).setImage(chip(chip), Row.IMAGE_TYPE_SMALL)
                        .apply { if (fact.text.text.isNotBlank()) addText(toned(listOf(fact.text))) }.build(),
                )
            }
            for (button in buttons) pane.addAction(action(button))
        }
        return PaneTemplate.Builder(pane.build()).setHeader(header(title, root)).build()
    }

    fun message(title: String, text: String, buttons: List<CarButton>, root: Boolean = false): MessageTemplate =
        MessageTemplate.Builder(text).setHeader(header(title, root)).apply { for (b in buttons) addAction(action(b)) }.build()

    private fun action(button: CarButton): Action = Action.Builder().setTitle(button.label)
        .apply {
            button.icon?.let { setIcon(icon(it.res)) }
            if (button.main) {
                setFlags(Action.FLAG_PRIMARY)
                setBackgroundColor(ACCENT)
            }
        }
        .setOnClickListener(if (button.parked) ParkedOnlyOnClickListener.create { button.onTap() } else OnClickListener { button.onTap() })
        .build()

    // ── Sur la carte ────────────────────────────────────────────────────

    /** Un bouton de bande : un dessin, et parfois un mot (l'hôte n'en admet qu'un par bande de liste). */
    fun button(glyph: CarGlyph, label: String = "", onTap: () -> Unit): Action = button(glyph.res, label, onTap)

    private fun button(@DrawableRes res: Int, label: String, onTap: () -> Unit): Action =
        Action.Builder().setIcon(icon(res)).apply { if (label.isNotEmpty()) setTitle(label) }.setOnClickListener { onTap() }.build()

    fun strip(vararg actions: Action): ActionStrip = ActionStrip.Builder().apply { actions.forEach(::addAction) }.build()

    /**
     * Les boutons de la carte : la déplacer (sans lui, l'hôte ne rend aucun geste), la retrouver — ou voir tout le
     * trajet —, et le zoom.
     */
    fun mapStrip(second: CarGlyph, onSecond: () -> Unit, onZoom: (Double) -> Unit): ActionStrip = strip(
        Action.Builder(Action.PAN).setIcon(icon(CarGlyph.PAN.res)).build(),
        button(second, onTap = onSecond),
        button(CarGlyph.PLUS) { onZoom(1.0) },
        button(CarGlyph.MINUS) { onZoom(-1.0) },
    )

    fun onMap(content: Template, map: ActionStrip, strip: ActionStrip?): Template = MapWithContentTemplate.Builder()
        .setContentTemplate(content)
        .setMapController(MapController.Builder().setMapActionStrip(map).build())
        .apply { if (strip != null) setActionStrip(strip) }
        .build()

    companion object {
        private const val CHIP_PX = 88
        const val PANE_ROWS = 4
        /** Ce que toute voiture tient d'une liste. */
        const val LIST_ROWS = 6
        /** L'indigo de Mika, et son rose, à la lumière du jour puis la nuit. */
        val ACCENT: CarColor = CarColor.createCustom(0xFF4F46E5.toInt(), 0xFF4F46E5.toInt())
        val HERS: CarColor = CarColor.createCustom(0xFFC8336A.toInt(), 0xFFFF8FB4.toInt())
        /** Le panneau des manœuvres. */
        val SIGN: CarColor = CarColor.createCustom(0xFF372FB8.toInt(), 0xFF372FB8.toInt())
        /** Ses flèches : l'hôte ne les blanchit pas de lui-même. */
        val ON_SIGN: CarColor = CarColor.createCustom(Color.WHITE, Color.WHITE)

        /** Un dessin en image, pour une notification. */
        fun drawn(context: Context, @DrawableRes res: Int, color: Int): Bitmap? {
            val drawable = ContextCompat.getDrawable(context, res)?.mutate() ?: return null
            drawable.setTint(color)
            return createBitmap(CHIP_PX, CHIP_PX).also { drawable.setBounds(0, 0, CHIP_PX, CHIP_PX); drawable.draw(Canvas(it)) }
        }

        val RETRY: String get() = either("Réessayer", "Try again")
    }
}

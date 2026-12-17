package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.core.DateNames
import fr.qwartz.mika.core.percent
import fr.qwartz.mika.data.moi.apps.Block
import fr.qwartz.mika.data.moi.apps.KitMeter
import fr.qwartz.mika.data.moi.apps.KitText
import fr.qwartz.mika.data.moi.apps.Series

/*
 * Les chiffres du kit (ADR 0322) : les courbes (line, area, bars, stack, donut, spark) dessinées sur un `Canvas`, les
 * avancées (bar, ring, steps), le calendrier d'un mois. Les bornes et les axes se calculent dans `KitText` (pur).
 */

/** Les teintes des séries qui n'en nomment pas : la première prend la couleur de l'app. */
private val SERIES = listOf("", "blue", "amber", "fuchsia", "teal", "slate")

private fun seriesColor(k: KitColors, s: Series, i: Int): Color =
    k.named(s.color) ?: SERIES[i % SERIES.size].let { k.named(it) ?: k.app }

/** La hauteur d'une courbe sur un téléphone. */
private fun plotHeight(h: String): Dp = when (h) {
    "sm" -> 140.dp
    "lg" -> 300.dp
    else -> 170.dp
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ChartBlock(b: Block.Chart) {
    val k = LocalKit.current.colors
    if (b.series.isEmpty()) return
    if (b.kind == "spark") {
        Spark(b.series.first().values, seriesColor(k, b.series.first(), 0), Modifier.fillMaxWidth().height(44.dp))
        return
    }
    val frame = if (LocalInCard.current) Modifier else Modifier.kitCard(k).padding(start = 12.dp, end = 12.dp, top = 12.dp, bottom = 10.dp)
    Column(Modifier.fillMaxWidth().then(frame), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        val legend = b.kind != "donut" && (b.series.size > 1 || b.legend)
        if (b.title.isNotEmpty() || legend) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (b.title.isNotEmpty()) KText(b.title, 13.5.sp, weight = FontWeight.SemiBold)
                if (legend) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        b.series.forEachIndexed { i, s ->
                            val c = seriesColor(k, s, i)
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                if (s.dash) {
                                    Canvas(Modifier.width(14.dp).height(2.dp)) {
                                        drawLine(c, Offset(0f, size.height / 2), Offset(size.width, size.height / 2), size.height, pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx())))
                                    }
                                } else {
                                    Box(Modifier.size(9.dp).clip(RoundedCornerShape(3.dp)).background(c))
                                }
                                KText(s.label, 12.sp, color = k.text2, maxLines = 1)
                            }
                        }
                    }
                }
            }
        }
        when (b.kind) {
            "donut" -> Donut(b)
            "bars", "stack" -> Bars(b)
            else -> Lines(b)
        }
    }
}

/** L'axe vertical : le haut, le milieu, le bas. */
@Composable
private fun YAxis(lo: Double, hi: Double, unit: String, h: Dp) {
    val k = LocalKit.current.colors
    Column(Modifier.height(h + 12.dp).padding(bottom = 0.dp), verticalArrangement = Arrangement.SpaceBetween, horizontalAlignment = Alignment.End) {
        for (v in listOf(hi, (hi + lo) / 2, lo)) KText(KitText.axis(v, unit), 11.sp, color = k.muted, maxLines = 1)
    }
}

@Composable
private fun Lines(b: Block.Chart) {
    val k = LocalKit.current.colors
    val h = plotHeight(b.height)
    val (lo, hi) = KitText.bounds(b.series.flatMap { it.values }, b.zero, b.y)
    val shown = KitText.xShown(b.x)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.padding(top = 0.dp)) { YAxis(lo, hi, b.unit, h) }
        Column(Modifier.weight(1f).padding(top = 6.dp)) {
            Canvas(Modifier.fillMaxWidth().height(h)) {
                val w = size.width
                val hh = size.height
                drawLine(k.line, Offset(0f, 0f), Offset(w, 0f), 1.dp.toPx())
                drawLine(k.line, Offset(0f, hh / 2), Offset(w, hh / 2), 1.dp.toPx())
                drawLine(k.lineStrong, Offset(0f, hh), Offset(w, hh), 1.dp.toPx())
                val span = if (hi == lo) 1.0 else hi - lo
                b.series.forEachIndexed { i, s ->
                    if (s.values.isEmpty()) return@forEachIndexed
                    val c = seriesColor(k, s, i)
                    val pts = s.values.mapIndexed { j, v ->
                        Offset(if (s.values.size < 2) w / 2 else j / (s.values.size - 1f) * w, ((1 - (v - lo) / span) * hh).toFloat())
                    }
                    val line = Path().apply { pts.forEachIndexed { j, p -> if (j == 0) moveTo(p.x, p.y) else lineTo(p.x, p.y) } }
                    if (b.kind == "area" && !s.dash) {
                        val area = Path().apply {
                            addPath(line)
                            lineTo(w, hh)
                            lineTo(0f, hh)
                            close()
                        }
                        drawPath(area, c.copy(alpha = 0.14f))
                    }
                    drawPath(
                        line, c,
                        style = Stroke(
                            (if (s.dash) 1.8 else 2.2).dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round,
                            pathEffect = if (s.dash) PathEffect.dashPathEffect(floatArrayOf(5.dp.toPx(), 5.dp.toPx())) else null,
                        ),
                    )
                }
            }
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                for (i in shown) KText(b.x[i], 11.sp, color = k.muted, maxLines = 1)
            }
        }
    }
}

@Composable
private fun Bars(b: Block.Chart) {
    val k = LocalKit.current.colors
    val h = plotHeight(b.height)
    val stack = b.kind == "stack"
    val n = b.series.maxOf { it.values.size }
    val (lo, hi) = if (stack) KitText.bounds(KitText.sums(b.series), true, b.y) else KitText.bounds(b.series.flatMap { it.values }, true, b.y)
    val span = if (hi == lo) 1.0 else hi - lo
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        YAxis(lo, hi, b.unit, h)
        Row(Modifier.weight(1f).padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            for (i in 0 until n) {
                val marked = b.mark == i
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(Modifier.fillMaxWidth().height(h).drawBottomRule(k.lineStrong), contentAlignment = Alignment.BottomCenter) {
                        if (stack) {
                            Column(Modifier.fillMaxWidth(0.62f).widthIn(max = 40.dp).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(2.dp, Alignment.Bottom)) {
                                for ((j, s) in b.series.withIndex().reversed()) {
                                    val v = s.values.getOrElse(i) { 0.0 }
                                    val f = ((v - lo) / span).toFloat().coerceIn(0f, 1f)
                                    if (f > 0f) Box(Modifier.fillMaxWidth().height(h * f).clip(RoundedCornerShape(3.dp)).background(seriesColor(k, s, j)).alpha(if (marked) 1f else 0.88f))
                                }
                            }
                        } else {
                            Row(Modifier.fillMaxWidth().fillMaxHeight(), horizontalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.Bottom) {
                                b.series.forEachIndexed { j, s ->
                                    val v = s.values.getOrElse(i) { 0.0 }
                                    val f = ((v - lo) / span).toFloat().coerceIn(0f, 1f)
                                    Box(
                                        Modifier.weight(1f, fill = false).widthIn(max = 34.dp).fillMaxWidth().heightIn(min = 2.dp).height(h * f)
                                            .clip(RoundedCornerShape(topStart = 5.dp, topEnd = 5.dp)).background(seriesColor(k, s, j).copy(alpha = if (marked) 1f else 0.88f)),
                                    )
                                }
                            }
                        }
                    }
                    Text(
                        b.x.getOrElse(i) { "" }, color = if (marked) k.text else k.muted, fontSize = 11.sp, fontWeight = if (marked) FontWeight.SemiBold else FontWeight.Normal,
                        maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 6.dp),
                    )
                }
            }
        }
    }
}

/** Le filet du bas d'une colonne de barres. */
private fun Modifier.drawBottomRule(c: Color): Modifier = this.drawBehind {
    drawLine(c, Offset(0f, size.height), Offset(size.width, size.height), 1.dp.toPx())
}

@Composable
private fun Donut(b: Block.Chart) {
    val k = LocalKit.current.colors
    val values = b.series.map { it.values.firstOrNull() ?: 0.0 }
    val total = values.sum().takeIf { it != 0.0 } ?: 1.0
    val said = { v: Double -> KitText.axis(v, b.unit) }
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Box(Modifier.size(128.dp), contentAlignment = Alignment.Center) {
            Canvas(Modifier.size(128.dp)) {
                val stroke = size.minDimension * (5.6f / 42f)
                val r = size.minDimension * (15.915f / 42f)
                val tl = Offset(center.x - r, center.y - r)
                var acc = 0.0
                b.series.forEachIndexed { i, s ->
                    val part = values[i] / total * 100
                    val sweep = (maxOf(0.0, part - 0.8) * 3.6).toFloat()
                    drawArc(seriesColor(k, s, i), (-90 + acc * 3.6).toFloat(), sweep, false, tl, Size(r * 2, r * 2), style = Stroke(stroke))
                    acc += part
                }
            }
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                KText(b.center.ifEmpty { said(values.sum()) }, 19.sp, weight = FontWeight.SemiBold, maxLines = 1)
                if (b.centerLabel.isNotEmpty()) KText(b.centerLabel, 11.5.sp, color = k.muted, maxLines = 1)
            }
        }
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            b.series.forEachIndexed { i, s ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.size(9.dp).clip(RoundedCornerShape(3.dp)).background(seriesColor(k, s, i)))
                    KText(s.label, 13.sp, Modifier.weight(1f), color = k.text2, maxLines = 1)
                    KText(said(values[i]), 13.sp, weight = FontWeight.SemiBold, maxLines = 1)
                    Text(percent(KitText.percent(values[i], total)), color = k.muted, fontSize = 12.sp, textAlign = TextAlign.End, modifier = Modifier.width(38.dp))
                }
            }
        }
    }
}

// ── progress ────────────────────────────────────────────────────────────

@Composable
internal fun ProgressBlock(b: Block.Progress) {
    val k = LocalKit.current.colors
    val c = k.of(b.tint)
    val r = KitText.ratio(b.value, b.max)
    val said = b.text.ifEmpty { percent(Math.round(r * 100)) }
    when (b.style) {
        "ring" -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            Ring(r, 76.dp, c) { KText(said, 16.sp, weight = FontWeight.SemiBold, maxLines = 1) }
            Column {
                if (b.label.isNotEmpty()) KText(b.label, 14.sp, weight = FontWeight.SemiBold)
                if (b.hint.isNotEmpty()) KText(b.hint, 12.sp, color = k.muted)
            }
        }
        "steps" -> {
            val n = (b.max ?: 1.0).toInt().coerceIn(1, 60)
            Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(7.dp)) {
                ProgressHead(b.label, b.text.ifEmpty { "${KitText.number(b.value)} / $n" }, c)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    for (i in 0 until n) Box(Modifier.weight(1f).height(8.dp).clip(RoundedCornerShape(4.dp)).background(if (i < b.value) c else c.copy(alpha = 0.16f)))
                }
                if (b.hint.isNotEmpty()) KText(b.hint, 12.sp, color = k.muted)
            }
        }
        else -> Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            ProgressHead(b.label, said, c)
            Meter(KitMeter(r, tint = b.tint), wide = true, big = true)
            if (b.hint.isNotEmpty()) KText(b.hint, 12.sp, color = k.muted)
        }
    }
}

@Composable
private fun ProgressHead(label: String, value: String, c: Color) {
    val k = LocalKit.current.colors
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        KText(label, 13.sp, Modifier.weight(1f), color = k.text2, weight = FontWeight.Medium)
        KText(value, 13.sp, color = c, weight = FontWeight.SemiBold, maxLines = 1)
    }
}

// ── calendar ────────────────────────────────────────────────────────────

private val WEEKDAYS = DateNames.DAY_LETTERS

@Composable
internal fun CalendarBlock(b: Block.Calendar) {
    val kit = LocalKit.current
    val k = kit.colors
    val month = KitText.month(b.month) ?: return
    val c = k.of(b.tint)
    val level = { n: Int ->
        when (n.coerceIn(0, 4)) {
            1 -> c.copy(alpha = 0.18f)
            2 -> c.copy(alpha = 0.40f)
            3 -> c.copy(alpha = 0.68f)
            4 -> c
            else -> k.bg
        }
    }
    val frame = if (LocalInCard.current) Modifier else Modifier.kitCard(k).padding(start = 16.dp, end = 16.dp, top = 14.dp, bottom = 16.dp)
    Column(Modifier.fillMaxWidth().then(frame)) {
        Row(Modifier.fillMaxWidth().padding(bottom = 10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            KText(b.title.ifEmpty { month.name }, 13.5.sp, Modifier.weight(1f), weight = FontWeight.SemiBold)
            if (b.legend.size == 2) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    KText(b.legend[0], 11.sp, color = k.muted, maxLines = 1)
                    for (n in 1..4) Box(Modifier.size(11.dp).clip(RoundedCornerShape(3.dp)).background(level(n)))
                    KText(b.legend[1], 11.sp, color = k.muted, maxLines = 1)
                }
            }
        }
        val cells: List<Int?> = List(month.blanks) { null } + (1..month.days).toList()
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                for (d in WEEKDAYS) Text(d, color = k.muted, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
            }
            for (week in cells.chunked(7)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    for (day in week) {
                        if (day == null) {
                            Spacer(Modifier.weight(1f))
                            continue
                        }
                        val key = KitText.dayKey(b.month, day)
                        val d = b.days[key]
                        val n = d?.level ?: 0
                        val dc = if (d != null && !d.tint.none) k.of(d.tint) else null
                        val bg = if (dc != null && n > 0) dc.copy(alpha = listOf(0f, 0.18f, 0.40f, 0.68f, 1f)[n.coerceIn(0, 4)]) else level(n)
                        val fg = if (n >= 3) k.onC else if (n > 0) k.text else k.text2
                        val shape = RoundedCornerShape(8.dp)
                        val href = d?.href
                        Column(
                            Modifier.weight(1f).heightIn(min = 36.dp).clip(shape).background(bg)
                                .then(if (key == b.today) Modifier.border(1.5.dp, k.text, shape) else Modifier)
                                .then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier)
                                .padding(vertical = 3.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            KText(day.toString(), 12.5.sp, color = fg, weight = FontWeight.Medium, maxLines = 1)
                            if (!d?.label.isNullOrEmpty()) KText(d?.label.orEmpty(), 10.sp, color = fg.copy(alpha = 0.8f), maxLines = 1)
                        }
                    }
                    repeat(7 - week.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

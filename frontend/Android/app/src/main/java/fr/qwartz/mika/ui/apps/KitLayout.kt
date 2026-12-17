package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.core.percent
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.Block
import fr.qwartz.mika.data.moi.apps.KitText

/*
 * Le moteur de rendu du kit, en Compose (ADR 0322) : un bloc après l'autre, d'après la maquette validée
 * (`frontend/Web/maquette/ecrans/apps-kit.js`, `apps-kit.css`, et ce que `frontend/Android/maquette/ecrans/apps.css`
 * change pour un téléphone). Ici, l'aiguillage et la mise en page : hero, section, grid, split, tabs, card, divider, et
 * l'encadré d'un bloc inconnu. Les autres blocs : `KitContent.kt`, `KitCharts.kt`, `KitImages.kt`, `KitForms.kt`.
 */

/** Des blocs l'un sous l'autre, espacés de [gap]. */
@Composable
internal fun KitBlocks(blocks: List<Block>, gap: Dp = 14.dp, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(gap)) {
        for (b in blocks) KitBlock(b)
    }
}

/** Un bloc, quel qu'il soit ; un bloc d'une sorte inconnue : l'encadré « mets l'app à jour ». */
@Composable
internal fun KitBlock(b: Block) {
    when (b) {
        is Block.Hero -> Hero(b)
        is Block.Section -> Section(b)
        is Block.Grid -> Grid(b)
        is Block.Split -> Split(b)
        is Block.Tabs -> KitTabs(b)
        is Block.Card -> Card(b)
        is Block.Divider -> Divider(b)
        is Block.Text -> TextBlock(b)
        is Block.Note -> NoteBlock(b)
        is Block.Stats -> StatsBlock(b)
        is Block.Facts -> FactsBlock(b)
        is Block.ListBlock -> ListBlockView(b)
        is Block.Table -> TableBlock(b)
        is Block.Timeline -> TimelineBlock(b)
        is Block.Tags -> TagsBlock(b)
        is Block.Empty -> EmptyBlock(b.title, b.text, b.icon, b.action)
        is Block.Chart -> ChartBlock(b)
        is Block.Progress -> ProgressBlock(b)
        is Block.Calendar -> CalendarBlock(b)
        is Block.Image -> ImageBlock(b)
        is Block.Gallery -> GalleryBlock(b)
        is Block.Buttons -> ButtonsBlock(b)
        is Block.Form -> FormBlock(b)
        is Block.Unknown -> UnknownBlock(b.type)
    }
}

/** Un bloc que cette version de l'app ne sait pas montrer (un serveur plus récent) : un encadré, jamais un plantage. */
@Composable
internal fun UnknownBlock(type: String) {
    val k = LocalKit.current.colors
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(k.tint).padding(horizontal = 14.dp, vertical = 11.dp),
        horizontalArrangement = Arrangement.spacedBy(11.dp),
    ) {
        KIcon("puzzle", 17.dp, k.muted, Modifier.padding(top = 1.dp))
        Column {
            KText(stringResource(R.string.kit_unknown_title, type), 13.5.sp, weight = FontWeight.SemiBold)
            KText(stringResource(R.string.kit_unknown_text), 13.5.sp, color = k.text2)
        }
    }
}

// ── hero ────────────────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Hero(b: Block.Hero) {
    val kit = LocalKit.current
    val k = kit.colors
    val c = k.of(b.tint)
    val cover = b.style == "cover"
    val plain = b.style == "plain"
    val shape = RoundedCornerShape(16.dp)
    val frame = when {
        plain -> Modifier
        cover -> Modifier.clip(shape).heightIn(min = 170.dp)
        else -> Modifier.clip(shape).drawBehind {
            drawRect(
                Brush.radialGradient(
                    0f to k.mix(c, 0.20f, k.card),
                    0.55f to k.mix(c, 0.08f, k.card),
                    1f to k.card,
                    center = Offset.Zero,
                    radius = maxOf(size.width, size.height) * 1.3f,
                ),
            )
        }
    }
    Box(Modifier.fillMaxWidth().then(frame)) {
        if (cover) {
            val url = b.image.takeIf { it.isNotEmpty() }?.let(kit.image)
            Box(Modifier.matchParentSize().background(Brush.linearGradient(listOf(c, Color(0xFF222222)))))
            if (url != null) KitImage(url, Modifier.matchParentSize(), ContentScale.Crop)
            Box(Modifier.matchParentSize().background(Brush.verticalGradient(listOf(Color(0x140A0A14), Color(0xB80A0A14)))))
        }
        WithInk(if (cover) Ink.ON_IMAGE else Ink.NORMAL) {
            Column(
                Modifier.fillMaxWidth().then(if (cover) Modifier.heightIn(min = 170.dp) else Modifier)
                    .padding(horizontal = if (plain) 0.dp else 16.dp, vertical = if (plain) 2.dp else 18.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp, if (cover) Alignment.Bottom else Alignment.Top),
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(13.dp)) {
                    if (b.icon.isNotEmpty()) Tile(b.icon, c, 46.dp, solid = true, radius = 13.dp)
                    Column(Modifier.weight(1f)) {
                        if (b.kicker.isNotEmpty()) {
                            KText(
                                b.kicker.uppercase(), 11.5.sp, Modifier.padding(bottom = 3.dp),
                                color = if (cover) Color.White.copy(alpha = 0.85f) else c, weight = FontWeight.Bold,
                            )
                        }
                        KText(b.title, 20.sp, weight = FontWeight.SemiBold, lineHeight = 24.sp)
                        if (b.text.isNotEmpty()) KText(b.text, 14.sp, Modifier.padding(top = 5.dp), color = inkText2(), lineHeight = 20.sp)
                        val shown = b.actions.filter { AppsRules.offered(it, kit.canAct) }
                        if (shown.isNotEmpty()) {
                            FlowRow(Modifier.padding(top = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                for (a in shown) KitBtn(a)
                            }
                        }
                    }
                }
                if (b.stats.isNotEmpty()) {
                    val rule = if (cover) Color.White.copy(alpha = 0.28f) else k.mix(c, 0.22f, k.line)
                    Column {
                        HorizontalDivider(color = rule)
                        Row(Modifier.fillMaxWidth().padding(top = 12.dp)) {
                            b.stats.forEachIndexed { i, s ->
                                Row(Modifier.weight(1f)) {
                                    if (i > 0) Box(Modifier.width(1.dp).height(40.dp).background(rule))
                                    Column(Modifier.padding(start = if (i > 0) 10.dp else 0.dp, end = 10.dp)) {
                                        KText(s.value.raw, 17.sp, weight = FontWeight.SemiBold, maxLines = 1)
                                        KText(s.label, 12.sp, color = inkMuted(), maxLines = 1)
                                    }
                                }
                            }
                        }
                    }
                }
                b.progress?.let { p ->
                    val r = KitText.ratio(p.value, p.max)
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Ring(r, 104.dp, if (cover) Color.White else c) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                KText(p.text.ifEmpty { percent(Math.round(r * 100)) }, 21.sp, weight = FontWeight.SemiBold, maxLines = 1)
                                if (p.label.isNotEmpty()) KText(p.label, 10.5.sp, color = inkMuted(), maxLines = 1)
                            }
                        }
                    }
                }
            }
        }
    }
}

// ── section, grid, split, tabs ──────────────────────────────────────────

@Composable
private fun Section(b: Block.Section) {
    val k = LocalKit.current.colors
    var open by rememberSaveable { mutableStateOf(b.open) }
    val shown = !b.collapsible || open
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 28.dp).then(if (b.collapsible) Modifier.clickable { open = !open } else Modifier),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (b.icon.isNotEmpty()) Tile(b.icon, k.of(b.tint), 28.dp, radius = 8.dp)
            Column(Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    KText(b.title, 15.sp, Modifier.weight(1f, fill = false), weight = FontWeight.SemiBold)
                    b.count?.let { KText(it.raw, 11.5.sp, Modifier.padding(start = 6.dp), color = inkMuted(), weight = FontWeight.Medium) }
                }
                if (b.description.isNotEmpty()) KText(b.description, 12.5.sp, Modifier.padding(top = 1.dp), color = inkMuted())
            }
            for (a in b.actions) KitBtn(a, small = true)
            if (b.collapsible) KIcon("chev-down", 18.dp, k.muted, Modifier.rotate(if (open) 0f else -90f))
        }
        if (shown) KitBlocks(b.items, 12.dp)
    }
}

/** Des blocs en colonnes ([columns]), qui se replient selon la place : [items] chacun avec sa part ([span]). */
@Composable
internal fun Columns(count: Int, gap: Dp, items: List<Block>) {
    if (count <= 1) {
        KitBlocks(items, gap)
        return
    }
    val rows = mutableListOf<List<Pair<Block, Int>>>()
    var row = mutableListOf<Pair<Block, Int>>()
    var used = 0
    for (b in items) {
        val span = b.span.coerceIn(1, count)
        if (used + span > count) {
            rows += row
            row = mutableListOf()
            used = 0
        }
        row += b to span
        used += span
    }
    if (row.isNotEmpty()) rows += row
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(gap)) {
        for (r in rows) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(gap)) {
                for ((b, span) in r) Box(Modifier.weight(span.toFloat())) { KitBlock(b) }
                val left = count - r.sumOf { it.second }
                if (left > 0) Spacer(Modifier.weight(left.toFloat()))
            }
        }
    }
}

@Composable
private fun Grid(b: Block.Grid) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        Columns(AppsRules.gridColumns(b.columns, b.min, maxWidth.value.toInt()), 14.dp, b.items)
    }
}

@Composable
private fun Split(b: Block.Split) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val width = maxWidth.value.toInt()
        if (AppsRules.splitStacked(width)) {
            // une colonne de côté passe dessous sur un téléphone
            KitBlocks(b.main + b.side)
        } else {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                val side = @Composable { KitBlocks(b.side, modifier = Modifier.width(AppsRules.sideWidth(b.sideWidth).dp)) }
                if (b.sideFirst) side()
                KitBlocks(b.main, modifier = Modifier.weight(1f))
                if (!b.sideFirst) side()
            }
        }
    }
}

@Composable
private fun KitTabs(b: Block.Tabs) {
    val kit = LocalKit.current
    val k = kit.colors
    if (b.items.isEmpty()) return
    var chosen by rememberSaveable { mutableStateOf(b.active.ifEmpty { b.items.first().key }) }
    val active = b.items.firstOrNull { it.key == chosen } ?: b.items.first()
    val pills = b.style == "pills"
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Box(Modifier.fillMaxWidth()) {
            if (!pills) HorizontalDivider(Modifier.align(Alignment.BottomStart), color = k.line)
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(if (pills) 6.dp else 2.dp)) {
                for (t in b.items) {
                    val on = t.key == active.key
                    val fg = when {
                        pills && on -> k.app
                        on -> k.text
                        else -> k.text2
                    }
                    val mod = if (pills) {
                        Modifier.height(30.dp).clip(RoundedCornerShape(15.dp))
                            .background(if (on) k.app.copy(alpha = 0.14f) else k.tint)
                    } else {
                        Modifier.height(36.dp).drawBehind {
                            if (on) {
                                val h = 2.dp.toPx()
                                drawRoundRect(k.app, Offset(8.dp.toPx(), size.height - h), androidx.compose.ui.geometry.Size(size.width - 16.dp.toPx(), h))
                            }
                        }
                    }
                    Row(
                        mod.clickable { chosen = t.key }.padding(horizontal = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        if (t.icon.isNotEmpty()) KIcon(t.icon, 16.dp, fg)
                        KText(t.label, 13.5.sp, color = fg, weight = if (on) FontWeight.SemiBold else FontWeight.Medium, maxLines = 1)
                        t.count?.let { KText(it.raw, 11.5.sp, color = k.muted, weight = FontWeight.Medium) }
                    }
                }
            }
        }
        KitBlocks(active.items, 14.dp)
    }
}

// ── card, divider ───────────────────────────────────────────────────────

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Card(b: Block.Card) {
    val kit = LocalKit.current
    val k = kit.colors
    val c = k.of(b.tint)
    val shape = RoundedCornerShape(16.dp)
    val (bg, border) = when (b.style) {
        "fill" -> c to null
        "tint" -> k.mix(c, 0.07f) to BorderStroke(1.dp, k.mix(c, 0.22f, k.line))
        else -> k.card to null
    }
    val href = b.href
    WithInk(if (b.style == "fill") Ink.ON_FILL else Ink.NORMAL) {
        Column(
            Modifier.fillMaxWidth().clip(shape).background(bg).then(if (border != null) Modifier.border(border, shape) else Modifier)
                .then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier),
        ) {
            if (b.image.isNotEmpty()) {
                Box(Modifier.fillMaxWidth().height(124.dp).background(k.tint)) {
                    kit.image(b.image)?.let { KitImage(it, Modifier.fillMaxSize(), ContentScale.Crop) }
                }
            }
            val head = b.title.isNotEmpty() || b.icon.isNotEmpty()
            if (head) {
                Row(
                    Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 13.dp, bottom = if (b.items.isEmpty()) 13.dp else 0.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    if (b.icon.isNotEmpty()) Tile(b.icon, c, 28.dp, radius = 8.dp)
                    Column(Modifier.weight(1f)) {
                        KText(b.title, 14.sp, weight = FontWeight.SemiBold)
                        if (b.subtitle.isNotEmpty()) KText(b.subtitle, 12.sp, color = inkMuted())
                    }
                    b.badge?.let { Badge(it) }
                }
            }
            if (b.items.isNotEmpty()) {
                CompositionLocalProvider(LocalInCard provides true) {
                    KitBlocks(b.items, 12.dp, Modifier.padding(start = 16.dp, end = 16.dp, top = if (head) 10.dp else 12.dp, bottom = 16.dp))
                }
            }
            val actions = b.actions.filter { AppsRules.offered(it, kit.canAct) }
            if (actions.isNotEmpty()) {
                HorizontalDivider(color = inkText().copy(alpha = 0.08f))
                FlowRow(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (a in actions) KitBtn(a, small = true)
                }
            }
        }
    }
}

@Composable
private fun Divider(b: Block.Divider) {
    val k = LocalKit.current.colors
    if (b.label.isEmpty()) {
        HorizontalDivider(Modifier.padding(vertical = 2.dp), color = k.line)
        return
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        HorizontalDivider(Modifier.weight(1f), color = k.line)
        KText(b.label.uppercase(), 11.5.sp, color = k.muted, weight = FontWeight.SemiBold, maxLines = 1)
        HorizontalDivider(Modifier.weight(1f), color = k.line)
    }
}

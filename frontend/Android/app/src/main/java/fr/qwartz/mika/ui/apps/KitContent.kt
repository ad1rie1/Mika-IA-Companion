package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.Block
import fr.qwartz.mika.data.moi.apps.Cell
import fr.qwartz.mika.data.moi.apps.GestureEntry
import fr.qwartz.mika.data.moi.apps.Href
import fr.qwartz.mika.data.moi.apps.KitButton
import fr.qwartz.mika.data.moi.apps.KitMeter
import fr.qwartz.mika.data.moi.apps.KitText
import fr.qwartz.mika.data.moi.apps.Lead
import fr.qwartz.mika.data.moi.apps.Pagination
import fr.qwartz.mika.data.moi.apps.RowItem
import fr.qwartz.mika.data.moi.apps.Stat
import fr.qwartz.mika.ui.shell.MIcon

/*
 * Les blocs de contenu du kit (ADR 0322) : text, note, stats, facts, list (rows, cards, compact, feed), table, timeline,
 * tags, empty, buttons, et les cellules. Quand la place manque, l'app Android s'arrange : les gestes d'une ligne sous ⋯
 * dès qu'il y en a deux, une table de plus de quatre colonnes en une fiche par ligne (`AppsRules`).
 */

// ── Le Markdown réduit ──────────────────────────────────────────────────

/** Un texte du kit en Markdown réduit (gras, italique, code, liens http(s), listes à tirets), rien d'autre. */
@Composable
internal fun MdText(src: String, size: TextUnit, color: Color, lineHeight: TextUnit = TextUnit.Unspecified, italic: Boolean = false) {
    val k = LocalKit.current.colors
    val strong = inkText()
    val blocks = remember(src) { KitText.markdown(src) }
    val style = { spans: List<KitText.Span> ->
        buildAnnotatedString {
            for (s in spans) {
                val span = SpanStyle(
                    fontWeight = if (s.bold) FontWeight.SemiBold else null,
                    fontStyle = if (s.italic || italic) FontStyle.Italic else null,
                    fontFamily = if (s.code) FontFamily.Monospace else null,
                    background = if (s.code) k.tint else Color.Unspecified,
                    color = if (s.bold) strong else Color.Unspecified,
                )
                if (s.url.isNotEmpty()) {
                    withLink(LinkAnnotation.Url(s.url, TextLinkStyles(SpanStyle(color = k.you)))) { withStyle(span) { append(s.text) } }
                } else {
                    withStyle(span) { append(s.text) }
                }
            }
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (b in blocks) {
            when (b) {
                is KitText.Md.Para -> Text(style(b.spans), color = color, fontSize = size, lineHeight = lineHeight)
                is KitText.Md.Bullets -> Column(Modifier.padding(start = 4.dp)) {
                    for (item in b.items) {
                        Row {
                            Text("•", color = color, fontSize = size, lineHeight = lineHeight, modifier = Modifier.width(14.dp))
                            Text(style(item), color = color, fontSize = size, lineHeight = lineHeight)
                        }
                    }
                }
            }
        }
    }
}

// ── text, note ──────────────────────────────────────────────────────────

@Composable
internal fun TextBlock(b: Block.Text) {
    val k = LocalKit.current.colors
    when (b.style) {
        "title" -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (b.icon.isNotEmpty()) KIcon(b.icon, 18.dp, k.app)
            KText(b.text, 17.sp, weight = FontWeight.SemiBold)
        }
        "lead" -> MdText(b.text, 15.5.sp, inkText(), 24.sp)
        "caption" -> MdText(b.text, 12.sp, inkMuted(), 17.sp)
        "quote" -> Box(
            Modifier.fillMaxWidth().drawBehind { drawRect(k.app, size = androidx.compose.ui.geometry.Size(3.dp.toPx(), size.height)) }
                .padding(start = 14.dp, top = 2.dp, bottom = 2.dp),
        ) { MdText(b.text, 13.5.sp, inkText(), 21.sp, italic = true) }
        else -> MdText(b.text, 13.5.sp, inkText2(), 21.sp)
    }
}

/** L'icône d'un ton, quand la note n'en nomme pas. */
private fun toneIcon(tone: String): String = when (tone) {
    "ok" -> "check-circle"
    "warn", "danger" -> "alert"
    "accent" -> "sparkle"
    else -> "info"
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun NoteBlock(b: Block.Note) {
    val kit = LocalKit.current
    val k = kit.colors
    val tone = b.tone.takeIf { it in setOf("accent", "info", "ok", "warn", "danger", "muted") } ?: "info"
    val c = k.tone(tone) ?: k.info
    val bg = if (tone == "muted") k.tint else k.mix(c, 0.08f)
    val actions = b.actions.filter { AppsRules.offered(it, kit.canAct) }
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(bg).padding(horizontal = 14.dp, vertical = 11.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(11.dp)) {
            KIcon(b.icon.ifEmpty { toneIcon(b.tone) }, 17.dp, c, Modifier.padding(top = 1.dp))
            Column(Modifier.weight(1f)) {
                if (b.title.isNotEmpty()) KText(b.title, 13.sp, weight = FontWeight.SemiBold)
                MdText(b.text, 13.sp, k.text2, 19.sp)
            }
        }
        if (actions.isNotEmpty()) {
            FlowRow(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for (a in actions) KitBtn(a, small = true)
            }
        }
    }
}

// ── stats, facts ────────────────────────────────────────────────────────

@Composable
internal fun StatsBlock(b: Block.Stats) {
    val kit = LocalKit.current
    val k = kit.colors
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val cols = AppsRules.statColumns(b.columns, b.items.size, maxWidth.value.toInt())
        if (b.style == "inline") {
            Column(Modifier.fillMaxWidth().blockFrame(k)) {
                b.items.chunked(cols).forEachIndexed { i, row ->
                    if (i > 0) HorizontalDivider(color = k.line)
                    Row(Modifier.fillMaxWidth()) {
                        for (s in row) {
                            Column(Modifier.weight(1f).statLink(s).padding(horizontal = 13.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                KText(s.label, 12.5.sp, color = k.muted, weight = FontWeight.Medium, maxLines = 1)
                                StatValue(s, 21.sp)
                            }
                        }
                        repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                    }
                }
            }
            return@BoxWithConstraints
        }
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            for (row in b.items.chunked(cols)) {
                Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    for (s in row) StatTile(s, Modifier.weight(1f).fillMaxHeight())
                    repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

@Composable
private fun Modifier.statLink(s: Stat): Modifier {
    val kit = LocalKit.current
    val href = s.href ?: return this
    return this.clickable { kit.onLink(href, false) }
}

@Composable
private fun StatTile(s: Stat, modifier: Modifier) {
    val k = LocalKit.current.colors
    val c = k.of(s.tint)
    Box(modifier.kitCard(k).statLink(s)) {
        Column(
            Modifier.fillMaxWidth().padding(start = 13.dp, end = 13.dp, top = 12.dp, bottom = if (s.spark.isNotEmpty()) 38.dp else 13.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (s.icon.isNotEmpty()) Tile(s.icon, c, 28.dp, radius = 8.dp)
                KText(s.label, 12.5.sp, Modifier.weight(1f), color = k.muted, weight = FontWeight.Medium, maxLines = 2)
            }
            StatValue(s, 22.sp)
            if (s.sub.isNotEmpty()) KText(s.sub, 12.sp, color = k.muted)
            s.progress?.let { Meter(KitMeter(it, tint = s.tint), Modifier.padding(top = 2.dp), wide = true) }
        }
        if (s.spark.isNotEmpty()) Spark(s.spark, c, Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(38.dp))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StatValue(s: Stat, size: TextUnit) {
    val k = LocalKit.current.colors
    FlowRow(horizontalArrangement = Arrangement.spacedBy(5.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        Row(verticalAlignment = Alignment.Bottom) {
            KText(KitText.shown(s.value), size, weight = FontWeight.SemiBold, maxLines = 1)
            if (s.unit.isNotEmpty()) KText(s.unit, 13.sp, Modifier.padding(start = 5.dp, bottom = 2.dp), color = k.muted, weight = FontWeight.Medium)
        }
        s.delta?.let { d ->
            val tone = d.tone.ifEmpty { if (d.dir == "up") "ok" else if (d.dir == "down") "danger" else "muted" }
            val c = k.tone(tone) ?: k.muted
            Row(
                Modifier.padding(start = 4.dp).height(20.dp).clip(RoundedCornerShape(10.dp)).background(c.copy(alpha = 0.12f)).padding(horizontal = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                KIcon(if (d.dir == "up") "trend-up" else if (d.dir == "down") "trend-down" else "minus", 12.dp, c)
                KText(d.text, 11.5.sp, color = c, weight = FontWeight.SemiBold, maxLines = 1)
            }
        }
    }
}

@Composable
internal fun FactsBlock(b: Block.Facts) {
    val k = LocalKit.current.colors
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val cols = AppsRules.factColumns(b.columns, maxWidth.value.toInt())
        Column(Modifier.fillMaxWidth()) {
            if (b.title.isNotEmpty()) KText(b.title, 13.sp, Modifier.padding(bottom = 8.dp), color = k.text2, weight = FontWeight.SemiBold)
            for (row in b.items.chunked(cols)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(28.dp)) {
                    for (f in row) {
                        Column(Modifier.weight(1f)) {
                            Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    if (f.icon.isNotEmpty()) KIcon(f.icon, 16.dp, k.muted)
                                    KText(f.label, 12.5.sp, color = k.muted, maxLines = 1)
                                }
                                Column(Modifier.weight(1f), horizontalAlignment = Alignment.End) {
                                    CellView(f.value, size = 13.5.sp, weight = FontWeight.Medium, align = TextAlign.End)
                                    if (f.hint.isNotEmpty()) KText(f.hint, 11.5.sp, color = k.muted)
                                }
                            }
                            HorizontalDivider(color = k.line)
                        }
                    }
                    repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

// ── list ────────────────────────────────────────────────────────────────

@Composable
internal fun ListBlockView(b: Block.ListBlock) {
    val k = LocalKit.current.colors
    if (b.items.isEmpty()) {
        EmptyBlock(b.empty.ifEmpty { stringResource(R.string.kit_list_empty) }, "", "inbox", null, compact = true)
        return
    }
    Column(Modifier.fillMaxWidth()) {
        if (b.title.isNotEmpty()) SubTitle(b.title)
        if (b.style == "cards") {
            BoxWithConstraints(Modifier.fillMaxWidth()) {
                val cols = AppsRules.cardColumns(b.min, maxWidth.value.toInt())
                Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    for (row in b.items.chunked(cols)) {
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                            for (it in row) RowCard(it, Modifier.weight(1f))
                            repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                        }
                    }
                }
            }
        } else {
            // dans une carte, la liste n'a plus de cadre et va jusqu'à ses bords
            val inCard = LocalInCard.current
            Column(Modifier.fillMaxWidth().then(if (inCard && b.style != "feed") Modifier.bleed(16.dp) else Modifier).blockFrame(k)) {
                b.items.forEachIndexed { i, it ->
                    if (i > 0) HorizontalDivider(color = k.line)
                    RowLine(it, b.style)
                }
            }
        }
        b.pagination?.let { Pager(it) }
    }
}

/** Un intertitre de bloc (`.k-sub`). */
@Composable
internal fun SubTitle(text: String) {
    KText(text, 13.sp, Modifier.padding(bottom = 8.dp), color = LocalKit.current.colors.text2, weight = FontWeight.SemiBold)
}

@Composable
private fun RowLine(it: RowItem, style: String) {
    val kit = LocalKit.current
    val k = kit.colors
    val compact = style == "compact"
    val feed = style == "feed"
    val c = k.of(it.tint)
    val href = it.href
    val check = it.check
    var on by remember(check?.on, kit.version) { mutableStateOf(check?.on == true) }
    Row(
        Modifier.fillMaxWidth()
            .then(if (it.tint.none) Modifier else Modifier.background(c.copy(alpha = 0.06f)))
            .then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier)
            .heightIn(min = if (compact) 44.dp else 56.dp)
            .padding(horizontal = 12.dp, vertical = if (feed) 12.dp else if (compact) 5.dp else 9.dp),
        verticalAlignment = if (feed) Alignment.Top else Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(if (feed) 12.dp else 10.dp),
    ) {
        if (check != null) {
            CheckBox(on, k.of(it.tint), enabled = kit.canAct && check.action.isNotEmpty()) {
                on = !on
                kit.onCheck(check, on)
            }
        } else {
            it.lead?.let { l -> LeadView(l, compact, feed) }
        }
        Column(Modifier.weight(1f)) {
            RowTitle(it, if (feed) 14.5.sp else 13.5.sp, done = on, badges = !feed)
            if (it.subtitle.isNotEmpty()) KText(it.subtitle, 12.5.sp, Modifier.padding(top = if (feed) 2.dp else 0.dp), color = k.muted)
            if (it.text.isNotEmpty()) {
                KText(it.text, if (feed) 13.sp else 12.5.sp, Modifier.padding(top = if (feed) 6.dp else 3.dp), color = k.text2, maxLines = if (feed) 3 else 2, lineHeight = 19.sp)
            }
            if (feed && it.badges.isNotEmpty()) BadgeRow(it, Modifier.padding(top = 8.dp))
        }
        // la jauge d'une ligne se tait sur un téléphone ; le reste du côté demeure
        if (it.meta.isNotEmpty()) KText(it.meta, 12.5.sp, color = k.muted, maxLines = 1)
        RowGestures(it.actions)
        if (href != null && it.actions.none { b -> AppsRules.offered(b, kit.canAct) }) KIcon("chev-right", 18.dp, k.lineStrong)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RowTitle(it: RowItem, size: TextUnit, done: Boolean, badges: Boolean) {
    val k = LocalKit.current.colors
    FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(2.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        Text(
            it.title,
            color = if (done) k.muted else k.text,
            fontSize = size,
            fontWeight = FontWeight.SemiBold,
            textDecoration = if (done) TextDecoration.LineThrough else null,
        )
        if (badges) for (b in it.badges) Badge(b)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BadgeRow(it: RowItem, modifier: Modifier = Modifier) {
    FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
        for (b in it.badges) Badge(b)
    }
}

@Composable
private fun RowCard(it: RowItem, modifier: Modifier) {
    val kit = LocalKit.current
    val k = kit.colors
    val href = it.href
    Column(modifier.kitCard(k).then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier)) {
        val image = it.lead?.image.orEmpty()
        if (image.isNotEmpty()) {
            Box(Modifier.fillMaxWidth().height(124.dp).background(k.tint)) {
                kit.image(image)?.let { u -> KitImage(u, Modifier.matchParentSize(), ContentScale.Crop) }
            }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 15.dp, vertical = 13.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            if (image.isEmpty()) it.lead?.let { l -> LeadView(l, false, false) }
            Column(Modifier.weight(1f)) {
                RowTitle(it, 14.sp, done = false, badges = true)
                if (it.subtitle.isNotEmpty()) KText(it.subtitle, 12.5.sp, color = k.muted)
                if (it.text.isNotEmpty()) KText(it.text, 12.5.sp, Modifier.padding(top = 3.dp), color = k.text2, maxLines = 2, lineHeight = 19.sp)
                it.meter?.let { m -> Meter(m, Modifier.padding(top = 9.dp), wide = true) }
            }
        }
        val gestures = it.actions.filter { b -> AppsRules.offered(b, kit.canAct) }
        if (it.meta.isNotEmpty() || gestures.isNotEmpty()) {
            HorizontalDivider(color = k.line)
            Row(Modifier.fillMaxWidth().padding(horizontal = 15.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                KText(it.meta, 12.5.sp, Modifier.weight(1f), color = k.muted, maxLines = 1)
                RowGestures(it.actions)
            }
        }
    }
}

/** Les gestes d'une ligne : un bouton, ou sous ⋯ dès qu'il y en a deux (un téléphone n'a pas la place). */
@Composable
private fun RowGestures(buttons: List<KitButton>) {
    val kit = LocalKit.current
    val shown = buttons.filter { AppsRules.offered(it, kit.canAct) }
    if (shown.isEmpty()) return
    if (!AppsRules.rowInMenu(shown, kit.canAct)) {
        KitBtn(shown.first(), small = true)
        return
    }
    GestureMenuButton(AppsRules.entries(shown, kit.canAct, kit.actions))
}

/** ⋯ : un menu de gestes ; chaque entrée garde son nom, une entrée dangereuse est rouge. */
@Composable
internal fun GestureMenuButton(entries: List<GestureEntry>) {
    val kit = LocalKit.current
    val k = kit.colors
    var open by remember { mutableStateOf(false) }
    val label = stringResource(R.string.kit_more)
    Box {
        IconButton(onClick = { open = true }, modifier = Modifier.size(36.dp).semantics { contentDescription = label }) {
            MIcon(R.drawable.ic_m_more, null, size = 20.dp, tint = k.text2)
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            for (e in entries) {
                DropdownMenuItem(
                    text = { Text(e.label, color = if (e.danger) k.danger else Color.Unspecified) },
                    leadingIcon = if (e.icon.isNotEmpty()) {
                        { KIcon(e.icon, 20.dp, if (e.danger) k.danger else k.text2) }
                    } else {
                        null
                    },
                    onClick = {
                        open = false
                        runEntry(kit, e)
                    },
                )
            }
        }
    }
}

/** Ce que fait une entrée d'un menu de gestes : son lien, ou son action. */
internal fun runEntry(kit: KitScope, e: GestureEntry) {
    val href = e.href
    if (href != null) kit.onLink(href, false) else if (e.action.isNotEmpty()) kit.onAct(e.action, e.args, e.form)
}

/** La case d'une ligne (`.k-check`, au doigt) : cochée, de la couleur de la ligne. */
@Composable
private fun CheckBox(on: Boolean, color: Color, enabled: Boolean, onToggle: () -> Unit) {
    val k = LocalKit.current.colors
    Box(
        Modifier.size(28.dp).then(if (enabled) Modifier.clickable(onClick = onToggle) else Modifier),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier.size(22.dp).clip(RoundedCornerShape(5.dp))
                .then(if (on) Modifier.background(color) else Modifier.border(2.dp, k.text2.copy(alpha = if (enabled) 1f else 0.55f), RoundedCornerShape(5.dp))),
            contentAlignment = Alignment.Center,
        ) { if (on) KIcon("check", 14.dp, k.onC) }
    }
}

/** La tête d'une ligne : une icône, un émoji, une image, un rond d'initiales, un rang, un score. */
@Composable
private fun LeadView(l: Lead, compact: Boolean, feed: Boolean) {
    val kit = LocalKit.current
    val k = kit.colors
    val c = k.of(l.tint)
    when {
        l.image.isNotEmpty() -> {
            val s = if (feed) 72.dp else 44.dp
            Box(Modifier.size(s).clip(RoundedCornerShape(if (feed) 10.dp else 9.dp)).background(k.tint)) {
                kit.image(l.image)?.let { KitImage(it, Modifier.matchParentSize(), ContentScale.Crop) }
            }
        }
        l.emoji.isNotEmpty() -> Box(Modifier.size(36.dp).clip(RoundedCornerShape(10.dp)).background(k.bg), contentAlignment = Alignment.Center) {
            Text(l.emoji, fontSize = 19.sp)
        }
        l.avatar.isNotEmpty() -> Avatar(l.avatar)
        l.number != null -> Box(Modifier.size(28.dp).clip(CircleShape).background(c.copy(alpha = 0.13f)), contentAlignment = Alignment.Center) {
            KText(l.number.toString(), 12.5.sp, color = c, weight = FontWeight.Bold, maxLines = 1)
        }
        l.value != null -> Column(
            Modifier.size(44.dp).clip(RoundedCornerShape(12.dp)).background(c.copy(alpha = 0.11f)),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            KText(l.value.raw, 14.5.sp, color = c, weight = FontWeight.Bold, maxLines = 1)
            if (l.label.isNotEmpty()) KText(l.label, 10.sp, color = c.copy(alpha = 0.85f), weight = FontWeight.Medium, maxLines = 1)
        }
        l.icon.isNotEmpty() -> if (compact) Tile(l.icon, c, 26.dp, radius = 7.dp) else Tile(l.icon, c)
    }
}

/** La pagination d'une liste ou d'une table : « 1–12 sur 86 », la page d'avant, « 1 / 8 », la suivante. */
@Composable
internal fun Pager(p: Pagination) {
    val kit = LocalKit.current
    val k = kit.colors
    val n = AppsRules.pages(p) ?: return
    val key = AppsRules.pageParam(p)
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        KText(AppsRules.pageSpan(p), 12.5.sp, Modifier.weight(1f), color = k.muted, maxLines = 1)
        PageStep("chev-left", stringResource(R.string.kit_page_prev), p.page > 1) { kit.onLink(Href.Screen("", mapOf(key to (p.page - 1).toString())), true) }
        KText("${p.page} / $n", 12.5.sp, Modifier.padding(horizontal = 4.dp), color = k.text2, weight = FontWeight.Medium)
        PageStep("chev-right", stringResource(R.string.kit_page_next), p.page < n) { kit.onLink(Href.Screen("", mapOf(key to (p.page + 1).toString())), true) }
    }
}

@Composable
private fun PageStep(icon: String, label: String, enabled: Boolean, onClick: () -> Unit) {
    val k = LocalKit.current.colors
    IconButton(onClick = onClick, enabled = enabled, modifier = Modifier.size(36.dp).semantics { contentDescription = label }) {
        val id = if (icon == "chev-left") R.drawable.ic_m_chev_left else R.drawable.ic_m_chev_right
        MIcon(id, null, size = 18.dp, tint = k.text2.copy(alpha = if (enabled) 1f else 0.35f))
    }
}

// ── table ───────────────────────────────────────────────────────────────

@Composable
internal fun TableBlock(b: Block.Table) {
    val k = LocalKit.current.colors
    if (b.rows.isEmpty()) {
        EmptyBlock(b.empty.ifEmpty { stringResource(R.string.kit_table_empty) }, "", "table", null, compact = true)
        return
    }
    Column(Modifier.fillMaxWidth()) {
        if (b.title.isNotEmpty()) SubTitle(b.title)
        Column(Modifier.fillMaxWidth().kitCard(k)) {
            if (AppsRules.asFiches(b.columns)) {
                // plus de quatre colonnes ne tiennent pas : une fiche par ligne
                b.rows.forEachIndexed { i, r ->
                    if (i > 0) HorizontalDivider(color = k.line)
                    FicheView(AppsRules.fiche(b.columns, r))
                }
            } else {
                val pad = if (b.dense) 6.dp else 8.dp
                Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp)) {
                    for (c in b.columns) {
                        KText(
                            c.label.uppercase(), 11.5.sp, Modifier.weight(1f).padding(horizontal = 6.dp, vertical = pad),
                            color = k.muted, weight = FontWeight.SemiBold, maxLines = 1,
                        )
                    }
                }
                for (r in b.rows) {
                    HorizontalDivider(color = k.line)
                    val rc = k.of(r.tint)
                    Row(
                        Modifier.fillMaxWidth().then(if (r.tint.none) Modifier else Modifier.background(rc.copy(alpha = 0.06f))).padding(horizontal = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        b.columns.forEachIndexed { i, c ->
                            Box(Modifier.weight(1f).padding(horizontal = 6.dp, vertical = pad), contentAlignment = if (c.align == "num") Alignment.CenterEnd else Alignment.CenterStart) {
                                CellView(r.cells.getOrNull(i) ?: Cell.Empty, align = if (c.align == "num") TextAlign.End else TextAlign.Start)
                            }
                        }
                    }
                }
            }
        }
        b.pagination?.let { Pager(it) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FicheView(f: fr.qwartz.mika.data.moi.apps.Fiche) {
    val k = LocalKit.current.colors
    val c = k.of(f.tint)
    Column(
        Modifier.fillMaxWidth().then(if (f.tint.none) Modifier else Modifier.background(c.copy(alpha = 0.06f))).padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.padding(end = 4.dp)) { CellView(f.title, size = 14.sp, weight = FontWeight.SemiBold) }
            for (b in f.badges) Badge(b)
        }
        for (pair in f.pairs.chunked(2)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                for ((label, v) in pair) {
                    Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        KText(label, 12.sp, color = k.muted, maxLines = 1)
                        Box(Modifier.weight(1f), contentAlignment = Alignment.CenterEnd) { CellView(v, size = 12.5.sp, align = TextAlign.End, maxLines = 1, meterBar = 34.dp) }
                    }
                }
                if (pair.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

/** Une cellule d'une table ou la valeur d'un fait (`valeur` du kit). */
@Composable
internal fun CellView(
    v: Cell,
    size: TextUnit = 13.sp,
    weight: FontWeight = FontWeight.Normal,
    align: TextAlign = TextAlign.Start,
    maxLines: Int = Int.MAX_VALUE,
    meterBar: Dp? = null,
) {
    val kit = LocalKit.current
    val k = kit.colors
    val plain = @Composable { text: String, color: Color, w: FontWeight ->
        Text(text, color = color, fontSize = size, fontWeight = w, textAlign = align, maxLines = maxLines, overflow = TextOverflow.Ellipsis)
    }
    when (v) {
        Cell.Empty -> plain("—", k.muted, FontWeight.Normal)
        is Cell.Bool -> if (v.on) KIcon("check", 16.dp, k.text) else plain("—", k.muted, FontWeight.Normal)
        is Cell.Number -> plain(KitText.shown(v.value), k.text, weight)
        is Cell.Plain -> plain(v.text, k.text, weight)
        is Cell.Text -> {
            val c = if (v.tint.none) k.text else k.of(v.tint)
            val shown = buildAnnotatedString {
                withStyle(SpanStyle(color = c, fontWeight = if (v.emphasis) FontWeight.SemiBold else weight)) { append(v.text) }
                if (v.secondary.isNotEmpty()) withStyle(SpanStyle(color = k.muted, fontSize = size * 0.9f)) { append(" " + v.secondary) }
            }
            Text(shown, fontSize = size, textAlign = align, maxLines = maxLines, overflow = TextOverflow.Ellipsis)
        }
        is Cell.Num -> plain(v.text, if (v.tint.none) k.text else k.of(v.tint), weight)
        is Cell.Mono -> Text(
            v.text, color = k.text, fontSize = 12.sp, fontFamily = FontFamily.Monospace, maxLines = maxLines, overflow = TextOverflow.Ellipsis,
            modifier = Modifier.clip(RoundedCornerShape(4.dp)).background(k.tint).padding(horizontal = 5.dp, vertical = 1.dp),
        )
        is Cell.Muted -> plain(v.text, k.muted, FontWeight.Normal)
        is Cell.Badge -> Badge(v.badge)
        is Cell.Meter -> Meter(v.meter, barWidth = meterBar)
        is Cell.When -> plain(KitText.whenText(v.at, kit.now, v.relative), k.muted, FontWeight.Normal)
        is Cell.Link -> {
            val href = v.href
            Text(
                v.text, color = k.you, fontSize = size, fontWeight = weight, textAlign = align, maxLines = maxLines, overflow = TextOverflow.Ellipsis,
                modifier = if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier,
            )
        }
        is Cell.Icon -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            KIcon(v.icon, 16.dp, k.of(v.tint))
            if (v.text.isNotEmpty()) plain(v.text, k.text, weight)
        }
        is Cell.Avatar -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Avatar(v.text, 20.dp)
            plain(v.text, k.text, weight)
        }
        is Cell.Unknown -> plain(stringResource(R.string.kit_unknown_cell), k.muted, FontWeight.Normal)
    }
}

// ── timeline, tags, empty, buttons ──────────────────────────────────────

@Composable
internal fun TimelineBlock(b: Block.Timeline) {
    val kit = LocalKit.current
    val k = kit.colors
    if (b.items.isEmpty()) {
        EmptyBlock(b.empty.ifEmpty { stringResource(R.string.kit_timeline_empty) }, "", "clock", null, compact = true)
        return
    }
    Column(Modifier.fillMaxWidth()) {
        if (b.title.isNotEmpty()) SubTitle(b.title)
        b.items.forEachIndexed { i, e ->
            val c = k.of(e.tint)
            val last = i == b.items.lastIndex
            val href = e.href
            Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.width(22.dp).fillMaxHeight()) {
                    if (!last) {
                        Box(
                            Modifier.align(Alignment.TopCenter).padding(top = 23.dp).width(1.5.dp).fillMaxHeight().background(k.line),
                        )
                    }
                    Box(
                        Modifier.padding(top = 1.dp).size(22.dp).clip(CircleShape).background(k.mix(c, 0.14f))
                            .border(1.5.dp, c.copy(alpha = 0.4f), CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (e.icon.isNotEmpty()) KIcon(e.icon, 12.dp, c) else Box(Modifier.size(7.dp).clip(CircleShape).background(c))
                    }
                }
                Column(
                    Modifier.weight(1f).padding(bottom = if (last) 0.dp else 16.dp)
                        .then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier),
                ) {
                    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        KText(e.title, 13.5.sp, Modifier.weight(1f), weight = FontWeight.Medium)
                        KText(KitText.whenText(e.at, kit.now), 12.sp, color = k.muted, maxLines = 1)
                    }
                    if (e.text.isNotEmpty()) KText(e.text, 12.5.sp, Modifier.padding(top = 2.dp), color = k.text2)
                    if (e.meta.isNotEmpty()) KText(e.meta, 11.5.sp, color = k.muted)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun TagsBlock(b: Block.Tags) {
    val kit = LocalKit.current
    val k = kit.colors
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        if (b.title.isNotEmpty()) KText(b.title, 12.5.sp, Modifier.padding(end = 2.dp), color = k.muted)
        for (t in b.items) {
            val c = k.of(t.tint)
            val colored = !t.tint.none
            val (bg, fg) = when {
                t.on -> c to k.onC
                colored -> c.copy(alpha = 0.10f) to c
                else -> Color.Transparent to k.text2
            }
            val shape = RoundedCornerShape(8.dp)
            val href = t.href
            val act = t.action.isNotEmpty() && kit.canAct
            Row(
                Modifier.height(32.dp).clip(shape).background(bg)
                    .then(if (!t.on && !colored) Modifier.border(1.dp, k.lineStrong, shape) else Modifier)
                    .then(
                        when {
                            href != null -> Modifier.clickable { kit.onLink(href, false) }
                            act -> Modifier.clickable { kit.onAct(t.action, t.args, false) }
                            else -> Modifier
                        },
                    )
                    .padding(horizontal = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                if (t.icon.isNotEmpty()) KIcon(t.icon, 14.dp, fg)
                KText(t.text, 13.sp, color = fg, weight = FontWeight.Medium, maxLines = 1)
                t.count?.let { KText(it.raw, 11.sp, color = fg.copy(alpha = 0.75f)) }
            }
        }
    }
}

/** Rien à montrer (`.k-empty`) : une icône, un titre, un mot, un geste. */
@Composable
internal fun EmptyBlock(title: String, text: String, icon: String, action: KitButton?, compact: Boolean = false) {
    val k = LocalKit.current.colors
    Column(
        Modifier.fillMaxWidth().dashed(k.line).padding(horizontal = if (compact) 16.dp else 20.dp, vertical = if (compact) 22.dp else 44.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        val s = if (compact) 38.dp else 52.dp
        Box(Modifier.padding(bottom = 6.dp).size(s).clip(CircleShape).background(k.app.copy(alpha = 0.11f)), contentAlignment = Alignment.Center) {
            KIcon(icon.ifEmpty { "inbox" }, if (compact) 18.dp else 24.dp, k.app)
        }
        KText(title, if (compact) 13.5.sp else 15.sp, weight = FontWeight.SemiBold)
        if (text.isNotEmpty()) Text(text, color = k.muted, fontSize = 13.sp, textAlign = TextAlign.Center)
        if (action != null) Box(Modifier.padding(top = 10.dp)) { KitBtn(action) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ButtonsBlock(b: Block.Buttons) {
    val kit = LocalKit.current
    val shown = b.items.filter { AppsRules.offered(it, kit.canAct) }
    if (shown.isEmpty()) return
    val arrangement = when (b.align) {
        "end" -> Arrangement.spacedBy(8.dp, Alignment.End)
        "center" -> Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally)
        else -> Arrangement.spacedBy(8.dp)
    }
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = arrangement, verticalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        for (a in shown) KitBtn(a, modifier = if (b.align == "stretch") Modifier.weight(1f) else Modifier)
    }
}

/** Une courbe en trait fin, sous un chiffre (`.k-spark`). */
@Composable
internal fun Spark(values: List<Double>, color: Color, modifier: Modifier) {
    androidx.compose.foundation.Canvas(modifier) {
        if (values.isEmpty()) return@Canvas
        val lo0 = values.min()
        val hi0 = if (values.max() == lo0) lo0 + 1 else values.max()
        val lo = lo0 - (hi0 - lo0) * 0.12
        val hi = hi0 + (hi0 - lo0) * 0.12
        val pts = values.mapIndexed { i, v ->
            Offset(
                if (values.size < 2) size.width / 2 else i / (values.size - 1f) * size.width,
                ((1 - (v - lo) / (hi - lo)) * size.height).toFloat(),
            )
        }
        val line = androidx.compose.ui.graphics.Path().apply { pts.forEachIndexed { i, p -> if (i == 0) moveTo(p.x, p.y) else lineTo(p.x, p.y) } }
        val area = androidx.compose.ui.graphics.Path().apply {
            addPath(line)
            lineTo(size.width, size.height)
            lineTo(0f, size.height)
            close()
        }
        drawPath(area, color.copy(alpha = 0.13f))
        drawPath(
            line, color,
            style = androidx.compose.ui.graphics.drawscope.Stroke(
                1.8.dp.toPx(), cap = androidx.compose.ui.graphics.StrokeCap.Round, join = androidx.compose.ui.graphics.StrokeJoin.Round,
            ),
        )
    }
}

package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage
import coil3.compose.LocalPlatformContext
import coil3.request.ImageRequest
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.Block
import okhttp3.HttpUrl

/*
 * Les images du kit (ADR 0322) : une image, une galerie, et ce qui les charge. Une image d'un écran est toujours une
 * adresse de ce serveur, qui l'a allée chercher et vérifiée (`/api/moi/apps/<app>/image`, signée) : le chargeur
 * d'images de l'app la lit sous le jeton du téléphone, jamais chez un tiers (`AppsApi.image`). Tant qu'elle n'est pas
 * là, ou si elle ne se lit pas, un fond neutre.
 */

/** Une image d'un écran, chargée de ce serveur. */
@Composable
internal fun KitImage(url: HttpUrl, modifier: Modifier, scale: ContentScale, alt: String? = null) {
    val context = LocalPlatformContext.current
    val shown = url.toString()
    AsyncImage(
        model = remember(shown) { ImageRequest.Builder(context).data(shown).build() },
        contentDescription = alt,
        contentScale = scale,
        modifier = modifier,
    )
}

/** La forme d'une image : `wide` (16/10, le défaut), `square`, `portrait` (3/4), `banner` (3/1). */
private fun ratioOf(r: String): Float = when (r) {
    "square" -> 1f
    "portrait" -> 3f / 4f
    "banner" -> 3f
    else -> 16f / 10f
}

@Composable
internal fun ImageBlock(b: Block.Image) {
    val kit = LocalKit.current
    val k = kit.colors
    val href = b.href
    Column(Modifier.fillMaxWidth()) {
        Box(
            Modifier.fillMaxWidth().heightIn(max = if (b.ratio == "banner") 240.dp else 380.dp).aspectRatio(ratioOf(b.ratio))
                .clip(RoundedCornerShape(16.dp)).background(k.tint)
                .then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier),
        ) {
            kit.image(b.src)?.let { KitImage(it, Modifier.matchParentSize(), if (b.fit == "contain") ContentScale.Fit else ContentScale.Crop, b.alt.ifEmpty { null }) }
        }
        if (b.caption.isNotEmpty()) KText(b.caption, 12.sp, Modifier.padding(top = 6.dp), color = k.muted)
    }
}

@Composable
internal fun GalleryBlock(b: Block.Gallery) {
    val kit = LocalKit.current
    val k = kit.colors
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val cols = AppsRules.galleryColumns(b.columns, b.min, maxWidth.value.toInt())
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            for (row in b.items.chunked(cols)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    for (g in row) {
                        val href = g.href
                        Column(Modifier.weight(1f).then(if (href != null) Modifier.clickable { kit.onLink(href, false) } else Modifier)) {
                            Box(Modifier.fillMaxWidth().aspectRatio(ratioOf(b.ratio)).clip(RoundedCornerShape(16.dp)).background(k.tint)) {
                                kit.image(g.src)?.let { KitImage(it, Modifier.matchParentSize(), ContentScale.Crop, g.title.ifEmpty { null }) }
                                g.badge?.let { Box(Modifier.align(Alignment.TopStart).padding(8.dp)) { Badge(it, onImage = true) } }
                            }
                            if (g.title.isNotEmpty()) KText(g.title, 13.5.sp, Modifier.padding(top = 6.dp), weight = FontWeight.SemiBold, maxLines = 1)
                            if (g.subtitle.isNotEmpty()) KText(g.subtitle, 12.sp, color = k.muted, maxLines = 1)
                        }
                    }
                    repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

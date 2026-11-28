package fr.qwartz.mika.ui.apps

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.SnapshotStateMap
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.apps.AppsRules
import fr.qwartz.mika.data.moi.apps.Block
import fr.qwartz.mika.data.moi.apps.ScreenAction
import fr.qwartz.mika.data.moi.apps.ScreenField
import fr.qwartz.mika.data.moi.apps.ScreenParam
import fr.qwartz.mika.ui.shell.MIcon
import kotlinx.serialization.json.JsonObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

/*
 * Les formulaires du kit (ADR 0322) : les champs d'une action déclarée au manifeste, posés dans l'écran (le bloc
 * `form`) ou en feuille (un geste qui demande son formulaire, ses champs requis, ou une confirmation), avec les champs du
 * téléphone ; et la barre des filtres d'un écran (ses paramètres). Ce qu'ils envoient se décide dans `AppsRules`.
 */

/** Ce qu'on tape dans un formulaire : un texte par champ (vrai/faux : « 1 » ou vide), et les refus par champ. Il tient à
 *  une rotation, et à une relecture de l'écran (une saisie en cours ne se perd pas). */
internal class FormState(val texts: SnapshotStateMap<String, String>, val errors: SnapshotStateMap<String, String>) {
    fun set(key: String, value: String) {
        texts[key] = value
        errors.remove(key)
    }
}

private val FormSaver = Saver<FormState, Map<String, String>>(
    save = { HashMap(it.texts) },
    restore = { saved -> FormState(mutableStateMapOf<String, String>().apply { putAll(saved) }, mutableStateMapOf()) },
)

/** L'état d'un formulaire, prérempli : la valeur préparée par l'écran ([given]), sinon le défaut de chaque champ. */
@Composable
internal fun rememberForm(key: String, fields: List<ScreenField>, vararg given: JsonObject): FormState =
    rememberSaveable(key, saver = FormSaver) {
        FormState(
            mutableStateMapOf<String, String>().apply { for (f in fields) put(f.key, AppsRules.initialText(f, *given)) },
            mutableStateMapOf(),
        )
    }

/** Les champs d'une action, avec l'intertitre de leurs groupes ; [inline] : sans libellé (il passe en exemple). */
@Composable
internal fun FormFields(fields: List<ScreenField>, state: FormState, inline: Boolean = false) {
    val k = LocalKit.current.colors
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(if (inline) 10.dp else 12.dp)) {
        for ((head, f) in AppsRules.grouped(fields)) {
            if (head.isNotEmpty()) {
                Column(Modifier.fillMaxWidth().padding(top = 6.dp)) {
                    KText(head.uppercase(), 12.sp, Modifier.padding(bottom = 6.dp), color = k.muted, weight = FontWeight.SemiBold)
                    HorizontalDivider(color = k.line)
                }
            }
            Field(f, state, inline)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
private fun Field(f: ScreenField, state: FormState, inline: Boolean) {
    val k = LocalKit.current.colors
    val value = state.texts[f.key].orEmpty()
    val error = state.errors[f.key]
    if (f.type == "bool") {
        Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Switch(checked = value == "1", onCheckedChange = { state.set(f.key, if (it) "1" else "") })
            KText(f.label, 14.sp, Modifier.weight(1f), weight = FontWeight.Medium)
        }
        if (f.description.isNotEmpty()) KText(f.description, 11.5.sp, color = k.muted)
        return
    }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(5.dp)) {
        if (!inline) {
            Row {
                KText(f.label, 13.sp, color = k.text2, weight = FontWeight.Medium)
                if (f.required) KText(" *", 13.sp, color = k.danger)
            }
        }
        val placeholder = f.placeholder.ifEmpty { if (inline) f.label else if (f.type == "lines") stringResource(R.string.kit_lines_hint) else "" }
        when {
            AppsRules.segmented(f) -> Segmented(f, value) { state.set(f.key, it) }
            f.type == "select" -> SelectField(f, value, placeholder, error) { state.set(f.key, it) }
            f.type == "date" -> DateField(value, error) { state.set(f.key, it) }
            else -> OutlinedTextField(
                value = value,
                onValueChange = { v -> state.set(f.key, if (f.maxLength > 0) v.take(f.maxLength) else v) },
                placeholder = if (placeholder.isNotEmpty()) {
                    { Text(placeholder) }
                } else {
                    null
                },
                singleLine = f.type != "textarea" && f.type != "lines",
                minLines = when (f.type) {
                    "lines" -> 4
                    "textarea" -> 3
                    else -> 1
                },
                isError = error != null,
                keyboardOptions = KeyboardOptions(
                    keyboardType = when (f.type) {
                        "int" -> KeyboardType.Number
                        "number" -> KeyboardType.Decimal
                        "email" -> KeyboardType.Email
                        "url" -> KeyboardType.Uri
                        else -> KeyboardType.Text
                    },
                ),
                trailingIcon = if (f.unit.isNotEmpty()) {
                    {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.width(1.dp).height(48.dp).background(k.line))
                            KText(f.unit, 13.sp, Modifier.padding(horizontal = 14.dp), color = k.muted)
                        }
                    }
                } else {
                    null
                },
                shape = RoundedCornerShape(8.dp),
                colors = OutlinedTextFieldDefaults.colors(unfocusedBorderColor = k.lineStrong, focusedContainerColor = k.bg, unfocusedContainerColor = k.bg),
                modifier = Modifier.fillMaxWidth(),
            )
        }
        when {
            error != null -> KText(error, 11.5.sp, color = k.danger)
            f.description.isNotEmpty() -> KText(f.description, 11.5.sp, color = k.muted)
        }
    }
}

/** Un choix de quatre au plus, en segments (`.k-seg`). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Segmented(f: ScreenField, value: String, onChoose: (String) -> Unit) {
    val k = LocalKit.current.colors
    val scheme = MaterialTheme.colorScheme
    FlowRow(
        Modifier.border(1.dp, k.lineStrong, RoundedCornerShape(20.dp)).padding(3.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        for ((v, label) in f.choices) {
            val on = v == value
            Box(
                Modifier.height(34.dp).clip(RoundedCornerShape(16.dp)).background(if (on) scheme.secondaryContainer else Color.Transparent)
                    .clickable { onChoose(v) }.padding(horizontal = 14.dp),
                contentAlignment = Alignment.Center,
            ) {
                KText(label, 14.sp, color = if (on) scheme.onSecondaryContainer else k.text2, weight = if (on) FontWeight.SemiBold else FontWeight.Normal, maxLines = 1)
            }
        }
    }
}

/** Un choix de plus de quatre : une liste déroulante (un vide en tête si le champ n'est pas requis). */
@Composable
private fun SelectField(f: ScreenField, value: String, placeholder: String, error: String?, onChoose: (String) -> Unit) {
    val k = LocalKit.current.colors
    var open by remember { mutableStateOf(false) }
    val shown = f.choices.firstOrNull { it.first == value }?.second ?: value
    Box(Modifier.fillMaxWidth()) {
        OutlinedTextField(
            value = shown,
            onValueChange = {},
            readOnly = true,
            placeholder = if (placeholder.isNotEmpty()) {
                { Text(placeholder) }
            } else {
                null
            },
            trailingIcon = { MIcon(R.drawable.ic_m_chev_down, null, size = 18.dp) },
            isError = error != null,
            singleLine = true,
            shape = RoundedCornerShape(8.dp),
            colors = OutlinedTextFieldDefaults.colors(unfocusedBorderColor = k.lineStrong, focusedContainerColor = k.bg, unfocusedContainerColor = k.bg),
            modifier = Modifier.fillMaxWidth(),
        )
        Box(Modifier.matchParentSize().clickable { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            if (!f.required) DropdownMenuItem(text = { Text("—") }, onClick = { open = false; onChoose("") })
            for ((v, label) in f.choices) DropdownMenuItem(text = { Text(label) }, onClick = { open = false; onChoose(v) })
        }
    }
}

/** Un jour : `jj/mm/aaaa` à l'écran, `AAAA-MM-JJ` à l'app ; il se choisit dans le calendrier du téléphone. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DateField(value: String, error: String?, onChoose: (String) -> Unit) {
    val k = LocalKit.current.colors
    var picking by remember { mutableStateOf(false) }
    val pick = stringResource(R.string.kit_date_pick)
    Box(Modifier.fillMaxWidth()) {
        OutlinedTextField(
            value = AppsRules.dayShown(value),
            onValueChange = {},
            readOnly = true,
            placeholder = { Text(stringResource(R.string.kit_date_placeholder)) },
            trailingIcon = { MIcon(R.drawable.ic_m_calendar, null, size = 20.dp) },
            isError = error != null,
            singleLine = true,
            shape = RoundedCornerShape(8.dp),
            colors = OutlinedTextFieldDefaults.colors(unfocusedBorderColor = k.lineStrong, focusedContainerColor = k.bg, unfocusedContainerColor = k.bg),
            modifier = Modifier.fillMaxWidth(),
        )
        Box(Modifier.matchParentSize().clickable { picking = true }.semantics { contentDescription = pick })
    }
    if (picking) {
        val initial = runCatching { LocalDate.parse(value).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli() }.getOrNull()
        val picker = rememberDatePickerState(initialSelectedDateMillis = initial)
        DatePickerDialog(
            onDismissRequest = { picking = false },
            confirmButton = {
                TextButton(onClick = {
                    picking = false
                    picker.selectedDateMillis?.let { onChoose(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate().toString()) }
                }) { Text(stringResource(R.string.kit_ok)) }
            },
            dismissButton = {
                TextButton(onClick = {
                    picking = false
                    onChoose("")
                }) { Text(stringResource(R.string.kit_date_clear)) }
            },
        ) { DatePicker(picker) }
    }
}

/** La confirmation d'une action dangereuse : la case à cocher, son texte (`.k-field.confirm`). */
@Composable
internal fun ConfirmBox(text: String, checked: Boolean, error: Boolean, onChange: (Boolean) -> Unit) {
    val k = LocalKit.current.colors
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(k.danger.copy(alpha = 0.07f))
            .then(if (error) Modifier.border(1.dp, k.danger, RoundedCornerShape(8.dp)) else Modifier)
            .clickable { onChange(!checked) }.padding(horizontal = 6.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(checked = checked, onCheckedChange = onChange, colors = CheckboxDefaults.colors(checkedColor = k.danger))
        KText(text, 14.sp, Modifier.weight(1f), weight = FontWeight.Medium)
    }
}

/** Le bouton qui envoie un formulaire : l'indigo de l'app Android, ou rouge pour une action dangereuse. */
@Composable
internal fun SubmitButton(def: ScreenAction, label: String, busy: Boolean, onClick: () -> Unit) {
    val k = LocalKit.current.colors
    val bg = if (def.danger) k.danger else k.you
    val fg = if (def.danger) Color.White else k.onYou
    Surface(onClick = onClick, enabled = !busy, shape = RoundedCornerShape(20.dp), color = bg, contentColor = fg) {
        Row(Modifier.height(40.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (def.icon.isNotEmpty()) KIcon(def.icon, 16.dp, fg)
            KText(label, 13.5.sp, color = fg, weight = FontWeight.Medium, maxLines = 1)
        }
    }
}

/** « Annuler » au pied d'une feuille. */
@Composable
internal fun CancelButton(onClick: () -> Unit) {
    val k = LocalKit.current.colors
    Surface(onClick = onClick, shape = RoundedCornerShape(20.dp), color = Color.Transparent, border = BorderStroke(1.dp, k.lineStrong)) {
        Box(Modifier.height(40.dp).padding(horizontal = 16.dp), contentAlignment = Alignment.Center) {
            KText(stringResource(R.string.cancel), 13.5.sp, color = k.you, weight = FontWeight.Medium)
        }
    }
}

/** Le bloc `form` : le formulaire d'une action de l'écran, posé dans l'écran ; il se vide quand le geste a abouti. */
@Composable
internal fun FormBlock(b: Block.Form) {
    val kit = LocalKit.current
    val k = kit.colors
    val def = kit.actions[b.action] ?: return
    if (!kit.canAct) return
    val shown = AppsRules.asked(def.fields, b.args) // ce que le bloc fixe ne se redemande pas
    val state = rememberForm("form|${b.action}|${b.title}", shown, b.initial)
    val inline = b.layout == "inline"
    val required = stringResource(R.string.kit_required)
    val frame = if (LocalInCard.current) Modifier else Modifier.kitCard(k).padding(if (inline) 10.dp else 16.dp)
    Column(Modifier.fillMaxWidth().then(frame), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        if (b.title.isNotEmpty()) KText(b.title, 14.sp, weight = FontWeight.SemiBold)
        FormFields(shown, state, inline)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            SubmitButton(def, b.submit.ifEmpty { def.submit.ifEmpty { def.label } }, kit.busy(b.action)) {
                val missing = AppsRules.missing(shown, state.texts)
                if (missing.isNotEmpty()) {
                    for (m in missing) state.errors[m] = required
                } else {
                    kit.onSubmit(
                        b.action,
                        AppsRules.formValues(shown, state.texts, b.args),
                        { refused -> state.errors.putAll(refused) },
                        { for (f in shown) state.texts[f.key] = AppsRules.initialText(f, b.initial) },
                    )
                }
            }
        }
    }
}

// ── La barre des filtres ────────────────────────────────────────────────

/**
 * Les paramètres d'un écran, sur un téléphone : la recherche sur sa ligne, le reste en puces sur une rangée qui défile,
 * « Effacer » en tête dès qu'un filtre est posé. [values] : ce que l'écran porte ; [onChange] : un filtre changé
 * ([typing] : une recherche qu'on tape, relue après une pause).
 */
@Composable
internal fun FilterBarView(params: List<ScreenParam>, values: Map<String, String>, onChange: (key: String, value: String, typing: Boolean) -> Unit, onClear: () -> Unit) {
    if (params.isEmpty()) return
    val k = LocalKit.current.colors
    val bar = AppsRules.filters(params, values)
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (p in bar.searches) SearchPill(p, AppsRules.current(p, values)) { onChange(p.key, it, true) }
        if (bar.chips.isNotEmpty()) {
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (bar.active > 0) {
                    FilterChipBox(on = false, dashed = true, onClick = onClear) {
                        KIcon("x", 14.dp, k.muted)
                        KText(if (bar.active > 1) stringResource(R.string.kit_filter_clear_n, bar.active) else stringResource(R.string.kit_filter_clear), 13.sp, color = k.muted, maxLines = 1)
                    }
                }
                for (p in bar.chips) FilterChip(p, AppsRules.current(p, values)) { onChange(p.key, it, false) }
            }
        }
    }
}

@Composable
private fun SearchPill(p: ScreenParam, value: String, onType: (String) -> Unit) {
    val k = LocalKit.current.colors
    val scheme = MaterialTheme.colorScheme
    var text by remember(p.key) { mutableStateOf(value) }
    Row(
        Modifier.padding(horizontal = 16.dp).fillMaxWidth().height(48.dp).clip(RoundedCornerShape(24.dp)).background(scheme.surfaceContainer).padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        MIcon(R.drawable.ic_m_search, null, size = 18.dp, tint = k.muted)
        BasicTextField(
            value = text,
            onValueChange = {
                text = it
                onType(it)
            },
            singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { onType(text) }),
            textStyle = TextStyle(color = k.text, fontSize = 15.sp),
            cursorBrush = SolidColor(k.you),
            modifier = Modifier.weight(1f).semantics { contentDescription = p.label },
            decorationBox = { inner ->
                Box(contentAlignment = Alignment.CenterStart) {
                    if (text.isEmpty()) Text(p.label, color = k.muted, fontSize = 15.sp, maxLines = 1)
                    inner()
                }
            },
        )
        if (text.isNotEmpty()) {
            Box(Modifier.size(32.dp).clip(RoundedCornerShape(16.dp)).clickable { text = ""; onType("") }, contentAlignment = Alignment.Center) {
                MIcon(R.drawable.ic_m_x, null, size = 16.dp, tint = k.muted)
            }
        }
    }
}

/** Une puce de filtre (`.k-fchip`) : un filet, ou le fond du conteneur secondaire quand elle est posée. */
@Composable
private fun FilterChipBox(on: Boolean, dashed: Boolean = false, onClick: () -> Unit, content: @Composable () -> Unit) {
    val k = LocalKit.current.colors
    val scheme = MaterialTheme.colorScheme
    val shape = RoundedCornerShape(8.dp)
    Row(
        Modifier.height(32.dp).clip(shape)
            .then(
                when {
                    on -> Modifier.background(scheme.secondaryContainer)
                    dashed -> Modifier.dashed(k.lineStrong, 8.dp)
                    else -> Modifier.border(1.dp, k.lineStrong, shape)
                },
            )
            .clickable(onClick = onClick).padding(horizontal = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp),
    ) { content() }
}

@Composable
private fun FilterChip(p: ScreenParam, value: String, onChoose: (String) -> Unit) {
    val k = LocalKit.current.colors
    val scheme = MaterialTheme.colorScheme
    val on = value.isNotEmpty()
    val fg = if (on) scheme.onSecondaryContainer else k.text2
    val weight = if (on) FontWeight.SemiBold else FontWeight.Medium
    when (p.kind) {
        "bool" -> FilterChipBox(on = value == "1", onClick = { onChoose(if (value == "1") "" else "1") }) {
            if (value == "1") KIcon("check", 14.dp, fg)
            KText(p.label, 13.sp, color = fg, weight = weight, maxLines = 1)
        }
        "int" -> {
            var text by remember(p.key, value) { mutableStateOf(value) }
            FilterChipBox(on = value.isNotEmpty(), onClick = {}) {
                KText(p.label, 13.sp, color = fg, weight = weight, maxLines = 1)
                BasicTextField(
                    value = text,
                    onValueChange = { v -> text = v.filter { it.isDigit() || it == '-' }.take(12) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { onChoose(text) }),
                    textStyle = TextStyle(color = k.text, fontSize = 13.sp, textAlign = TextAlign.End),
                    cursorBrush = SolidColor(k.you),
                    modifier = Modifier.width(46.dp).semantics { contentDescription = p.label },
                )
            }
        }
        else -> {
            var open by remember { mutableStateOf(false) }
            Box {
                FilterChipBox(on = value.isNotEmpty(), onClick = { open = true }) {
                    KText(AppsRules.chipLabel(p, value), 13.sp, color = fg, weight = weight, maxLines = 1)
                    KIcon("chev-down", 14.dp, fg)
                }
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    DropdownMenuItem(text = { Text(stringResource(R.string.kit_filter_all)) }, onClick = { open = false; onChoose("") })
                    for ((v, label) in p.choices) {
                        DropdownMenuItem(
                            text = { Text(label, fontWeight = if (v == value) FontWeight.SemiBold else null) },
                            leadingIcon = if (v == value) {
                                { MIcon(R.drawable.ic_m_check, null, size = 18.dp) }
                            } else {
                                null
                            },
                            onClick = { open = false; onChoose(v) },
                        )
                    }
                }
            }
        }
    }
}

package fr.qwartz.mika.ui.apps

import androidx.annotation.DrawableRes
import fr.qwartz.mika.R

/**
 * Les icônes qu'une app de la Forge peut nommer (ADR 0322, `KitSets.ICONS`, 135 noms) et leur vecteur, tirés du
 * sprite de la maquette par `tools/icones.py`. Écrites une à une, jamais cherchées par leur nom à l'exécution : la
 * construction minifiée garde ainsi chaque vecteur. Un nom inconnu (un serveur plus récent) : `null`, l'écran se passe
 * d'icône. `AppIconsTest` vérifie que le jeu fermé y est tout entier.
 */
internal object AppIcons {
    private val BY_NAME: Map<String, Int> = mapOf(
        // celles du kit
        "apps" to R.drawable.ic_m_apps, "home" to R.drawable.ic_m_home, "list" to R.drawable.ic_m_list,
        "list-check" to R.drawable.ic_m_list_check, "layout" to R.drawable.ic_m_layout,
        "columns" to R.drawable.ic_m_columns, "table" to R.drawable.ic_m_table, "layers" to R.drawable.ic_m_layers,
        "cart" to R.drawable.ic_m_cart, "bag" to R.drawable.ic_m_bag, "package" to R.drawable.ic_m_package,
        "wallet" to R.drawable.ic_m_wallet, "card" to R.drawable.ic_m_card, "euro" to R.drawable.ic_m_euro,
        "percent" to R.drawable.ic_m_percent, "receipt" to R.drawable.ic_m_receipt,
        "chart-bar" to R.drawable.ic_m_chart_bar, "chart-line" to R.drawable.ic_m_chart_line,
        "chart-pie" to R.drawable.ic_m_chart_pie, "trend-up" to R.drawable.ic_m_trend_up,
        "trend-down" to R.drawable.ic_m_trend_down, "arrow-up" to R.drawable.ic_m_arrow_up,
        "arrow-down" to R.drawable.ic_m_arrow_down, "arrow-right" to R.drawable.ic_m_arrow_right,
        "activity" to R.drawable.ic_m_activity, "heart-pulse" to R.drawable.ic_m_heart_pulse,
        "dumbbell" to R.drawable.ic_m_dumbbell, "footprints" to R.drawable.ic_m_footprints,
        "scale" to R.drawable.ic_m_scale, "pill" to R.drawable.ic_m_pill, "bed" to R.drawable.ic_m_bed,
        "timer" to R.drawable.ic_m_timer, "hourglass" to R.drawable.ic_m_hourglass,
        "target" to R.drawable.ic_m_target, "trophy" to R.drawable.ic_m_trophy, "flame" to R.drawable.ic_m_flame,
        "leaf" to R.drawable.ic_m_leaf, "droplet" to R.drawable.ic_m_droplet, "cloud" to R.drawable.ic_m_cloud,
        "cloud-rain" to R.drawable.ic_m_cloud_rain, "thermometer" to R.drawable.ic_m_thermometer,
        "mountain" to R.drawable.ic_m_mountain, "compass" to R.drawable.ic_m_compass,
        "plane" to R.drawable.ic_m_plane, "car" to R.drawable.ic_m_car, "bike" to R.drawable.ic_m_bike,
        "building" to R.drawable.ic_m_building, "gift" to R.drawable.ic_m_gift, "coffee" to R.drawable.ic_m_coffee,
        "utensils" to R.drawable.ic_m_utensils, "music" to R.drawable.ic_m_music, "film" to R.drawable.ic_m_film,
        "play" to R.drawable.ic_m_play, "tv" to R.drawable.ic_m_tv, "gamepad" to R.drawable.ic_m_gamepad,
        "camera" to R.drawable.ic_m_camera, "headphones" to R.drawable.ic_m_headphones,
        "newspaper" to R.drawable.ic_m_newspaper, "rss" to R.drawable.ic_m_rss,
        "megaphone" to R.drawable.ic_m_megaphone, "bulb" to R.drawable.ic_m_bulb, "wrench" to R.drawable.ic_m_wrench,
        "puzzle" to R.drawable.ic_m_puzzle, "palette" to R.drawable.ic_m_palette, "type" to R.drawable.ic_m_type,
        "sliders" to R.drawable.ic_m_sliders, "cursor" to R.drawable.ic_m_cursor, "form" to R.drawable.ic_m_form,
        "bookmark" to R.drawable.ic_m_bookmark, "flag" to R.drawable.ic_m_flag, "hash" to R.drawable.ic_m_hash,
        "check-circle" to R.drawable.ic_m_check_circle, "plus-circle" to R.drawable.ic_m_plus_circle,
        "x-circle" to R.drawable.ic_m_x_circle, "circle" to R.drawable.ic_m_circle, "paw" to R.drawable.ic_m_paw,
        "tree" to R.drawable.ic_m_tree, "grad-cap" to R.drawable.ic_m_grad_cap,
        "briefcase" to R.drawable.ic_m_briefcase, "basket" to R.drawable.ic_m_basket,
        "recycle" to R.drawable.ic_m_recycle,
        // celles du cadre
        "star" to R.drawable.ic_m_star, "heart" to R.drawable.ic_m_heart, "bell" to R.drawable.ic_m_bell,
        "calendar" to R.drawable.ic_m_calendar, "clock" to R.drawable.ic_m_clock, "pin" to R.drawable.ic_m_pin,
        "map" to R.drawable.ic_m_map, "user" to R.drawable.ic_m_user, "users" to R.drawable.ic_m_users,
        "tag" to R.drawable.ic_m_tag, "folder" to R.drawable.ic_m_folder, "file" to R.drawable.ic_m_file,
        "image" to R.drawable.ic_m_image, "link" to R.drawable.ic_m_link, "external" to R.drawable.ic_m_external,
        "search" to R.drawable.ic_m_search, "filter" to R.drawable.ic_m_filter, "refresh" to R.drawable.ic_m_refresh,
        "download" to R.drawable.ic_m_download, "upload" to R.drawable.ic_m_upload, "pen" to R.drawable.ic_m_pen,
        "trash" to R.drawable.ic_m_trash, "copy" to R.drawable.ic_m_copy, "check" to R.drawable.ic_m_check,
        "x" to R.drawable.ic_m_x, "plus" to R.drawable.ic_m_plus, "minus" to R.drawable.ic_m_minus,
        "lock" to R.drawable.ic_m_lock, "shield" to R.drawable.ic_m_shield, "key" to R.drawable.ic_m_key,
        "globe" to R.drawable.ic_m_globe, "server" to R.drawable.ic_m_server, "plug" to R.drawable.ic_m_plug,
        "sparkle" to R.drawable.ic_m_sparkle, "bolt" to R.drawable.ic_m_bolt, "book" to R.drawable.ic_m_book,
        "code" to R.drawable.ic_m_code, "terminal" to R.drawable.ic_m_terminal, "mail" to R.drawable.ic_m_mail,
        "chat" to R.drawable.ic_m_chat, "phone" to R.drawable.ic_m_phone, "eye" to R.drawable.ic_m_eye,
        "info" to R.drawable.ic_m_info, "alert" to R.drawable.ic_m_alert, "smile" to R.drawable.ic_m_smile,
        "sun" to R.drawable.ic_m_sun, "moon" to R.drawable.ic_m_moon, "archive" to R.drawable.ic_m_archive,
        "inbox" to R.drawable.ic_m_inbox, "send" to R.drawable.ic_m_send, "video" to R.drawable.ic_m_video,
        "repeat" to R.drawable.ic_m_repeat, "settings" to R.drawable.ic_m_settings, "tools" to R.drawable.ic_m_tools,
    )

    val names: Set<String> get() = BY_NAME.keys

    @DrawableRes
    fun of(name: String): Int? = BY_NAME[name]
}

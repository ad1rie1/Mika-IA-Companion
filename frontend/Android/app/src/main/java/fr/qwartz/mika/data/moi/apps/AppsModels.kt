package fr.qwartz.mika.data.moi.apps

import kotlinx.serialization.Serializable

/*
 * La liste des apps dans l'API par personne (`backend/docs/protocole-moi/apps.md`, `GET /api/moi/apps`, code
 * `app/domains/forge/api.py`, ADR 0322) : les apps de la Forge qui ont des écrans et que tu peux ouvrir. Chaque champ a
 * son défaut : `MikaJson` ignore ce qu'il ne connaît pas. L'écran d'une app, lui, se lit par `KitDecoder` (le kit).
 */

/** Les états d'une app : elle tourne, éteinte, mise de côté, en panne ; seule la première rend ses écrans. */
object AppStates {
    const val OK = "ok"
    const val DISABLED = "disabled"
    const val HELD = "held"
    const val BROKEN = "broken"
}

/** Un écran d'une app dans la liste : ceux qui ont un [parent] sont des écrans de détail, hors de la navigation ;
 *  [group] : sa famille dans le menu de l'app. */
@Serializable
data class AppScreenRef(
    val key: String = "",
    val label: String = "",
    val icon: String = "",
    val parent: String = "",
    val group: String = "",
) {
    val detail: Boolean get() = parent.isNotEmpty()
}

@Serializable
data class AppProject(val id: Int = 0, val title: String = "")

@Serializable
data class AppCan(val act: Boolean = false)

/** Une app que tu peux ouvrir. [owner] : le prénom de qui elle est, quand ce n'est pas toi. */
@Serializable
data class AppItem(
    val name: String = "",
    val title: String = "",
    val description: String = "",
    val icon: String = "apps",
    val color: String = "indigo",
    val nav: String = KitSets.NAV_TABS,
    val first: String = "",
    val screens: List<AppScreenRef> = emptyList(),
    val mine: Boolean = false,
    val owner: String = "",
    val project: AppProject? = null,
    val can: AppCan = AppCan(),
    val state: String = AppStates.OK,
    val why: String = "",
    val version: Int = 0,
) {
    val running: Boolean get() = state == AppStates.OK

    fun screen(key: String): AppScreenRef? = screens.firstOrNull { it.key == key }
}

/** `GET /api/moi/apps` : les tiennes d'abord, puis celles qu'on t'ouvre. */
@Serializable
data class AppsList(val items: List<AppItem> = emptyList())

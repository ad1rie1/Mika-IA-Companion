package fr.qwartz.mika.car

import androidx.annotation.DrawableRes
import androidx.car.app.navigation.model.Maneuver
import fr.qwartz.mika.R
import fr.qwartz.mika.data.moi.carte.Step

/** Les dessins des lignes et des boutons de la voiture. */
internal enum class CarGlyph(@param:DrawableRes val res: Int) {
    FLAG(R.drawable.ic_m_flag),
    LOCATE(R.drawable.ic_m_locate),
    SPARKLE(R.drawable.ic_m_sparkle),
    ROUTE(R.drawable.ic_m_route),
    COMPASS(R.drawable.ic_m_compass),
    SEARCH(R.drawable.ic_m_search),
    FOOD(R.drawable.ic_m_utensils),
    CAR(R.drawable.ic_m_car),
    BED(R.drawable.ic_m_bed),
    EYE(R.drawable.ic_m_eye),
    CART(R.drawable.ic_m_cart),
    HEALTH(R.drawable.ic_m_heart_pulse),
    TREE(R.drawable.ic_m_tree),
    STAR(R.drawable.ic_m_star_fill),
    CLOCK(R.drawable.ic_m_clock),
    PIN(R.drawable.ic_m_pin),
    PHONE(R.drawable.ic_m_phone),
    HISTORY(R.drawable.ic_m_history),
    BOLT(R.drawable.ic_m_bolt),
    REFRESH(R.drawable.ic_m_refresh),
    PLUS(R.drawable.ic_m_plus),
    MINUS(R.drawable.ic_m_minus),
    CLOSE(R.drawable.ic_m_x),
    PAN(R.drawable.ic_v_pan),
    OVERVIEW(R.drawable.ic_v_ensemble),
    SOUND(R.drawable.ic_v_son),
    MUTED(R.drawable.ic_v_son_coupe),
}

/** Une manœuvre pour l'hôte : son dessin, et sa sorte (ce que montre l'écran derrière le volant). */
internal data class CarManeuver(@param:DrawableRes val icon: Int, val type: Int, val exit: Int = 0) {
    fun build(icon: androidx.car.app.model.CarIcon): Maneuver =
        Maneuver.Builder(type).setIcon(icon).apply { if (exit > 0) setRoundaboutExitNumber(exit) }.build()

    companion object {
        /** Une sorte que l'app ne connaît pas (un serveur plus récent) : tout droit, sans rien inventer. */
        fun of(step: Step): CarManeuver = when (step.kind) {
            "start" -> CarManeuver(R.drawable.ic_v_tout_droit, Maneuver.TYPE_DEPART)
            "arrive" -> CarManeuver(R.drawable.ic_m_flag, Maneuver.TYPE_DESTINATION)
            "arrive_right" -> CarManeuver(R.drawable.ic_m_flag, Maneuver.TYPE_DESTINATION_RIGHT)
            "arrive_left" -> CarManeuver(R.drawable.ic_m_flag, Maneuver.TYPE_DESTINATION_LEFT)
            "slight_right" -> CarManeuver(R.drawable.ic_v_droite_leger, Maneuver.TYPE_TURN_SLIGHT_RIGHT)
            "right" -> CarManeuver(R.drawable.ic_v_droite, Maneuver.TYPE_TURN_NORMAL_RIGHT)
            "sharp_right" -> CarManeuver(R.drawable.ic_v_droite_serree, Maneuver.TYPE_TURN_SHARP_RIGHT)
            "slight_left" -> CarManeuver(R.drawable.ic_v_gauche_leger, Maneuver.TYPE_TURN_SLIGHT_LEFT)
            "left" -> CarManeuver(R.drawable.ic_v_gauche, Maneuver.TYPE_TURN_NORMAL_LEFT)
            "sharp_left" -> CarManeuver(R.drawable.ic_v_gauche_serree, Maneuver.TYPE_TURN_SHARP_LEFT)
            "uturn_right" -> CarManeuver(R.drawable.ic_v_demi_tour_droite, Maneuver.TYPE_U_TURN_RIGHT)
            "uturn_left" -> CarManeuver(R.drawable.ic_v_demi_tour_gauche, Maneuver.TYPE_U_TURN_LEFT)
            "ramp" -> CarManeuver(R.drawable.ic_v_tout_droit, Maneuver.TYPE_STRAIGHT)
            "ramp_right" -> CarManeuver(R.drawable.ic_v_sortie, Maneuver.TYPE_ON_RAMP_SLIGHT_RIGHT)
            "ramp_left" -> CarManeuver(R.drawable.ic_v_sortie_gauche, Maneuver.TYPE_ON_RAMP_SLIGHT_LEFT)
            "exit_right" -> CarManeuver(R.drawable.ic_v_sortie, Maneuver.TYPE_OFF_RAMP_SLIGHT_RIGHT)
            "exit_left" -> CarManeuver(R.drawable.ic_v_sortie_gauche, Maneuver.TYPE_OFF_RAMP_SLIGHT_LEFT)
            "keep_right" -> CarManeuver(R.drawable.ic_v_fourche_droite, Maneuver.TYPE_KEEP_RIGHT)
            "keep_left" -> CarManeuver(R.drawable.ic_v_fourche_gauche, Maneuver.TYPE_KEEP_LEFT)
            "merge" -> CarManeuver(R.drawable.ic_v_insertion, Maneuver.TYPE_MERGE_SIDE_UNSPECIFIED)
            "merge_right" -> CarManeuver(R.drawable.ic_v_insertion, Maneuver.TYPE_MERGE_RIGHT)
            "merge_left" -> CarManeuver(R.drawable.ic_v_insertion, Maneuver.TYPE_MERGE_LEFT)
            "roundabout" -> if (step.roundaboutExit > 0) {
                CarManeuver(R.drawable.ic_v_rondpoint, Maneuver.TYPE_ROUNDABOUT_ENTER_AND_EXIT_CCW, step.roundaboutExit)
            } else {
                CarManeuver(R.drawable.ic_v_rondpoint, Maneuver.TYPE_ROUNDABOUT_ENTER_CCW)
            }
            "roundabout_exit" -> CarManeuver(R.drawable.ic_v_rondpoint, Maneuver.TYPE_ROUNDABOUT_EXIT_CCW)
            "ferry" -> CarManeuver(R.drawable.ic_v_bac, Maneuver.TYPE_FERRY_BOAT)
            else -> CarManeuver(R.drawable.ic_v_tout_droit, Maneuver.TYPE_STRAIGHT)
        }
    }
}

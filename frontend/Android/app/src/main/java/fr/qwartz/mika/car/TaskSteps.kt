package fr.qwartz.mika.car

/** Jusqu'où l'hôte admet un gabarit : une liste jamais en dernier, un volet ou un message si, un GPS remet le compte à un. */
internal enum class StepKind(val most: Int) { LIST(4), LAST(5), DRIVE(Int.MAX_VALUE) }

/**
 * Le compte que l'hôte tient des écrans enchaînés (ADR 0383), refait ici parce qu'il ne le dit pas : passé cinq, **il
 * ferme l'app**. Il compte un cran par gabarit neuf ; revenir à un écran rend les crans d'après, mais seulement s'il l'a
 * vu : revenir et ouvrir d'un même geste ne rend rien.
 */
internal class TaskSteps {
    private var last = 0

    /** Un écran montre son premier gabarit ; [unseen] : combien, dessous, n'en ont encore montré aucun. */
    fun first(kind: StepKind, unseen: Int = 0): Int {
        last = if (kind == StepKind.DRIVE) 1 else last + unseen + 1
        return last
    }

    /** Un écran déjà compté se redit, ou l'on y revient. */
    fun again(step: Int) {
        last = step
    }

    companion object {
        /** Un écran de cette sorte tient-il au-dessus d'un écran qui en est à [step] ? */
        fun fits(step: Int, kind: StepKind): Boolean = kind == StepKind.DRIVE || step + 1 <= kind.most
    }
}

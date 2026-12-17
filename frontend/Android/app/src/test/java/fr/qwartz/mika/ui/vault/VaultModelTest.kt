package fr.qwartz.mika.ui.vault

import fr.qwartz.mika.data.approvals.ApprovalView
import fr.qwartz.mika.data.moi.LiveSignal
import fr.qwartz.mika.data.moi.MoiApi
import fr.qwartz.mika.data.moi.MoiError
import fr.qwartz.mika.data.moi.vault.CategoryShare
import fr.qwartz.mika.data.moi.vault.EntryShares
import fr.qwartz.mika.data.moi.vault.ImportFile
import fr.qwartz.mika.data.moi.vault.OpenPart
import fr.qwartz.mika.data.moi.vault.ReceivedCard
import fr.qwartz.mika.data.moi.vault.ReceivedShare
import fr.qwartz.mika.data.moi.vault.VaultCan
import fr.qwartz.mika.data.moi.vault.VaultCategory
import fr.qwartz.mika.data.moi.vault.VaultCounts
import fr.qwartz.mika.data.moi.vault.VaultEntry
import fr.qwartz.mika.data.moi.vault.VaultNote
import fr.qwartz.mika.data.moi.vault.VaultNotes
import fr.qwartz.mika.data.moi.vault.VaultSummary
import fr.qwartz.mika.data.moi.vault.pickable
import fr.qwartz.mika.data.net.ApprovalDecision
import fr.qwartz.mika.data.net.MessageNote
import fr.qwartz.mika.data.net.ServerBase
import fr.qwartz.mika.data.net.Topics
import fr.qwartz.mika.ui.Route
import fr.qwartz.mika.ui.mail.MainDispatcherRule
import fr.qwartz.mika.ui.shell.Load
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.take
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withTimeoutOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/**
 * Les écrans du Coffre contre une fausse API : la liste (sa vue, sa recherche, le direct) ; une entrée — rien ne
 * s'ouvre sans l'empreinte (annulée, absente : aucun appel), puis l'ouverture passe par le `POST` de l'API, se montre
 * 30 s et se masque d'elle-même ; copier remplit le presse-papier pour 30 s ; l'identifiant se copie sans empreinte ;
 * le code 2FA vit jusqu'à la fin de sa période ; une carte s'ouvre par sa référence, jamais par l'entrée ; ce qu'un
 * partage quitté ou une entrée supprimée fait de l'écran ; les cartes du chat.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class VaultModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val api = FakeVaultApi()
    private val clip = FakeClipboard()

    private fun TestScope.deps() = VaultDeps(api, { testScheduler.currentTime }, clip)

    private val ok: Gate = { UnlockResult.Ok }
    private val canceled: Gate = { UnlockResult.Canceled }
    private val noLock: Gate = { UnlockResult.NoLock }

    private val edf = VaultEntry(
        id = 4, name = "EDF", kind = "login", login = "compte@outlook.example", category = 1, hasSecret = true, hasTotp = true,
        level = "seule", can = VaultCan(reveal = true, code = true, edit = true, favorite = true, level = true, history = true, share = true),
    )

    init {
        api.summary = VaultSummary(categories = listOf(VaultCategory(id = 1, name = "Personnel")), counts = VaultCounts(all = 1))
        api.entries[4] = edf
        api.values["4"] = "s3cr3t!"
    }

    // ── La liste ──

    @Test fun `la liste lit le résumé puis sa vue, une catégorie demande son numéro`() = runTest {
        val vm = main.model { VaultListViewModel(deps()) }
        vm.resume()
        advanceUntilIdle()
        assertEquals(listOf("summary", "entries:tout:0::nom:0"), api.calls)
        assertEquals(listOf(4), (vm.listing as Load.Ready).value.items.map { it.id })
        api.calls.clear()
        vm.show("cat-1")
        advanceUntilIdle()
        assertEquals("entries:categorie:1::nom:0", api.calls.last())
    }

    @Test fun `la recherche part après la pause de frappe, le direct relit sans bruit, une panne garde ce qui était montré`() = runTest {
        val vm = main.model { VaultListViewModel(deps()) }
        vm.resume()
        advanceUntilIdle()
        api.calls.clear()
        vm.search("e")
        vm.search("ed")
        vm.search("edf")
        advanceUntilIdle()
        assertEquals(listOf("summary", "entries:tout:0:edf:nom:0"), api.calls)
        api.fail = MoiError(0, MoiError.NETWORK)
        vm.onLive(LiveSignal(mapOf(Topics.VAULT to setOf("4"))))
        advanceUntilIdle()
        assertTrue("ce qui était montré reste", vm.listing is Load.Ready)
        api.fail = null
        api.calls.clear()
        vm.onLive(LiveSignal(mapOf(Topics.AGENDA to null)))
        advanceUntilIdle()
        assertTrue("un autre sujet ne relit rien", api.calls.isEmpty())
    }

    // ── Une entrée ──

    private fun TestScope.opened(route: Route.VaultEntry = Route.VaultEntry(id = 4)): VaultEntryViewModel {
        val vm = main.model { VaultEntryViewModel(deps()) }
        vm.open(route)
        advanceUntilIdle()
        api.calls.clear()
        return vm
    }

    @Test fun `rien ne s'ouvre sans l'empreinte - annulée ou absente, aucun appel`() = runTest {
        val vm = opened()
        vm.reveal(OpenPart.Secret, canceled)
        vm.copy(OpenPart.Secret, canceled)
        vm.showCode(canceled)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        vm.reveal(OpenPart.Secret, noLock)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertEquals(VaultSaid.NoLock, withTimeoutOrNull(200) { vm.said.first() })
        assertNull(vm.shownValue(OpenPart.SECRET))
        assertTrue(clip.copies.isEmpty())
    }

    @Test fun `révéler passe par l'API, se montre 30 s puis se masque de lui-même`() = runTest {
        val vm = opened()
        vm.reveal(OpenPart.Secret, ok)
        runCurrent()
        assertEquals(listOf("reveal:4:secret:revelee"), api.calls)
        assertEquals("s3cr3t!", vm.shownValue(OpenPart.SECRET))
        assertEquals(VaultSaid.Revealed(30), withTimeoutOrNull(200) { vm.said.first() })
        advanceTimeBy(29_000)
        assertEquals("s3cr3t!", vm.shownValue(OpenPart.SECRET))
        val before = vm.shownVersion
        advanceTimeBy(1_100)
        assertNull("masquée après 30 s", vm.shownValue(OpenPart.SECRET))
        assertTrue("l'écran est prévenu", vm.shownVersion > before)
        // toucher de nouveau l'œil d'une valeur montrée la masque, sans appel
        vm.reveal(OpenPart.Secret, ok)
        runCurrent()
        api.calls.clear()
        vm.reveal(OpenPart.Secret, ok)
        runCurrent()
        assertTrue(api.calls.isEmpty())
        assertNull(vm.shownValue(OpenPart.SECRET))
    }

    @Test fun `copier ouvre en copiee et remplit le presse-papier pour 30 s, l'identifiant sans empreinte ni appel`() = runTest {
        val vm = opened()
        vm.copy(OpenPart.Secret, ok)
        advanceUntilIdle()
        assertEquals(listOf("reveal:4:secret:copiee"), api.calls)
        assertEquals("s3cr3t!" to 30, clip.copies.single())
        assertNull("copier ne montre rien", vm.shownValue(OpenPart.SECRET))
        api.calls.clear()
        vm.copyPlain("compte@outlook.example")
        assertTrue(api.calls.isEmpty())
        assertEquals("compte@outlook.example", clip.copies.last().first)
    }

    @Test fun `le code 2FA se montre jusqu'à la fin de sa période`() = runTest {
        val vm = opened()
        vm.showCode(ok)
        runCurrent()
        assertEquals(listOf("code:4"), api.calls)
        assertEquals("482913", vm.shownCode()?.code)
        advanceTimeBy(17_100)
        assertNull(vm.shownCode())
    }

    @Test fun `une carte s'ouvre par sa référence, jamais par l'entrée, et n'a ni partages ni historique`() = runTest {
        api.cards["c3"] = VaultEntry(id = 4, name = "Wi-Fi", mine = false, access = "carte", hasSecret = true, card = ReceivedCard("c3", 99), can = VaultCan(reveal = true))
        api.values["c3"] = "wifi-pass"
        val vm = main.model { VaultEntryViewModel(deps()) }
        vm.open(Route.VaultEntry(card = "c3", tab = "historique"))
        advanceUntilIdle()
        assertEquals(listOf("summary", "card:c3"), api.calls)
        api.calls.clear()
        vm.reveal(OpenPart.Secret, ok)
        runCurrent()
        assertEquals(listOf("revealCard:c3:revelee"), api.calls)
        assertEquals("wifi-pass", vm.shownValue(OpenPart.SECRET))
    }

    @Test fun `quitter un partage ou supprimer - l'écran s'en va, ce qui se montrait s'efface`() = runTest {
        api.entries[7] = VaultEntry(id = 7, name = "Disney+", mine = false, access = "utiliser", hasSecret = true, can = VaultCan(reveal = true, quit = true))
        api.shares = EntryShares(mine = false, level = "utiliser", received = listOf(ReceivedShare(id = 5)))
        api.values["7"] = "disney"
        val vm = opened(Route.VaultEntry(id = 7))
        vm.reveal(OpenPart.Secret, ok)
        runCurrent()
        vm.quit(5)
        advanceUntilIdle()
        assertTrue(api.calls.contains("quit:5"))
        assertEquals(Unit, withTimeoutOrNull(200) { vm.gone.first() })
        assertNull(vm.shownValue(OpenPart.SECRET))
    }

    @Test fun `le niveau de Mika et le favori partent tels quels`() = runTest {
        val vm = opened()
        vm.level("accord")
        advanceUntilIdle()
        assertTrue(api.calls.contains("level:4:accord"))
        vm.favorite()
        advanceUntilIdle()
        assertTrue(api.calls.contains("favorite:4:true"))
    }

    @Test fun `tout masquer - l'écran qu'on quitte n'emporte rien`() = runTest {
        val vm = opened()
        vm.reveal(OpenPart.Secret, ok)
        vm.showCode(ok)
        runCurrent()
        vm.hideAll()
        assertNull(vm.shownValue(OpenPart.SECRET))
        assertNull(vm.shownCode())
    }

    // ── Le formulaire ──

    @Test fun `« Changer le mot de passe » ouvre le formulaire avec une valeur neuve tirée sur le serveur, enregistrer n'envoie que ce qui change`() = runTest {
        val vm = main.model { VaultFormViewModel(deps()) }
        vm.open(Route.VaultForm(id = 4, generate = true))
        advanceUntilIdle()
        assertTrue(api.calls.contains("generate:caracteres:20"))
        assertEquals("Tiré-par-le-serveur-42", vm.form.secret)
        assertTrue(vm.drawn)
        api.calls.clear()
        vm.save(ok)
        advanceUntilIdle()
        val edit = api.calls.single()
        assertTrue(edit, edit.startsWith("edit:4:") && edit.contains("\"secret\":\"Tiré-par-le-serveur-42\""))
        assertFalse("rien d'autre ne part", edit.contains("\"name\""))
    }

    @Test fun `une entrée neuve sans nom ne part pas`() = runTest {
        val vm = main.model { VaultFormViewModel(deps()) }
        vm.open(Route.VaultForm())
        advanceUntilIdle()
        api.calls.clear()
        vm.save(ok)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertEquals(VaultFormViewModel.NAME_REQUIRED, vm.errors["name"])
        vm.edit { it.copy(name = "Wi-Fi", secret = "abc") }
        vm.save(ok)
        advanceUntilIdle()
        assertTrue(api.calls.single().startsWith("create:"))
        assertEquals(99, withTimeoutOrNull(200) { vm.done.first() })
        vm.clear()
        assertEquals("", vm.form.secret)
    }

    // ── Les cartes du chat ──

    @Test fun `une carte du chat se lit une fois, s'ouvre après l'empreinte, et dit qu'elle montre quelque chose`() = runTest {
        api.cards["e4"] = edf.copy(can = VaultCan(reveal = true, code = true))
        api.values["e4"] = "s3cr3t!"
        val vm = main.model { VaultChatModel(deps()) }
        vm.ensure("e4")
        vm.ensure("e4")
        advanceUntilIdle()
        assertEquals(listOf("card:e4"), api.calls)
        assertFalse(vm.showing)
        vm.reveal("e4", canceled)
        runCurrent()
        assertEquals(listOf("card:e4"), api.calls)
        vm.reveal("e4", ok)
        runCurrent()
        assertEquals("s3cr3t!", vm.shownValue("e4"))
        assertTrue("la fenêtre se ferme aux captures", vm.showing)
        advanceTimeBy(30_100)
        assertFalse(vm.showing)
        vm.showCode("e4", ok, copy = true)
        runCurrent()
        assertEquals("482913" to 30, clip.copies.last())
        vm.onLive(LiveSignal(mapOf(Topics.VAULT to null)))
        advanceUntilIdle()
        assertEquals("card:e4", api.calls.last())
    }

    @Test fun `une note du chat sans référence ne s'ouvre pas`() {
        assertEquals("", VaultNote("vault", "Netflix", 0, "").ref)
    }

    // ── Lot G : les corrections de la relecture, ses décisions du 2026-12-02 ──

    private val outside = (ServerBase.parse("http://203.0.113.5:8001") as ServerBase.Parsed.Ok).base

    private fun TestScope.insecureDeps() = VaultDeps(api, { testScheduler.currentTime }, clip) { outside }

    @Test fun `la tuile déjà allumée ne fige pas un niveau hérité, une autre le pose`() = runTest {
        api.entries[4] = edf.copy(level = "seule", levelOwn = "")
        val vm = opened()
        vm.level("seule")
        advanceUntilIdle()
        assertTrue("rien ne part : l'entrée suit toujours sa catégorie", api.calls.none { it.startsWith("level:") })
        api.entries[4] = edf.copy(level = "accord", levelOwn = "accord")
        val own = opened()
        own.level("accord")
        advanceUntilIdle()
        assertTrue(api.calls.none { it.startsWith("level:") })
        own.level("connait")
        advanceUntilIdle()
        assertTrue(api.calls.contains("level:4:connait"))
    }

    @Test fun `partager, tendre une carte - l'empreinte d'abord, annulée, rien ne part, retirer sans elle`() = runTest {
        val vm = opened()
        vm.share("personne:lea", "utiliser", canceled)
        advanceUntilIdle()
        vm.share("personne:lea", HOW_CARD, canceled)
        advanceUntilIdle()
        vm.setShare("personne:lea", "modifier", canceled)
        advanceUntilIdle()
        assertTrue(api.calls.toString(), api.calls.isEmpty())
        vm.share("personne:lea", HOW_CARD, ok)
        advanceUntilIdle()
        assertTrue(api.calls.contains("card:4:personne:lea"))
        api.calls.clear()
        var asked = false
        vm.setShare("personne:lea", "") {
            asked = true
            UnlockResult.Ok
        }
        advanceUntilIdle()
        assertFalse("retirer ne demande rien", asked)
        assertTrue(api.calls.contains("share:4:personne:lea:"))
    }

    @Test fun `ranger une entrée dans une catégorie partagée demande l'empreinte, ailleurs non`() = runTest {
        val famille = VaultCategory(id = 2, name = "Famille", shares = listOf(CategoryShare(5, "personne:lea", "Léa", "utiliser")))
        api.summary = api.summary.copy(categories = listOf(VaultCategory(id = 1, name = "Personnel"), famille))
        val vm = opened()
        vm.move(2, canceled)
        advanceUntilIdle()
        assertTrue(api.calls.none { it.startsWith("move:") })
        vm.move(0, canceled)
        advanceUntilIdle()
        assertTrue("hors catégorie : personne ne la reçoit", api.calls.contains("move:4:0"))
        vm.move(2, ok)
        advanceUntilIdle()
        assertTrue(api.calls.contains("move:4:2"))
        // le formulaire : changer sa catégorie pour une partagée, de même
        val form = main.model { VaultFormViewModel(deps()) }
        form.open(Route.VaultForm(id = 4))
        advanceUntilIdle()
        api.calls.clear()
        form.edit { it.copy(category = 2) }
        form.save(canceled)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertFalse(form.saving)
        form.save(ok)
        advanceUntilIdle()
        assertTrue(api.calls.single().startsWith("edit:4:"))
    }

    @Test fun `une valeur arrivée après qu'on a quitté l'écran ne se remontre pas au retour`() = runTest {
        val vm = opened()
        val unlocked = CompletableDeferred<UnlockResult>()
        vm.reveal(OpenPart.Secret) { unlocked.await() }
        runCurrent()
        vm.hideAll() // l'écran quitté pendant l'invite
        unlocked.complete(UnlockResult.Ok)
        runCurrent()
        assertNull(vm.shownValue(OpenPart.SECRET))
        vm.open(Route.VaultEntry(id = 4))
        runCurrent()
        assertNull("rouverte dans les 30 s : rien sans une nouvelle empreinte", vm.shownValue(OpenPart.SECRET))
        // de même dans le chat
        api.cards["e4"] = edf
        api.values["e4"] = "s3cr3t!"
        val chat = main.model { VaultChatModel(deps()) }
        val late = CompletableDeferred<UnlockResult>()
        chat.reveal("e4") { late.await() }
        runCurrent()
        chat.hideAll()
        late.complete(UnlockResult.Ok)
        runCurrent()
        assertNull(chat.shownValue("e4"))
        assertFalse(chat.showing)
    }

    @Test fun `un geste commencé sur une entrée ne dit rien et ne ferme rien sur la suivante`() = runTest {
        api.entries[7] = VaultEntry(id = 7, name = "Disney+", hasSecret = true, can = VaultCan(reveal = true))
        val vm = opened()
        // un mot resté sans écran pour le lire (l'identifiant copié, puis l'écran quitté)
        vm.copyPlain("compte@outlook.example")
        // supprimer EDF : la réponse arrive après qu'on a ouvert Disney+
        val late = CompletableDeferred<Unit>()
        api.held = late
        vm.delete()
        runCurrent()
        vm.open(Route.VaultEntry(id = 7))
        runCurrent()
        late.complete(Unit)
        advanceUntilIdle()
        assertTrue(api.calls.contains("delete:4"))
        assertNull("Disney+ ne se ferme pas", withTimeoutOrNull(200) { vm.gone.first() })
        assertNull("ni le mot d'EDF ni sa copie ne s'y disent", withTimeoutOrNull(200) { vm.said.first() })
        assertEquals(7, vm.entry.valueOrNull?.id)
    }

    @Test fun `une catégorie neuve repart de rien - ni le nom ni les partages de la précédente`() = runTest {
        val vm = main.model { VaultCategoryViewModel(deps()) }
        vm.open(0)
        advanceUntilIdle()
        vm.onName("Famille")
        vm.share("personne:lea", "Léa", "modifier", ok)
        advanceUntilIdle()
        vm.save()
        advanceUntilIdle()
        assertTrue(api.calls.any { it.startsWith("createCategory:") })
        assertTrue(api.calls.contains("shareCategory:7:personne:lea:modifier"))
        assertEquals(false, withTimeoutOrNull(200) { vm.done.first() })
        // la page quittée, puis « Nouvelle catégorie » : le même modèle (porté par l'activité) repart de rien
        vm.clear()
        vm.open(0)
        advanceUntilIdle()
        assertEquals("", vm.name)
        assertTrue(vm.shares.isEmpty())
        // des réglages abandonnés (✕) ne reviennent pas non plus
        vm.onName("Banque")
        vm.share("personne:lea", "Léa", "utiliser", ok)
        advanceUntilIdle()
        vm.clear()
        vm.open(0)
        advanceUntilIdle()
        assertEquals("", vm.name)
        assertTrue(vm.shares.isEmpty())
    }

    @Test fun `partager une catégorie demande l'empreinte, annulée, rien ne part ni ne s'ajoute`() = runTest {
        val vm = main.model { VaultCategoryViewModel(deps()) }
        vm.open(1)
        advanceUntilIdle()
        api.calls.clear()
        vm.share("personne:lea", "Léa", "utiliser", canceled)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertTrue(vm.shares.isEmpty())
        vm.share("personne:lea", "Léa", "utiliser", ok)
        advanceUntilIdle()
        assertEquals(listOf("shareCategory:1:personne:lea:utiliser"), api.calls)
        // une neuve : annulée, la personne ne s'ajoute pas à ce qui partira
        val fresh = main.model { VaultCategoryViewModel(deps()) }
        fresh.clear()
        fresh.open(0)
        advanceUntilIdle()
        fresh.share("personne:lea", "Léa", "utiliser", canceled)
        advanceUntilIdle()
        assertTrue(fresh.shares.isEmpty())
    }

    @Test fun `un partage refusé d'une catégorie neuve se dit, et la page reste sur la catégorie créée`() = runTest {
        api.refuseShareTo += "personne:julien"
        val vm = main.model { VaultCategoryViewModel(deps()) }
        vm.open(0)
        advanceUntilIdle()
        vm.onName("Banque")
        vm.share("personne:lea", "Léa", "utiliser", ok)
        advanceUntilIdle()
        vm.share("personne:julien", "Julien", "utiliser", ok)
        advanceUntilIdle()
        vm.save()
        advanceUntilIdle()
        val said = withTimeoutOrNull(200) { vm.said.take(2).toList() }.orEmpty()
        assertEquals(VaultSaid.Text("Catégorie créée."), said.firstOrNull())
        assertEquals(VaultSaid.Text("Un partage va à une personne qui a un compte (pas à toi)."), said.getOrNull(1))
        assertNull("on reste sur la page", withTimeoutOrNull(200) { vm.done.first() })
        assertEquals(7, vm.ready.valueOrNull?.category?.id)
        assertEquals(listOf("personne:lea"), vm.shares.map { it.person })
        // enregistrer de nouveau ne crée pas une seconde catégorie
        vm.save()
        advanceUntilIdle()
        assertEquals(1, api.calls.count { it.startsWith("createCategory:") })
    }

    @Test fun `en http hors de la maison, rien ne s'ouvre, ne se change ni ne s'importe - et c'est dit`() = runTest {
        val vm = main.model { VaultEntryViewModel(insecureDeps()) }
        vm.open(Route.VaultEntry(id = 4))
        advanceUntilIdle()
        api.calls.clear()
        vm.reveal(OpenPart.Secret, ok)
        vm.copy(OpenPart.Secret, ok)
        vm.showCode(ok)
        vm.copyCode(ok)
        advanceUntilIdle()
        assertTrue(api.calls.toString(), api.calls.isEmpty())
        assertEquals(VaultSaid.Insecure, withTimeoutOrNull(200) { vm.said.first() })
        assertTrue(vm.insecure)
        assertTrue(clip.copies.isEmpty())
        // le formulaire : une valeur ne part pas ; un nom seul, si
        val form = main.model { VaultFormViewModel(insecureDeps()) }
        form.open(Route.VaultForm(id = 4))
        advanceUntilIdle()
        api.calls.clear()
        form.edit { it.copy(secret = "neuf") }
        form.save(ok)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertEquals(VaultSaid.Insecure, withTimeoutOrNull(200) { form.said.first() })
        form.edit { it.copy(secret = "", name = "EDF Pro") }
        form.save(ok)
        advanceUntilIdle()
        assertTrue(api.calls.single().startsWith("edit:4:"))
        // « Changer le mot de passe » ne tire rien
        val drawn = main.model { VaultFormViewModel(insecureDeps()) }
        api.calls.clear()
        drawn.open(Route.VaultForm(id = 4, generate = true))
        advanceUntilIdle()
        assertTrue(api.calls.none { it.startsWith("generate:") })
        // l'import
        val imp = main.model { VaultImportViewModel(insecureDeps()) }
        imp.start()
        advanceUntilIdle()
        imp.picked(ImportFile("export.csv", "text/csv", "a,b".toByteArray()))
        api.calls.clear()
        imp.read()
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertEquals(VaultSaid.Insecure, withTimeoutOrNull(200) { imp.said.first() })
        // le chat
        val chat = main.model { VaultChatModel(insecureDeps()) }
        chat.reveal("e4", ok)
        chat.copy("e4", ok)
        chat.showCode("e4", ok)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertEquals(VaultSaid.Insecure, chat.said)
    }

    @Test fun `ce que le serveur dit du transport prime sur l'adresse`() = runTest {
        // une adresse de la maison, mais le serveur dit que ce transport ne peut pas porter de valeur
        api.summary = api.summary.copy(secure = false)
        val vm = opened()
        assertTrue(vm.insecure)
        vm.reveal(OpenPart.Secret, ok)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        // une adresse en http hors de la maison (un nom qui mène au réseau local), mais le serveur dit oui
        api.summary = api.summary.copy(secure = true)
        val lan = main.model { VaultEntryViewModel(insecureDeps()) }
        lan.open(Route.VaultEntry(id = 4))
        advanceUntilIdle()
        api.calls.clear()
        assertFalse(lan.insecure)
        lan.reveal(OpenPart.Secret, ok)
        advanceUntilIdle()
        assertEquals(listOf("reveal:4:secret:revelee"), api.calls)
    }

    @Test fun `le refus du serveur (403 insecure_transport) se dit comme celui de l'app`() = runTest {
        val vm = opened()
        api.fail = MoiError(403, "Refusé.", reason = "insecure_transport")
        vm.reveal(OpenPart.Secret, ok)
        advanceUntilIdle()
        assertEquals(VaultSaid.Insecure, withTimeoutOrNull(200) { vm.said.first() })
    }

    @Test fun `la feuille d'un service lit toutes tes entrées, page après page, une panne se dit`() = runTest {
        api.entries.clear()
        for (i in 1..250) api.entries[i] = VaultEntry(id = i, name = "E$i", kind = "login", hasSecret = true)
        api.entries[251] = VaultEntry(id = 251, name = "Note", kind = "note", hasSecret = true)
        val got = api.pickable() as MoiApi.Result.Ok
        assertEquals(250, got.value.size)
        assertEquals(2, api.calls.count { it.startsWith("entries:") })
        api.fail = MoiError(0, MoiError.NETWORK)
        assertTrue(api.pickable() is MoiApi.Result.Failed)
    }

    @Test fun `l'import - « Réessayer » relit le résumé`() = runTest {
        api.fail = MoiError(0, MoiError.NETWORK)
        val vm = main.model { VaultImportViewModel(deps()) }
        vm.start()
        advanceUntilIdle()
        assertTrue(vm.summary is Load.Failed)
        api.fail = null
        vm.retry()
        advanceUntilIdle()
        assertTrue(vm.summary is Load.Ready)
    }

    @Test fun `le chat vide le presse-papier au délai du serveur, pas à 30 s fixes`() = runTest {
        api.summary = api.summary.copy(hideAfterS = 45)
        api.cards["e4"] = edf
        val chat = main.model { VaultChatModel(deps()) }
        chat.copyLogin("compte@outlook.example")
        advanceUntilIdle()
        assertEquals("compte@outlook.example" to 45, clip.copies.last())
        assertEquals(VaultSaid.LoginCopied(45), chat.said)
        chat.showCode("e4", ok, copy = true)
        advanceUntilIdle()
        assertEquals("482913" to 45, clip.copies.last())
        assertEquals(1, api.calls.count { it == "summary" })
    }

    @Test fun `faire passer ou partager durablement depuis le chat - l'empreinte d'abord, refuser sans elle`() = runTest {
        val chat = main.model { VaultChatModel(deps()) }
        val card = ApprovalView(
            id = 3, title = "Faire passer « Wi-Fi » à Julien", text = "", digest = "d", blocked = null, expiry = null, expired = false,
            pending = null, canAccept = true, canRefuse = true, hint = null, capability = "vault.pass",
        )
        val sent = mutableListOf<ApprovalDecision>()
        chat.decide(card, ApprovalDecision.ACCEPT, canceled) { _, d -> sent += d }
        chat.decide(card, ApprovalDecision.SHARE, canceled) { _, d -> sent += d }
        advanceUntilIdle()
        assertTrue(sent.isEmpty())
        chat.decide(card, ApprovalDecision.SHARE, ok) { _, d -> sent += d }
        advanceUntilIdle()
        assertEquals(listOf(ApprovalDecision.SHARE), sent)
        var asked = false
        chat.decide(card, ApprovalDecision.REFUSE, {
            asked = true
            UnlockResult.Ok
        }) { _, d -> sent += d }
        assertFalse("refuser ne demande rien", asked)
        assertEquals(ApprovalDecision.REFUSE, sent.last())
        // une autre carte (un mail) part telle quelle
        chat.decide(card.copy(capability = "email.send"), ApprovalDecision.ACCEPT, canceled) { _, d -> sent += d }
        assertEquals(ApprovalDecision.ACCEPT, sent.last())
    }

    @Test fun `une carte de 24 h reçue par une parole de Mika s'ouvre - sa note porte c-n`() = runTest {
        val note = VaultNotes.read(listOf(MessageNote(kind = "vault", text = "Wi-Fi maison", ref = "c7"))).single()
        assertEquals("c7", note.ref)
        api.cards["c7"] = VaultEntry(id = 12, name = "Wi-Fi maison", mine = false, access = "carte", hasSecret = true, card = ReceivedCard("c7", 99), can = VaultCan(reveal = true))
        api.values["c7"] = "wifi-pass"
        val chat = main.model { VaultChatModel(deps()) }
        chat.ensure(note.ref)
        advanceUntilIdle()
        val x = (chat.card("c7") as Load.Ready).value
        chat.reveal("c7", ok)
        runCurrent()
        assertEquals(listOf("card:c7", "revealCard:c7:revelee"), api.calls)
        assertEquals("wifi-pass", chat.shownValue("c7"))
        assertEquals(Route.VaultEntry(card = "c7", view = "recus"), vaultRoute(VaultNotes.target(x, note.ref)))
    }
}

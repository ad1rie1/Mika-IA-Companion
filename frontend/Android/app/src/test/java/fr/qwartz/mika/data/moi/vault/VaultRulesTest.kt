package fr.qwartz.mika.data.moi.vault

import fr.qwartz.mika.data.moi.Tone
import fr.qwartz.mika.data.net.MessageNote
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Les règles pures du Coffre (ADR 0329), portées du web (`screens/coffre/words.ts`, `form.ts`, `secrets.ts`, `chat.ts`) :
 * les niveaux et leur phrase, la santé, une vue et ce qu'elle demande, une ligne d'historique en mots et son filtre, ce
 * que voit un partage, les notes du chat, ce qu'un formulaire envoie, le plan d'un import ; ce qui se montre et combien
 * de temps (le masquage à 30 s, le code 2FA jusqu'à la fin de sa période), le presse-papier qu'on vide, la fenêtre
 * fermée aux captures.
 */
class VaultRulesTest {
    private val zone = ZoneId.of("Europe/Paris")
    private fun at(y: Int, mo: Int, d: Int, h: Int = 12, mi: Int = 0) = LocalDateTime.of(y, mo, d, h, mi).atZone(zone).toInstant().toEpochMilli()
    private val now = at(2026, 12, 1, 15, 0)

    @Test fun `les quatre niveaux, un inconnu vaut Invisible`() {
        assertEquals(listOf("invisible", "connait", "accord", "seule"), VaultWords.LEVELS.map { it.code })
        assertEquals("S'en sert seule", VaultWords.level("seule").label)
        assertEquals("Invisible", VaultWords.level("n'importe quoi").label)
        val cat = VaultCategory(id = 2, name = "Famille", level = "connait")
        assertEquals("Comme la catégorie · Le connaît", VaultWords.asCategory(cat))
        assertTrue(VaultWords.asCategorySays(cat).startsWith("Comme la catégorie « Famille » : Elle voit le nom"))
    }

    @Test fun `l'icône d'une entrée vient d'un jeu fermé, un nom inconnu redonne les initiales`() {
        assertEquals(68, VaultWords.ENTRY_ICONS.size)
        assertEquals(VaultWords.ENTRY_ICONS.size, VaultWords.ENTRY_ICONS.toSet().size)
        assertEquals("wallet", VaultWords.entryIconOf("wallet"))
        assertNull(VaultWords.entryIconOf("folder"))
        assertNull(VaultWords.entryIconOf(""))
        assertNull(VaultWords.entryIconOf(null))
    }

    @Test fun `la santé se range par gravité, la force a son ton`() {
        assertEquals(listOf("faible", "ancien", "2fa"), VaultWords.healthOf(listOf("2fa", "ancien", "faible", "inconnu")).map { it.code })
        assertEquals(Tone.DANGER, VaultWords.health("faible")?.tone)
        assertEquals(Tone.OK, VaultWords.strength("forte")?.tone)
        assertNull(VaultWords.strength(""))
        assertEquals("1 faible, 2 réutilisés, 3 anciens", VaultWords.reviewDetail(mapOf("faible" to 1, "reutilise" to 2, "ancien" to 3, "2fa" to 4)))
        assertEquals("", VaultWords.reviewDetail(emptyMap()))
    }

    @Test fun `la ligne sous le nom - l'identifiant, une clé et son site, une note, de qui elle vient, une carte du code`() {
        assertEquals("compte@outlook.example", VaultWords.subtitle(VaultEntry(kind = "login", login = "compte@outlook.example")))
        assertEquals("Clé d'API · eu.api.ovh.com", VaultWords.subtitle(VaultEntry(kind = "cle", sites = listOf("eu.api.ovh.com"))))
        assertEquals("Note sécurisée", VaultWords.subtitle(VaultEntry(kind = "note")))
        assertEquals("lea@x.fr · de Léa", VaultWords.subtitle(VaultEntry(kind = "login", login = "lea@x.fr", mine = false, ownerName = "Léa Moreau")))
        assertEquals("Code 2FA · d'Adrien", VaultWords.subtitle(VaultEntry(mine = false, ownerName = "Adrien Moreau", card = ReceivedCard("c3", 9, code = true))))
    }

    @Test fun `une vue - ce qu'elle demande, son titre, son compte`() {
        assertEquals(EntriesQuery(VaultViews.CATEGORY, 7, "edf", "change"), VaultWords.queryOf("cat-7", "edf", "change"))
        assertEquals(EntriesQuery(VaultViews.CATEGORY, 0), VaultWords.queryOf("cat-0"))
        assertEquals(EntriesQuery(VaultViews.HEALTH), VaultWords.queryOf("sante"))
        assertEquals("tout", VaultWords.known("n'importe"))
        assertTrue("sante" in VaultWords.PAGES && "favoris" !in VaultWords.PAGES)
        val s = VaultSummary(
            categories = listOf(VaultCategory(id = 7, name = "Dev", count = 4)),
            counts = VaultCounts(all = 20, favorites = 3, uncategorized = 2, received = 2, sharing = 4, review = 5),
        )
        assertEquals("Dev", VaultWords.viewTitle("cat-7", s.categories))
        assertEquals("Hors catégorie", VaultWords.viewTitle("cat-0", s.categories))
        assertEquals("À revoir", VaultWords.viewTitle("sante", s.categories))
        assertEquals(4, VaultWords.countOf("cat-7", s))
        assertEquals(2, VaultWords.countOf("cat-0", s))
        assertEquals(5, VaultWords.countOf("sante", s))
        assertEquals("1 entrée", VaultWords.entries(1))
        assertEquals("20 entrées", VaultWords.entries(20))
    }

    @Test fun `de qui vient ce qu'on te partage`() {
        val r = listOf(VaultEntry(ownerName = "Léa Moreau"), VaultEntry(ownerName = "Julien Roux"), VaultEntry(ownerName = "Léa Moreau"))
        assertEquals("de Léa et Julien", VaultWords.fromWhom(r))
        assertEquals("d'Adrien", VaultWords.fromWhom(listOf(VaultEntry(ownerName = "Adrien"))))
        assertEquals("", VaultWords.fromWhom(emptyList()))
    }

    @Test fun `les couleurs et les icônes venues du serveur sont gardées`() {
        assertEquals("orange", VaultWords.colorOf("orange"))
        assertEquals("ardoise", VaultWords.colorOf("#ff0000"))
        assertEquals("folder", VaultWords.iconOf("bombe"))
        assertEquals(listOf("edf.fr", "*.edf.fr"), VaultWords.parseSites(" edf.fr, *.edf.fr ;edf.fr "))
        assertEquals("https://edf.fr", VaultWords.siteUrl("*.edf.fr"))
    }

    @Test fun `les dates du coffre`() {
        assertEquals("10 nov.", VaultWords.shortDate(at(2026, 11, 10), now, zone))
        assertEquals("14 mars 2025", VaultWords.shortDate(at(2025, 3, 14), now, zone))
        assertEquals("Aujourd'hui 06:00", VaultWords.historyWhen(at(2026, 12, 1, 6, 0), now, zone))
        assertEquals("Hier 06:00", VaultWords.historyWhen(at(2026, 11, 30, 6, 0), now, zone))
        assertEquals("28 nov. 21:14", VaultWords.historyWhen(at(2026, 11, 28, 21, 14), now, zone))
        assertEquals("il y a 3 semaines", VaultWords.since(at(2026, 11, 10), now, zone))
        assertEquals("il y a 1 an", VaultWords.since(at(2025, 10, 1), now, zone))
        assertEquals("expire dans 23 h", VaultWords.expiresWords(now + 23 * 3_600_000L + 5, now))
        assertEquals("expire dans 12 min", VaultWords.expiresWords(now + 11 * 60_000L + 1, now))
        assertEquals("échue", VaultWords.expiresWords(now - 1, now))
    }

    @Test fun `une ligne d'historique en mots, jamais une valeur`() {
        fun line(action: String, detail: String = "", outcome: String = "", via: String = "web", app: String = "", host: String = "", about: String = "", kind: String = WhoKinds.ME, name: String = "") =
            HistoryLine(action = action, detail = detail, outcome = outcome, via = via, app = app, host = host, about = about, whoKind = kind, whoName = name)
        assertEquals("Envoyé par l'app « Relevés EDF »", VaultWords.historyText(line("envoyee", via = "app:Relevés EDF", app = "Relevés EDF", outcome = "ok")))
        assertEquals("Refusé : envoyé par l'app « Relevés EDF » (pas un site de l'entrée)", VaultWords.historyText(line("envoyee", "pas un site de l'entrée", "refuse", "app:Relevés EDF", "Relevés EDF")))
        assertEquals("Mot de passe changé (version 3)", VaultWords.historyText(line("valeur", "version 3")))
        assertEquals("Clé changée", VaultWords.historyText(line("valeur"), VaultKinds.KEY))
        assertEquals("Partagée avec Léa Moreau (Utiliser)", VaultWords.historyText(line("partagee", "user_2 utiliser", about = "Léa Moreau")))
        assertEquals("Carte du code 2FA tendue à Julien", VaultWords.historyText(line("carte", "user_3 code2fa", about = "Julien")))
        assertEquals("Accepté : l'app « releves » peut s'en servir", VaultWords.historyText(line("lien", "app:releves")))
        assertEquals("Version 2 : copié", VaultWords.historyText(line("copiee", "version 2")))
        assertEquals("« Code confidentiel » : révélé", VaultWords.historyText(line("revelee", "Code confidentiel")))
        assertEquals("Modifiée : le nom, les sites", VaultWords.historyText(line("modifiee", "nom, sites")))
        assertEquals("Pour Mika : Sur ton accord", VaultWords.historyText(line("niveau", "accord")))
        assertEquals("Accord demandé pour l'app « factures »", VaultWords.historyText(line("accord_demande", outcome = "attente", via = "app:factures", app = "factures")))
        assertEquals("Passé par Mika", VaultWords.historyText(line("passee")))
        assertEquals("Toi", VaultWords.whoWords(line("revelee")))
        assertEquals("Mika", VaultWords.whoWords(line("revelee", kind = WhoKinds.HER)))
        assertEquals("Service « factures »", VaultWords.whoWords(line("envoyee", kind = WhoKinds.SERVICE, name = "factures")))
        assertEquals("Android · vers espace-client.edf.fr", VaultWords.viaWords(line("revelee", via = "android", host = "espace-client.edf.fr")))
        assertEquals("vers edf.fr", VaultWords.viaWords(line("envoyee", via = "app:x", host = "edf.fr")))
        assertEquals(Tone.DANGER to "refusé", VaultWords.outcome("refuse"))
        assertNull(VaultWords.outcome(""))
        assertEquals(listOf("", "elle", "personnes", "changements"), VaultWords.HISTORY_FILTERS.map { it.first })
    }

    @Test fun `le code 2FA en deux groupes`() {
        assertEquals("482 913", VaultWords.codeWords("482913"))
        assertEquals("1234 5678", VaultWords.codeWords("1234 5678"))
        assertEquals("12345", VaultWords.codeWords("12345"))
    }

    @Test fun `ce que voit un partage, ce qu'on en dit`() {
        val s = EntryShares(
            shares = listOf(EntryShare(person = "user_2", name = "Léa Moreau", category = NamedRef(2, "Famille"))),
            cards = listOf(GivenCard(ref = "c3", name = "Julien Roux")),
        )
        assertEquals("Léa, Julien (24 h)", VaultWords.sharedWith(s, 24))
        assertEquals("", VaultWords.sharedWith(null, 24))
        assertEquals("Modifier", VaultWords.shareLevelLabel(VaultAccess.EDIT))
        assertEquals("Utiliser", VaultWords.shareLevelLabel(VaultAccess.USE))
        assertEquals("Tu peux la révéler et la copier. Léa voit dans son historique quand tu t'en sers.", VaultWords.receivedSays("Léa Moreau", VaultAccess.USE))
        assertTrue(VaultWords.receivedSays("Julien", VaultAccess.EDIT).contains("changer sa valeur"))
        val link = EntryLink(1, "app", "Relevés EDF", created = at(2026, 11, 20), uses = 12, used = at(2026, 12, 1, 6, 0))
        assertEquals("app de la Forge · acceptée le 20 nov. · 12 envois · le dernier il y a 9 h", VaultWords.linkSays(link, now))
        assertEquals("service MCP · jamais servie", VaultWords.linkSays(EntryLink(2, "mcp", "factures"), now))
    }

    @Test fun `les notes du coffre d'une parole - validées, sans doublon, une référence illisible ne s'ouvre pas`() {
        val notes = VaultNotes.read(
            listOf(
                MessageNote("vault", "  Wi-Fi\nmaison ", 5, "c3"),
                MessageNote("vault_code", "GitHub", 0, "e17"),
                MessageNote("vault", "  Wi-Fi\nmaison ", 5, "c3"),
                MessageNote("vault", "Netflix", 1, "x9"),
                MessageNote("location", "Lyon", 0, ""),
                MessageNote("trip", "Alpes", 0, "640"),
            ),
        )
        assertEquals(3, notes.size)
        assertEquals(VaultNote("vault", "Wi-Fi maison", 5, "c3"), notes[0])
        assertTrue(notes[1].code)
        assertEquals("", notes[2].ref)
        assertEquals("Mika t'a passé « Wi-Fi maison » du Coffre", VaultNotes.line(notes[0]))
        assertEquals("Mika t'a passé le code 2FA de « GitHub »", VaultNotes.line(notes[1]))
        assertEquals("Mika t'a passé « Netflix » du Coffre · la carte n'est plus valable", VaultNotes.line(notes[2]))
        assertTrue(VaultNotes.read(null).isEmpty())
    }

    @Test fun `où mène Coffre d'une carte du chat`() {
        assertEquals(VaultTarget.Entry(17), VaultNotes.target(VaultEntry(id = 17), "e17"))
        assertEquals(VaultTarget.Card("c3"), VaultNotes.target(VaultEntry(id = 4, mine = false, card = ReceivedCard("c3")), "c3"))
        assertEquals(VaultTarget.Card("c3"), VaultNotes.target(VaultEntry(id = 4), "3"))
    }

    @Test fun `une entrée neuve envoie ce qu'on a rempli, selon sa sorte`() {
        val login = VaultForms.draft(EntryForm(kind = "login", name = " EDF ", key = "EDF", category = 1, login = "a@b.fr", secret = "pw", sites = "edf.fr *.edf.fr", totp = " JBSW ", level = "seule"))
        assertEquals("EDF", login["name"]!!.jsonPrimitive.content)
        assertEquals("edf", login["key"]!!.jsonPrimitive.content)
        assertEquals(2, (login["sites"] as JsonArray).size)
        assertEquals("JBSW", login["totp"]!!.jsonPrimitive.content)
        assertEquals("seule", login["level"]!!.jsonPrimitive.content)
        val note = VaultForms.draft(EntryForm(kind = "note", name = "Portail", secret = "1234#", sites = "x.fr", totp = "X", level = LEVEL_AS_CATEGORY))
        assertNull("une note n'a ni sites", note["sites"])
        assertNull("ni code 2FA", note["totp"])
        assertNull("comme la catégorie : pas de niveau", note["level"])
        assertEquals("1234#", note["secret"]!!.jsonPrimitive.content)
    }

    @Test fun `une modification n'envoie que ce qui change, et ce qui règle l'entrée seulement à son propriétaire`() {
        val x = VaultEntry(id = 4, kind = "login", name = "EDF", key = "edf", category = 1, login = "a@b.fr", sites = listOf("edf.fr"), levelOwn = "", hasNotes = true, hasTotp = true)
        val same = EntryForm.of(x)
        assertTrue(VaultForms.change(x, same, owner = true).isEmpty())
        val f = same.copy(name = "EDF perso", secret = "neuf", sites = "edf.fr, *.edf.fr", level = "accord", category = 2, dropNotes = true, dropTotp = true)
        val mine = VaultForms.change(x, f, owner = true)
        assertEquals(setOf("name", "secret", "sites", "level", "category", "notes", "totp"), mine.keys)
        assertEquals("", mine["notes"]!!.jsonPrimitive.content)
        // un partage « Modifier » : le contenu seulement, ni les sites, ni la catégorie, ni le niveau, ni la clé
        val shared = VaultForms.change(x, f.copy(key = "autre"), owner = false)
        assertEquals(setOf("name", "secret", "notes", "totp"), shared.keys)
        // le niveau de sa catégorie choisi : vide
        val back = VaultForms.change(x.copy(levelOwn = "seule"), EntryForm.of(x.copy(levelOwn = "seule")).copy(level = LEVEL_AS_CATEGORY), owner = true)
        assertEquals("", back["level"]!!.jsonPrimitive.content)
    }

    @Test fun `une clé SSH ne se tape pas - ni sa clé privée ni des sites ne partent d'un formulaire (ADR 0332)`() {
        val x = VaultEntry(id = 12, kind = VaultKinds.SSH, name = "vps deploy", key = "vps-deploy", category = 3, login = "deploy", ssh = VaultSsh(publicKey = "ssh-ed25519 AAAA", fingerprint = "SHA256:abc", type = "ssh-ed25519"))
        val f = EntryForm.of(x).copy(name = "vps", secret = "-----BEGIN OPENSSH PRIVATE KEY-----", sites = "vps.exemple.net")
        assertEquals(setOf("name"), VaultForms.change(x, f, owner = true).keys)
        assertEquals("Clé SSH", VaultWords.kindLabel(VaultKinds.SSH))
        assertEquals("Clé privée", VaultWords.valueLabel(VaultKinds.SSH))
        assertFalse("une clé SSH ne se tape pas", VaultKinds.SSH in VaultKinds.ALL)
    }

    @Test fun `une catégorie - tout en la créant, ce qui change en la réglant`() {
        assertEquals(setOf("name", "icon", "color", "level"), VaultForms.category("Jeux", "star", "violet", "connait").keys)
        val c = VaultCategory(id = 2, name = "Famille", icon = "heart", color = "orange", level = "connait")
        assertTrue(VaultForms.category("Famille", "heart", "orange", "connait", c).isEmpty())
        assertEquals(setOf("level"), VaultForms.category("Famille", "heart", "orange", "accord", c).keys)
    }

    @Test fun `le plan d'un import et combien il créera`() {
        val p = ImportPreview(
            total = 10,
            groups = listOf(
                ImportGroup("Banque", 3, suggestion = ImportSuggestion(category = 4)),
                ImportGroup("Internet/Jeux", 2, suggestion = ImportSuggestion(create = "Jeux")),
                ImportGroup("Corbeille", 1, suggestion = ImportSuggestion(category = 0)),
                ImportGroup("", 4, suggestion = ImportSuggestion(category = 0)),
            ),
            duplicates = listOf(ImportDuplicate(0, 5, "EDF", "EDF")),
        )
        assertEquals("cat:4", VaultForms.defaultChoice(p.groups[0]))
        assertEquals("new", VaultForms.defaultChoice(p.groups[1]))
        assertEquals("none", VaultForms.defaultChoice(p.groups[2]))
        val choices = mapOf("Corbeille" to VaultForms.GroupChoice.SKIP)
        val plan = VaultForms.importPlan(p, choices, VaultForms.DUPLICATES_IGNORE, VaultLevels.INVISIBLE)
        val groups = plan["groups"]!!.toString()
        assertTrue(groups.contains("\"Banque\":{\"category\":4}"))
        assertTrue(groups.contains("\"Internet/Jeux\":{\"create\":\"Jeux\"}"))
        assertTrue(groups.contains("\"Corbeille\":{\"skip\":true}"))
        assertFalse("hors catégorie : le groupe n'est pas nommé", groups.contains("\"\":"))
        assertEquals("ignorer", plan["duplicates"]!!.jsonPrimitive.content)
        assertEquals("invisible", plan["level"]!!.jsonPrimitive.content)
        assertEquals(8, VaultForms.importCount(p, choices, VaultForms.DUPLICATES_IGNORE))
        assertEquals(9, VaultForms.importCount(p, choices, VaultForms.DUPLICATES_SHOW))
    }

    // ── Ce qui se montre, combien de temps ──

    private class Clock(var t: Long = 1_000_000L) : () -> Long {
        override fun invoke(): Long = t
    }

    @Test fun `une valeur révélée se masque d'elle-même après son délai`() {
        val clock = Clock()
        val s = ShownValues(clock)
        s.show(secretKey("e4", "secret"), "s3cr3t", 30)
        assertEquals("s3cr3t", s.get("e4|secret"))
        assertEquals(clock.t + 30_000, s.nextExpiry())
        clock.t += 29_999
        assertTrue(s.has("e4|secret"))
        clock.t += 1
        assertNull("30 s : masquée", s.get("e4|secret"))
        assertEquals(0, s.size)
        assertFalse(s.toString().contains("s3cr3t"))
    }

    @Test fun `révéler de nouveau repart pour un délai entier, masquer et tout masquer`() {
        val clock = Clock()
        val s = ShownValues(clock)
        s.show("a", "1", 30)
        clock.t += 20_000
        s.show("a", "1", 30)
        clock.t += 20_000
        assertEquals("1", s.get("a"))
        s.show("b", "2", 0)
        clock.t += 999
        assertEquals("au moins une seconde", "2", s.get("b"))
        s.hide("a")
        assertNull(s.get("a"))
        s.show("c", "3", 30)
        clock.t += 1
        assertTrue("une échue s'oublie au balayage", s.sweep())
        s.hideAll()
        assertEquals(0, s.size)
        assertNull(s.nextExpiry())
    }

    @Test fun `le code 2FA vit jusqu'à la fin de sa période`() {
        val clock = Clock()
        val c = TotpCodes(clock)
        c.set("e17", TotpCode("482913", 17, 30))
        val shown = c.get("e17")!!
        assertEquals(17, shown.remaining)
        assertEquals(17f / 30f, shown.share, 1e-6f)
        clock.t += 16_500
        assertEquals(1, c.get("e17")!!.remaining)
        clock.t += 500
        assertNull(c.get("e17"))
        assertFalse(ShownCode("482913", 3, 30).toString().contains("482913"))
    }

    @Test fun `le presse-papier se vide seulement s'il tient encore la dernière copie du coffre`() {
        assertTrue(ClipPolicy.shouldClear(3, 3, ClipPolicy.LABEL))
        assertTrue("illisible en arrière-plan : on vide", ClipPolicy.shouldClear(3, 3, null))
        assertFalse("une copie d'ailleurs depuis", ClipPolicy.shouldClear(3, 3, "Notes"))
        assertFalse("une copie du coffre plus récente garde la place", ClipPolicy.shouldClear(2, 3, ClipPolicy.LABEL))
    }

    @Test fun `la fenêtre refuse les captures tant qu'un écran ou une carte le demande`() {
        val applied = mutableListOf<Pair<String, Boolean>>()
        val t = SecureTable<String> { k, on -> applied += k to on }
        val w = "fenêtre"
        t.acquire(w)
        t.acquire(w)
        t.release(w)
        assertTrue(t.held(w))
        t.release(w)
        t.release(w)
        assertEquals(listOf(w to true, w to false), applied)
        assertFalse(t.held(w))
        assertEquals("une fenêtre sans demande n'y reste pas", 0, t.size)
    }

    @Test fun `la table des fenêtres protégées ne retient pas une fenêtre - une activité recréée ne fuit pas`() {
        val t = SecureTable<Any> { _, _ -> }
        var window: Any? = Any()
        val probe = java.lang.ref.WeakReference(window)
        // l'écran tenu puis quitté (une rotation), et un autre encore tenu : ni l'un ni l'autre ne la garde en vie
        t.acquire(window!!)
        t.acquire(window)
        t.release(window)
        window = null
        repeat(50) {
            if (probe.get() == null) return@repeat
            System.gc()
            Thread.sleep(10)
        }
        assertNull("la fenêtre d'avant est libérée", probe.get())
    }

    // ── Le transport et les gestes qui donnent (ses décisions du 2026-12-02) ──

    private fun base(url: String) = (fr.qwartz.mika.data.net.ServerBase.parse(url) as fr.qwartz.mika.data.net.ServerBase.Parsed.Ok).base

    @Test fun `en http, le coffre refuse hors de la maison - la boucle locale, le réseau local et Tailscale passent`() {
        assertTrue(VaultTransport.refused(base("http://203.0.113.5:8001")))
        assertTrue(VaultTransport.refused(base("http://mika.example.org")))
        assertTrue("une adresse IPv6 publique", VaultTransport.refused(base("http://[2a01:cb05::1]:8001")))
        assertFalse(VaultTransport.refused(base("https://mika.example.org")))
        assertFalse(VaultTransport.refused(base("http://localhost:8001")))
        assertFalse(VaultTransport.refused(base("http://10.0.2.2:8001")))
        assertFalse(VaultTransport.refused(base("http://192.168.1.22:8001")))
        assertFalse(VaultTransport.refused(base("http://machine.tail1234.ts.net:8001")))
        assertFalse(VaultTransport.refused(base("http://100.101.102.103:8001")))
        assertFalse("sans session, rien ne part", VaultTransport.refused(null))
        // ce que le serveur dit (son résumé, `secure`) prime : un nom qui mène au réseau local, un mandataire
        assertFalse(VaultTransport.refused(base("http://mika.maison.example.org"), serverSecure = true))
        assertTrue(VaultTransport.refused(base("http://192.168.1.22:8001"), serverSecure = false))
        assertTrue(VaultTransport.refused(base("http://mika.example.org"), serverSecure = null))
        // le refus du serveur, lui, se reconnaît à son statut et à son mot
        assertTrue(VaultTransport.refusedBy(fr.qwartz.mika.data.moi.MoiError(403, "…", reason = "insecure_transport")))
        assertFalse(VaultTransport.refusedBy(fr.qwartz.mika.data.moi.MoiError(403, "Ce n'est pas ouvert pour toi.")))
    }

    @Test fun `ce qui porte une valeur - la valeur, les notes, la graine 2FA, des champs, retirer n'en porte pas`() {
        val x = VaultEntry(id = 4, name = "EDF", kind = VaultKinds.LOGIN, mine = true, hasSecret = true)
        assertFalse(VaultTransport.carriesValue(VaultForms.change(x, EntryForm.of(x).copy(name = "EDF Pro"), owner = true)))
        assertTrue(VaultTransport.carriesValue(VaultForms.change(x, EntryForm.of(x).copy(secret = "neuf"), owner = true)))
        assertTrue(VaultTransport.carriesValue(VaultForms.change(x, EntryForm.of(x).copy(notes = "question : …"), owner = true)))
        assertTrue(VaultTransport.carriesValue(VaultForms.change(x, EntryForm.of(x).copy(totp = "JBSWY3DP"), owner = true)))
        assertFalse(VaultTransport.carriesValue(VaultForms.change(x, EntryForm.of(x).copy(dropNotes = true, dropTotp = true), owner = true)))
        assertTrue(VaultTransport.carriesValue(VaultForms.draft(EntryForm(name = "PIN", fields = listOf(FieldRow(name = "PIN", value = "1234", sealed = true))))))
        // comme le serveur (`api/write.py`) : des champs en plus, même en clair, en portent une
        assertTrue(VaultTransport.carriesValue(VaultForms.draft(EntryForm(name = "Client", fields = listOf(FieldRow(name = "n°", value = "42"))))))
        assertTrue(VaultTransport.carriesValue(kotlinx.serialization.json.JsonObject(mapOf("generate" to kotlinx.serialization.json.JsonPrimitive(true)))))
        assertFalse(VaultTransport.carriesValue(kotlinx.serialization.json.JsonObject(mapOf("generate" to kotlinx.serialization.json.JsonPrimitive(false)))))
    }

    @Test fun `ce que l'historique garde, dit en mots (history_days)`() {
        assertEquals("un an", VaultWords.keptFor(365))
        assertEquals("un an", VaultWords.keptFor(0))
        assertEquals("2 ans", VaultWords.keptFor(730))
        assertEquals("6 mois", VaultWords.keptFor(180))
        assertEquals("un mois", VaultWords.keptFor(30))
        assertEquals("2 semaines", VaultWords.keptFor(14))
        assertEquals("45 jours", VaultWords.keptFor(45))
        assertEquals("un jour", VaultWords.keptFor(1))
    }

    @Test fun `la clé d'un partage du Coffre, et monter son niveau demande l'empreinte`() {
        assertEquals(VaultResource(category = false, id = 12), VaultResource.of("entree:12"))
        assertEquals(VaultResource(category = true, id = 3), VaultResource.of("categorie:3"))
        assertNull(VaultResource.of("boite:pro"))
        assertNull(VaultResource.of("entree:x"))
        assertTrue(VaultGates.raiseNeedsUnlock("utiliser", "modifier"))
        assertTrue(VaultGates.raiseNeedsUnlock("", "utiliser"))
        assertFalse("baisser ne donne rien de plus", VaultGates.raiseNeedsUnlock("modifier", "utiliser"))
        assertFalse(VaultGates.raiseNeedsUnlock("utiliser", "utiliser"))
        assertFalse("retirer", VaultGates.raiseNeedsUnlock("modifier", ""))
    }

    @Test fun `l'empreinte pour ce qui donne la valeur à quelqu'un d'autre, jamais pour retirer ni refuser`() {
        assertTrue(VaultGates.shareNeedsUnlock("utiliser"))
        assertTrue(VaultGates.shareNeedsUnlock("modifier"))
        assertTrue(VaultGates.shareNeedsUnlock("carte"))
        assertFalse(VaultGates.shareNeedsUnlock(""))
        val accept = fr.qwartz.mika.data.net.ApprovalDecision.ACCEPT
        val share = fr.qwartz.mika.data.net.ApprovalDecision.SHARE
        val refuse = fr.qwartz.mika.data.net.ApprovalDecision.REFUSE
        assertTrue(VaultGates.decisionNeedsUnlock("vault.pass", accept))
        assertTrue(VaultGates.decisionNeedsUnlock("vault.pass", share))
        assertFalse(VaultGates.decisionNeedsUnlock("vault.pass", refuse))
        assertFalse("une app, un usage : ils ne donnent rien à une personne", VaultGates.decisionNeedsUnlock("vault.link", accept))
        assertFalse(VaultGates.decisionNeedsUnlock("email.send", accept))
    }
}

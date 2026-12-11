package fr.qwartz.mika.data.net

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Les trames telles que `adapters/web/protocol.py` les écrit (fixtures sous `resources/frames/`). */
class FrameCodecTest {
    private fun fixture(name: String): String =
        requireNotNull(javaClass.classLoader?.getResource("frames/$name")) { "fixture $name" }.readText()

    private inline fun <reified T : ServerFrame> decode(name: String): T {
        val frame = FrameCodec.decode(fixture(name))
        assertTrue("$name → $frame", frame is T)
        return frame as T
    }

    @Test fun `une parole complète`() {
        val s = decode<ServerFrame.Speech>("speech.json")
        assertEquals("Coucou ! [LAUGH] Tu m'as manqué.", s.text)
        assertEquals("happy", s.emotion)
        assertEquals(0.72, s.emotionIntensity, 1e-9)
        assertEquals(listOf(BlendPart("happy", 0.8), BlendPart("playful", 0.35)), s.emotionBlend)
        assertEquals(42L, s.messageId)
        assertEquals(41L, s.userMessageId)
        assertEquals("cabc-1", s.clientMsgId)
        assertFalse(s.isInner)
        assertTrue(s.attachments.isEmpty())
    }

    @Test fun `une pensée à voix haute n'a pas d'identifiant`() {
        val s = decode<ServerFrame.Speech>("speech_inner.json")
        assertTrue(s.isInner)
        assertNull(s.messageId)
        assertNull(s.clientMsgId)
    }

    @Test fun `elle dort — une parole sans texte rattachée au message`() {
        val s = decode<ServerFrame.Speech>("speech_asleep.json")
        assertEquals("", s.text)
        assertEquals(MikaProtocol.VOICE_REASON_ASLEEP, s.voiceReason)
        assertEquals(57L, s.userMessageId)
        assertEquals("cnuit-3", s.clientMsgId)
    }

    @Test fun `la réponse de repli vient de la machine`() {
        val s = decode<ServerFrame.Speech>("speech_error.json")
        assertEquals(MikaProtocol.SOURCE_ERROR, s.source)
        assertNull(s.messageId)
    }

    @Test fun `les fichiers de Mika arrivent avec la parole`() {
        val s = decode<ServerFrame.Speech>("speech_files.json")
        val f = s.attachments.single()
        assertEquals("0123456789abcdef0123456789abcdef", f.id)
        assertEquals("courses.md", f.name)
        assertEquals("text/markdown", f.mime)
        assertEquals(312L, f.size)
        assertEquals("/files/0123456789abcdef0123456789abcdef", f.url)
        assertEquals(true, f.available)
    }

    @Test fun `un historique garde ses lignes lisibles et écarte la ligne cassée`() {
        val h = decode<ServerFrame.History>("history.json")
        assertTrue(h.isInitial)
        val messages = h.messages!!
        assertEquals(listOf(10L, 11L), messages.map { it.id })
        assertEquals("a1b2c3d4e5f60708", h.life)
        assertTrue(h.truncated)
        assertFalse(h.reset)
        assertEquals(11L, h.lastId)
        assertEquals(1759572002000.5, messages[1].ts!!, 1e-3)
        assertEquals(listOf(AttachmentRef(name = "chat.png", kind = "image")), messages[0].attachments)
        assertEquals(false, messages[1].attachments.single().available)
    }

    @Test fun `un historique sans liste de messages reste un historique`() {
        val h = FrameCodec.decode("""{"type":"history","mode":"catchup","last_id":3}""") as ServerFrame.History
        assertNull(h.messages)
        assertEquals(3L, h.lastId)
    }

    @Test fun `un accusé porte ce qui a été écarté`() {
        val a = decode<ServerFrame.Ack>("ack_rejected.json")
        assertEquals("c42", a.clientMsgId)
        assertEquals("accepted", a.status)
        assertEquals(
            listOf(RejectedAttachment("gros.png", "too_large"), RejectedAttachment("6e.pdf", "too_many")),
            a.rejectedAttachments,
        )
    }

    @Test fun `un second accusé dit pourquoi la réponse ne viendra pas`() {
        val a = decode<ServerFrame.Ack>("ack_no_reply.json")
        assertEquals("no_reply", a.status)
        assertEquals("no_model", a.reason)
        assertEquals("/admin/reglages/fournisseurs", a.href)
        assertNotNull(a.detail)
    }

    @Test fun `une humeur entre deux tours`() {
        val e = decode<ServerFrame.EmotionUpdate>("emotion_update.json")
        assertEquals("curious", e.emotion)
        assertEquals(0.41, e.emotionIntensity, 1e-9)
        assertEquals(2, e.emotionBlend.size)
    }

    @Test fun `un état intérieur complet`() {
        val s = decode<ServerFrame.InnerStateUpdate>("inner_state_full.json").state
        assertEquals("awake", s.sleepPhase)
        assertEquals(0.734, s.energy!!, 1e-9)
        val circadian = s.circadian!!
        assertEquals("evening", circadian.phase)
        assertEquals(21.0, circadian.hour, 0.0)
        assertEquals(0.9, s.drives!!["curiosity"]!!.tension, 1e-9)
        assertEquals(0.62, s.estime!!, 1e-9)
        assertEquals(true, s.personScope)
        assertEquals("Adrien", s.identity!!.knownAs)
        assertEquals("Son journal d'hier", s.todayJournal!!.title)
        assertEquals("associative", s.lastDream!!.dreamType)
        assertEquals("Je suis quelqu'un qui…", s.selfNarrative!!.content)
        assertEquals("impersonnel", s.projects!!.single().modeLabel)
        assertEquals("friend", s.personProfile!!.closeness)
        assertEquals(listOf("Lui envoyer le lien"), s.pendingCommitments)
        assertTrue(s.malformed.isEmpty())
    }

    @Test fun `un état intérieur minimal ne parle de personne`() {
        val s = decode<ServerFrame.InnerStateUpdate>("inner_state_minimal.json").state
        assertEquals("rem", s.sleepPhase)
        assertEquals(false, s.personScope)
        assertNull(s.identity)
        assertNull(s.todayJournal)
        assertEquals(emptyList<Rumination>(), s.ruminations)
    }

    @Test fun `une section malformée est isolée, le reste du panneau passe`() {
        val s = decode<ServerFrame.InnerStateUpdate>("inner_state_malformed.json").state
        assertEquals("deep_sleep", s.sleepPhase)
        assertNull(s.energy)
        assertNull(s.circadian)
        assertNull(s.drives)
        assertEquals(setOf("energy", "circadian", "drives"), s.malformed)
        assertEquals("ok", s.ruminations!!.single().summary)
        assertEquals("Toujours là.", s.selfNarrative!!.content)
    }

    @Test fun `un type inconnu est ignoré, pas fatal`() {
        assertEquals(ServerFrame.Unknown("avatar_state"), FrameCodec.decode("""{"type":"avatar_state","state":{}}"""))
    }

    @Test fun `une trame d'un type connu mais illisible devient inconnue`() {
        assertEquals(ServerFrame.Unknown("ack"), FrameCodec.decode("""{"type":"ack","client_msg_id":{"x":1}}"""))
    }

    @Test fun `sans type ou sans JSON, rien`() {
        assertNull(FrameCodec.decode("{pas du json"))
        assertNull(FrameCodec.decode("""{"text":"sans type"}"""))
        assertNull(FrameCodec.decode("""[1,2]"""))
        assertNull(FrameCodec.decode("""{"type":3}"""))
        assertNull(FrameCodec.decode(""))
    }

    @Test fun `un pong renvoie l'heure telle quelle`() {
        assertEquals(ServerFrame.Pong(1.7e12), FrameCodec.decode("""{"type":"pong","t":1700000000000}"""))
        assertEquals(ServerFrame.Pong(null), FrameCodec.decode("""{"type":"pong","t":null}"""))
    }

    @Test fun `les trames de contrôle du client, au JSON exact`() {
        assertEquals("""{"type":"sync","after_id":42}""", FrameCodec.sync(42))
        assertEquals("""{"type":"ping","t":1700000000123}""", FrameCodec.ping(1_700_000_000_123))
        assertEquals("""{"type":"presence","here":true}""", FrameCodec.presence(true))
        assertEquals("""{"type":"presence","here":false}""", FrameCodec.presence(false))
        assertEquals("""{"type":"gesture","gesture":"pet","seconds":4.5}""", FrameCodec.gesture(MikaProtocol.GESTURE_PET, 4.5f))
    }

    // ── Cartes d'accord (ADR 0064) ───────────────────────────────────────────────────────

    @Test fun `des cartes d'accord — les lisibles passent, les mal formées sont écartées une à une`() {
        val a = decode<ServerFrame.Approvals>("approvals.json")
        assertEquals(listOf(905L, 906L, 912L), a.items.map { it.id })

        val first = a.items[0]
        assertEquals("Appeler « prevision » (meteo) : {\"ville\": \"Lyon\"}", first.title)
        assertEquals("Service : meteo\nOutil : prevision\nCe qui partira :\n{\n \"ville\": \"Lyon\"\n}", first.text)
        assertEquals("3f9c0a7e", first.digest)
        assertEquals("", first.blocked)
        assertEquals(1_790_602_215_002L, first.expiresAt)
        assertTrue(first.complete)

        // Le doublon de 905 ne remplace pas la première.
        assertEquals("3f9c0a7e", a.items.single { it.id == 905L }.digest)

        val blocked = a.items[1]
        assertEquals("l'outil a changé depuis la demande", blocked.blocked)
        assertNull(blocked.expiresAt)

        // Rien d'autre que l'identifiant : lisible, vide (elle ne pourra qu'être refusée).
        val bare = a.items[2]
        assertEquals("", bare.text)
        assertEquals("", bare.digest)
        assertEquals("", bare.blocked)
    }

    @Test fun `une carte dit ce qu'elle veut faire et son brouillon, sans jamais s'en faire écarter (ADR 0191)`() {
        val a = FrameCodec.decode(
            """{"type":"approvals","items":[""" +
                """{"id":1,"digest":"ab","capability":"email.send","draft":"d-42"},""" +
                """{"id":2,"digest":"ab","capability":"teams.send","draft":7},""" +
                """{"id":3,"digest":"ab","capability":{"x":1},"draft":"${"z".repeat(MikaProtocol.MAX_APPROVAL_DRAFT_CHARS + 1)}"},""" +
                """{"id":4,"digest":"ab"}]}""",
        ) as ServerFrame.Approvals
        assertEquals(listOf(1L, 2L, 3L, 4L), a.items.map { it.id })
        assertEquals("email.send" to "d-42", a.items[0].capability to a.items[0].draft)
        // un brouillon qui n'est pas une chaîne, ou coupé, ne désigne rien : vide
        assertEquals("teams.send" to "", a.items[1].capability to a.items[1].draft)
        assertEquals("" to "", a.items[2].capability to a.items[2].draft)
        assertEquals("" to "", a.items[3].capability to a.items[3].draft)
    }

    @Test fun `une carte du coffre dit les décisions qu'elle propose en plus (« share », ADR 0329)`() {
        val a = FrameCodec.decode(
            """{"type":"approvals","items":[""" +
                """{"id":1,"digest":"ab","capability":"vault.pass","choices":["share"]},""" +
                """{"id":2,"digest":"ab","capability":"vault.pass","choices":[]},""" +
                """{"id":3,"digest":"ab","capability":"vault.pass","choices":"share"},""" +
                """{"id":4,"digest":"ab","capability":"vault.pass","choices":[7,"share","share"]}]}""",
        ) as ServerFrame.Approvals
        assertEquals(listOf(listOf("share"), emptyList(), emptyList(), listOf("share")), a.items.map { it.choices })
    }

    @Test fun `une liste vide est une liste — elle efface ce qui était montré`() {
        assertEquals(ServerFrame.Approvals(emptyList()), FrameCodec.decode("""{"type":"approvals","items":[]}"""))
    }

    @Test fun `sans items lisible, la trame est ignorée plutôt que de vider la liste`() {
        assertEquals(ServerFrame.Unknown("approvals"), FrameCodec.decode("""{"type":"approvals"}"""))
        assertEquals(ServerFrame.Unknown("approvals"), FrameCodec.decode("""{"type":"approvals","items":null}"""))
        assertEquals(ServerFrame.Unknown("approvals"), FrameCodec.decode("""{"type":"approvals","items":{"id":1}}"""))
    }

    @Test fun `une empreinte de plus de 128 caractères est écartée`() {
        val ok = "a".repeat(128)
        val tooLong = "a".repeat(129)
        val a = FrameCodec.decode(
            """{"type":"approvals","items":[{"id":1,"text":"x","digest":"$ok"},{"id":2,"text":"x","digest":"$tooLong"}]}""",
        ) as ServerFrame.Approvals
        assertEquals(listOf(1L), a.items.map { it.id })
    }

    @Test fun `un texte trop long est coupé et la carte marquée incomplète, un titre trop long est coupé`() {
        val text = "x".repeat(MikaProtocol.MAX_APPROVAL_TEXT_CHARS + 10)
        val title = "t".repeat(MikaProtocol.MAX_APPROVAL_TITLE_CHARS + 10)
        val a = FrameCodec.decode(
            """{"type":"approvals","items":[{"id":3,"title":"$title","text":"$text","digest":"ab"}]}""",
        ) as ServerFrame.Approvals
        val card = a.items.single()
        assertFalse(card.complete)
        assertEquals(MikaProtocol.MAX_APPROVAL_TEXT_CHARS, card.text.length)
        assertEquals(MikaProtocol.MAX_APPROVAL_TITLE_CHARS, card.title.length)
        assertTrue(card.title.endsWith("…"))
    }

    @Test fun `une échéance à virgule est lue, une échéance nulle ou négative écarte la carte`() {
        val a = FrameCodec.decode(
            """{"type":"approvals","items":[{"id":1,"digest":"ab","expires_at":1790602215002.0},""" +
                """{"id":2,"digest":"ab","expires_at":0},{"id":3,"digest":"ab","expires_at":-5}]}""",
        ) as ServerFrame.Approvals
        assertEquals(listOf(1L), a.items.map { it.id })
        assertEquals(1_790_602_215_002L, a.items.single().expiresAt)
    }

    @Test fun `le sort d'une décision`() {
        assertEquals(
            ServerFrame.ApprovalResult(905, "approved"),
            FrameCodec.decode("""{"type":"approval_result","id":905,"status":"approved"}"""),
        )
        assertEquals(
            ServerFrame.ApprovalResult(905, "quelque chose de nouveau"),
            FrameCodec.decode("""{"type":"approval_result","id":905,"status":"quelque chose de nouveau"}"""),
        )
        assertEquals(ServerFrame.Unknown("approval_result"), FrameCodec.decode("""{"type":"approval_result","id":"905","status":"approved"}"""))
        assertEquals(ServerFrame.Unknown("approval_result"), FrameCodec.decode("""{"type":"approval_result","id":905}"""))
        assertEquals(ServerFrame.Unknown("approval_result"), FrameCodec.decode("""{"type":"approval_result","id":0,"status":"approved"}"""))
    }

    @Test fun `une décision d'accord, au JSON exact`() {
        assertEquals(
            """{"type":"approval","id":905,"decision":"accept","digest":"3f9c"}""",
            FrameCodec.approval(905, ApprovalDecision.ACCEPT, "3f9c"),
        )
        assertEquals(
            """{"type":"approval","id":7,"decision":"refuse","digest":""}""",
            FrameCodec.approval(7, ApprovalDecision.REFUSE, ""),
        )
        // « Partager durablement » une demande du coffre (ADR 0329) : la décision `share`
        assertEquals(
            """{"type":"approval","id":12,"decision":"share","digest":"a1"}""",
            FrameCodec.approval(12, ApprovalDecision.SHARE, "a1"),
        )
    }

    @Test fun `le sort d'un avis sur une de ses réponses, et la trame qui le donne (ADR 0113)`() {
        val got = FrameCodec.decode(
            """{"type":"verdict_result","message_id":812,"verdict":"ko","comment":"trop long","status":"ok"}""",
        )
        assertEquals(ServerFrame.VerdictResult(812, "ko", "trop long", "ok"), got)
        assertEquals(ServerFrame.Unknown("verdict_result"), FrameCodec.decode("""{"type":"verdict_result","status":"ok"}"""))
        val sent = FrameCodec.verdict(812, "ko", "  juste « salut ! »  ")
        assertTrue(sent.contains("\"type\":\"verdict\"") && sent.contains("\"comment\":\"juste « salut ! »\""))
        assertTrue(FrameCodec.verdict(812, "", "oublié").contains("\"comment\":\"\""))
        val h = FrameCodec.decode(
            """{"type":"history","mode":"initial","last_id":812,"messages":[{"id":812,"role":"assistant","text":"Coucou",""" +
                """"ts":1790601615002,"verdict":"ko","verdict_note":"trop long"}]}""",
        ) as ServerFrame.History
        assertEquals("ko", h.messages!!.single().verdict)
        assertEquals("trop long", h.messages!!.single().verdictNote)
    }

    @Test fun `le mode pro d'une parole et d'une ligne d'historique, et ses outils (ADR 0116)`() {
        val s = FrameCodec.decode(
            """{"type":"speech","text":"Voilà le mail…","speak":false,"voice_reason":"pro","mode":"pro",""" +
                """"message_id":812,"user_message_id":811}""",
        ) as ServerFrame.Speech
        assertTrue(s.isPro)
        assertEquals(MikaProtocol.VOICE_REASON_PRO, s.voiceReason)
        assertFalse((FrameCodec.decode("""{"type":"speech","text":"coucou","mode":""}""") as ServerFrame.Speech).isPro)
        assertFalse((FrameCodec.decode("""{"type":"speech","text":"coucou"}""") as ServerFrame.Speech).isPro)

        val h = FrameCodec.decode(
            """{"type":"history","mode":"initial","last_id":812,"messages":[""" +
                """{"id":811,"role":"user","text":"trouve le mail","ts":1790601613000,"mode":"pro"},""" +
                """{"id":812,"role":"assistant","text":"Voilà","ts":1790601615002,"mode":"pro",""" +
                """"tools":[{"name":"email_search","ok":true},{"name":"email_read","ok":false},{"ok":true},{"name":7},"x"]},""" +
                """{"id":813,"role":"assistant","text":"cassé","mode":"pro","tools":"pas une liste"},""" +
                """{"id":814,"role":"assistant","text":"ordinaire"}]}""",
        ) as ServerFrame.History
        val (user, reply, broken, plain) = h.messages!!
        assertEquals("pro", user.mode)
        assertNull(user.tools)
        assertEquals(listOf(ToolUse("email_search", true), ToolUse("email_read", false)), reply.tools)
        // une liste cassée n'emporte pas le message
        assertEquals("cassé", broken.text)
        assertNull(broken.tools)
        assertNull(plain.mode)
        assertNull(plain.tools)
    }

    @Test fun `ses outils en direct - les quatre phases (ADR 0116)`() {
        val start = FrameCodec.decode(
            """{"type":"tool","episode":"01JB","reply_to":811,"phase":"start","call_id":"toolu_1",""" +
                """"name":"memory_search","args":"{\"query\": \"anniversaire de Léa\"}","at":1790601613001}""",
        )
        assertEquals(
            ServerFrame.Tool("01JB", 811, "start", callId = "toolu_1", name = "memory_search",
                args = "{\"query\": \"anniversaire de Léa\"}", at = 1790601613001),
            start,
        )
        val end = FrameCodec.decode(
            """{"type":"tool","episode":"01JB","reply_to":811,"phase":"end","call_id":"toolu_1","name":"memory_search",""" +
                """"ok":true,"result":"3 souvenirs : …","duration_ms":182,"at":1790601613183}""",
        ) as ServerFrame.Tool
        assertEquals(true, end.ok)
        assertEquals("3 souvenirs : …", end.result)
        assertEquals(182L, end.durationMs)
        val note = FrameCodec.decode(
            """{"type":"tool","episode":"01JB","reply_to":null,"phase":"note","text":"Je regarde dans ta boîte…","at":1}""",
        ) as ServerFrame.Tool
        assertNull(note.replyTo)
        assertEquals("Je regarde dans ta boîte…", note.text)
        val done = FrameCodec.decode("""{"type":"tool","episode":"01JB","reply_to":811,"phase":"done","outcome":"done"}""")
            as ServerFrame.Tool
        assertEquals("done", done.outcome)
        assertNull(done.at)
    }

    @Test fun `une trame d'outil illisible est inconnue, un texte trop long est coupé`() {
        val unknown = ServerFrame.Unknown(MikaProtocol.TYPE_TOOL)
        assertEquals(unknown, FrameCodec.decode("""{"type":"tool","episode":"e","phase":"ailleurs"}"""))
        assertEquals(unknown, FrameCodec.decode("""{"type":"tool","phase":"start","call_id":"c"}"""))
        assertEquals(unknown, FrameCodec.decode("""{"type":"tool","episode":"","phase":"start"}"""))
        val long = "x".repeat(MikaProtocol.MAX_TOOL_TEXT_CHARS + 50)
        val t = FrameCodec.decode(
            """{"type":"tool","episode":"e","reply_to":"811","phase":"end","call_id":"c","ok":"oui","result":"$long",""" +
                """"duration_ms":-3}""",
        ) as ServerFrame.Tool
        assertEquals(MikaProtocol.MAX_TOOL_TEXT_CHARS, t.result.length)
        assertTrue(t.result.endsWith("…"))
        // un identifiant en chaîne, un `ok` qui n'est pas un booléen, une durée négative : rien
        assertNull(t.replyTo)
        assertNull(t.ok)
        assertNull(t.durationMs)
    }

    // ── Sa position (ADR 0119) ───────────────────────────────────────────────────────────

    @Test fun `où est la personne, au JSON exact - la précision et le lieu omis quand on ne les a pas`() {
        assertEquals(
            """{"type":"where","lat":45.764043,"lon":4.835659,"accuracy":12,"label":"Rue de la République, Lyon","age_ms":1500}""",
            FrameCodec.where(45.764043, 4.835659, 12, "Rue de la République, Lyon", 1_500),
        )
        assertEquals(
            """{"type":"where","lat":-33.5,"lon":151.25,"age_ms":0}""",
            FrameCodec.where(-33.5, 151.25, 0, "", -40),
        )
        assertEquals("""{"type":"where","off":true}""", FrameCodec.whereOff())
        val long = FrameCodec.where(1.0, 2.0, 5, "x".repeat(300), 0)
        assertTrue(long.contains("\"label\":\"${"x".repeat(MikaProtocol.MAX_WHERE_LABEL_CHARS)}\""))
    }

    @Test fun `ses petites bulles d'une parole - le lieu, de quand, les sortes inconnues écartées`() {
        val s = FrameCodec.decode(
            """{"type":"speech","text":"Tu es à Lyon !","message_id":812,"notes":[""" +
                """{"kind":"location","text":"Rue de la République, Lyon","at":1760889000000},""" +
                """{"kind":"weather","text":"il pleut","at":1},""" +
                """{"kind":"location","text":"","at":1760889000000.0},""" +
                """{"kind":"location","text":7},"x",{"text":"sans sorte"}]}""",
        ) as ServerFrame.Speech
        assertEquals("Tu es à Lyon !", s.text)
        assertEquals(
            listOf(
                MessageNote("location", "Rue de la République, Lyon", 1_760_889_000_000),
                MessageNote("location", "", 1_760_889_000_000),
                // un texte qui n'est pas une chaîne vaut vide, un instant absent vaut 0
                MessageNote("location", "", 0),
            ),
            s.notes,
        )
        assertNull((FrameCodec.decode("""{"type":"speech","text":"coucou"}""") as ServerFrame.Speech).notes)
        assertNull((FrameCodec.decode("""{"type":"speech","text":"coucou","notes":[{"kind":"weather"}]}""") as ServerFrame.Speech).notes)
    }

    @Test fun `ses notes de carte passent avec ce qu'elles ouvrent, une note vidée aussi (ADR 0196)`() {
        val s = FrameCodec.decode(
            """{"type":"speech","text":"Voilà","message_id":9,"notes":[""" +
                """{"kind":"look","text":"Dormir · près de Talloires","at":1790601500000,"ref":"812"},""" +
                """{"kind":"trip","text":"Les Alpes","at":1790601520000,"ref":640},""" +
                """{"kind":"map","text":"Le lac","ref":{"x":1}},""" +
                """{"kind":"trip","text":"","at":0},""" +
                """{"kind":"location","text":"Lyon","at":1,"ref":"99"},""" +
                """{"kind":"meteo","text":"Soleil","ref":"9"}]}""",
        ) as ServerFrame.Speech
        assertEquals(
            listOf(
                MessageNote("look", "Dormir · près de Talloires", 1_790_601_500_000, "812"),
                MessageNote("trip", "Les Alpes", 1_790_601_520_000, "640"),
                // ce qui n'est ni une chaîne ni un entier n'ouvre rien ; une note vidée reste (elle remplace l'ancienne)
                MessageNote("map", "Le lac", 0, ""),
                MessageNote("trip", "", 0, ""),
                // la bulle 📍 n'ouvre rien
                MessageNote("location", "Lyon", 1, ""),
            ),
            s.notes,
        )
    }

    @Test fun `des petites bulles cassées n'emportent ni la parole ni la ligne d'historique`() {
        val s = FrameCodec.decode("""{"type":"speech","text":"coucou","message_id":3,"notes":"pas une liste"}""")
        assertTrue("$s", s is ServerFrame.Speech)
        assertEquals("coucou", (s as ServerFrame.Speech).text)
        assertNull(s.notes)
        assertEquals(3L, s.messageId)

        val h = FrameCodec.decode(
            """{"type":"history","mode":"initial","last_id":813,"messages":[""" +
                """{"id":811,"role":"assistant","text":"Tu es au parc","ts":1790601615002,""" +
                """"notes":[{"kind":"location","text":"Parc de la Tête d'Or, Lyon","at":1790601500000}]},""" +
                """{"id":812,"role":"assistant","text":"cassé","notes":{"kind":"location"}},""" +
                """{"id":813,"role":"assistant","text":"pro","mode":"pro","tools":[{"name":"location_where","ok":true}],""" +
                """"notes":[{"kind":"location","text":"45.764043,4.835659","at":1790601500000}]}]}""",
        ) as ServerFrame.History
        val (park, broken, pro) = h.messages!!
        assertEquals(listOf(MessageNote("location", "Parc de la Tête d'Or, Lyon", 1_790_601_500_000)), park.notes)
        assertEquals("cassé", broken.text)
        assertNull(broken.notes)
        // ses outils et ses bulles se lisent chacun à part
        assertEquals(listOf(ToolUse("location_where", true)), pro.tools)
        assertEquals("45.764043,4.835659", pro.notes!!.single().text)
    }
}

package fr.qwartz.mika.data.moi

import fr.qwartz.mika.data.auth.Credentials
import fr.qwartz.mika.data.net.ServerBase
import fr.qwartz.mika.data.net.Topics
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

@OptIn(ExperimentalCoroutinesApi::class)
class AppearanceRepositoryTest {
    private val server = MockWebServer()
    private val tissues = List(117) { """{"volume":1}""" }.joinToString(",")
    private val profile = """{"aspect":{"taille":1,"coiffure":3},"tissus":[$tissues],"cheveux":0.16,"liberte":0,"ecartPoitrine":0}"""
    private val applied = """{"version":1,"active":$profile,"slots":["privé"]}"""
    private val disabled = """{"version":1,"active":null}"""
    private var onResponse: () -> Unit = {}

    @Before fun start() = server.start()
    @After fun stop() = server.close()

    private fun TestScope.repository(): AppearanceRepository {
        val client = OkHttpClient.Builder().readTimeout(2, TimeUnit.SECONDS).addInterceptor { chain ->
            chain.proceed(chain.request()).also { onResponse() }
        }.build()
        val base = (ServerBase.parse(server.url("/mika").toString()) as ServerBase.Parsed.Ok).base
        val credentials = Credentials(base, "mw_test")
        val api = MoiApi(client, { credentials }, {}, StandardTestDispatcher(testScheduler))
        return AppearanceRepository(api, this)
    }

    private fun answer(body: String, code: Int = 200) = server.enqueue(MockResponse.Builder().code(code).body(body).build())

    @Test fun `la fenêtre lit seulement le profil actif sous le jeton et le relit sur réglage et reconnexion`() = runTest {
        val repo = repository()
        val live = Live()
        answer(applied)
        val window = backgroundScope.launch {
            live.follow(repo.topics, ready = repo::refresh) { repo.refresh() }
        }
        runCurrent()
        val request = server.takeRequest(2, TimeUnit.SECONDS)!!
        assertEquals("GET", request.method)
        assertEquals("/mika/api/moi/apparence", request.url.encodedPath)
        assertEquals("Bearer mw_test", request.headers["Authorization"])
        assertEquals(profile, repo.active.value)
        live.onChanged(mapOf(Topics.MAIL to null))
        runCurrent()
        assertEquals(1, server.requestCount)

        answer(disabled)
        live.onChanged(mapOf(Topics.SETTINGS to null))
        runCurrent()
        assertNull(repo.active.value)
        answer(applied)
        live.onOpened()
        runCurrent()
        assertEquals(profile, repo.active.value)
        window.cancel()
        runCurrent()
        live.onOpened()
        runCurrent()
        assertEquals(3, server.requestCount)
    }

    @Test fun `une panne ou une forme inconnue garde le profil, un ancien serveur rend le modèle habituel`() = runTest {
        val repo = repository()
        fun read(body: String, status: Int = 200) {
            answer(body, status)
            repo.refresh()
            runCurrent()
        }
        read("{}", 503)
        assertNull(repo.active.value)
        read(applied)
        read("{}", 503)
        assertEquals(profile, repo.active.value)
        for (invalid in listOf("""{"version":2,"active":null}""", """{"version":1}""",
            """{"version":1,"active":{"aspect":{},"tissus":[]}}""", "illisible")) {
            read(invalid)
            assertEquals(profile, repo.active.value)
        }
        read("{}", 404)
        assertNull(repo.active.value)
    }

    @Test fun `la fermeture du compte efface le profil même quand une lecture revient après`() = runTest {
        val repo = repository()
        answer(applied)
        repo.refresh()
        runCurrent()
        assertEquals(profile, repo.active.value)
        onResponse = repo::clear
        answer(applied)
        repo.refresh()
        runCurrent()
        assertNull(repo.active.value)
        onResponse = {}
        answer(applied)
        repo.refresh()
        runCurrent()
        assertEquals(profile, repo.active.value)
    }
}

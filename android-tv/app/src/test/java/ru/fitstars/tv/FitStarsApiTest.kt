package ru.fitstars.tv

import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class FitStarsApiTest {
    @Test
    fun usesCategoryAndAccountEndpointsWithTheTvToken() = runBlocking {
        val requests = mutableListOf<String>()
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val request = chain.request()
            val body = Buffer().apply { request.body?.writeTo(this) }.readUtf8()
            requests += "${request.method} ${request.url.encodedPath} ${request.url.query.orEmpty()} $body".trimEnd()
            val (code, json) = when (request.url.encodedPath.substringAfter("/api/tv/v1/")) {
                "categories" -> 200 to """{"categories":["Сила & баланс"]}"""
                "packs" -> 200 to """{"items":[],"next_offset":48}"""
                "profile/history" -> 200 to """{"items":[{"key":"courses/a/2","section":"courses","slug":"a","title":"Second","training_id":"2","video_media":"video2","cover_media":null,"href":"/courses/a"}],"next_offset":48}"""
                "profile/favorites" -> 409 to "{}"
                "profile/favorite" -> 200 to """{"enabled":${request.method == "POST"}}"""
                "profile/watch" -> 200 to """{"saved":true}"""
                "logout" -> 204 to ""
                else -> 404 to "{}"
            }
            Response.Builder().request(request).protocol(Protocol.HTTP_1_1)
                .code(if (request.header("Authorization") == "Bearer session") code else 401)
                .message("Fixture response").body(json.toResponseBody()).build()
        }.build()
        val api = FitStarsApi("https://fitstars.example", client)
        val category = api.categories("session", Section.Courses).single()
        assertEquals(48, api.packs("session", Section.Courses, 24, 24, category).nextOffset)
        assertEquals(
            PlaybackTarget("courses/a/2", "Second", "video2"),
            api.profile("session", ProfileList.History, 24, 24).items.single().historyPlayback(),
        )
        val error = runCatching { api.profile("session", ProfileList.Favorites, 0, 24) }.exceptionOrNull()
        assertTrue(error is ApiFailure && error.status == 409)
        assertEquals(false, api.favorite("session", "courses/a"))
        assertTrue(api.setFavorite("session", "courses/a", true))
        api.watch("session", "courses/a/2")
        api.logout("session")
        val path = "/api/tv/v1"
        assertEquals(listOf(
            "GET $path/categories section=courses",
            "GET $path/packs section=courses&offset=24&limit=24&category=Сила & баланс",
            "GET $path/profile/history offset=24&limit=24",
            "GET $path/profile/favorites offset=0&limit=24",
            "GET $path/profile/favorite key=courses/a",
            """POST $path/profile/favorite  {"key":"courses/a","enabled":true}""",
            """POST $path/profile/watch  {"key":"courses/a/2"}""",
            "POST $path/logout",
        ), requests)
    }

    @Test
    fun authorizesCatalogueAndDecodesPairingResponses() = runBlocking {
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val request = chain.request()
            val (code, json) = when (request.url.encodedPath.substringAfter("/api/tv/v1/")) {
                "pairings/redeem" -> if (Buffer().apply { request.body?.writeTo(this) }.readUtf8().contains("approved")) {
                    200 to """{"token":"session","expires_at":"2026-12-03T22:00:00Z"}"""
                } else {
                    200 to """{"state":"pending"}"""
                }
                "packs" -> if (request.header("Authorization") == "Bearer session") {
                    200 to """{"items":[{"section":"programs","slug":"item","title":"Test","cover_media":null}],"next_offset":null}"""
                } else {
                    401 to "{}"
                }
                else -> 404 to "{}"
            }
            Response.Builder().request(request).protocol(Protocol.HTTP_1_1)
                .code(code).message("Fixture response").body(json.toResponseBody()).build()
        }.build()
        val api = FitStarsApi("https://fitstars.example", client)
        assertEquals(PairingResult.Pending, api.redeemPairing("waiting"))
        val accepted = api.redeemPairing("approved") as PairingResult.Accepted
        assertEquals("item", api.packs(accepted.session.token, Section.Programs, 0, 10).items.single().slug)
        val error = runCatching { api.packs("bad", Section.Programs, 0, 10) }.exceptionOrNull()
        assertTrue(error is ApiFailure && error.status == 401)
    }
}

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

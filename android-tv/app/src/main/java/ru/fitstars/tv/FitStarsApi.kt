package ru.fitstars.tv

import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

class ApiFailure(val status: Int) : IOException("FitStars API: $status")

class FitStarsApi(
    origin: String,
    private val http: OkHttpClient = OkHttpClient.Builder()
        .followRedirects(false)
        .callTimeout(15, TimeUnit.SECONDS)
        .build(),
) : TvApi {
    private val base = origin.toHttpUrl()
    private val json = Json { ignoreUnknownKeys = true }
    private val contentType = "application/json".toMediaType()

    private fun url(vararg path: String): HttpUrl.Builder =
        base.newBuilder().addPathSegments("api/tv/v1").apply { path.forEach { addPathSegment(it) } }

    private suspend fun send(builder: Request.Builder, token: String? = null): String = withContext(Dispatchers.IO) {
        if (token != null) builder.header("Authorization", "Bearer $token")
        http.newCall(builder.build()).execute().use { response ->
            if (!response.isSuccessful) throw ApiFailure(response.code)
            response.body?.string() ?: throw IOException("Missing response body")
        }
    }

    override suspend fun createPairing(): Pairing = json.decodeFromString(
        send(Request.Builder().url(url("pairings").build()).post("{}".toRequestBody(contentType))),
    )

    override suspend fun redeemPairing(deviceSecret: String): PairingResult {
        val body = json.encodeToString(RedeemPairing.serializer(), RedeemPairing(deviceSecret))
        val response = send(Request.Builder().url(url("pairings", "redeem").build()).post(body.toRequestBody(contentType)))
        return if ("state" in json.parseToJsonElement(response).jsonObject) PairingResult.Pending
        else PairingResult.Accepted(json.decodeFromString(response))
    }

    override suspend fun packs(token: String, section: Section, offset: Int, limit: Int): PackPage =
        json.decodeFromString(send(Request.Builder().url(
            url("packs").addQueryParameter("section", section.name.lowercase())
                .addQueryParameter("offset", offset.toString()).addQueryParameter("limit", limit.toString()).build(),
        ), token))

    override suspend fun pack(token: String, section: Section, slug: String): Pack =
        json.decodeFromString(send(Request.Builder().url(url("packs", section.name.lowercase(), slug).build()), token))

    override suspend fun media(token: String, id: String): MediaLink =
        json.decodeFromString(send(Request.Builder().url(url("media", id).build()), token))
}

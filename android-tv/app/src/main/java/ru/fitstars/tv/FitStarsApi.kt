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

    override suspend fun logout(token: String) {
        send(Request.Builder().url(url("logout").build()).post("".toRequestBody()), token)
    }

    override suspend fun categories(token: String, section: Section): List<String> =
        json.decodeFromString<Categories>(send(Request.Builder().url(
            url("categories").addQueryParameter("section", section.name.lowercase()).build(),
        ), token)).categories

    override suspend fun packs(token: String, section: Section, offset: Int, limit: Int, category: String?): PackPage =
        json.decodeFromString(send(Request.Builder().url(
            url("packs").addQueryParameter("section", section.name.lowercase())
                .addQueryParameter("offset", offset.toString()).addQueryParameter("limit", limit.toString())
                .apply { if (category != null) addQueryParameter("category", category) }.build(),
        ), token))

    override suspend fun pack(token: String, section: Section, slug: String): Pack =
        json.decodeFromString(send(Request.Builder().url(url("packs", section.name.lowercase(), slug).build()), token))

    override suspend fun media(token: String, id: String): MediaLink =
        json.decodeFromString(send(Request.Builder().url(url("media", id).build()), token))

    override suspend fun profile(token: String, list: ProfileList, offset: Int, limit: Int): ProfilePage =
        json.decodeFromString(send(Request.Builder().url(
            url("profile", list.path).addQueryParameter("offset", offset.toString())
                .addQueryParameter("limit", limit.toString()).build(),
        ), token))

    override suspend fun favorite(token: String, key: String): Boolean =
        json.decodeFromString<FavoriteState>(send(Request.Builder().url(
            url("profile", "favorite").addQueryParameter("key", key).build(),
        ), token)).enabled

    override suspend fun setFavorite(token: String, key: String, enabled: Boolean): Boolean =
        json.decodeFromString<FavoriteState>(send(Request.Builder().url(url("profile", "favorite").build())
            .post(json.encodeToString(FavoriteChange.serializer(), FavoriteChange(key, enabled))
                .toRequestBody(contentType)), token)).enabled

    override suspend fun watch(token: String, key: String) {
        val result = json.decodeFromString<WatchResult>(send(Request.Builder().url(url("profile", "watch").build())
            .post(json.encodeToString(WatchEvent.serializer(), WatchEvent(key)).toRequestBody(contentType)), token))
        if (!result.saved) throw IOException("Watch event was not saved")
    }
}

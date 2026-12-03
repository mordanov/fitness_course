package ru.fitstars.tv

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class Section {
    @SerialName("programs") Programs,
    @SerialName("courses") Courses,
}

@Serializable
data class Training(
    val id: String,
    val title: String,
    @SerialName("video_media") val videoMedia: String?,
)

@Serializable
data class PackCard(
    val section: Section,
    val slug: String,
    val title: String,
    @SerialName("cover_media") val coverMedia: String?,
)

@Serializable
data class Pack(
    val section: Section,
    val slug: String,
    val title: String,
    @SerialName("cover_media") val coverMedia: String?,
    val trainings: List<Training>,
)

@Serializable
data class Snapshot(
    @SerialName("schema_version") val schemaVersion: Int,
    val packs: List<Pack>,
)

@Serializable
data class PackPage(
    val items: List<PackCard>,
    @SerialName("next_offset") val nextOffset: Int?,
)

@Serializable
data class MediaLink(val url: String, @SerialName("expires_at") val expiresAt: String)

@Serializable
data class Pairing(
    val code: String,
    @SerialName("device_secret") val deviceSecret: String,
    @SerialName("expires_at") val expiresAt: String,
)

@Serializable
data class RedeemPairing(@SerialName("device_secret") val deviceSecret: String)

@Serializable
data class TvSession(val token: String, @SerialName("expires_at") val expiresAt: String)

@Serializable
data class TvRelease(
    @SerialName("version_code") val versionCode: Long,
    @SerialName("apk_path") val apkPath: String,
    val sha256: String,
)

sealed interface PairingResult {
    data object Pending : PairingResult
    data class Accepted(val session: TvSession) : PairingResult
}

interface TvApi {
    suspend fun createPairing(): Pairing
    suspend fun redeemPairing(deviceSecret: String): PairingResult
    suspend fun packs(token: String, section: Section, offset: Int, limit: Int): PackPage
    suspend fun pack(token: String, section: Section, slug: String): Pack
    suspend fun media(token: String, id: String): MediaLink
}

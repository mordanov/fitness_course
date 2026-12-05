package ru.fitstars.tv

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

internal const val PAGE_SIZE = 24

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
    @SerialName("cover_media") val coverMedia: String? = null,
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
) {
    internal fun trainingPage(offset: Int): TrainingPage {
        val end = (offset + PAGE_SIZE).coerceAtMost(trainings.size)
        return TrainingPage(
            trainings.subList(offset, end),
            (offset - PAGE_SIZE).takeIf { it >= 0 },
            end.takeIf { it < trainings.size },
        )
    }
}

internal data class TrainingPage(
    val items: List<Training>,
    val previousOffset: Int?,
    val nextOffset: Int?,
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
internal data class Categories(val categories: List<String>)

enum class ProfileList(val path: String) {
    Favorites("favorites"),
    History("history"),
}

@Serializable
data class ProfilePage(
    val items: List<ProfileItem>,
    @SerialName("next_offset") val nextOffset: Int?,
)

@Serializable
data class ProfileItem(
    val key: String,
    val section: String,
    val slug: String,
    val title: String,
    @SerialName("pack_title") val packTitle: String? = null,
    @SerialName("training_id") val trainingId: String? = null,
    @SerialName("video_media") val videoMedia: String? = null,
    @SerialName("cover_media") val coverMedia: String? = null,
    val href: String,
) {
    internal fun historyPlayback(): PlaybackTarget? {
        val id = trainingId?.takeIf { it.isNotBlank() && '/' !in it } ?: return null
        val media = videoMedia?.takeIf { it.isNotBlank() } ?: return null
        if (section != "courses" && section != "programs") return null
        if (slug.isBlank() || '/' in slug || key != "$section/$slug/$id") return null
        return PlaybackTarget(key, title, media)
    }

    internal fun favoriteCard(): PackCard? =
        if (section == "courses" && slug.isNotBlank() && '/' !in slug && key == "courses/$slug") {
            PackCard(Section.Courses, slug, title, coverMedia)
        } else null
}

internal data class PlaybackTarget(val key: String, val title: String, val mediaId: String)

@Serializable
internal data class FavoriteState(val enabled: Boolean)

@Serializable
internal data class FavoriteChange(val key: String, val enabled: Boolean)

@Serializable
internal data class WatchEvent(val key: String)

@Serializable
internal data class WatchResult(val saved: Boolean)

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
    suspend fun logout(token: String)
    suspend fun categories(token: String, section: Section): List<String>
    suspend fun packs(token: String, section: Section, offset: Int, limit: Int, category: String? = null): PackPage
    suspend fun pack(token: String, section: Section, slug: String): Pack
    suspend fun media(token: String, id: String): MediaLink
    suspend fun profile(token: String, list: ProfileList, offset: Int, limit: Int): ProfilePage
    suspend fun favorite(token: String, key: String): Boolean
    suspend fun setFavorite(token: String, key: String, enabled: Boolean): Boolean
    suspend fun watch(token: String, key: String)
}

package ru.fitstars.tv

import java.io.File
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Test

class ContractsTest {
    @Test
    fun trainingPagesReplaceItemsAndKeepTheLastPartialPage() {
        val trainings = (1..180).map { Training("$it", "Training $it", "video$it") }
        val pack = Pack(Section.Programs, "pack", "Pack", null, trainings)
        val second = pack.trainingPage(24)
        assertEquals(trainings.subList(24, 48), second.items)
        assertEquals(0, second.previousOffset)
        assertEquals(48, second.nextOffset)
        val last = pack.trainingPage(168)
        assertEquals(trainings.subList(168, 180), last.items)
        assertEquals(144, last.previousOffset)
        assertEquals(null, last.nextOffset)
    }

    @Test
    fun historyOnlyOpensAnExactPlayableTvTraining() {
        val item = ProfileItem("programs/pack/second", "programs", "pack", "Second",
            trainingId = "second", videoMedia = "train2", href = "/programs/pack")
        assertEquals(PlaybackTarget(item.key, item.title, "train2"), item.historyPlayback())
        assertEquals(null, item.copy(key = "programs/pack/first").historyPlayback())
        assertEquals(null, item.copy(section = "recipes").historyPlayback())
        assertEquals(null, item.copy(trainingId = null).historyPlayback())
        assertEquals(null, item.copy(videoMedia = null).historyPlayback())
    }

    @Test
    fun readsTheServerSnapshotFixture() {
        val fixture = File(requireNotNull(System.getProperty("tv.contract"))).readText()
        val snapshot = Json.decodeFromString<Snapshot>(fixture)
        val pack = snapshot.packs.single()

        assertEquals(1, snapshot.schemaVersion)
        assertEquals(Section.Programs, pack.section)
        assertEquals("fixture-cover", pack.coverMedia)
        assertEquals("fixture-video", pack.trainings.single().videoMedia)
        assertEquals(null, pack.trainings.single().coverMedia)
    }

    @Test
    fun preservesLessonPreviewWhenVideoIsUnavailable() {
        val pack = Json.decodeFromString<Pack>(
            """
            {
              "section": "courses", "slug": "pack", "title": "Pack", "cover_media": "pack-cover",
              "trainings": [
                {"id": "1", "title": "First", "video_media": null, "cover_media": "lesson-cover"},
                {"id": "2", "title": "Second", "video_media": "lesson-video", "cover_media": null}
              ]
            }
            """.trimIndent(),
        )

        val (first, second) = pack.trainingPage(0).items
        assertEquals("lesson-cover", first.coverMedia)
        assertEquals(null, first.videoMedia)
        assertEquals(null, second.coverMedia)
        assertEquals("lesson-video", second.videoMedia)
    }
}

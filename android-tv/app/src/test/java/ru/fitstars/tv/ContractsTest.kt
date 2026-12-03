package ru.fitstars.tv

import java.io.File
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Test

class ContractsTest {
    @Test
    fun readsTheServerSnapshotFixture() {
        val fixture = File(requireNotNull(System.getProperty("tv.contract"))).readText()
        val snapshot = Json.decodeFromString<Snapshot>(fixture)
        val pack = snapshot.packs.single()

        assertEquals(1, snapshot.schemaVersion)
        assertEquals(Section.Programs, pack.section)
        assertEquals("fixture-cover", pack.coverMedia)
        assertEquals("fixture-video", pack.trainings.single().videoMedia)
    }
}

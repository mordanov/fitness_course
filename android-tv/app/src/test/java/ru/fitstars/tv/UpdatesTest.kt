package ru.fitstars.tv

import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class UpdatesTest {
    @get:Rule val folder = TemporaryFolder()

    @Test
    fun acceptsOnlyNewerVersionAtExactExpectedPath() {
        val checksum = "a".repeat(64)
        val release = TvRelease(4, "/updates/tv/fitstars-tv-4.apk", checksum)
        assertEquals(release, eligibleRelease(release, 3))
        assertNull(eligibleRelease(release, 4))
        assertNull(eligibleRelease(release.copy(apkPath = "//other.invalid/fitstars-tv-4.apk"), 3))
        assertNull(eligibleRelease(release.copy(sha256 = ""), 3))
    }

    @Test
    fun promotesOnlyAnIntactApkAcceptedByPackageInspection() {
        val data = "example APK".toByteArray()
        val checksum = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
        val file = File(folder.root, "fitstars-tv-4.apk")
        val release = TvRelease(4, "/updates/tv/fitstars-tv-4.apk", checksum)
        assertThrows(IOException::class.java) {
            stageUpdate(ByteArrayInputStream(data + 1), file, release) { true }
        }
        assertThrows(IOException::class.java) {
            stageUpdate(ByteArrayInputStream(data), file, release) { false }
        }
        assertEquals(emptyList<String>(), folder.root.list()!!.toList())
        stageUpdate(ByteArrayInputStream(data), file, release) { it.readBytes().contentEquals(data) }
        assertEquals("example APK", file.readText())
    }
}

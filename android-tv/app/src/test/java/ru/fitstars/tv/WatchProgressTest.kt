package ru.fitstars.tv

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WatchProgressTest {
    @Test
    fun countsOnlyActivePlaybackAcrossPauses() {
        val progress = WatchProgress()
        progress.setPlaying(true, at = 100)
        progress.setPlaying(false, at = 5_100)
        assertFalse(progress.eligible(at = 50_000))
        progress.setPlaying(true, at = 50_000)
        assertFalse(progress.eligible(at = 54_999))
        assertTrue(progress.eligible(at = 55_000))
    }

    @Test
    fun shortVideoMustActuallyPlayAndFinish() {
        val progress = WatchProgress()
        assertFalse(progress.eligible(at = 1_000, completedDuration = 8_000))
        progress.setPlaying(true, at = 1_000)
        progress.setPlaying(false, at = 9_000)
        assertFalse(progress.eligible(at = 9_000))
        assertFalse(progress.eligible(at = 9_000, completedDuration = 90_000))
        assertTrue(progress.eligible(at = 9_000, completedDuration = 8_000))
    }
}

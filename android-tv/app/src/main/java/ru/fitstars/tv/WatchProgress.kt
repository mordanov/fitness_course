package ru.fitstars.tv

internal class WatchProgress {
    private var played = 0L
    private var startedAt: Long? = null

    fun setPlaying(playing: Boolean, at: Long) {
        val started = startedAt
        if (playing && started == null) startedAt = at
        if (!playing && started != null) {
            played += at - started
            startedAt = null
        }
    }

    fun eligible(at: Long, completedDuration: Long? = null): Boolean {
        val total = played + (startedAt?.let { at - it } ?: 0L)
        return total >= 10_000 || (total > 0 && completedDuration != null && completedDuration in 1 until 10_000)
    }

    fun remaining(at: Long): Long =
        (10_000 - played - (startedAt?.let { at - it } ?: 0L)).coerceAtLeast(0)
}

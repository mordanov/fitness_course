package ru.fitstars.tv

import android.content.Context
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.cache.LeastRecentlyUsedCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import java.io.File

internal object VideoCache {
    @Volatile private var cache: SimpleCache? = null

    fun get(context: Context): SimpleCache =
        cache ?: synchronized(this) {
            cache ?: SimpleCache(
                File(context.applicationContext.cacheDir, "exo-video"),
                LeastRecentlyUsedCacheEvictor(1_073_741_824L), // 1 GiB
                StandaloneDatabaseProvider(context.applicationContext),
            ).also { cache = it }
        }
}

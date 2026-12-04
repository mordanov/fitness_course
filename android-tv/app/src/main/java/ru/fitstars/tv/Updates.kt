package ru.fitstars.tv

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.core.content.FileProvider
import androidx.core.content.pm.PackageInfoCompat
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Request

private const val MaxApkBytes = 150L * 1024 * 1024

internal fun eligibleRelease(release: TvRelease, installed: Long): TvRelease? = release.takeIf {
    it.versionCode > installed &&
        it.apkPath == "/updates/tv/fitstars-tv-${it.versionCode}.apk" &&
        Regex("[a-f0-9]{64}").matches(it.sha256)
}

internal fun stageUpdate(
    input: InputStream,
    apk: File,
    release: TvRelease,
    checkActive: () -> Unit = {},
    accepts: (File) -> Boolean,
) {
    val temporary = File.createTempFile("update-", ".apk", apk.parentFile)
    try {
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
        var total = 0L
        temporary.outputStream().use { out ->
            while (true) {
                checkActive()
                val count = input.read(buffer)
                if (count < 0) break
                total += count
                if (total > MaxApkBytes) throw IOException("Update is too large")
                digest.update(buffer, 0, count)
                out.write(buffer, 0, count)
            }
        }
        val checksum = digest.digest().joinToString("") { "%02x".format(it) }
        if (checksum != release.sha256 || !accepts(temporary)) throw IOException("Update verification failed")
        checkActive()
        if (!temporary.renameTo(apk)) throw IOException("Could not save update")
    } finally {
        temporary.delete()
    }
}

internal class Updates(private val context: Context) {
    private val http = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false).build()
    private val packages = context.packageManager
    private val flags = PackageManager.GET_SIGNING_CERTIFICATES
    private val root = File(context.cacheDir, "updates")

    suspend fun downloadNewer(): File? = withContext(Dispatchers.IO) {
        val origin = BuildConfig.ORIGIN
        val debugLoopback = BuildConfig.DEBUG && Regex("http://127\\.0\\.0\\.1:\\d{1,5}").matches(origin)
        if (!origin.startsWith("https://") && !debugLoopback) return@withContext null
        val installed = packages.getPackageInfo(context.packageName, flags)
        val installedSigners = installed.signingInfo?.apkContentsSigners?.toSet().orEmpty()
        if (installedSigners.isEmpty()) return@withContext null
        val installedVersion = PackageInfoCompat.getLongVersionCode(installed)
        val release = http.newCall(request("/updates/tv/latest.json")).execute().use { response ->
            if (!response.isSuccessful) return@withContext null
            val source = response.body?.source() ?: return@withContext null
            if (source.request(16_385L)) return@withContext null
            eligibleRelease(Json.decodeFromString<TvRelease>(source.readUtf8()), installedVersion)
                ?: return@withContext null
        }
        root.mkdirs()
        val target = File(root, "fitstars-tv-${release.versionCode}.apk")
        fun matches(file: File): Boolean {
            val candidate = packages.getPackageArchiveInfo(file.absolutePath, flags) ?: return false
            return candidate.packageName == installed.packageName &&
                PackageInfoCompat.getLongVersionCode(candidate) == release.versionCode &&
                candidate.signingInfo?.apkContentsSigners?.toSet() == installedSigners
        }
        if (target.isFile() && matches(target) && expectedDigest(target, release.sha256)) return@withContext target
        ensureActive()
        http.newCall(request(release.apkPath)).execute().use { response ->
            val body = response.body
            if (!response.isSuccessful || body == null || body.contentLength() > MaxApkBytes) return@withContext null
            body.byteStream().use { input -> stageUpdate(input, target, release, { ensureActive() }, ::matches) }
        }
        target
    }

    private fun request(path: String) = Request.Builder().url(BuildConfig.ORIGIN + path).build()

    private fun expectedDigest(file: File, expected: String): Boolean {
        if (file.length() > MaxApkBytes) return false
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                digest.update(buffer, 0, count)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) } == expected
    }

    fun install(apk: File): Boolean = try {
        val intent = if (!packages.canRequestPackageInstalls()) {
            Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
        } else {
            val uri = FileProvider.getUriForFile(context, "${context.packageName}.updates", apk)
            Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(intent)
        true
    } catch (_: ActivityNotFoundException) {
        false
    } catch (_: SecurityException) {
        false
    }
}

package ru.fitstars.tv

import androidx.annotation.OptIn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.platform.LocalContext
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import androidx.tv.material3.Text
import kotlinx.coroutines.CancellationException

@OptIn(UnstableApi::class)
@Composable
internal fun PlaybackScreen(
    api: TvApi,
    token: String,
    mediaId: String,
    onUnauthorized: () -> Unit,
    onClose: () -> Unit,
) {
    val context = LocalContext.current
    val player = remember { ExoPlayer.Builder(context).build() }
    var error by remember { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    var renewed by remember { mutableStateOf(false) }
    DisposableEffect(player) {
        val listener = object : Player.Listener {
            override fun onPlayerError(failure: PlaybackException) {
                if (!renewed && failure.errorCode == PlaybackException.ERROR_CODE_IO_BAD_HTTP_STATUS) {
                    renewed = true
                    attempt++
                } else {
                    error = true
                }
            }
        }
        player.addListener(listener)
        onDispose { player.release() }
    }
    LaunchedEffect(mediaId, attempt) {
        val position = player.currentPosition
        val play = attempt == 0 || player.playWhenReady
        error = false
        try {
            val link = api.media(token, mediaId)
            player.setMediaItem(MediaItem.fromUri(link.url), position)
            player.prepare()
            player.playWhenReady = play
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            if (failure is ApiFailure && failure.status == 401) onUnauthorized()
            else if (failure is ApiFailure && failure.status == 404) onClose()
            else error = true
        }
    }
    if (error) {
        Page("Не удалось воспроизвести видео") {
            Text("Проверьте подключение и повторите попытку.")
            Retry("Повторить") { attempt++ }
        }
    } else {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = {
                PlayerView(it).apply {
                    this.player = player
                    isFocusable = true
                    requestFocus()
                }
            },
        )
    }
}

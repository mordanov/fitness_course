package ru.fitstars.tv

import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import androidx.compose.ui.layout.ContentScale
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import androidx.tv.material3.Button
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import androidx.tv.material3.darkColorScheme
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import coil.compose.AsyncImage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import java.io.File

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val key = MasterKey.Builder(this).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
        val preferences = EncryptedSharedPreferences.create(
            this, "tv-session", key,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
        val api = FitStarsApi(BuildConfig.ORIGIN)
        val updates = Updates(this)
        setContent {
            var token by remember { mutableStateOf(preferences.getString("token", null)) }
            fun saveSession(value: String?) {
                preferences.edit().putString("token", value).apply()
                token = value
            }
            MaterialTheme(colorScheme = darkColorScheme()) {
                Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                    val current = token
                    if (current == null) PairScreen(api) { saveSession(it) }
                    else CatalogueScreen(api, current, updates) { saveSession(null) }
                }
            }
        }
    }
}

@Composable
private fun PairScreen(api: TvApi, onSession: (String) -> Unit) {
    var code by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var attempt by remember { mutableIntStateOf(0) }
    LaunchedEffect(attempt) {
        code = null
        error = null
        try {
            val pairing = api.createPairing()
            code = pairing.code
            while (true) {
                delay(3_000)
                when (val result = api.redeemPairing(pairing.deviceSecret)) {
                    PairingResult.Pending -> Unit
                    is PairingResult.Accepted -> {
                        onSession(result.session.token)
                        break
                    }
                }
            }
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            error = if (failure is ApiFailure && failure.status == 410) "Код истёк" else "Не удалось подключиться"
        }
    }
    Page("Подключение FitStars TV") {
        val current = code
        if (error != null) {
            Text(error.orEmpty())
            Retry("Получить новый код") { attempt++ }
        } else if (current != null) {
            val bitmap = remember(current) { qr("${BuildConfig.ORIGIN}/tv/pair#$current") }
            Image(bitmap.asImageBitmap(), "QR-код для входа", Modifier.size(152.dp))
            Text("${BuildConfig.ORIGIN}/tv/pair")
            Text("Код: $current", style = MaterialTheme.typography.headlineMedium)
        } else {
            Text("Получение кода…")
        }
    }
}

private fun qr(value: String): Bitmap {
    val matrix = QRCodeWriter().encode(value, BarcodeFormat.QR_CODE, 240, 240)
    val pixels = IntArray(matrix.width * matrix.height) { index ->
        if (matrix[index % matrix.width, index / matrix.width]) Color.BLACK else Color.WHITE
    }
    return Bitmap.createBitmap(pixels, matrix.width, matrix.height, Bitmap.Config.ARGB_8888)
}

@Composable
private fun CatalogueScreen(api: TvApi, token: String, updates: Updates, onUnauthorized: () -> Unit) {
    var section by remember { mutableStateOf(Section.Programs) }
    var page by remember { mutableStateOf<PackPage?>(null) }
    var card by remember { mutableStateOf<PackCard?>(null) }
    var pack by remember { mutableStateOf<Pack?>(null) }
    var training by remember { mutableStateOf<Training?>(null) }
    var playing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var attempt by remember { mutableIntStateOf(0) }
    var cardFocus by remember { mutableIntStateOf(0) }
    var trainingFocus by remember { mutableIntStateOf(0) }
    var loadingMore by remember { mutableStateOf(false) }
    var pendingUpdate by remember { mutableStateOf<File?>(null) }
    var deferredUpdate by remember { mutableStateOf(false) }
    var installError by remember { mutableStateOf(false) }

    LaunchedEffect(playing) {
        if (!playing && pendingUpdate == null && !deferredUpdate) {
            try {
                pendingUpdate = updates.downloadNewer()
            } catch (failure: Exception) {
                if (failure is CancellationException) throw failure
            }
        }
    }

    LaunchedEffect(section, card, attempt, loadingMore) {
        error = null
        try {
            val selected = card
            if (selected == null && page == null) page = api.packs(token, section, 0, 24)
            if (selected == null && loadingMore) {
                val old = page
                val offset = old?.nextOffset
                if (old != null && offset != null) {
                    val more = api.packs(token, section, offset, 24)
                    page = PackPage(old.items + more.items, more.nextOffset)
                }
                loadingMore = false
            }
            if (selected != null && pack == null) pack = api.pack(token, selected.section, selected.slug)
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            if (failure is ApiFailure && failure.status == 401) onUnauthorized()
            else error = "Не удалось загрузить каталог"
        }
    }
    BackHandler(enabled = card != null) {
        when {
            playing -> playing = false
            training != null -> training = null
            else -> {
                card = null
                pack = null
            }
        }
        error = null
    }

    val selected = training
    val videoId = selected?.videoMedia
    if (playing && videoId != null) {
        PlaybackScreen(api, token, videoId, onUnauthorized, onClose = { playing = false })
        return
    }
    Page(selected?.title ?: card?.title ?: "FitStars TV") {
        val currentPack = pack
        val currentPage = page
        when {
            error != null -> {
                Text(error.orEmpty())
                Retry("Повторить") { attempt++ }
            }
            selected != null -> if (videoId == null) Text("Видео недоступно") else {
                Retry("Воспроизвести") { playing = true }
            }
            currentPack != null -> FocusList(
                currentPack.trainings.map { it.title }, trainingFocus,
            ) {
                trainingFocus = it
                training = currentPack.trainings[it]
            }
            card != null -> Text("Загрузка…")
            else -> {
                val apk = pendingUpdate
                if (apk != null && !deferredUpdate) {
                    if (installError) Text("Не удалось открыть установщик Android")
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Button(onClick = { installError = !updates.install(apk) }) { Text("Установить обновление") }
                        Button(onClick = { deferredUpdate = true }) { Text("Позже") }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Button(onClick = {
                        if (section != Section.Programs) {
                            page = null
                            loadingMore = false
                            cardFocus = 0
                            section = Section.Programs
                        }
                    }) { Text("Программы") }
                    Button(onClick = {
                        if (section != Section.Courses) {
                            page = null
                            loadingMore = false
                            cardFocus = 0
                            section = Section.Courses
                        }
                    }) { Text("Курсы") }
                }
                if (currentPage == null) Text("Загрузка…")
                else if (currentPage.items.isEmpty()) Text("Нет доступных материалов")
                else {
                    val titles = currentPage.items.map { it.title }
                    FocusList(
                        if (currentPage.nextOffset != null) titles + if (loadingMore) "Загрузка…" else "Показать ещё"
                        else titles,
                        cardFocus,
                        cover = { i -> PackCover(api, token, currentPage.items.getOrNull(i)?.coverMedia) },
                    ) {
                        if (it == titles.size) {
                            cardFocus = it
                            loadingMore = true
                        } else {
                            cardFocus = it
                            trainingFocus = 0
                            card = currentPage.items[it]
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FocusList(
    titles: List<String>,
    index: Int,
    cover: @Composable (Int) -> Unit = {},
    onSelect: (Int) -> Unit,
) {
    if (titles.isEmpty()) {
        Text("Нет доступных материалов")
        return
    }
    val selected = index.coerceIn(titles.indices)
    val requester = remember(selected) { FocusRequester() }
    val list = rememberLazyListState(initialFirstVisibleItemIndex = (selected - 2).coerceAtLeast(0))
    LazyColumn(state = list, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        itemsIndexed(titles) { position, title ->
            Button(onClick = { onSelect(position) },
                modifier = if (position == selected) Modifier.focusRequester(requester) else Modifier) {
                cover(position)
                Text(title)
            }
        }
    }
    LaunchedEffect(requester) { requester.requestFocus() }
}

@Composable
private fun PackCover(api: TvApi, token: String, id: String?) {
    if (id == null) return
    var url by remember(id) { mutableStateOf<String?>(null) }
    LaunchedEffect(id) {
        try {
            url = api.media(token, id).url
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
        }
    }
    AsyncImage(
        model = url, contentDescription = null, contentScale = ContentScale.Crop,
        modifier = Modifier.padding(end = 14.dp).size(width = 112.dp, height = 63.dp),
    )
}

@Composable
internal fun Page(title: String, body: @Composable () -> Unit) {
    Column(Modifier.fillMaxSize().padding(36.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(title, style = MaterialTheme.typography.headlineLarge, color = MaterialTheme.colorScheme.onBackground)
        body()
    }
}

@Composable
internal fun Retry(title: String, onClick: () -> Unit) {
    val requester = remember { FocusRequester() }
    Button(onClick, modifier = Modifier.focusRequester(requester)) { Text(title) }
    LaunchedEffect(requester) { requester.requestFocus() }
}

package ru.fitstars.tv

import android.graphics.Bitmap
import android.graphics.Color as BitmapColor
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.layout.ContentScale
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import androidx.lifecycle.lifecycleScope
import androidx.tv.material3.Button
import androidx.tv.material3.Card
import androidx.tv.material3.CardDefaults
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import androidx.tv.material3.darkColorScheme
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import coil.compose.AsyncImage
import coil.request.ImageRequest
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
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
                    else CatalogueScreen(api, current, updates, onUnauthorized = { saveSession(null) }) {
                        saveSession(null)
                        lifecycleScope.launch {
                            try {
                                api.logout(current)
                            } catch (failure: Exception) {
                                if (failure is CancellationException) throw failure
                            }
                        }
                    }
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
    BoxWithConstraints(
        Modifier.fillMaxSize().background(Color.Black).padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        val current = code
        if (error != null) {
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text(error.orEmpty(), color = Color.White)
                Retry("Получить новый код") { attempt++ }
            }
        } else if (current != null) {
            val bitmap = remember(current) { qr("${BuildConfig.ORIGIN}/tv/pair#$current") }
            val codeSize = minOf(120f, maxWidth.value / 6f)
            Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
                Column(
                    Modifier.weight(1f),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Bottom,
                ) {
                    Text("Подключение FitStars TV", style = MaterialTheme.typography.headlineMedium, color = Color.White)
                    Text("Введите код на странице подключения или отсканируйте QR-код", color = Color.White)
                }
                Text(
                    current, color = Color.White, fontSize = codeSize.sp, lineHeight = (codeSize * 1.1f).sp,
                    fontWeight = FontWeight.Bold, letterSpacing = (codeSize * 0.1f).sp, maxLines = 1,
                )
                Column(
                    Modifier.weight(1f),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text("${BuildConfig.ORIGIN}/tv/pair", color = Color.White)
                    Image(bitmap.asImageBitmap(), "QR-код для входа", Modifier.size(112.dp))
                }
            }
        } else {
            Text("Получение кода…", color = Color.White)
        }
    }
}

private fun qr(value: String): Bitmap {
    val matrix = QRCodeWriter().encode(value, BarcodeFormat.QR_CODE, 240, 240)
    val pixels = IntArray(matrix.width * matrix.height) { index ->
        if (matrix[index % matrix.width, index / matrix.width]) BitmapColor.BLACK else BitmapColor.WHITE
    }
    return Bitmap.createBitmap(pixels, matrix.width, matrix.height, Bitmap.Config.ARGB_8888)
}

@Composable
private fun CatalogueScreen(
    api: TvApi, token: String, updates: Updates, onUnauthorized: () -> Unit, onLogout: () -> Unit,
) {
    var tab by remember { mutableStateOf(BrowseTab.Programs) }
    var category by remember { mutableStateOf<String?>(null) }
    var choosingCategory by remember { mutableStateOf(false) }
    var offsets by remember { mutableStateOf(listOf(0)) }
    val offset = offsets.last()
    var page by remember(tab, category, offset) { mutableStateOf<BrowsePage?>(null) }
    var card by remember { mutableStateOf<PackCard?>(null) }
    var pack by remember { mutableStateOf<Pack?>(null) }
    var unavailableTraining by remember { mutableStateOf<Training?>(null) }
    var playback by remember { mutableStateOf<PlaybackTarget?>(null) }
    var needsPairing by remember { mutableStateOf(false) }
    var pageError by remember(tab, category, offset) { mutableStateOf(false) }
    var packError by remember(card) { mutableStateOf(false) }
    var pageAttempt by remember { mutableIntStateOf(0) }
    var packAttempt by remember { mutableIntStateOf(0) }
    var cardFocus by remember { mutableIntStateOf(0) }
    var trainingFocus by remember { mutableIntStateOf(0) }
    var trainingOffset by remember { mutableIntStateOf(0) }
    var pendingUpdate by remember { mutableStateOf<File?>(null) }
    var deferredUpdate by remember { mutableStateOf(false) }
    var installError by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(playback != null) {
        if (playback == null && pendingUpdate == null && !deferredUpdate) {
            try {
                pendingUpdate = updates.downloadNewer()
            } catch (failure: Exception) {
                if (failure is CancellationException) throw failure
            }
        }
    }

    LaunchedEffect(tab, category, offset, pageAttempt) {
        val section = tab.section
        if (section == null && needsPairing) return@LaunchedEffect
        pageError = false
        try {
            page = if (section != null) {
                val result = api.packs(token, section, offset, PAGE_SIZE, category)
                BrowsePage(result.items.map { BrowseEntry(it.title, it.coverMedia, card = it) }, result.nextOffset)
            } else {
                val history = tab == BrowseTab.History
                val result = api.profile(token, if (history) ProfileList.History else ProfileList.Favorites, offset, PAGE_SIZE)
                val entries = if (history) result.items.mapNotNull { item ->
                    item.historyPlayback()?.let { target ->
                        val title = listOfNotNull(item.packTitle, item.title).joinToString(" — ")
                        BrowseEntry(title, item.coverMedia, playback = target)
                    }
                } else result.items.mapNotNull { item ->
                    item.favoriteCard()?.let { BrowseEntry(it.title, it.coverMedia, card = it) }
                }
                BrowsePage(entries, result.nextOffset)
            }
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            if (failure is ApiFailure && failure.status == 401) onUnauthorized()
            else if (section == null && failure is ApiFailure && failure.status == 409) needsPairing = true
            else pageError = true
        }
    }
    LaunchedEffect(card, packAttempt) {
        val selected = card ?: return@LaunchedEffect
        packError = false
        try {
            pack = api.pack(token, selected.section, selected.slug)
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            if (failure is ApiFailure && failure.status == 401) onUnauthorized()
            else packError = true
        }
    }
    BackHandler(enabled = playback != null || card != null || choosingCategory) {
        when {
            playback != null -> playback = null
            unavailableTraining != null -> unavailableTraining = null
            choosingCategory -> choosingCategory = false
            else -> {
                card = null
                pack = null
            }
        }
    }

    val target = playback
    if (target != null) {
        PlaybackScreen(api, token, target, onUnauthorized, onClose = { playback = null }) { watchKey ->
            if (!needsPairing) scope.launch {
                try {
                    api.watch(token, watchKey)
                    if (tab == BrowseTab.History) pageAttempt++
                } catch (failure: Exception) {
                    if (failure is CancellationException) throw failure
                    if (failure is ApiFailure && failure.status == 401) onUnauthorized()
                    else if (failure is ApiFailure && failure.status == 409) needsPairing = true
                }
            }
        }
        return
    }
    val section = tab.section
    if (choosingCategory && section != null) {
        CategoryScreen(api, token, section, category, onUnauthorized) { selectedCategory ->
            choosingCategory = false
            if (category != selectedCategory) {
                category = selectedCategory
                offsets = listOf(0)
                cardFocus = 0
            }
        }
        return
    }

    Page(unavailableTraining?.title ?: card?.title ?: "FitStars TV") {
        val currentCard = card
        val currentPack = pack
        when {
            packError -> {
                Text("Не удалось загрузить каталог")
                Retry("Повторить") { packAttempt++ }
            }
            unavailableTraining != null -> {
                Text("Видео недоступно")
                if (needsPairing) ProfileRepair(onUnauthorized, focus = true)
            }
            currentPack != null -> {
                if (needsPairing) {
                    ProfileRepair(onUnauthorized, focus = currentPack.trainings.isEmpty())
                } else if (currentPack.section == Section.Courses) {
                    CourseFavorite(api, token, currentPack.slug, onUnauthorized, onNeedsPairing = {
                        needsPairing = true
                    }, focus = currentPack.trainings.isEmpty()) {
                        if (tab == BrowseTab.Favorites) pageAttempt++
                    }
                }
                val choices = currentPack.trainingPage(trainingOffset)
                fun goToTrainingPage(offset: Int) {
                    trainingFocus = 0
                    trainingOffset = offset
                }
                key(trainingOffset) {
                    PagedCardGrid(
                        api, token, choices.items, trainingFocus,
                        title = { it.title }, cover = { it.coverMedia },
                        previous = choices.previousOffset?.let { { goToTrainingPage(it) } },
                        next = choices.nextOffset?.let { { goToTrainingPage(it) } },
                    ) {
                        trainingFocus = it
                        val lesson = choices.items[it]
                        val videoId = lesson.videoMedia
                        if (videoId == null) {
                            unavailableTraining = lesson
                        } else {
                            playback = PlaybackTarget(
                                "${currentPack.section.name.lowercase()}/${currentPack.slug}/${lesson.id}",
                                lesson.title, videoId,
                            )
                        }
                    }
                }
            }
            currentCard != null -> Text("Загрузка…")
            else -> {
                val apk = pendingUpdate
                if (apk != null && !deferredUpdate) {
                    if (installError) Text("Не удалось открыть установщик Android")
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Button(onClick = { installError = !updates.install(apk) }) { Text("Установить обновление") }
                        Button(onClick = { deferredUpdate = true }) { Text("Позже") }
                    }
                }
                val tabFocus = remember { FocusRequester() }
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    for (destination in BrowseTab.entries) {
                        Button(onClick = {
                            if (tab != destination) {
                                tab = destination
                                category = null
                                offsets = listOf(0)
                                cardFocus = 0
                            }
                        }, modifier = if (tab == destination) Modifier.focusRequester(tabFocus) else Modifier) {
                            Text(destination.title)
                        }
                    }
                    Button(onClick = onLogout) { Text("Выйти") }
                }
                if (section != null) {
                    Button(onClick = { choosingCategory = true }) { Text("Категория: ${category ?: "Все"}") }
                }
                val currentPage = page
                when {
                    section == null && needsPairing -> ProfileRepair(onUnauthorized, focus = true)
                    pageError -> {
                        Text("Не удалось загрузить список")
                        Retry("Повторить") { pageAttempt++ }
                    }
                    currentPage == null -> Text("Загрузка…")
                    else -> key(tab, category, offset) {
                        val entries = currentPage.items
                        val previous = offsets.size > 1
                        val next = currentPage.nextOffset?.takeIf { it > offset }
                        if (entries.isEmpty() && !previous && next == null) {
                            LaunchedEffect(tabFocus) { tabFocus.requestFocus() }
                        }
                        val previousPage: (() -> Unit)? =
                            if (previous) ({ cardFocus = 0; offsets = offsets.dropLast(1) }) else null
                        val nextPage: (() -> Unit)? = next?.let { ({ cardFocus = 0; offsets = offsets + it }) }
                        val openEntry: (Int) -> Unit = { index ->
                            val entry = entries[index]
                            cardFocus = index
                            trainingFocus = 0
                            trainingOffset = 0
                            card = entry.card
                            playback = entry.playback
                        }
                        if (section != null && entries.isNotEmpty()) {
                            PagedCardGrid(
                                api, token, entries, cardFocus,
                                title = { it.title }, cover = { it.cover },
                                previous = previousPage, next = nextPage, onSelect = openEntry,
                            )
                        } else {
                            PagedFocusList(
                                entries.map { it.title }, cardFocus,
                                previous = previousPage, next = nextPage,
                                cover = { i -> PackCover(api, token, entries.getOrNull(i)?.cover) },
                                onSelect = openEntry,
                            )
                        }
                    }
                }
            }
        }
    }
}

private enum class BrowseTab(val title: String, val section: Section? = null) {
    Programs("Программы", Section.Programs),
    Courses("Курсы", Section.Courses),
    Favorites("Избранное"),
    History("История"),
}

private data class BrowseEntry(
    val title: String,
    val cover: String?,
    val card: PackCard? = null,
    val playback: PlaybackTarget? = null,
)

private data class BrowsePage(val items: List<BrowseEntry>, val nextOffset: Int?)

@Composable
private fun CategoryScreen(
    api: TvApi, token: String, section: Section, category: String?, onUnauthorized: () -> Unit,
    onSelect: (String?) -> Unit,
) {
    var categories by remember { mutableStateOf<List<String>?>(null) }
    var error by remember { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    LaunchedEffect(section, attempt) {
        error = false
        try {
            categories = api.categories(token, section)
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            if (failure is ApiFailure && failure.status == 401) onUnauthorized()
            else error = true
        }
    }
    Page("Категории") {
        val options = categories
        when {
            error -> {
                Text("Не удалось загрузить категории")
                Retry("Повторить") { attempt++ }
            }
            options == null -> Text("Загрузка…")
            else -> FocusList(listOf("Все") + options, options.indexOf(category) + 1) {
                onSelect(options.getOrNull(it - 1))
            }
        }
    }
}

@Composable
private fun CourseFavorite(
    api: TvApi, token: String, slug: String, onUnauthorized: () -> Unit, onNeedsPairing: () -> Unit,
    focus: Boolean, onChanged: () -> Unit,
) {
    var enabled by remember(slug) { mutableStateOf<Boolean?>(null) }
    var desired by remember(slug) { mutableStateOf<Boolean?>(null) }
    var busy by remember(slug) { mutableStateOf(true) }
    var error by remember(slug) { mutableStateOf(false) }
    var attempt by remember(slug) { mutableIntStateOf(0) }
    LaunchedEffect(slug, attempt) {
        val key = "courses/$slug"
        busy = true
        error = false
        try {
            val change = desired
            enabled = if (change == null) api.favorite(token, key) else api.setFavorite(token, key, change)
            desired = null
            if (change != null) onChanged()
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
            when ((failure as? ApiFailure)?.status) {
                401 -> onUnauthorized()
                409 -> onNeedsPairing()
                else -> error = true
            }
        } finally {
            busy = false
        }
    }
    val current = enabled
    when {
        error -> ProfileAction("Повторить запрос избранного", focus) { if (!busy) { busy = true; attempt++ } }
        current != null -> ProfileAction(if (current) "Убрать из избранного" else "Добавить в избранное", focus) {
            if (!busy) {
                busy = true
                desired = !current
                attempt++
            }
        }
    }
}

@Composable
private fun ProfileRepair(onUnauthorized: () -> Unit, focus: Boolean) {
    Text("Для доступа к профилю подключите телевизор заново.")
    ProfileAction("Подключить заново", focus, onUnauthorized)
}

@Composable
private fun ProfileAction(title: String, focus: Boolean, onClick: () -> Unit) {
    if (focus) Retry(title, onClick)
    else Button(onClick = onClick) { Text(title) }
}

@Composable
private fun <T> PagedCardGrid(
    api: TvApi,
    token: String,
    entries: List<T>,
    index: Int,
    title: (T) -> String,
    cover: (T) -> String?,
    previous: (() -> Unit)?,
    next: (() -> Unit)?,
    onSelect: (Int) -> Unit,
) {
    if (entries.isEmpty()) {
        Text("Нет доступных материалов")
        return
    }
    val columns = 4
    val selected = index.coerceIn(entries.indices)
    val requester = remember(selected) { FocusRequester() }
    val grid = rememberLazyGridState(initialFirstVisibleItemIndex = selected / columns * columns)
    LazyVerticalGrid(
        columns = GridCells.Fixed(columns),
        state = grid,
        contentPadding = PaddingValues(8.dp),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        itemsIndexed(entries) { position, entry ->
            Card(
                onClick = { onSelect(position) },
                modifier = if (position == selected) Modifier.focusRequester(requester) else Modifier,
                scale = CardDefaults.scale(focusedScale = 1.04f),
            ) {
                Box(
                    Modifier.fillMaxWidth().aspectRatio(16f / 9f).background(MaterialTheme.colorScheme.surfaceVariant),
                    contentAlignment = Alignment.Center,
                ) {
                    Text("Нет обложки", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    PackCover(api, token, cover(entry), Modifier.fillMaxSize())
                }
                Text(
                    title(entry),
                    modifier = Modifier.fillMaxWidth().height(64.dp).padding(horizontal = 10.dp, vertical = 8.dp),
                    style = MaterialTheme.typography.titleMedium,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        if (previous != null || next != null) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (previous != null) Button(onClick = previous) { Text("Предыдущая страница") }
                    if (next != null) Button(onClick = next) { Text("Следующая страница") }
                }
            }
        }
    }
    LaunchedEffect(requester) { requester.requestFocus() }
}

@Composable
private fun PagedFocusList(
    titles: List<String>,
    index: Int,
    previous: (() -> Unit)?,
    next: (() -> Unit)?,
    cover: @Composable (Int) -> Unit = {},
    onSelect: (Int) -> Unit,
) {
    if (titles.isEmpty() && (previous != null || next != null)) Text("Нет доступных материалов")
    val rows = titles + listOfNotNull(
        previous?.let { "Предыдущая страница" }, next?.let { "Следующая страница" },
    )
    FocusList(rows, index, cover) {
        when {
            it < titles.size -> onSelect(it)
            it == titles.size && previous != null -> previous()
            else -> next?.invoke()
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
    val list = rememberLazyListState(initialFirstVisibleItemIndex = selected)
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
private fun PackCover(
    api: TvApi, token: String, id: String?,
    modifier: Modifier = Modifier.padding(end = 14.dp).size(width = 112.dp, height = 63.dp),
) {
    if (id == null) return
    var url by remember(id) { mutableStateOf<String?>(null) }
    LaunchedEffect(id) {
        try {
            url = api.media(token, id).url
        } catch (failure: Exception) {
            if (failure is CancellationException) throw failure
        }
    }
    val context = LocalContext.current
    AsyncImage(
        model = url?.let {
            ImageRequest.Builder(context).data(it).memoryCacheKey(id).diskCacheKey(id).build()
        },
        contentDescription = null, contentScale = ContentScale.Crop,
        modifier = modifier,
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

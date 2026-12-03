{
  const api = "/api/profile";
  let csrf;

  async function request(path, options) {
    const response = await fetch(path, options);
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    return response;
  }

  function token() {
    return csrf ||= request(`${api}/csrf`).then(response => response.json()).then(data => data.csrf)
      .catch(error => { csrf = null; throw error; });
  }

  async function write(path, body) {
    return request(path, {
      method: "POST",
      keepalive: true,
      headers: {"Content-Type": "application/json", "X-FitStars-CSRF": await token()},
      body: JSON.stringify(body),
    });
  }

  window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
  const logout = document.querySelector("[data-logout]");
  logout.addEventListener("click", async () => {
    logout.disabled = true;
    try {
      await write("/logout", {});
      location.replace("/login");
    } catch {
      document.querySelector("[data-logout-status]").textContent = "Не удалось выйти. Попробуйте ещё раз.";
      logout.disabled = false;
    }
  });
  logout.disabled = false;

  const favorite = document.querySelector("[data-favorite-key]");
  if (favorite) {
    const key = favorite.dataset.favoriteKey;
    const status = document.querySelector("[data-favorite-status]");
    let enabled;

    function show(value) {
      enabled = value;
      favorite.setAttribute("aria-pressed", String(value));
      favorite.textContent = value ? "Убрать из избранного" : "В избранное";
    }

    request(`${api}/favorite?${new URLSearchParams({key})}`).then(response => response.json())
      .then(data => { show(data.enabled); favorite.disabled = false; })
      .catch(() => { status.textContent = "Избранное недоступно. Обновите страницу."; });
    favorite.addEventListener("click", async () => {
      favorite.disabled = true;
      status.textContent = "";
      try {
        const response = await write(`${api}/favorite`, {key, enabled: !enabled});
        show((await response.json()).enabled);
      } catch {
        status.textContent = "Не удалось сохранить. Попробуйте ещё раз.";
      } finally {
        favorite.disabled = false;
      }
    });
  }

  function element(tag, className, parent, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  }

  const list = document.querySelector("[data-profile-list]");
  if (list) {
    const prev = document.querySelector("[data-profile-prev]");
    const next = document.querySelector("[data-profile-next]");
    const status = document.querySelector("[data-profile-status]");
    const size = 100;
    let offset = 0;
    let nextOffset = null;

    async function load(target) {
      prev.disabled = next.disabled = true;
      status.textContent = "Загрузка…";
      try {
        const response = await request(`${api}/${list.dataset.profileList}?offset=${target}&limit=${size}`);
        const page = await response.json();
        if (target && !page.items.length) return await load(Math.max(0, target - size));
        list.replaceChildren();
        for (const item of page.items) {
          const link = element("a", "card-link", element("li", "card", list));
          link.href = item.href;
          const cover = element("div", "card-image", link);
          if (item.cover_media) {
            const image = element("img", "", cover);
            image.alt = "";
            image.loading = "lazy";
            image.src = `/media/${item.cover_media}`;
          }
          const details = element("div", "card-body", link);
          element("div", "card-title", details, item.title);
          if (item.pack_title) element("div", "card-meta", details, item.pack_title);
        }
        offset = target;
        nextOffset = page.next_offset;
        status.textContent = page.items.length ? `Страница ${offset / size + 1}` : "Пока ничего нет";
      } catch {
        status.textContent = "Не удалось загрузить список. Обновите страницу.";
      } finally {
        prev.disabled = offset <= 0;
        next.disabled = nextOffset === null;
      }
    }
    prev.addEventListener("click", () => load(Math.max(0, offset - size)));
    next.addEventListener("click", () => { if (nextOffset !== null) load(nextOffset); });
    load(0);
  }

  for (const video of document.querySelectorAll("video[data-watch-key]")) {
    let elapsed = 0;
    let last = null;
    let sent = false;
    let retried = false;
    video.addEventListener("play", () => { token().catch(() => {}); });
    video.addEventListener("playing", () => { last = performance.now(); });
    for (const name of ["pause", "waiting", "seeking", "emptied", "error"]) {
      video.addEventListener(name, () => { last = null; });
    }

    function save() {
      if (sent) return;
      sent = true;
      write(`${api}/watch`, {key: video.dataset.watchKey}).catch(() => {
        if (!retried) {
          retried = true;
          sent = false;
          setTimeout(save, 1500);
        }
      });
    }

    video.addEventListener("timeupdate", () => {
      if (!video.paused && !video.seeking && video.readyState >= 3) {
        const now = performance.now();
        if (last !== null) elapsed += now - last;
        last = now;
      }
      if (elapsed >= 10000) save();
    });
    video.addEventListener("ended", () => { if (elapsed > 0 && video.duration < 10) save(); });
  }
}

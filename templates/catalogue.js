{
  const search = document.querySelector("#catalogue-search");
  const category = document.querySelector("#catalogue-category");
  const target = document.querySelector("#cards");
  const prev = document.querySelector("#catalogue-prev");
  const next = document.querySelector("#catalogue-next");
  const status = document.querySelector("#catalogue-status");
  const items = Array.from(document.querySelector("#catalogue-items").content.children,
    card => ({card, title: card.dataset.title || "", categories: JSON.parse(card.dataset.categories || "[]")}));
  const size = 100;
  const params = new URLSearchParams(location.search);
  if (search) search.value = params.get("q") || "";
  if (category) {
    category.value = params.get("category") || "";
    if (category.selectedIndex < 0) category.selectedIndex = 0;
  }
  let page = Number(params.get("page")) || 1;

  function render() {
    const q = search?.value.trim().toLowerCase() || "";
    const matches = items.filter(item => item.title.includes(q) &&
      (!category?.value || item.categories.includes(category.value)));
    const pages = Math.ceil(matches.length / size);
    page = Math.max(1, Math.min(Math.trunc(page), pages));
    target.replaceChildren(...matches.slice((page - 1) * size, page * size).map(item => item.card.cloneNode(true)));
    if (target.tagName === "OL") target.start = (page - 1) * size + 1;
    status.textContent = pages ? `Страница ${page} из ${pages}` : "Ничего не найдено";
    prev.disabled = page <= 1;
    next.disabled = page >= pages;
    const url = new URL(location.href);
    for (const [key, value] of [["q", search?.value.trim()], ["category", category?.value], ["page", page > 1 ? page : ""]]) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    history.replaceState(null, "", url);
  }

  for (const control of [search, category]) {
    control?.addEventListener("input", () => { page = 1; render(); });
  }
  prev.addEventListener("click", () => { page--; render(); target.scrollIntoView({block: "start"}); });
  next.addEventListener("click", () => { page++; render(); target.scrollIntoView({block: "start"}); });
  render();
}

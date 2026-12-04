for (const video of document.querySelectorAll("video[data-media]")) {
  const retry = video.nextElementSibling;
  let position = 0;
  let shouldPlay = false;
  let attempted = false;
  let restoring = false;
  let generation = 0;

  function reload() {
    restoring = true;
    retry.hidden = true;
    video.src = `${video.dataset.media}?retry=${++generation}`;
  }

  video.addEventListener("timeupdate", () => {
    if (!restoring) position = video.currentTime;
  });
  video.addEventListener("play", () => { if (!restoring) shouldPlay = true; });
  video.addEventListener("pause", () => {
    if (!restoring && !video.error) shouldPlay = false;
  });
  video.addEventListener("loadedmetadata", () => {
    if (!restoring) return;
    video.currentTime = Math.min(position, video.duration || position);
    restoring = false;
    if (shouldPlay) video.play().catch(() => {});
  });
  video.addEventListener("error", () => {
    if (!attempted) {
      attempted = true;
      reload();
    } else {
      restoring = false;
      retry.hidden = false;
    }
  });
  retry.addEventListener("click", reload);
}

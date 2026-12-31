const searchInput = document.getElementById("file-search");
const emptyState = document.getElementById("empty-state");
const emptyTitle = document.getElementById("empty-title");
const emptyMessage = document.getElementById("empty-message");
const resultCount = document.getElementById("result-count");
const pager = document.getElementById("pager");
const categoryTabs = [...document.querySelectorAll(".category-tab")];
const sourceFilter = document.getElementById("source-filter");
const fileList = document.getElementById("file-list");
const viewButtons = [...document.querySelectorAll(".view-button")];
const playlistPanel = document.getElementById("playlist-panel");
const playlistCount = document.getElementById("playlist-count");
const playlistItems = document.getElementById("playlist-items");
const playlistStatus = document.getElementById("playlist-status");
const playPlaylistButton = document.getElementById("play-playlist");
const playlistToggle = document.getElementById("playlist-toggle");
const pageSize = 20;
const mediaById = new Map();
let currentPage = 1;
let selectedCategory = "all";
let selectedSource = "all";
let selectedView = "list";
let playlistIds = [];
let activeRequest;
let searchTimer;

function updatePlaylistSpacing() {
  const isVisible = !playlistPanel.hidden;
  document.body.classList.toggle("playlist-visible", isVisible);
  document.documentElement.style.setProperty(
    "--playlist-space",
    isVisible ? `${playlistPanel.offsetHeight + 18}px` : "0px"
  );
}

function savePreference(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch (error) {
    // Keep the current selection even if it cannot be saved.
  }
}

function updatePlaylist() {
  playlistPanel.hidden = playlistIds.length === 0;
  playlistCount.textContent = `${playlistIds.length} 件`;
  playlistItems.replaceChildren();
  for (const id of playlistIds) {
    const item = document.createElement("li");
    item.className = "playlist-item";
    const name = document.createElement("span");
    name.className = "playlist-item-name";
    name.textContent = mediaById.get(String(id)) || `ファイル ${id}`;
    const removeButton = document.createElement("button");
    removeButton.className = "playlist-remove";
    removeButton.type = "button";
    removeButton.textContent = "削除";
    removeButton.setAttribute("aria-label", `${name.textContent}をプレイリストから削除`);
    removeButton.addEventListener("click", () => {
      playlistIds = playlistIds.filter(playlistId => playlistId !== id);
      savePlaylist();
    });
    item.append(name, removeButton);
    playlistItems.append(item);
  }
  playPlaylistButton.disabled = playlistIds.length === 0;
  for (const row of fileList.querySelectorAll(".file-row")) {
    const button = row.querySelector(".playlist-add");
    if (!button) continue;
    const isAdded = playlistIds.includes(Number(row.dataset.id));
    button.setAttribute("aria-pressed", String(isAdded));
    button.setAttribute("aria-label", `${isAdded ? "プレイリストから削除" : "プレイリストに追加"}: ${row.dataset.title}`);
    button.title = isAdded ? "プレイリストから削除" : "プレイリストに追加";
  }
  updatePlaylistSpacing();
}

function savePlaylist() {
  try {
    sessionStorage.setItem("file-playlist", JSON.stringify(playlistIds));
    playlistStatus.textContent = "";
  } catch (error) {
    playlistStatus.textContent = "ブラウザーの保存領域を利用できないため、プレイリストを保存できません。";
  }
  updatePlaylist();
}

function showEmpty(title, message) {
  emptyTitle.textContent = title;
  emptyMessage.textContent = message;
  emptyState.classList.add("is-visible");
}

function createSvg(viewBox, pathData, options = {}) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", viewBox);
  svg.setAttribute("fill", "none");
  svg.setAttribute("aria-hidden", "true");
  if (options.className) svg.setAttribute("class", options.className);
  if (options.dataIcon) svg.dataset.icon = options.dataIcon;
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", pathData);
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", options.strokeWidth || "1.6");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  svg.append(path);
  return svg;
}

function renderFile(file) {
  const filename = file.relative_path.split("/").at(-1);
  const lastSlash = file.relative_path.lastIndexOf("/");
  const parentPath = lastSlash >= 0
    ? file.relative_path.slice(0, lastSlash)
    : "マイファイル";
  const sourceLabel = file.source === "content" ? "content1" : file.source;
  const row = document.createElement("li");
  row.className = "file-row";
  row.dataset.id = String(file.id);
  row.dataset.category = file.category;
  row.dataset.source = file.source;
  row.dataset.title = filename;

  const link = document.createElement("a");
  link.className = "file-link";
  link.href = `/files/${file.id}/view`;
  link.target = "_blank";
  link.rel = "noopener";

  if (file.has_thumbnail) {
    const thumbnail = document.createElement("span");
    thumbnail.className = "thumbnail";
    const image = document.createElement("img");
    image.src = `/files/${file.id}/thumbnail`;
    image.alt = "";
    image.width = 52;
    image.height = 52;
    image.loading = "lazy";
    thumbnail.append(image);
    link.append(thumbnail);
  } else {
    const placeholder = document.createElement("span");
    placeholder.className = "file-placeholder";
    placeholder.setAttribute("aria-hidden", "true");
    placeholder.append(createSvg(
      "0 0 24 24",
      "M6.75 3.75h7l4.5 4.5v12h-11.5v-16.5Z M13.5 3.9v4.7h4.6M9.5 13h6M9.5 16.5h6"
    ));
    link.append(placeholder);
  }

  const info = document.createElement("span");
  info.className = "file-info";
  const name = document.createElement("span");
  name.className = "file-name";
  name.textContent = filename;
  const path = document.createElement("span");
  path.className = "file-path";
  path.textContent = `${sourceLabel} / ${parentPath}`;
  info.append(name, path);
  const size = document.createElement("span");
  size.className = "file-size";
  size.textContent = file.size_display;
  const arrow = document.createElement("span");
  arrow.className = "row-arrow";
  arrow.setAttribute("aria-hidden", "true");
  arrow.append(createSvg("0 0 16 16", "m6 3.5 4.5 4.5L6 12.5", { strokeWidth: "1.5" }));
  link.append(info, size, arrow);
  row.append(link);

  if (file.category === "audio" || file.category === "video") {
    mediaById.set(String(file.id), filename);
    const addButton = document.createElement("button");
    addButton.className = "playlist-add";
    addButton.type = "button";
    addButton.setAttribute("aria-pressed", "false");
    addButton.setAttribute("aria-label", `プレイリストに追加: ${filename}`);
    addButton.title = "プレイリストに追加";
    const addIcon = createSvg(
      "0 0 20 20",
      "M10 4v12M4 10h12",
      { dataIcon: "add", strokeWidth: "1.7" }
    );
    addButton.append(addIcon);
    addButton.addEventListener("click", () => {
      const id = Number(file.id);
      playlistIds = playlistIds.includes(id)
        ? playlistIds.filter(playlistId => playlistId !== id)
        : [...playlistIds, id];
      savePlaylist();
    });
    row.append(addButton);
  }
  return row;
}

function renderPager(pageCount) {
  pager.replaceChildren();
  pager.hidden = pageCount === 0;
  if (pageCount === 0) return;

  function addPageButton(label, page, { disabled = false, current = false, ariaLabel } = {}) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pager-button";
    button.textContent = label;
    button.disabled = disabled;
    if (ariaLabel) button.setAttribute("aria-label", ariaLabel);
    if (current) {
      button.setAttribute("aria-current", "page");
      button.setAttribute("aria-label", `ページ ${page}、現在のページ`);
    } else if (/^\d+$/.test(label)) {
      button.setAttribute("aria-label", `ページ ${page}`);
    }
    button.addEventListener("click", () => {
      currentPage = page;
      loadPage();
    });
    pager.append(button);
  }

  addPageButton("‹", currentPage - 1, {
    disabled: currentPage === 1,
    ariaLabel: "前のページ",
  });
  let pages;
  if (pageCount <= 5) {
    pages = Array.from({ length: pageCount }, (_, index) => index + 1);
  } else if (currentPage <= 3) {
    pages = [1, 2, 3, 4, 5, "…", pageCount];
  } else if (currentPage >= pageCount - 2) {
    pages = [1, "…", pageCount - 4, pageCount - 3, pageCount - 2, pageCount - 1, pageCount];
  } else {
    pages = [1, "…", currentPage - 1, currentPage, currentPage + 1, "…", pageCount];
  }
  for (const page of pages) {
    if (page === "…") {
      const ellipsis = document.createElement("span");
      ellipsis.className = "pager-ellipsis";
      ellipsis.textContent = "…";
      ellipsis.setAttribute("aria-hidden", "true");
      pager.append(ellipsis);
    } else {
      addPageButton(String(page), page, { current: page === currentPage });
    }
  }
  addPageButton("›", currentPage + 1, {
    disabled: currentPage === pageCount,
    ariaLabel: "次のページ",
  });
}

async function loadPage() {
  activeRequest?.abort();
  activeRequest = new AbortController();
  const { signal } = activeRequest;
  const parameters = new URLSearchParams({
    query: searchInput.value.trim(),
    category: selectedCategory,
    source: selectedSource,
    page: String(currentPage),
    page_size: String(pageSize),
  });

  fileList.replaceChildren();
  fileList.setAttribute("aria-busy", "true");
  resultCount.textContent = "";
  pager.replaceChildren();
  pager.hidden = true;
  showEmpty("読み込み中...", "");

  try {
    const response = await fetch(`/api/files?${parameters}`, { signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    const pageCount = Math.ceil(result.total / pageSize);
    if (pageCount > 0 && currentPage > pageCount) {
      currentPage = pageCount;
      return loadPage();
    }

    fileList.classList.toggle("icon-view", selectedView === "icon");
    for (const tab of categoryTabs) {
      tab.setAttribute("aria-selected", String(tab.dataset.category === selectedCategory));
    }
    sourceFilter.value = selectedSource;
    for (const button of viewButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.view === selectedView));
    }
    for (const file of result.items) fileList.append(renderFile(file));
    fileList.setAttribute("aria-busy", "false");
    updatePlaylist();

    const start = result.total === 0 ? 0 : (currentPage - 1) * pageSize + 1;
    const end = Math.min(currentPage * pageSize, result.total);
    resultCount.textContent = result.total
      ? `${start}-${end} 件 / ${result.total} 件`
      : "0 件";
    if (result.total === 0) {
      const hasFilters = searchInput.value.trim() !== ""
        || selectedCategory !== "all"
        || selectedSource !== "all";
      showEmpty(
        hasFilters ? "ファイルが見つかりません" : "ファイルはまだありません",
        hasFilters ? "検索条件や絞り込みを変更してください。" : "ファイルが追加されると、ここに表示されます。"
      );
    } else {
      emptyState.classList.remove("is-visible");
    }
    renderPager(pageCount);
  } catch (error) {
    if (error.name === "AbortError") return;
    console.error("ファイル一覧を読み込めませんでした。", error);
    fileList.setAttribute("aria-busy", "false");
    resultCount.textContent = "";
    showEmpty("一覧を読み込めませんでした", "時間をおいて再度お試しください。");
  }
}

async function loadPlaylistMetadata() {
  if (playlistIds.length === 0) {
    updatePlaylist();
    return;
  }
  const requestedIds = [...playlistIds];
  const requestedIdSet = new Set(requestedIds);
  try {
    const response = await fetch("/api/files/playlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: requestedIds }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    for (const file of result.items) mediaById.set(String(file.id), file.filename);
    const validIds = new Set(result.items.map(file => file.id));
    playlistIds = playlistIds.filter(
      id => !requestedIdSet.has(id) || validIds.has(id)
    );
    savePlaylist();
  } catch (error) {
    console.error("一時プレイリストを読み込めませんでした。", error);
    playlistStatus.textContent = "一時プレイリストを読み込めませんでした。";
    updatePlaylist();
  }
}

try {
  const savedCategory = localStorage.getItem("file-list-category");
  const savedSource = localStorage.getItem("file-list-source");
  const savedView = localStorage.getItem("file-list-view");
  if (categoryTabs.some(tab => tab.dataset.category === savedCategory)) selectedCategory = savedCategory;
  if ([...sourceFilter.options].some(option => option.value === savedSource)) selectedSource = savedSource;
  if (viewButtons.some(button => button.dataset.view === savedView)) selectedView = savedView;
} catch (error) {
  // Storage may be unavailable in some browser settings.
}

try {
  const savedPlaylist = JSON.parse(sessionStorage.getItem("file-playlist") || "[]");
  if (Array.isArray(savedPlaylist)) {
    playlistIds = [...new Set(savedPlaylist.filter(id => Number.isSafeInteger(id) && id > 0))];
  }
} catch (error) {
  playlistStatus.textContent = "一時プレイリストを読み込めませんでした。";
}

searchInput.addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    currentPage = 1;
    loadPage();
  }, 200);
});
for (const tab of categoryTabs) {
  tab.addEventListener("click", () => {
    selectedCategory = tab.dataset.category;
    savePreference("file-list-category", selectedCategory);
    currentPage = 1;
    loadPage();
  });
}
sourceFilter.addEventListener("change", () => {
  selectedSource = sourceFilter.value;
  savePreference("file-list-source", selectedSource);
  currentPage = 1;
  loadPage();
});
for (const button of viewButtons) {
  button.addEventListener("click", () => {
    selectedView = button.dataset.view;
    savePreference("file-list-view", selectedView);
    fileList.classList.toggle("icon-view", selectedView === "icon");
    for (const viewButton of viewButtons) {
      viewButton.setAttribute("aria-pressed", String(viewButton.dataset.view === selectedView));
    }
  });
}
document.getElementById("clear-playlist").addEventListener("click", () => {
  playlistIds = [];
  savePlaylist();
});
playPlaylistButton.addEventListener("click", () => {
  if (playlistIds.length === 0) return;
  window.location.href = `/files/${playlistIds[0]}/view?autoplay=1&playlist=custom`;
});
playlistToggle.addEventListener("click", () => {
  const isExpanded = playlistToggle.getAttribute("aria-expanded") === "true";
  playlistToggle.setAttribute("aria-expanded", String(!isExpanded));
  playlistToggle.setAttribute("aria-label", `一時プレイリストを${isExpanded ? "展開" : "折りたたむ"}`);
  playlistToggle.title = isExpanded ? "展開" : "折りたたむ";
  playlistPanel.classList.toggle("is-collapsed", isExpanded);
  updatePlaylistSpacing();
});
window.addEventListener("resize", updatePlaylistSpacing);

fileList.classList.toggle("icon-view", selectedView === "icon");
sourceFilter.value = selectedSource;
loadPage();
loadPlaylistMetadata();

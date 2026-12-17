import htmx from "htmx.org";
import "hyperscript.org";
import { EventSourcePlus } from "event-source-plus";
import "basecoat-css/basecoat";
import "basecoat-css/command";

window.htmx = htmx;

const colorScheme = matchMedia("(prefers-color-scheme: dark)");
const applyColorScheme = () =>
  document.documentElement.classList.toggle("dark", colorScheme.matches);
applyColorScheme();
colorScheme.addEventListener("change", applyColorScheme);

const SIDEBAR_WIDTH_KEY = "backofficeSidebarWidth";
const SIDEBAR_MIN_WIDTH = 200;
const SIDEBAR_MAX_WIDTH = 480;
const setSidebarWidth = (width) =>
  document.documentElement.style.setProperty("--sidebar-width", `${width}px`);
try {
  const savedSidebarWidth = localStorage.getItem(SIDEBAR_WIDTH_KEY);
  if (savedSidebarWidth) {
    setSidebarWidth(savedSidebarWidth);
  }
} catch {}

const sidebarWidth = (handle) =>
  Number.parseFloat(
    document.documentElement.style.getPropertyValue("--sidebar-width"),
  ) || Math.round(handle.parentElement.getBoundingClientRect().width);
const resizeSidebar = (handle, width) => {
  const clamped = Math.round(
    Math.min(SIDEBAR_MAX_WIDTH, Math.max(SIDEBAR_MIN_WIDTH, width)),
  );
  setSidebarWidth(clamped);
  handle.setAttribute("aria-valuenow", clamped);
  return clamped;
};
const saveSidebarWidth = (width) => {
  try {
    localStorage.setItem(SIDEBAR_WIDTH_KEY, width);
  } catch {}
};

document.addEventListener("pointerdown", (event) => {
  const handle = event.target.closest("[data-sidebar-resize]");
  if (!handle) {
    return;
  }
  event.preventDefault();
  handle.setPointerCapture(event.pointerId);
  const sidebar = handle.parentElement;
  const left = sidebar.getBoundingClientRect().left;
  sidebar.style.transition = "none";
  let width = null;
  const onMove = (moveEvent) => {
    width = resizeSidebar(handle, moveEvent.clientX - left);
  };
  const onUp = () => {
    handle.removeEventListener("pointermove", onMove);
    sidebar.style.removeProperty("transition");
    if (width !== null) {
      saveSidebarWidth(width);
    }
  };
  handle.addEventListener("pointermove", onMove);
  handle.addEventListener("lostpointercapture", onUp, { once: true });
});

document.addEventListener("focusin", (event) => {
  const handle = event.target.closest("[data-sidebar-resize]");
  if (handle) {
    handle.setAttribute("aria-valuenow", sidebarWidth(handle));
  }
});

document.addEventListener("keydown", (event) => {
  const handle = event.target.closest("[data-sidebar-resize]");
  const step = { ArrowLeft: -16, ArrowRight: 16 }[event.key];
  if (!handle || step === undefined) {
    return;
  }
  event.preventDefault();
  saveSidebarWidth(resizeSidebar(handle, sidebarWidth(handle) + step));
});

document.addEventListener("dblclick", (event) => {
  const handle = event.target.closest("[data-sidebar-resize]");
  if (handle) {
    try {
      localStorage.removeItem(SIDEBAR_WIDTH_KEY);
    } catch {}
    document.documentElement.style.removeProperty("--sidebar-width");
    handle.setAttribute("aria-valuenow", sidebarWidth(handle));
  }
});

// Full HTML swapped into #content nests the sidebar inside itself.
const extractContentSwapPartial = (html) => {
  if (!/<html[\s>]/i.test(html)) {
    return null;
  }
  const doc = new DOMParser().parseFromString(html, "text/html");
  const content = doc.getElementById("content");
  if (!content) {
    return null;
  }
  const pieces = [content.innerHTML];
  for (const el of doc.querySelectorAll("[hx-swap-oob], [data-hx-swap-oob]")) {
    if (content.contains(el)) {
      continue;
    }
    pieces.push(el.outerHTML);
  }
  return pieces.join("");
};

document.addEventListener("htmx:beforeSwap", (event) => {
  const { target, serverResponse } = event.detail;
  if (!target || target.id !== "content" || typeof serverResponse !== "string") {
    return;
  }
  const partial = extractContentSwapPartial(serverResponse);
  if (partial !== null) {
    event.detail.serverResponse = partial;
  }
});

let pendingContentRequest = null;

// Latest navigation wins, like a full page load. Completion is tracked on the
// XHR because htmx:afterRequest doesn't bubble once a swap detaches the link.
// Uses htmx's request class so history snapshots don't keep the loading state.
document.addEventListener("htmx:beforeSend", (event) => {
  const { target, elt, xhr } = event.detail;
  if (!target || target.id !== "content") {
    return;
  }
  pendingContentRequest?.abort();
  pendingContentRequest = xhr;
  target.classList.add(htmx.config.requestClass);
  xhr.addEventListener("loadend", () => {
    if (pendingContentRequest === xhr) {
      pendingContentRequest = null;
      target.classList.remove(htmx.config.requestClass);
    }
  });
  if (elt.closest(".drawer-side")) {
    document.getElementById("menu-toggle").checked = false;
  }
});

let commandPaletteSearch;

const updateCommandPalette = (palette) => {
  const query = palette.querySelector("header input").value.trim();
  const menu = palette.querySelector("[role=menu]");
  const results = palette.querySelector("[data-results-url]");
  if (results.dataset.query !== query) {
    results.dataset.query = query;
    results.replaceChildren();
    clearTimeout(commandPaletteSearch);
    htmx.trigger(results, "htmx:abort");
    const searching = query.length >= 3;
    menu.dataset.empty = searching ? "Searching…" : "Nothing found";
    if (searching) {
      const url = `${results.dataset.resultsUrl}?q=${encodeURIComponent(query)}`;
      commandPaletteSearch = setTimeout(
        () =>
          htmx
            .ajax("GET", url, {
              source: results,
              target: results,
              swap: "innerHTML",
            })
            .finally(() => {
              if (results.dataset.query === query) {
                menu.dataset.empty = "Nothing found";
                refreshCommandPalette(palette);
              }
            }),
        250,
      );
    }
  }
  refreshCommandPalette(palette);
};

const refreshCommandPalette = (palette) => {
  palette.querySelectorAll("[role=menuitem]").forEach((item, index) => {
    item.id = `command-palette-item-${index}`;
    item.classList.remove("active");
  });
  palette.querySelector(".command").refresh?.();
};

const toggleCommandPalette = () => {
  const palette = document.getElementById("command-palette");
  if (!palette) {
    return;
  }
  if (palette.open) {
    palette.close();
    return;
  }
  palette.querySelector("header input").value = "";
  updateCommandPalette(palette);
  palette.showModal();
};

document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    toggleCommandPalette();
  }
});

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-command-palette-open]")) {
    toggleCommandPalette();
  } else if (event.target.id === "command-palette") {
    event.target.close();
  } else if (event.target.closest("#command-palette [role=menuitem]")) {
    document.activeElement?.blur();
  }
});

const followRowLink = (event) => {
  const link = event.target
    .closest("[data-row-link]")
    ?.querySelector("a[href]");
  if (!link || event.target.closest("a, button, input, select, label")) {
    return;
  }
  if (event.button === 1 || event.metaKey || event.ctrlKey || event.shiftKey) {
    window.open(link.href, "_blank", "noopener");
  } else if (event.type === "click") {
    link.click();
  }
};

document.addEventListener("click", followRowLink);
document.addEventListener("auxclick", followRowLink);

document.addEventListener("input", (event) => {
  const palette = event.target.closest("#command-palette");
  if (palette) {
    updateCommandPalette(palette);
  }
});

document.addEventListener("mouseover", (event) => {
  const time = event.target.closest("time[datetime]");
  if (time) {
    time.title = new Date(time.dateTime).toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      hourCycle: "h23",
      timeZoneName: "short",
    });
  }
});

document.addEventListener("htmx:historyRestore", () =>
  window.basecoat.initAll({ force: true }),
);

const formPostSSE = (formElement, target) => {
  const eventSource = new EventSourcePlus(formElement.action, {
    method: formElement.method || "GET",
    body: new FormData(formElement),
    withCredentials: true,
    retryStrategy: "on-error",
  });
  const controller = eventSource.listen({
    onRequest() {
      formElement
        .querySelectorAll('button[type="submit"]')
        .forEach((button) => {
          button.disabled = true;
        });
    },
    onMessage(message) {
      htmx.swap(target, message.data, { swapStyle: "innerHTML" });
      if (message.event === "close") {
        controller.abort();
        formElement
          .querySelectorAll('button[type="submit"]')
          .forEach((button) => {
            button.disabled = false;
          });
      }
    },
    onResponse({ response }) {
      if (response.status === 422) {
        controller.abort();
        return;
      }
    },
  });
};

window.formPostSSE = formPostSSE;

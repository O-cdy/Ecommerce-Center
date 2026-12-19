/**
 * Shared product topbar (48px). Zero-build ESM.
 * Modes: standalone | export. Embedded detection only for preference sync (not a gate).
 */
import { iconHtml } from "./icons.js";

const THEME_KEY = "platform-theme";
const LOCALE_KEY = "platform-locale";
const LEGACY_THEME = "news-board-theme";
const LEGACY_LOCALE = "news-board-ui-lang";

function readTheme() {
  return localStorage.getItem(THEME_KEY) || localStorage.getItem(LEGACY_THEME) || "system";
}

function readLocale() {
  // Prefer platform-locale; ignore legacy en leftovers once product forces zh on boot.
  const cur = localStorage.getItem(LOCALE_KEY);
  if (cur === "en" || cur === "zh") return cur;
  const legacy = localStorage.getItem(LEGACY_LOCALE);
  if (legacy === "en" || legacy === "zh") return legacy;
  return "zh";
}

function applyTheme(theme, { notify = true } = {}) {
  const t = ["light", "dark", "system"].includes(theme) ? theme : "system";
  document.documentElement.dataset.theme = t;
  localStorage.setItem(THEME_KEY, t);
  if (notify) notifyParent(THEME_KEY, t);
  return t;
}

function applyLocale(locale, { notify = true } = {}) {
  const l = locale === "en" ? "en" : "zh";
  document.documentElement.lang = l === "zh" ? "zh-CN" : "en";
  localStorage.setItem(LOCALE_KEY, l);
  if (notify) notifyParent(LOCALE_KEY, l);
  return l;
}

function notifyParent(key, value) {
  if (window.parent === window) return;
  try {
    window.parent.postMessage({ source: "platform-preference", key, value }, "*");
  } catch {
    /* ignore */
  }
}

function isEmbedded() {
  try {
    return window.parent !== window;
  } catch {
    return true;
  }
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "className") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "disabled") node.disabled = Boolean(v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of [].concat(children).filter(Boolean)) {
    node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return node;
}

/**
 * @param {HTMLElement} root
 * @param {object} opts
 */
export function mountOhTopbar(root, opts = {}) {
  const mode = opts.mode === "export" ? "export" : "standalone";
  const i18n = opts.i18n || {};
  const t = (zh, en) => (readLocale() === "en" ? en || zh : zh);

  // First paint anti-flash
  applyTheme(readTheme(), { notify: false });
  applyLocale(readLocale(), { notify: false });

  root.innerHTML = "";
  root.className = "oh-topbar";
  root.dataset.mode = mode;
  root.dataset.embedded = String(isEmbedded());

  const left = el("div", { className: "oh-topbar__left" });
  const mid = el("div", { className: "oh-topbar__mid oh-topbar__secondary" });
  const right = el("div", { className: "oh-topbar__right" });

  // Left: brand + optional project + view seg
  if (opts.brandText !== false) {
    left.appendChild(el("strong", { className: "oh-topbar__brand", text: opts.brandText || "Ecommerce Center" }));
  }
  if (mode !== "export" && opts.projectSelect) {
    left.appendChild(opts.projectSelect);
  }
  if (mode !== "export" && opts.showViewSeg !== false) {
    // Product chrome is Chinese-first: always 看板/管理 (ignore locale / stale en cache).
    const seg = el("div", { className: "oh-topbar__seg", id: "oh-view-seg" }, [
      el("button", {
        type: "button",
        "data-view": "board",
        "aria-pressed": String((opts.view || "board") === "board"),
        text: "看板",
        onClick: () => opts.onViewChange && opts.onViewChange("board"),
      }),
      el("button", {
        type: "button",
        "data-view": "admin",
        "aria-pressed": String(opts.view === "admin"),
        text: "管理",
        onClick: () => opts.onViewChange && opts.onViewChange("admin"),
      }),
    ]);
    left.appendChild(seg);
  }
  if (opts.leftExtra) left.appendChild(opts.leftExtra);

  // Mid: FX / display / refresh / export
  // Ensure FX badge carries online dot markup when a plain node is passed.
  if (opts.fxBadge) {
    const fxNode = opts.fxBadge;
    if (fxNode && !fxNode.querySelector?.(".oh-topbar__online")) {
      if (fxNode.classList && fxNode.classList.contains("oh-topbar__fx")) {
        const text = fxNode.textContent || "";
        fxNode.textContent = "";
        fxNode.appendChild(el("span", { className: "oh-topbar__online", "aria-hidden": "true" }));
        fxNode.appendChild(el("span", { className: "oh-topbar__fx-text", text }));
      }
    }
    mid.appendChild(fxNode);
  }
  if (opts.displaySeg) mid.appendChild(opts.displaySeg);
  if (opts.onRefresh) {
    mid.appendChild(
      el("button", {
        type: "button",
        className: "oh-icon-btn",
        id: "oh-refresh",
        title: t("刷新", "Refresh"),
        "aria-label": t("刷新", "Refresh"),
        html: iconHtml("refresh"),
        onClick: opts.onRefresh,
      })
    );
  }
  if (mode !== "export" && opts.exportHref) {
    mid.appendChild(
      el("a", {
        className: "oh-icon-btn",
        id: "oh-export",
        href: opts.exportHref,
        target: "_blank",
        rel: "noopener noreferrer",
        title: t("外发视图", "Export view"),
        "aria-label": t("外发视图", "Export view"),
        html: iconHtml("export"),
      })
    );
  }
  if (opts.midExtra) mid.appendChild(opts.midExtra);

  const overflowBtn = el("button", {
    type: "button",
    className: "oh-icon-btn oh-topbar__overflow",
    id: "oh-overflow",
    title: t("更多", "More"),
    "aria-label": t("更多", "More"),
    html: iconHtml("more"),
    onClick: () => mid.classList.toggle("is-open"),
  });

  // Right fixed prefs
  right.appendChild(el("span", { className: "oh-topbar__divider", "aria-hidden": "true" }));

  const themeCycle = ["system", "light", "dark"];
  const themeLabels = { system: t("跟随系统", "System"), light: t("浅色", "Light"), dark: t("深色", "Dark") };
  const themeBtn = el("button", {
    type: "button",
    className: "oh-icon-btn",
    id: "oh-theme",
    title: themeLabels[readTheme()],
    "aria-label": themeLabels[readTheme()],
    html: iconHtml(readTheme() === "dark" ? "themeDark" : readTheme() === "light" ? "themeLight" : "themeSystem"),
    onClick: () => {
      const cur = readTheme();
      const next = themeCycle[(themeCycle.indexOf(cur) + 1) % themeCycle.length];
      applyTheme(next);
      themeBtn.title = themeLabels[next];
      themeBtn.setAttribute("aria-label", themeLabels[next]);
      themeBtn.innerHTML = iconHtml(next === "dark" ? "themeDark" : next === "light" ? "themeLight" : "themeSystem");
      if (opts.onThemeChange) opts.onThemeChange(next);
    },
  });
  right.appendChild(themeBtn);

  const localeBtn = el("button", {
    type: "button",
    className: "oh-icon-btn",
    id: "oh-locale",
    title: readLocale() === "en" ? "中文" : "English",
    "aria-label": readLocale() === "en" ? "中文" : "English",
    html: iconHtml("locale"),
    onClick: () => {
      const next = readLocale() === "en" ? "zh" : "en";
      applyLocale(next);
      localeBtn.title = next === "en" ? "中文" : "English";
      if (opts.onLocaleChange) opts.onLocaleChange(next);
      // Remount labels if consumer asks
      if (opts.remountOnLocale) mountOhTopbar(root, { ...opts, view: opts.view });
    },
  });
  right.appendChild(localeBtn);

  const prefs = el("div", { className: "oh-prefs-panel", id: "oh-prefs", hidden: true }, [
    el("h3", { text: t("偏好与运行信息", "Preferences & runtime") }),
    el("p", { text: t("主题与界面语言写入 platform-theme / platform-locale，并与底座壳同步。", "Theme/locale write platform-* keys and sync with the shell.") }),
    el("p", {
      text:
        t("运行形态：", "Mode: ") +
        mode +
        (isEmbedded() ? t(" · 嵌于 iframe（偏好协议可用）", " · embedded iframe") : t(" · 独立打开", " · standalone")),
    }),
    el("p", { text: t("账号与登录未接通，头像仅为占位。", "Account is a placeholder; no login backend.") }),
  ]);

  if (mode !== "export") {
    const settingsBtn = el("button", {
      type: "button",
      className: "oh-icon-btn",
      id: "oh-settings",
      title: t("设置", "Settings"),
      "aria-label": t("设置", "Settings"),
      html: iconHtml("settings"),
      onClick: () => {
        prefs.hidden = !prefs.hidden;
      },
    });
    right.appendChild(settingsBtn);
  }

  right.appendChild(
    el("button", {
      type: "button",
      className: "oh-icon-btn",
      id: "oh-user",
      title: t("账户", "Account"),
      "aria-label": t("账户", "Account"),
      html: iconHtml("user"),
      onClick: () => {
        let toast = document.getElementById("si-toast");
        if (!toast) {
          toast = el("div", { id: "si-toast", className: "si-toast", hidden: true });
          document.body.appendChild(toast);
        }
        toast.textContent = t("账号体系暂未接入", "Account system not connected yet");
        toast.hidden = false;
        clearTimeout(toast._timer);
        toast._timer = setTimeout(() => {
          toast.hidden = true;
        }, 1400);
      },
    })
  );

  root.append(left, overflowBtn, mid, right, prefs);

  // Close prefs on outside click
  const onDoc = (ev) => {
    if (!prefs.hidden && !root.contains(ev.target)) prefs.hidden = true;
  };
  document.addEventListener("click", onDoc);

  // Listen parent preference pushes (no echo)
  const onMsg = (ev) => {
    if (ev.source !== window.parent) return;
    const data = ev.data || {};
    if (data.source !== "platform-preference") return;
    if (data.key === THEME_KEY) applyTheme(data.value, { notify: false });
    if (data.key === LOCALE_KEY) applyLocale(data.value, { notify: false });
  };
  window.addEventListener("message", onMsg);

  return {
    root,
    setView(view) {
      root.querySelectorAll("#oh-view-seg button").forEach((b) => {
        b.setAttribute("aria-pressed", String(b.dataset.view === view));
      });
    },
    setFxText(text, meta = {}) {
      let badge = mid.querySelector(".oh-topbar__fx");
      if (!badge) {
        badge = el("span", { className: "oh-topbar__fx" }, [
          el("span", { className: "oh-topbar__online", "aria-hidden": "true" }),
          el("span", { className: "oh-topbar__fx-text", text: text || "" }),
        ]);
        mid.insertBefore(badge, mid.firstChild);
      } else {
        let label = badge.querySelector(".oh-topbar__fx-text");
        if (!label) {
          if (!badge.querySelector(".oh-topbar__online")) {
            badge.insertBefore(
              el("span", { className: "oh-topbar__online", "aria-hidden": "true" }),
              badge.firstChild
            );
          }
          label = el("span", { className: "oh-topbar__fx-text" });
          badge.appendChild(label);
        }
        label.textContent = text || "";
      }
      if (meta && meta.title) {
        badge.title = meta.title;
        badge.setAttribute("aria-label", meta.title);
      }
    },
    /** Hide/show board-only mid chrome (FX + native/USD). Admin view should pass false. */
    setBoardChromeVisible(visible) {
      const show = visible !== false;
      mid.querySelectorAll(".oh-topbar__fx, #display-seg, .oh-topbar__seg[data-role=display]").forEach((n) => {
        n.hidden = !show;
      });
      if (opts.displaySeg) opts.displaySeg.hidden = !show;
      if (opts.fxBadge) opts.fxBadge.hidden = !show;
      root.dataset.boardChrome = show ? "1" : "0";
    },
    destroy() {
      document.removeEventListener("click", onDoc);
      window.removeEventListener("message", onMsg);
    },
  };
}

export { applyTheme, applyLocale, readTheme, readLocale, isEmbedded };

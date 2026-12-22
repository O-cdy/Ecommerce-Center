import { el } from "../../vendor/oh-admin-kit/dom.js";
import { formatDateTime } from "../../shared/format.js";
import { adminLocale, t } from "../admin-i18n.js";
import { openSideDrawer } from "../../vendor/oh-admin-kit/side-drawer.js";

function profileLabel(p) {
  if (!p) return "";
  const en = adminLocale() === "en";
  return (en ? p.label_en : p.label_zh) || p.label || p.id || "";
}

function profileDescription(p) {
  if (!p) return "";
  const en = adminLocale() === "en";
  return (en ? p.description_en : p.description_zh) || p.description || "";
}

export async function renderCollectPolicyCard(host, { api, flash, onSaved } = {}) {
  let settingsPayload = { settings: {}, profiles: [] };
  let health = {};
  let sched = {};
  try {
    settingsPayload = await api("/api/collect-settings");
  } catch {
    settingsPayload = { settings: {}, profiles: [] };
  }
  try {
    health = await api("/api/health");
  } catch {
    health = {};
  }
  try {
    sched = await api("/api/scheduler");
  } catch {
    sched = {};
  }
  const st = settingsPayload.settings || {};
  const profiles = settingsPayload.profiles || [];
  const profileId = st.profile || "balanced";
  const currentProfile = profiles.find((p) => p.id === profileId) || { id: profileId };
  const schedText = sched.registered
    ? t("自动调度已开启", "Automatic schedule is on")
    : t("自动调度未开启", "Automatic schedule is off");
  const workerText = health.worker_disabled
    ? t("后台采集进程未运行", "Background collector is not running")
    : t("后台采集进程可运行", "Background collector can run");
  const auto = health.autostart || {};
  const autoText = auto.detected
    ? t("已设置开机启动", "Starts with Windows")
    : t("未设置开机启动", "Does not start with Windows");

  const summary = el("div", { className: "collect-policy-summary" }, [
    el("strong", { text: t("采集策略", "Collect policy") }),
    el("span", {
      className: "muted",
      text: `${t("每日", "Daily")} ${String(st.daily_hour ?? 9).padStart(2, "0")}:${String(st.daily_minute ?? 0).padStart(2, "0")} · ${profileLabel(currentProfile)} · ${schedText}`,
    }),
  ]);
  const editBtn = el("button", {
    type: "button",
    className: "btn wide",
    text: t("调整策略", "Edit policy"),
    onClick: () => openPolicyDrawer({ st, profiles, health, sched, api, flash, onSaved, workerText, autoText, schedText }),
  });
  const card = el("div", { className: "card collect-policy-card" }, [summary, editBtn]);
  host.appendChild(card);
  return card;
}

function openPolicyDrawer({ st, profiles, api, flash, onSaved, workerText, autoText, schedText, sched }) {
  const hour = el("input", {
    type: "number",
    min: "0",
    max: "23",
    value: String(st.daily_hour ?? 9),
    "aria-label": t("每日小时", "Hour"),
  });
  const minute = el("input", {
    type: "number",
    min: "0",
    max: "59",
    value: String(st.daily_minute ?? 0),
    "aria-label": t("每日分钟", "Minute"),
  });
  const profile = el("select", { "aria-label": t("采集档位", "Collect profile") });
  for (const p of profiles) {
    const desc = profileDescription(p);
    const opt = el("option", {
      value: p.id,
      text: desc ? `${profileLabel(p)} · ${desc}` : profileLabel(p),
    });
    if (p.id === (st.profile || "balanced")) opt.selected = true;
    profile.appendChild(opt);
  }
  const catchUp = el("select", { "aria-label": t("错过整点", "Missed slot") });
  for (const [v, label] of [
    ["once_if_missed", t("错过则补跑一次", "Run once if missed")],
    ["skip", t("错过等到明天", "Wait until tomorrow")],
  ]) {
    const opt = el("option", { value: v, text: label });
    if (v === (st.catch_up || "once_if_missed")) opt.selected = true;
    catchUp.appendChild(opt);
  }
  const field = (label, control) => el("label", { className: "field" }, [el("span", { text: label }), control]);
  openSideDrawer({
    title: t("调整策略", "Edit policy"),
    closeLabel: t("关闭", "Close"),
    body: [
      el("div", {
        className: "muted",
        text: `${t("下次运行", "Next run")} ${sched.next_run ? formatDateTime(sched.next_run) : "—"} · ${schedText} · ${workerText} · ${autoText}`,
      }),
      el("div", { className: "policy-grid" }, [
        el("label", { className: "field inline" }, [
          el("span", { text: t("每日", "Daily") }),
          hour,
          el("span", { text: ":" }),
          minute,
        ]),
        field(t("档位", "Profile"), profile),
        field(t("补跑", "Catch-up"), catchUp),
      ]),
      el("button", {
        type: "button",
        className: "btn primary wide",
        text: t("保存策略", "Save policy"),
        onClick: async () => {
          await api("/api/collect-settings", {
            method: "PATCH",
            body: JSON.stringify({
              daily_hour: Number(hour.value),
              daily_minute: Number(minute.value),
              profile: profile.value,
              catch_up: catchUp.value,
            }),
          });
          if (flash) flash(t("策略已保存，下一任务生效", "Policy saved. It applies to the next job."), false);
          if (onSaved) onSaved();
        },
      }),
    ],
  });
}

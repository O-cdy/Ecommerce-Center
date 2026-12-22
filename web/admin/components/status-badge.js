import { el } from "../../shared/dom.js";
import { t } from "../admin-i18n.js";

export function probeLabel(status) {
  const s = status || "pending";
  if (s === "pass") return t("通过", "Passed");
  if (s === "fail") return t("失败", "Failed");
  return t("待探测", "Pending");
}

export function probeBadge(status) {
  const s = status || "pending";
  const cls = s === "pass" ? " ok" : s === "fail" ? " bad" : "";
  return el("span", { className: "pill" + cls, text: probeLabel(s) });
}

export function enabledBadge(enabled) {
  return el("span", {
    className: "pill" + (enabled ? " ok" : ""),
    text: enabled ? t("启用", "On") : t("停用", "Off"),
  });
}

export function fxModeLabel(mode) {
  return mode === "manual" ? t("手工汇率", "Manual FX") : t("系统汇率", "System FX");
}

export function jobStatusLabel(status) {
  const map = {
    queued: t("排队", "Queued"),
    running: t("进行中", "Running"),
    ok: t("成功", "Succeeded"),
    deferred: t("延后", "Deferred"),
    failed: t("失败", "Failed"),
    skipped: t("跳过", "Skipped"),
    partial: t("部分成功", "Partial"),
    成功: t("成功", "Succeeded"),
    失败: t("失败", "Failed"),
    未执行: t("未执行", "Not run"),
    cancelling: t("取消中", "Cancelling"),
    cancelled: t("已取消", "Cancelled"),
  };
  return map[status] || status || "—";
}

export function jobStatusBadge(status) {
  const label = jobStatusLabel(status);
  let cls = "pill";
  if (status === "ok" || status === "成功") cls += " ok";
  else if (status === "failed" || status === "失败" || status === "cancelled") cls += " bad";
  else if (status === "deferred" || status === "partial" || status === "cancelling" || status === "skipped") cls += " warn";
  return el("span", { className: cls, text: label });
}

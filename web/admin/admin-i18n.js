import { formatUserError } from "../vendor/oh-admin-kit/format-error.js";

export function adminLocale() {
  try {
    return localStorage.getItem("platform-locale") || localStorage.getItem("news-board-ui-lang") || "zh";
  } catch {
    return "zh";
  }
}

export function t(zh, en) {
  return adminLocale() === "en" ? en || zh : zh;
}

export function explainError(err) {
  const locale = adminLocale() === "en" ? "en" : "zh";
  if (err && err.name === "TimeoutError") {
    return t("启动超时，请确认服务可用后重试。", "Startup timed out. Check the service, then retry.");
  }
  return formatUserError(err, { locale });
}

export function friendlyCollectError(raw) {
  const text = String(raw || "").trim();
  if (!text) return "";
  if (/timeout|timed out/i.test(text)) return t("采集超时，请稍后补采。", "Collect timed out. Retry later.");
  if (/429|rate.?limit/i.test(text)) return t("站点限流，请稍后补采。", "The site rate-limited the collect. Retry later.");
  if (/404|not found/i.test(text)) return t("站点页面不存在。", "The site page was not found.");
  if (/ssl|certificate/i.test(text)) return t("站点证书校验失败。", "The site certificate check failed.");
  if (/urlopen|Traceback|ECONNREFUSED|Failed to fetch|Name or service not known/i.test(text)) {
    return t("采集失败，站点暂时不可达。", "Collect failed. The site is unreachable.");
  }
  return formatUserError({ message: text }, { locale: adminLocale() === "en" ? "en" : "zh" });
}

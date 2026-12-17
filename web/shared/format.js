/* shared format helpers — plain script, no bundler */
(function (global) {
  function formatMoney(cents, currency) {
    if (cents == null || cents === "") return "—";
    var n = Number(cents) / 100;
    try {
      return new Intl.NumberFormat("zh-CN", { style: "currency", currency: currency || "USD" }).format(n);
    } catch (e) {
      return n.toFixed(2) + " " + (currency || "");
    }
  }
  global.SIFormat = { formatMoney: formatMoney };
})(window);

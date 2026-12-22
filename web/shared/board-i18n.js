const MARKET_LABELS = {
  zh: { na: "北美", eu: "欧洲", apac: "亚太", latam_mea: "拉美与中东非", other: "其他" },
  en: { na: "North America", eu: "Europe", apac: "Asia Pacific", latam_mea: "LatAm and MEA", other: "Other" },
};

const EVENT_LABELS = {
  zh: {
    new: "新品",
    first_seen: "首次入库",
    delisted: "下架",
    restocked: "恢复可售",
    price_down: "降价",
    price_up: "涨价",
    changed: "变更",
  },
  en: {
    new: "New",
    first_seen: "First seen",
    delisted: "Delisted",
    restocked: "Back in stock",
    price_down: "Price down",
    price_up: "Price up",
    changed: "Changed",
  },
};

const KPI_LABELS = {
  zh: { down: "降价", up: "涨价", promo: "促销", oos: "缺货", new: "新品" },
  en: { down: "Price down", up: "Price up", promo: "Promo", oos: "Out of stock", new: "New" },
};

const EVENT_ALIASES = {
  new: "new",
  新品: "new",
  first_seen: "first_seen",
  首次入库: "first_seen",
  delisted: "delisted",
  下架: "delisted",
  restocked: "restocked",
  恢复可售: "restocked",
  price_down: "price_down",
  降价: "price_down",
  price_up: "price_up",
  涨价: "price_up",
  changed: "changed",
  变更: "changed",
};

const MARKET_ALIASES = {
  na: "na",
  北美: "na",
  eu: "eu",
  欧洲: "eu",
  apac: "apac",
  亚太: "apac",
  latam_mea: "latam_mea",
  拉美与中东非: "latam_mea",
  other: "other",
  其他: "other",
};

export function boardLocale() {
  try {
    const locale = localStorage.getItem("platform-locale") || localStorage.getItem("news-board-ui-lang");
    return locale === "en" ? "en" : "zh";
  } catch {
    return "zh";
  }
}

export function t(zh, en) {
  return boardLocale() === "en" ? en || zh : zh;
}

export function marketCode(value) {
  return MARKET_ALIASES[String(value || "").trim()] || String(value || "").trim();
}

export function marketLabel(value) {
  const code = marketCode(value);
  const pack = MARKET_LABELS[boardLocale()] || MARKET_LABELS.zh;
  return pack[code] || String(value || "");
}

export function eventCode(value) {
  return EVENT_ALIASES[String(value || "").trim()] || String(value || "").trim();
}

export function eventLabel(value) {
  const code = eventCode(value);
  const pack = EVENT_LABELS[boardLocale()] || EVENT_LABELS.zh;
  return pack[code] || String(value || "");
}

export function kpiLabel(value) {
  const pack = KPI_LABELS[boardLocale()] || KPI_LABELS.zh;
  return pack[value] || String(value || "");
}

export function availLabel(available) {
  return available ? t("可售", "In stock") : t("缺货", "Out of stock");
}

export function colLabel(key) {
  const zh = {
    product: "商品",
    sku: "SKU / 规格",
    brand: "品牌",
    site: "站点",
    price: "价格",
    delta: "日变幅",
    discount: "折扣",
    avail: "库存",
    captured: "采集",
  };
  const en = {
    product: "Product",
    sku: "SKU / variant",
    brand: "Brand",
    site: "Site",
    price: "Price",
    delta: "Daily change",
    discount: "Discount",
    avail: "Stock",
    captured: "Collected",
  };
  return boardLocale() === "en" ? en[key] || key : zh[key] || key;
}

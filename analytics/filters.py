from __future__ import annotations

from dataclasses import dataclass, field


ALLOWED_SORT = frozenset({"price", "delta", "discount", "updated_at", "first_seen_at"})
ALLOWED_PRODUCT_SORT = frozenset({"updated_at", "price_min", "discount_max", "variant_count"})
ALLOWED_GROUP_BY = frozenset({"none", "product"})
ALLOWED_ORDER = frozenset({"asc", "desc"})
ALLOWED_KPI = frozenset({"down", "up", "promo", "oos", "new"})
ALLOWED_LIMIT = frozenset({50, 100, 200})
ALLOWED_WINDOW = frozenset({"7", "30", "90", "all"})
ALLOWED_DISPLAY = frozenset({"native", "base"})

# Canonical market codes. Chinese labels remain accepted as query aliases.
REGION_GROUPS: dict[str, list[str]] = {
    "na": ["US", "CA", "MX"],
    "eu": ["EU", "GB", "UK", "DE", "FR", "IT", "ES", "NL", "PL", "SE", "CH", "IE", "BE"],
    "apac": ["JP", "KR", "CN", "TW", "HK", "SG", "AU", "NZ", "IN", "TH", "MY", "ID", "PH", "VN"],
    "latam_mea": ["BR", "CL", "AR", "CO", "PE", "AE", "SA", "ZA", "EG", "TR", "IL", "NG"],
}

MARKET_ALIASES: dict[str, str] = {
    "na": "na",
    "北美": "na",
    "eu": "eu",
    "欧洲": "eu",
    "apac": "apac",
    "亚太": "apac",
    "latam_mea": "latam_mea",
    "拉美与中东非": "latam_mea",
    "other": "other",
    "其他": "other",
}

ALLOWED_MARKETS = frozenset(MARKET_ALIASES)
CANONICAL_MARKETS = frozenset(list(REGION_GROUPS.keys()) + ["other"])

# Light CN labels for country facet (fallback to code).
REGION_CN: dict[str, str] = {
    "US": "美国",
    "CA": "加拿大",
    "MX": "墨西哥",
    "EU": "欧盟",
    "GB": "英国",
    "UK": "英国",
    "DE": "德国",
    "FR": "法国",
    "IT": "意大利",
    "ES": "西班牙",
    "NL": "荷兰",
    "PL": "波兰",
    "SE": "瑞典",
    "CH": "瑞士",
    "IE": "爱尔兰",
    "BE": "比利时",
    "JP": "日本",
    "KR": "韩国",
    "CN": "中国",
    "TW": "台湾",
    "HK": "香港",
    "SG": "新加坡",
    "AU": "澳大利亚",
    "NZ": "新西兰",
    "IN": "印度",
    "TH": "泰国",
    "MY": "马来西亚",
    "ID": "印尼",
    "PH": "菲律宾",
    "VN": "越南",
    "BR": "巴西",
    "CL": "智利",
    "AR": "阿根廷",
    "CO": "哥伦比亚",
    "PE": "秘鲁",
    "AE": "阿联酋",
    "SA": "沙特",
    "ZA": "南非",
    "EG": "埃及",
    "TR": "土耳其",
    "IL": "以色列",
    "NG": "尼日利亚",
}


def region_cn_label(region: str) -> str:
    code = (region or "").strip().upper()
    if not code:
        return "未知"
    return REGION_CN.get(code, code)


def canonical_market(market: str | None) -> str:
    raw = (market or "").strip()
    if not raw:
        return ""
    return MARKET_ALIASES.get(raw, MARKET_ALIASES.get(raw.lower(), ""))


def region_group_label(region: str) -> str:
    r = (region or "").strip().upper()
    if not r:
        return "other"
    for label, members in REGION_GROUPS.items():
        if r in {m.upper() for m in members}:
            return label
    return "other"


def known_region_codes() -> set[str]:
    out: set[str] = set()
    for members in REGION_GROUPS.values():
        out.update(m.upper() for m in members)
    return out


def resolve_market_regions(
    market: str | None, regions: list[str] | None
) -> tuple[list[str], bool]:
    """Intersect market member codes with explicit regions.

    Returns (regions, market_other).
    - market_other=True means filter to unmapped / empty region codes.
    - Only market: expand to member list (or market_other).
    - Only country (regions): unchanged.
    - Both: intersection (empty intersection stays empty → no rows).
    """
    explicit = [r for r in (regions or []) if r]
    m = canonical_market(market)
    if not m:
        return explicit, False
    if m == "other":
        if explicit:
            return [r for r in explicit if region_group_label(r) == "other"], False
        return [], True
    members = {x.upper() for x in REGION_GROUPS.get(m, [])}
    if explicit:
        return [r for r in explicit if r.upper() in members], False
    return list(REGION_GROUPS.get(m, [])), False


@dataclass
class QueryFilter:
    days: int | None = 7
    brands: list[str] = field(default_factory=list)
    site_ids: list[str] = field(default_factory=list)
    regions: list[str] = field(default_factory=list)
    market: str | None = None
    market_other: bool = False
    price_min_base: float | None = None
    price_max_base: float | None = None
    q: str | None = None
    promo: bool | None = None
    available: bool | None = None
    ever_available: bool | None = None
    kpi: str | None = None
    sort: str = "updated_at"
    order: str = "desc"
    limit: int = 50
    offset: int = 0
    display_mode: str = "native"
    window: str = "30"
    group_by: str = "none"
    product_id: str | None = None

    def normalized(self) -> "QueryFilter":
        group_by = self.group_by if self.group_by in ALLOWED_GROUP_BY else "none"
        if group_by == "product":
            sort = self.sort if self.sort in ALLOWED_PRODUCT_SORT else "updated_at"
        else:
            sort = self.sort if self.sort in ALLOWED_SORT else "updated_at"
        order = self.order if self.order in ALLOWED_ORDER else "desc"
        limit = self.limit if self.limit in ALLOWED_LIMIT else 50
        offset = max(0, int(self.offset or 0))
        kpi = self.kpi if self.kpi in ALLOWED_KPI else None
        display = self.display_mode if self.display_mode in ALLOWED_DISPLAY else "native"
        window = self.window if self.window in ALLOWED_WINDOW else "30"
        days = self.days
        if days is not None and days < 0:
            days = None
        market = canonical_market(self.market) or None
        if market and market not in CANONICAL_MARKETS:
            market = None
        regions, market_other = resolve_market_regions(market, self.regions)
        return QueryFilter(
            days=days,
            brands=[b for b in (self.brands or []) if b],
            site_ids=[s for s in (self.site_ids or []) if s],
            regions=regions,
            market=market,
            market_other=market_other,
            price_min_base=self.price_min_base,
            price_max_base=self.price_max_base,
            q=(self.q or "").strip() or None,
            promo=self.promo,
            available=self.available,
            ever_available=self.ever_available,
            kpi=kpi,
            sort=sort,
            order=order,
            limit=limit,
            offset=offset,
            display_mode=display,
            window=window,
            group_by=group_by,
            product_id=(self.product_id or "").strip() or None,
        )

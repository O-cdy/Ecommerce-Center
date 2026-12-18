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

# Light region groups for facets (unmapped → 其他).
REGION_GROUPS: dict[str, list[str]] = {
    "北美": ["US", "CA", "MX"],
    "欧洲": ["EU", "GB", "UK", "DE", "FR", "IT", "ES", "NL", "PL", "SE", "CH", "IE"],
    "亚太": ["JP", "KR", "CN", "TW", "HK", "SG", "AU", "NZ", "IN", "TH", "MY", "ID", "PH", "VN"],
    "拉美与中东非": ["BR", "CL", "AR", "CO", "PE", "AE", "SA", "ZA", "EG", "TR", "IL", "NG"],
}


@dataclass
class QueryFilter:
    days: int | None = 7
    brands: list[str] = field(default_factory=list)
    site_ids: list[str] = field(default_factory=list)
    regions: list[str] = field(default_factory=list)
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
        return QueryFilter(
            days=days,
            brands=[b for b in (self.brands or []) if b],
            site_ids=[s for s in (self.site_ids or []) if s],
            regions=[r for r in (self.regions or []) if r],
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


def region_group_label(region: str) -> str:
    r = (region or "").strip().upper()
    if not r:
        return "其他"
    for label, members in REGION_GROUPS.items():
        if r in {m.upper() for m in members}:
            return label
    return "其他"

import { clear, el } from "../dom.js";

export function renderPagination(root, { total = 0, limit = 50, offset = 0, onChange } = {}) {
  clear(root);
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.max(1, Math.ceil(total / limit));
  const wrap = el("div", { className: "pager" });
  const size = el(
    "select",
    {
      onChange: (e) => onChange({ limit: Number(e.target.value), offset: 0 }),
    },
    [50, 100, 200].map((n) => el("option", { value: String(n), selected: limit === n, text: String(n) }))
  );
  wrap.append(
    el("label", {}, [el("span", { text: "每页 " }), size]),
    el("button", {
      type: "button",
      className: "btn wide",
      disabled: offset <= 0,
      text: "上一页",
      onClick: () => onChange({ offset: Math.max(0, offset - limit) }),
    }),
    el("span", { id: "page-info", text: `${page}/${pages} · 共 ${total}` }),
    el("button", {
      type: "button",
      className: "btn wide",
      disabled: offset + limit >= total,
      text: "下一页",
      onClick: () => onChange({ offset: offset + limit }),
    })
  );
  root.appendChild(wrap);
}

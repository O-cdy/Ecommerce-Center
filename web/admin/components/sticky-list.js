/** Mark a table wrap as the in-pane scroller with sticky headers. */
export function makeStickyList(wrap) {
  if (!wrap) return wrap;
  wrap.classList.add("admin-sticky-list");
  return wrap;
}

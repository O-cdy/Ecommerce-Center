import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def fail(message):
    raise SystemExit(message)


def html_text(value):
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    name = manifest.get("display_name")
    if not isinstance(name, str):
        fail("display_name must be a string")
    name = name.strip()
    if not name or any(char in name for char in "\r\n"):
        fail("display_name must be a single non-empty line")

    record_path = ROOT / "product.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["name"] = name
    names = manifest.get("names") if isinstance(manifest.get("names"), dict) else {}
    record["names"] = {
        "zh": str(names.get("zh") or name).strip() or name,
        "en": str(names.get("en") or name).strip() or name,
    }
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    template_path = ROOT / "entry.template.html"
    template = template_path.read_text(encoding="utf-8")
    token = "__DISPLAY_NAME__"
    if template.count(token) < 2:
        fail("template must carry the display name in the title and the heading")
    page = template.replace(token, html_text(name))
    (ROOT / "index.html").write_text(page, encoding="utf-8")
    print("display name synced")


if __name__ == "__main__":
    main()

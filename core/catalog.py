import json
from pathlib import Path


def lookup(code: str):
    catalog = Path(__file__).resolve().parents[1] / "sku.json"
    if not catalog.is_file():
        raise ValueError("Chưa có sku.json. Hãy tạo từ sku.example.json.")
    try:
        item = json.loads(catalog.read_text(encoding="utf-8-sig"))[code]
        name, size, images = item["name"], item["size"], item["images"]
        if not isinstance(images, list) or not images or not name.strip() or not size.strip():
            raise ValueError
        refs = [(catalog.parent / image).resolve() for image in images]
        if any(not p.is_file() for p in refs):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Kiểm tra mã SKU, tên, quy cách và đường dẫn ảnh trong sku.json.") from exc
    return f"{code} · {name}", size, refs

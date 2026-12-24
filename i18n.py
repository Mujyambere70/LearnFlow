from pathlib import Path
import json

LANGS = {
    "en": "English",
    "ru": "Русский",
    "fr": "Français",
    "es": "Español",
    "ar": "العربية",
    "zh": "中文",
}
CATALOGS = {
    p.stem: json.loads(p.read_text(encoding="utf-8"))
    for p in Path(__file__).parent.joinpath("translations").glob("*.json")
}


def tr(key, lang):
    return CATALOGS.get(lang, {}).get(key, key)

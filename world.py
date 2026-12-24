from datetime import datetime, timezone
from babel.dates import format_date
from babel.numbers import format_percent


def date(ts, lang):
    return format_date(datetime.fromtimestamp(ts, timezone.utc), "medium", locale=lang)


def progress(done, total, lang):
    return format_percent(done / total if total else 0, locale=lang)

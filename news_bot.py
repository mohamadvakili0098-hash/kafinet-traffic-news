
import os
import requests
import feedparser
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

TOKEN = os.environ["RUBIKA_TOKEN"]
CHAT_ID = os.environ["RUBIKA_CHAT_ID"]

STATE_FILE = Path("published.json")
MAX_NEWS = 20

SEARCHES = [
    "کافینت خدمات اینترنتی ثبت نام سامانه",
    "بیمه تامین اجتماعی خدمات بیمه ای",
    "ثبت شرکت تعاونی اتاق تعاون",
    "ثبت شرکت سهامی خاص مسئولیت محدود",
    "اخبار کامیاران کردستان",
    "سامانه های دولتی خدمات الکترونیک",
    "ثبت نام آزمون استخدامی یارانه ابلاغیه",
]

KEYWORDS = [
    "کافینت", "کافی نت", "خدمات اینترنتی", "دفتر پیشخوان",
    "ثبت نام", "سامانه", "ابلاغیه", "ثنا", "عدل ایران",
    "بیمه", "تامین اجتماعی", "تأمین اجتماعی",
    "تعاونی", "تعاون", "ثبت شرکت", "سهامی خاص",
    "مسئولیت محدود", "مسئولیت", "کامیاران",
    "کردستان", "سنندج", "یارانه", "استخدام",
    "آزمون", "کارت سوخت", "خدمات الکترونیک"
]


def send_message(text):
    url = f"https://botapi.rubika.ir/v3/{TOKEN}/sendMessage"

    response = requests.post(
        url,
        json={"chat_id": CHAT_ID, "text": text},
        timeout=30
    )

    response.raise_for_status()
    result = response.json()

    if result.get("status") != "OK":
        raise RuntimeError(str(result))


def load_published():
    if not STATE_FILE.exists():
        return set()

    try:
        return set(json.loads(
            STATE_FILE.read_text(encoding="utf-8")
        ))
    except Exception:
        return set()


def get_news():
    news = {}
    for query in SEARCHES:
        url = (
            "https://news.google.com/rss/search?q="
            + quote(query)
            + "&hl=fa&gl=IR&ceid=IR:fa"
        )

        feed = feedparser.parse(url)

        for item in feed.entries:
            title = item.get("title", "").strip()
            link = item.get("link", "").strip()

            if not title or not link:
                continue

            title_lower = title.lower()
            score = sum(
                1 for word in KEYWORDS
                if word.lower() in title_lower
            )

            if score < 1:
                continue

            item_id = hashlib.sha256(
                link.encode("utf-8")
            ).hexdigest()

            if item_id not in news:
                news[item_id] = {
                    "title": title,
                    "link": link,
                    "score": score
                }

    return sorted(
        news.items(),
        key=lambda x: x[1]["score"],
        reverse=True
    )


def main():
    published = load_published()
    news = get_news()

    sent_ids = []

    for item_id, item in news:
        if item_id in published:
            continue

        message = (
            "📰 اخبار کافینت ترافیک\n\n"
            f"🔹 {item['title']}\n\n"
            f"🔗 منبع خبر:\n{item['link']}\n\n"
            "📍 کافینت ترافیک کامیاران"
        )

        send_message(message)
        sent_ids.append(item_id)

        if len(sent_ids) >= MAX_NEWS:
            break

    published.update(sent_ids)

    STATE_FILE.write_text(
        json.dumps(
            list(published)[-2000:],
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print(f"تعداد خبرهای جدید ارسال‌شده: {len(sent_ids)}")


if __name__ == "__main__":
    main()

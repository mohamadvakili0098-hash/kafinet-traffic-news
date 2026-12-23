
import os
import json
import time
import hashlib
import requests
import feedparser

from pathlib import Path
from urllib.parse import quote

TOKEN = os.environ["RUBIKA_TOKEN"]
CHAT_ID = os.environ["RUBIKA_CHAT_ID"]

STATE_FILE = Path("published.json")
MAX_NEWS = 20

HEADERS = {
    "User-Agent": "Mozilla/5.0 KafinetTrafficNewsBot/1.0"
}

SEARCHES = [
    "اخبار کامیاران کردستان",
    "اطلاعیه استانداری کردستان",
    "ثبت نام آزمون استخدامی ایران",
    "ثبت نام اینترنتی سامانه های دولتی",
    "بیمه تامین اجتماعی اطلاعیه جدید",
    "بیمه سلامت اطلاعیه جدید",
    "ثبت شرکت تعاونی اتاق تعاون",
    "ثبت شرکت سهامی خاص مسئولیت محدود",
    "خدمات کافینت و دفاتر پیشخوان",
    "ابلاغیه قضایی سامانه ثنا عدل ایران",
    "کارت ورود به جلسه آزمون ثبت نام",
    "اطلاعیه سازمان سنجش ثبت نام"
]

KEYWORDS = [
    "کامیاران", "کردستان", "سنندج",
    "کافینت", "کافی نت", "خدمات اینترنتی",
    "دفتر پیشخوان", "ثبت نام", "ثبت‌نام",
    "آزمون", "کارت ورود به جلسه",
    "سامانه", "ابلاغیه", "ثنا", "عدل ایران",
    "بیمه", "تامین اجتماعی", "تأمین اجتماعی",
    "بیمه سلامت", "تعاونی", "تعاون",
    "ثبت شرکت", "سهامی خاص", "مسئولیت محدود",
    "اتاق تعاون", "استخدام", "یارانه"
]

def load_published():
    if not STATE_FILE.exists():
        return set()

    try:
        return set(json.loads(
            STATE_FILE.read_text(encoding="utf-8")
        ))
    except Exception:
        return set()


def save_published(published):
    STATE_FILE.write_text(
        json.dumps(
            list(published)[-3000:],
            ensure_ascii=False
        ),
        encoding="utf-8"
    )


def get_feed(url):
    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=25
        )
        response.raise_for_status()
        return feedparser.parse(response.content)
    except Exception as error:
        print(f"خطا در دریافت منبع: {error}")
        return None


def get_news():
    news = {}
    checked_feeds = 0

    # دریافت اخبار ایرنا
    irna = get_feed("https://www.irna.ir/rss")

    if irna:
        checked_feeds += 1
        for item in irna.entries:
            add_item(news, item)

    # جست‌وجوی موضوعی اخبار
    for query in SEARCHES:
        url = (
            "https://news.google.com/rss/search?q="
            + quote(query)
            + "&hl=fa&gl=IR&ceid=IR:fa"
        )

        feed = get_feed(url)

        if not feed:
            continue

        checked_feeds += 1

        for item in feed.entries:
            add_item(news, item)

        time.sleep(0.5)

    print(f"تعداد منابع بررسی‌شده: {checked_feeds}")
    print(f"تعداد خبرهای مرتبط پیدا شده: {len(news)}")

    return sorted(
        news.items(),
        key=lambda x: x[1]["score"],
        reverse=True
    )


def add_item(news, item):
    title = item.get("title", "").strip()
    link = item.get("link", "").strip()

    summary = item.get("summary", "")
    text = (title + " " + summary).lower()

    if not title or not link:
        return

    score = sum(
        1 for word in KEYWORDS
        if word.lower() in text
    )

    if score == 0:
        return

    item_id = hashlib.sha256(
        link.encode("utf-8")
    ).hexdigest()

    if item_id not in news:
        news[item_id] = {
            "title": title,
            "link": link,
            "score": score
        }


def send_message(text):
    url = f"https://botapi.rubika.ir/v3/{TOKEN}/sendMessage"

    response = requests.post(
        url,
        json={
            "chat_id": CHAT_ID,
            "text": text
        },
        timeout=30
    )

    response.raise_for_status()
    result = response.json()

    if result.get("status") != "OK":
        raise RuntimeError(str(result))


def main():
    published = load_published()
    news = get_news()

    sent = 0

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

        published.add(item_id)
        save_published(published)

        sent += 1
        print(f"خبر شماره {sent} ارسال شد: {item['title']}")

        if sent >= MAX_NEWS:
            break

        time.sleep(1)

    print(f"تعداد خبرهای جدید ارسال‌شده: {sent}")


if __name__ == "__main__":
    main()

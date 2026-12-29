
import os
import re
import json
import time
import hashlib
import html
import requests
import feedparser

from pathlib import Path
from urllib.parse import quote
from difflib import SequenceMatcher

TOKEN = os.environ["RUBIKA_TOKEN"]
CHAT_ID = os.environ["RUBIKA_CHAT_ID"]

STATE_FILE = Path("published.json")
MAX_NEWS = 10

HEADERS = {
    "User-Agent": "Mozilla/5.0 KafinetTrafficNewsBot/2.0"
}

# موضوعات جست‌وجو
SEARCHES = [
    "اخبار شهرستان کامیاران",
    "اطلاعیه فرمانداری کامیاران",
    "اخبار استانداری کردستان",
    "اخبار استان کردستان ادارات",
    "ثبت نام آزمون استخدامی جدید",
    "اطلاعیه سازمان سنجش ثبت نام آزمون",
    "تمدید مهلت ثبت نام آزمون",
    "کارت ورود به جلسه آزمون",
    "سامانه های خدمات الکترونیکی دولت اطلاعیه",
    "سامانه ثنا عدل ایران اطلاعیه",
    "ثبت شرکت تعاونی اتاق تعاون",
    "ثبت شرکت سهامی خاص مسئولیت محدود",
    "اطلاعیه بیمه سلامت خدمات بیمه",
    "اطلاعیه خدمات بیمه ای تامین اجتماعی"
]

# کلماتی که باعث حذف خبر می‌شوند
EXCLUDE = [
    "واریز حقوق بازنشستگان",
    "حقوق بازنشستگان",
    "واریز مستمری",
    "افزایش حقوق بازنشستگان",
    "زمان پرداخت حقوق",
    "جدول حقوق بازنشستگان",
    "معوقات بازنشستگان",
    "عیدی بازنشستگان",
    "قیمت دلار",
    "قیمت طلا",
    "قیمت سکه",
    "قیمت خودرو",
    "نتایج فوتبال",
    "مسابقات فوتبال",
    "تصادف",
    "قتل",
    "حوادث رانندگی"
]

def normalize(text):
    text = str(text or "").lower()

    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")
    text = text.replace("ۀ", "ه")

    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^\w\s]", " ", text)

    return text.strip()


def clean_text(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def load_state():
    if not STATE_FILE.exists():
        return set(), []

    try:
        data = json.loads(
            STATE_FILE.read_text(encoding="utf-8")
        )

        # سازگاری با فایل قدیمی
        if isinstance(data, list):
            return set(data), []

        return (
            set(data.get("ids", [])),
            data.get("titles", [])
        )

    except Exception as error:
        print(f"خطا در خواندن سوابق: {error}")
        return set(), []


def save_state(published, titles):
    data = {
        "ids": list(published)[-3000:],
        "titles": titles[-1000:]
    }

    STATE_FILE.write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8"
    )


def is_duplicate(title, old_titles):
    new_title = normalize(title)

    for old in old_titles:
        old_title = normalize(old)

        if new_title == old_title:
            return True

        if len(new_title) > 15 and len(old_title) > 15:
            similarity = SequenceMatcher(
                None,
                new_title,
                old_title
            ).ratio()

            if similarity >= 0.82:
                return True

            words1 = set(new_title.split())
            words2 = set(old_title.split())

            if words1 and words2:
                overlap = len(words1 & words2) / min(
                    len(words1), len(words2)
                )

                if overlap >= 0.85:
                    return True

    return False


def classify(title, summary):
    title_text = normalize(title)
    full_text = normalize(title + " " + summary)

    # حذف اخبار نامرتبط
    if any(
        normalize(word) in title_text
        for word in EXCLUDE
    ):
        return None, 0

    # اخبار محلی
    local_words = [
        "کامیاران",
        "شهرستان کامیاران",
        "فرمانداری کامیاران",
        "کردستان",
        "استان کردستان",
        "استانداری کردستان",
        "سنندج",
        "مریوان",
        "قروه",
        "سقز",
        "بانه",
        "دهگلان",
        "دیواندره",
        "بیجار"
    ]

    if any(normalize(w) in full_text for w in local_words):
        return "📍 اخبار کامیاران و کردستان", 100

    # ثبت نام و آزمون
    exam_words = [
        "ثبت نام آزمون",
        "ثبت‌نام آزمون",
        "کارت ورود به جلسه",
        "سازمان سنجش",
        "آزمون استخدامی",
        "کنکور",
        "تمدید مهلت ثبت نام",
        "اعلام نتایج آزمون",
        "پذیرش دانشجو",
        "آزمون سراسری"
    ]

    if any(normalize(w) in full_text for w in exam_words):
        return "🎓 ثبت‌نام و آزمون", 80

    # استخدام
    job_words = [
        "فراخوان استخدام",
        "جذب نیرو",
        "آگهی استخدام",
        "استخدام دولتی",
        "استخدام دستگاه های اجرایی",
        "آزمون استخدامی"
    ]

    if any(normalize(w) in full_text for w in job_words):
        return "💼 استخدام و فرصت شغلی", 75

    # خدمات الکترونیکی و دولتی
    service_words = [
        "پنجره ملی خدمات دولت",
        "سامانه ثنا",
        "عدل ایران",
        "خدمات الکترونیکی",
        "سامانه ثبت احوال",
        "سامانه مودیان",
        "سامانه سخا",
        "ابلاغیه الکترونیکی",
        "خدمات غیرحضوری",
        "سامانه اینترنتی",
        "درگاه ملی خدمات"
    ]

    if any(normalize(w) in full_text for w in service_words):
        return "💻 خدمات الکترونیکی و دولتی", 70

    # ثبت شرکت و تعاونی
    company_words = [
        "ثبت شرکت",
        "شرکت سهامی خاص",
        "مسئولیت محدود",
        "شرکت تعاونی",
        "ثبت تعاونی",
        "اتاق تعاون",
        "سامانه جامع تعاون",
        "تاسیس شرکت"
    ]

    if any(normalize(w) in full_text for w in company_words):
        return "🏢 ثبت شرکت و تعاونی", 70

    # بیمه و خدمات درمانی
    insurance_words = [
        "بیمه سلامت",
        "خدمات بیمه ای",
        "خدمات بیمه‌ای",
        "بیمه تامین اجتماعی",
        "بیمه تأمین اجتماعی",
        "نسخه الکترونیک",
        "دفترچه بیمه",
        "پوشش بیمه ای",
        "پوشش بیمه‌ای",
        "درمان بیمه شدگان"
    ]

    if any(normalize(w) in full_text for w in insurance_words):
        return "🩺 بیمه و خدمات درمانی", 60

    return None, 0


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


def add_item(news, item):
    title = clean_text(item.get("title", ""))
    link = item.get("link", "")
    summary = clean_text(item.get("summary", ""))

    if not title or not link:
        return

    category, score = classify(title, summary)

    if category is None:
        return

    item_id = hashlib.sha256(
        link.encode("utf-8")
    ).hexdigest()

    if item_id not in news:
        news[item_id] = {
            "title": title,
            "summary": summary,
            "category": category,
            "score": score
        }


def get_news():
    news = {}
    checked_feeds = 0

    # دریافت اخبار ایرنا
    irna = get_feed("https://www.irna.ir/rss")

    if irna:
        checked_feeds += 1

        for item in irna.entries:
            add_item(news, item)

    # جست‌وجوی موضوعی گوگل نیوز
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
    print(f"تعداد خبرهای مرتبط: {len(news)}")

    return sorted(
        news.items(),
        key=lambda x: x[1]["score"],
        reverse=True
    )


def send_message(message):
    url = f"https://botapi.rubika.ir/v3/{TOKEN}/sendMessage"

    response = requests.post(
        url,
        json={
            "chat_id": CHAT_ID,
            "text": message
        },
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if result.get("status") != "OK":
        raise RuntimeError(str(result))


def make_message(item):
    title = item["title"]
    summary = item["summary"][:350]
    category = item["category"]

    if summary and len(item["summary"]) > 350:
        summary += "..."

    message = (
        "🖤🟨 KT | KAFINET TRAFFIC\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"{category}\n\n"
        f"🔸 {title}\n\n"
    )

    if summary:
        message += f"{summary}\n\n"

    message += (
        "━━━━━━━━━━━━━━━━━━\n"
        "🟨 کافینت ترافیک کامیاران\n"
        "همیشه در خدمت شما هستیم"
    )

    return message


def main():
    published, old_titles = load_state()

    news = get_news()

    sent = 0
    skipped = 0

    for item_id, item in news:

        if item_id in published:
            skipped += 1
            continue

        if is_duplicate(item["title"], old_titles):
            skipped += 1
            continue

        message = make_message(item)

        try:
            send_message(message)

            published.add(item_id)
            old_titles.append(item["title"])

            save_state(published, old_titles)

            sent += 1

            print(
                f"خبر شماره {sent} ارسال شد: "
                f"{item['title']}"
            )

        except Exception as error:
            print(f"خطا در ارسال خبر: {error}")
            break

        if sent >= MAX_NEWS:
            break

        time.sleep(1)

    print(f"تعداد خبرهای ارسال‌شده: {sent}")
    print(f"تعداد خبرهای تکراری یا قبلاً منتشرشده: {skipped}")


if __name__ == "__main__":
    main()

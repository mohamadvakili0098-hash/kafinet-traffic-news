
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
from datetime import datetime, timedelta, timezone
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

TOKEN = os.environ["RUBIKA_TOKEN"]
CHAT_ID = os.environ["RUBIKA_CHAT_ID"]

STATE_FILE = Path("published.json")
MAX_NEWS = 5
MAX_AGE_DAYS = 30

HEADERS = {
    "User-Agent": "Mozilla/5.0 KafinetTrafficNewsBot/3.1",
    "Accept-Language": "fa-IR,fa;q=0.9"
}

# تنظیم تلاش مجدد برای خطاهای موقت
session = requests.Session()

retry = Retry(
    total=3,
    connect=3,
    read=3,
    status=3,
    backoff_factor=3,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
    respect_retry_after_header=True
)

adapter = HTTPAdapter(max_retries=retry)
session.mount("https://", adapter)
session.mount("http://", adapter)

# فقط ۷ جست‌وجوی اصلی برای کاهش درخواست‌ها
SEARCHES = [
    "اخبار کامیاران فرمانداری کردستان",
    "اطلاعیه آموزش و پرورش کامیاران کردستان",
    "ثبت نام آزمون استخدامی سازمان سنجش",
    "تمدید مهلت ثبت نام آزمون کارت ورود به جلسه",
    "ثبت نام کنکور کارشناسی ارشد دانشگاه فرهنگیان",
    "اطلاعیه سامانه های خدمات الکترونیکی دولت",
    "ثبت شرکت تعاونی سهامی خاص بیمه سلامت"
]

# کانال‌های عمومی تلگرام؛ منبع کمکی و نیازمند راستی‌آزمایی
TELEGRAM_SOURCES = [
    {
        "username": "kamyaranmedu",
        "name": "آموزش و پرورش کامیاران"
    },
    {
        "username": "ostandari_kurdestan",
        "name": "استانداری کردستان"
    },
    {
        "username": "Roydad_kamyaran",
        "name": "رویداد کامیاران"
    }
]

EXCLUDE = [
    "واریز حقوق بازنشستگان",
    "حقوق بازنشستگان",
    "واریز مستمری",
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
    "وام فوری",
    "فروش وام",
    "تبلیغات",
    "تخفیف ویژه",
    "نمونه ثبت نام",
    "نمونه کار",
    "مشتری عزیز",
    "مشتری گرامی",
    "جهت ثبت نام با ما تماس",
    "برای ثبت نام پیام دهید",
    "آیدی زیر پیام بدید",
    "شماره تماس جهت ثبت نام"
]

LOCAL_WORDS = [
    "کامیاران", "فرمانداری کامیاران",
    "کردستان", "استان کردستان",
    "سنندج", "مریوان", "قروه",
    "سقز", "بانه", "دهگلان",
    "دیواندره", "بیجار"
]

ACTION_WORDS = [
    "اطلاعیه", "اعلام شد", "ثبت نام",
    "ثبت‌نام", "مهلت", "تمدید",
    "آغاز شد", "شروع شد", "تعطیل",
    "فراخوان", "آزمون", "استخدام",
    "کارت ورود", "اعلام نتایج",
    "سامانه", "ابلاغیه", "بخشنامه",
    "خدمات الکترونیکی", "قطعی آب",
    "قطعی برق", "محدودیت", "هشدار"
]


def normalize(text):
    text = str(text or "").lower()
    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")
    text = text.replace("ۀ", "ه")
    text = text.replace("أ", "ا")
    text = text.replace("إ", "ا")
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
                None, new_title, old_title
            ).ratio()

            if similarity >= 0.84:
                return True

    return False


def classify(title, summary):
    full_text = normalize(title + " " + summary)

    if any(normalize(w) in full_text for w in EXCLUDE):
        return None, 0

    # خبرهای محلی
    if "کامیاران" in full_text:
        if any(normalize(w) in full_text for w in ACTION_WORDS):
            return "📍 اطلاعیه‌های کامیاران", 110

    if any(normalize(w) in full_text for w in LOCAL_WORDS):
        if any(normalize(w) in full_text for w in ACTION_WORDS):
            return "📍 اخبار و اطلاعیه‌های کردستان", 95

    # ثبت نام و آزمون
    exam_words = [
        "ثبت نام آزمون",
        "ثبت نام کنکور",
        "کارت ورود به جلسه",
        "سازمان سنجش",
        "آزمون استخدامی",
        "کنکور",
        "تمدید مهلت ثبت نام",
        "اعلام نتایج آزمون",
        "پذیرش دانشجو",
        "آزمون سراسری",
        "کارشناسی ارشد",
        "دانشگاه فرهنگیان"
    ]

    if any(normalize(w) in full_text for w in exam_words):
        return "🎓 ثبت‌نام و آزمون", 90

    # استخدام
    job_words = [
        "فراخوان استخدام",
        "جذب نیرو",
        "آگهی استخدام",
        "استخدام دولتی",
        "استخدام دستگاه های اجرایی"
    ]

    if any(normalize(w) in full_text for w in job_words):
        return "💼 استخدام و فرصت شغلی", 85

    # خدمات الکترونیکی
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
        "درگاه ملی خدمات",
        "سامانه جامع"
    ]

    if any(normalize(w) in full_text for w in service_words):
        return "💻 خدمات الکترونیکی و دولتی", 80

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
        return "🏢 ثبت شرکت و تعاونی", 75

    # بیمه
    insurance_words = [
        "بیمه سلامت",
        "خدمات بیمه ای",
        "بیمه تامین اجتماعی",
        "نسخه الکترونیک",
        "دفترچه بیمه",
        "پوشش بیمه ای",
        "درمان بیمه شدگان"
    ]

    if any(normalize(w) in full_text for w in insurance_words):
        return "🩺 بیمه و خدمات درمانی", 70

    return None, 0


def is_recent(date_string):
    if not date_string:
        return True

    try:
        date = datetime.fromisoformat(
            date_string.replace("Z", "+00:00")
        )

        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)

        age = datetime.now(timezone.utc) - date

        return timedelta(0) <= age <= timedelta(
            days=MAX_AGE_DAYS
        )

    except Exception:
        return True


def get_feed(url, params=None):
    try:
        response = session.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=25
        )

        response.raise_for_status()

        return feedparser.parse(response.content)

    except requests.exceptions.HTTPError as error:
        print(f"خطای HTTP در منبع: {error}")
        return None

    except Exception as error:
        print(f"خطا در دریافت منبع: {error}")
        return None


def add_item(news, item, source="منبع خبری"):
    title = clean_text(item.get("title", ""))
    summary = clean_text(item.get("summary", ""))
    link = item.get("link", "")

    if not title:
        return

    if not is_recent(item.get("published", "")):
        return

    category, score = classify(title, summary)

    if category is None:
        return

    item_id = hashlib.sha256(
        (link or title).encode("utf-8")
    ).hexdigest()

    if item_id not in news:
        news[item_id] = {
            "title": title,
            "summary": summary,
            "category": category,
            "score": score,
            "source": source
        }


def get_google_news(news):
    checked = 0

    for index, query in enumerate(SEARCHES):
        params = {
            "q": query,
            "hl": "fa",
            "gl": "IR",
            "ceid": "IR:fa"
        }

        feed = get_feed(
            "https://news.google.com/rss/search",
            params=params
        )

        if feed is None:
            print(f"جست‌وجوی شماره {index + 1} ناموفق بود.")
            time.sleep(5)
            continue

        checked += 1

        for item in feed.entries:
            source = "جست‌وجوی خبری"

            if item.get("source"):
                source = clean_text(
                    item.source.get("title", source)
                )

            add_item(
                news,
                item,
                source=source
            )

        # فاصله بین درخواست‌ها
        time.sleep(5)

    return checked


def get_telegram_posts(username):
    url = f"https://t.me/s/{username}"

    try:
        response = session.get(
            url,
            headers=HEADERS,
            timeout=25
        )

        response.raise_for_status()
        page = response.text

        blocks = re.findall(
            r'<div class="tgme_widget_message_wrap.*?</div>\s*</div>',
            page,
            flags=re.DOTALL
        )

        results = []

        for block in blocks:
            post_match = re.search(
                r'data-post="([^"]+)"',
                block
            )

            text_match = re.search(
                r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
                block,
                flags=re.DOTALL
            )

            if not post_match or not text_match:
                continue

            post_text = clean_text(
                text_match.group(1)
            )

            if not post_text:
                continue

            date_match = re.search(
                r'<time[^>]*datetime="([^"]+)"',
                block
            )

            post_date = (
                date_match.group(1)
                if date_match else ""
            )

            results.append({
                "title": post_text[:180],
                "summary": post_text,
                "link": "https://t.me/" + post_match.group(1),
                "published": post_date
            })

        return results

    except Exception as error:
        print(
            f"خطا در دریافت کانال {username}: {error}"
        )
        return []


def get_telegram_news(news):
    checked = 0

    for channel in TELEGRAM_SOURCES:
        posts = get_telegram_posts(
            channel["username"]
        )

        if posts:
            checked += 1

        for post in posts:
            add_item(
                news,
                post,
                source=channel["name"]
            )

        time.sleep(2)

    return checked


def get_news():
    news = {}
    checked = 0

    # خبرگزاری ایرنا
    irna = get_feed("https://www.irna.ir/rss")

    if irna:
        checked += 1

        for item in irna.entries:
            add_item(
                news,
                item,
                source="خبرگزاری ایرنا"
            )

    # گوگل نیوز
    checked += get_google_news(news)

    # کانال‌های عمومی تلگرام
    checked += get_telegram_news(news)

    print(f"تعداد منابع بررسی‌شده: {checked}")
    print(f"تعداد خبرهای مرتبط: {len(news)}")

    return sorted(
        news.items(),
        key=lambda x: x[1]["score"],
        reverse=True
    )


def send_message(message):
    url = (
        f"https://botapi.rubika.ir/v3/"
        f"{TOKEN}/sendMessage"
    )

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
    summary = item["summary"][:400]
    category = item["category"]
    source = item["source"]

    if len(item["summary"]) > 400:
        summary += "..."

    message = (
        "🖤🟨 KT | KAFINET TRAFFIC\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"{category}\n\n"
        f"🔸 {title}\n\n"
    )

    if summary and normalize(summary) != normalize(title):
        message += f"{summary}\n\n"

    message += (
        f"📌 منبع: {source}\n"
        "⚠️ منبع خبر باید پیش از انتشار عمومی بررسی شود.\n\n"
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

        try:
            send_message(make_message(item))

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

        time.sleep(2)

    print(f"تعداد خبرهای ارسال‌شده: {sent}")
    print(
        "تعداد خبرهای تکراری یا قبلاً منتشرشده: "
        f"{skipped}"
    )


if __name__ == "__main__":
    main()

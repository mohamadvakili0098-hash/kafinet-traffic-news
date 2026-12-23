
import os
import requests
import feedparser
import hashlib
import json
from pathlib import Path

TOKEN = os.environ["RUBIKA_TOKEN"]
CHAT_ID = os.environ["RUBIKA_CHAT_ID"]

RSS_FEEDS = [
    "https://www.irna.ir/rss",
]

STATE_FILE = Path("published.json")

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

def main():
    if STATE_FILE.exists():
        published = set(json.loads(STATE_FILE.read_text()))
    else:
        published = set()

    new_ids = []

    for feed_url in RSS_FEEDS:
        feed = feedparser.parse(feed_url)

        for item in feed.entries[:10]:
            title = item.get("title", "").strip()
            link = item.get("link", "").strip()

            if not title or not link:
                continue

            item_id = hashlib.sha256(link.encode()).hexdigest()

            if item_id in published:
                continue

            message = (
                "📰 اخبار کافینت ترافیک\n\n"
                f"🔹 {title}\n\n"
                f"🔗 منبع خبر:\n{link}\n\n"
                "📍 کافینت ترافیک کامیاران"
            )

            send_message(message)
            new_ids.append(item_id)

    published.update(new_ids)
    STATE_FILE.write_text(
        json.dumps(list(published), ensure_ascii=False)
    )

if __name__ == "__main__":
    main()
if __name__ == "__main__":
    url = f"https://botapi.rubika.ir/v3/{TOKEN}/getMe"
    response = requests.post(url, timeout=30)
    print(response.text)

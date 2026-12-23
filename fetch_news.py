import json
from email.utils import parsedate_to_datetime
import re
import html
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
import xml.etree.ElementTree as ET

USER_AGENT = "HodhodNewsBot/1.0 (+https://hossein-shirian.github.io/tehran-birds-atlas/)"

GLOBAL_FEEDS = [
    {
        "source": "All About Birds",
        "url": "https://www.allaboutbirds.org/news/feed/",
    },
    {
        "source": "BirdLife International",
        "url": "https://www.birdlife.org/feed/",
    },
    {
        "source": "Audubon",
        "url": "https://www.audubon.org/rss.xml",
    },
]

TELEGRAM_CHANNELS = [
    {
        "source": "کانال تلگرام آبچلیک",
        "username": "abchelike",
    }
]


def fetch_url(url, timeout=20):
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def strip_html(text):
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_rss_items(xml_text, source_name, limit=6):
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        print(f"[WARN] XML parse error for {source_name}: {e}")
        return items

    # RSS 2.0
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        description = strip_html(item.findtext("description") or "")
        if len(description) > 180:
            description = description[:177].rsplit(" ", 1)[0] + "..."
        if title and link:
            items.append({
                "title": html.unescape(title),
                "link": link,
                "source": source_name,
                "date": pub_date,
                "summary": description,
            })

    # Atom fallback
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall(".//atom:entry", ns)[:limit]:
            title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            link_el = entry.find("atom:link", ns)
            link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
            pub_date = (
                entry.findtext("atom:published", default="", namespaces=ns)
                or entry.findtext("atom:updated", default="", namespaces=ns)
                or ""
            ).strip()
            summary = strip_html(
                entry.findtext("atom:summary", default="", namespaces=ns)
                or entry.findtext("atom:content", default="", namespaces=ns)
                or ""
            )
            if len(summary) > 180:
                summary = summary[:177].rsplit(" ", 1)[0] + "..."
            if title and link:
                items.append({
                    "title": html.unescape(title),
                    "link": link,
                    "source": source_name,
                    "date": pub_date,
                    "summary": summary,
                })

    return items


def parse_telegram_channel(username, source_name, limit=10):
    url = f"https://t.me/s/{username}"
    items = []
    try:
        page = fetch_url(url)
    except (URLError, HTTPError, TimeoutError) as e:
        print(f"[WARN] Telegram fetch error for {username}: {e}")
        return items

    # Split message blocks
    blocks = re.split(r'class="tgme_widget_message_wrap[^"]*"', page)
    for block in blocks[1:]:
        link_match = re.search(
            r'data-post="' + re.escape(username) + r'/(\d+)"', block
        )
        post_id = link_match.group(1) if link_match else ""
        post_link = f"https://t.me/{username}/{post_id}" if post_id else url

        text_match = re.search(
            r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            block,
            re.DOTALL,
        )
        raw_text = text_match.group(1) if text_match else ""
        clean_text = strip_html(raw_text)
        if not clean_text or len(clean_text) < 15:
            continue

        date_match = re.search(r'<time[^>]+datetime="([^"]+)"', block)
        pub_date = date_match.group(1) if date_match else ""

        title = clean_text[:85]
        if len(clean_text) > 85:
            title = title.rsplit(" ", 1)[0] + "..."

        summary = clean_text[:200]
        if len(clean_text) > 200:
            summary = summary.rsplit(" ", 1)[0] + "..."

        items.append({
            "title": title,
            "link": post_link,
            "source": source_name,
            "date": pub_date,
            "summary": summary,
        })

    # Return newest first
    items.reverse()
    return items[:limit]


def translate(items):
    """ترجمهٔ ماشینی فارسی با مدل متن‌باز NLLB (بدون کلید و سرویس بیرونی)."""
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    name = "facebook/nllb-200-distilled-600M"
    tok = AutoTokenizer.from_pretrained(name, src_lang="eng_Latn")
    model = AutoModelForSeq2SeqLM.from_pretrained(name)
    persian = tok.convert_tokens_to_ids("pes_Arab")

    def fa(text):
        # جمله‌به‌جمله، تا مدل چیزی را جا نیندازد
        parts = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
        out = []
        for part in parts:
            enc = tok(part, return_tensors="pt", truncation=True, max_length=400)
            ids = model.generate(**enc, forced_bos_token_id=persian, max_length=500, num_beams=4)
            out.append(tok.batch_decode(ids, skip_special_tokens=True)[0])
        return " ".join(out)

    return [{**i, "title": fa(i["title"]), "summary": fa(i["summary"])} for i in items]


def for_site(items):
    """قالبی که index.html می‌خواند."""
    out = []
    for i in items:
        try:
            date = parsedate_to_datetime(i["date"]).isoformat()
        except (TypeError, ValueError):
            date = i["date"]
        out.append({"title": i["title"], "summary": i["summary"], "date": date,
                    "url": i["link"], "source": i["source"]})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def main():
    global_news = []
    for feed in GLOBAL_FEEDS:
        try:
            print(f"[INFO] Fetching {feed['source']}...")
            xml_text = fetch_url(feed["url"])
            parsed = parse_rss_items(xml_text, feed["source"], limit=5)
            global_news.extend(parsed)
            print(f"[OK] {feed['source']}: {len(parsed)} items")
        except Exception as e:
            print(f"[WARN] Failed {feed['source']}: {e}")

    local_news = []
    for ch in TELEGRAM_CHANNELS:
        print(f"[INFO] Fetching Telegram {ch['username']}...")
        parsed = parse_telegram_channel(ch["username"], ch["source"], limit=10)
        local_news.extend(parsed)
        print(f"[OK] {ch['username']}: {len(parsed)} items")

    # اگر چیزی دریافت نشد، فایل قبلی دست‌نخورده می‌ماند
    if not global_news and not local_news:
        raise SystemExit("No news fetched; keeping the old news.json")

    output = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "global": for_site(translate(global_news)) if global_news else [],
        "recent": for_site(local_news),
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(
        f"[DONE] Saved news.json "
        f"(global={len(global_news)}, recent={len(local_news)})"
    )


if __name__ == "__main__":
    main()

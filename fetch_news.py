import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USER_AGENT = "HodhodNewsBot/2.0 (+https://hossein-shirian.github.io/tehran-birds-atlas/)"
OUTPUT = Path("news.json")
MAX_IRAN_NEWS_AGE_DAYS = 14

# خبرهای بین‌المللی پرندگان
GLOBAL_FEEDS = [
    {"source": "All About Birds", "url": "https://www.allaboutbirds.org/news/feed/"},
    {"source": "BirdLife International", "url": "https://www.birdlife.org/feed/"},
    {"source": "Audubon", "url": "https://www.audubon.org/rss.xml"},
]

# منابع فارسی: فیدهای موضوعی در اولویت‌اند؛ فیدهای عمومی با کلیدواژه پالایش می‌شوند.
IRAN_RSS_FEEDS = [
    {"source": "همشهری آنلاین ـ محیط زیست", "url": "https://www.hamshahrionline.ir/rss/tp/584", "filter": False},
    {"source": "ایسنا", "url": "https://www.isna.ir/rss", "filter": True},
    {"source": "مهر", "url": "https://www.mehrnews.com/rss", "filter": True},
    {"source": "تابناک", "url": "https://www.tabnak.ir/fa/rss/allnews", "filter": True},
    {"source": "عصر ایران", "url": "https://www.asriran.com/fa/rss/allnews", "filter": True},
    {"source": "خبرآنلاین", "url": "https://www.khabaronline.ir/rss", "filter": True},
    {"source": "YJC", "url": "https://www.yjc.ir/fa/rss/allnews", "filter": True},
]

# کانال‌های تلگرامی عمومی/تخصصی مرتبط با محیط زیست و پرندگان ایران
TELEGRAM_CHANNELS = [
    {"source": "کانال تلگرام آبچلیک", "username": "abchelike"},
    {"source": "سازمان حفاظت محیط زیست", "username": "doenews"},
]

# فقط نشانه‌های مستقیمِ مرتبط با پرندگان؛ واژه‌های عمومی مثل «تالاب» و «محیط‌زیست» به‌تنهایی کافی نیستند.
IRAN_BIRD_KEYWORDS = (
    "پرنده", "پرندگان", "پرنده‌نگری", "پرنده نگری", "پرنده‌بان", "پرنده بان",
    "پرنده‌شناسی", "پرنده شناسی", "پرنده‌نگر", "پرنده نگر", "پرنده‌دوست",
    "پرنده دوست", "پرنده‌فروشی", "پرنده فروشی", "پرنده‌فروشان", "پرنده فروشان",
    "پرنده‌مهاجر", "پرنده مهاجر", "پرندگان مهاجر", "پرندگان شکاری",
    "پرندگان آبزی", "پرندگان کنارآبزی", "پرندگان بومی", "پرندگان وحشی",
    "پرندگان ایران", "زیستگاه پرندگان", "حفاظت از پرندگان", "سرشماری پرندگان",
    "تماشای پرندگان", "شکار پرندگان", "قاچاق پرنده", "قاچاق پرندگان",
    "فلامینگو", "درنا", "عقاب", "کرکس", "هما", "لک‌لک", "لک لک",
    "پلیکان", "اردک", "غاز", "کبک", "هوبره", "شاهین", "دال",
    "بلبل", "هدهد", "دارکوب", "چکاوک", "سهره", "قو", "حواصیل",
    "بوتیمار", "مرغابی", "مرغابی", "مرغ ماهی‌خوار", "مرغ ماهی خوار",
    "جغد", "کبوتر", "گنجشک", "پرستو", "سلیم طوقی", "سلیم کوچک", "سلیم بزرگ", "آبچلیک", "صدف‌خوار",
    "صدف خوار", "چنگر", "کشیم", "ماهی‌خورک", "ماهی خورک", "بالابان",
)


# موضوعات گسترده محیط‌زیستی برای کشف خبرهای زمینه‌ای مرتبط با زیستگاه پرندگان
IRAN_ENV_KEYWORDS = (
    "محیط زیست", "محیط‌زیست", "تالاب", "دریاچه", "رودخانه", "آب‌بندان", "آب بندان",
    "خشکسالی", "کم‌آبی", "کم آبی", "حق‌آبه", "حق آبه", "آلودگی آب", "آلودگی هوا",
    "آتش‌سوزی", "آتش سوزی", "تخریب زیستگاه", "زیستگاه", "شکار غیرمجاز", "شکار غیر مجاز",
    "قاچاق حیات وحش", "حیات وحش", "تنوع زیستی", "ریزگرد", "سموم کشاورزی", "نشت نفت",
)

# نشانه‌های پیوند اکولوژیک: برای خبرهایی که عنوانشان مستقیماً نام پرنده ندارد.
BIRD_ECOLOGY_TERMS = (
    "مهاجرت", "زمستان گذرانی", "زمستان‌گذرانی", "زیستگاه آبی", "آبزی", "کنارآبزی",
    "پرندگان مهاجر", "گونه های جانوری", "گونه‌های جانوری", "تنوع زیستی", "حیات وحش",
    "زنجیره غذایی", "تلفات حیات وحش", "شکار غیرمجاز", "شکار غیر مجاز", "قاچاق حیات وحش",
)

SEVERE_TERMS = (
    "تلف شدن", "تلفات", "مرگ", "کشته", "کشتار", "مسمومیت", "شکارچی", "شکار غیرمجاز", "شکار غیر مجاز",
    "قاچاق", "انقراض", "در معرض تهدید", "در معرض انقراض", "تخریب", "خشک شدن", "خشک‌شدن",
    "آتش سوزی", "آتش‌سوزی", "آلودگی شدید", "بحران آب", "نابودی",
)
URGENT_TERMS = ("فوری", "اضطراری", "بحران", "هشدار", "خطر جدی", "در آستانه نابودی")
CONSERVATION_TERMS = ("حفاظت", "نجات", "رهاسازی", "احیا", "سرشماری", "پایش", "منطقه حفاظت شده", "منطقه حفاظت‌شده")

GLOBAL_BIRD_KEYWORDS = (
    "bird", "birds", "birding", "birdwatch", "bird-watching", "avian",
    "ornitholog", "waterfowl", "shorebird", "songbird", "raptor",
    "bird migration", "migratory bird", "eagle", "owl", "falcon", "vulture",
    "flamingo", "crane", "stork", "pelican", "duck", "goose", "tern",
    "heron", "woodpecker", "sparrow", "swallow", "puffin", "albatross",
)


def fetch_url(url, timeout=25):
    req = Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    })
    with urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")

def strip_html(value):
    if not value:
        return ""
    value = html.unescape(str(value))
    value = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<br\s*/?>|</p\s*>|</div\s*>", " ", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()

def child_text(element, names):
    for name in names:
        found = element.find(name)
        if found is not None:
            text = "".join(found.itertext()).strip()
            if text:
                return text
    return ""

def parse_date(value):
    if not value:
        return ""
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return value

def parse_feed(xml_text, source_name, limit=40):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        print(f"[WARN] XML parse error for {source_name}: {exc}")
        return []

    items = []
    # RSS 2.0 / RSS 1.0
    for node in root.findall(".//item")[:limit]:
        title = child_text(node, ["title"])
        link = child_text(node, ["link"])
        date = child_text(node, ["pubDate", "{http://purl.org/dc/elements/1.1/}date"])
        summary = child_text(node, ["description", "{http://purl.org/rss/1.0/modules/content/}encoded"])
        if title and link:
            items.append({
                "title": strip_html(title),
                "summary": strip_html(summary)[:500],
                "date": parse_date(date),
                "url": link.strip(),
                "source": source_name,
            })

    # Atom
    if not items:
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for node in root.findall(".//a:entry", ns)[:limit]:
            title = node.findtext("a:title", default="", namespaces=ns).strip()
            link_node = node.find("a:link[@rel='alternate']", ns)
            if link_node is None:
                link_node = node.find("a:link", ns)
            link = link_node.attrib.get("href", "") if link_node is not None else ""
            date = (
                node.findtext("a:published", default="", namespaces=ns)
                or node.findtext("a:updated", default="", namespaces=ns)
            )
            summary = (
                node.findtext("a:summary", default="", namespaces=ns)
                or node.findtext("a:content", default="", namespaces=ns)
            )
            if title and link:
                items.append({
                    "title": strip_html(title),
                    "summary": strip_html(summary)[:500],
                    "date": parse_date(date),
                    "url": link.strip(),
                    "source": source_name,
                })
    return items

def normalize_farsi(value):
    value = str(value or "").replace("ي", "ی").replace("ك", "ک")
    value = value.replace("‌", " ").replace("ـ", " ")
    return re.sub(r"\s+", " ", value).strip().casefold()


def iran_news_text(item):
    return normalize_farsi(f"{item.get('title', '')} {item.get('summary', '')}")


def has_farsi_keyword(text, keyword):
    """تطبیق واژه/عبارت کامل؛ از تطبیق «سلیم» در «سلیمانی» جلوگیری می‌کند."""
    word = normalize_farsi(keyword)
    if not word:
        return False
    pattern = re.escape(word).replace(r"\ ", r"\s+")
    return re.search(rf"(?<![\w]){pattern}(?![\w])", text) is not None


def is_environment_news(item):
    text = iran_news_text(item)
    return any(has_farsi_keyword(text, word) for word in IRAN_ENV_KEYWORDS)


# عبارت‌هایی که پیوند روشن و مشخص یک خبر زیستگاهی با پرندگان را نشان می‌دهند.
BIRD_HABITAT_LINK_TERMS = (
    "زیستگاه پرندگان", "زیستگاه پرندگان مهاجر", "پرندگان مهاجر", "پرندگان آبزی",
    "پرندگان کنارآبزی", "مهاجرت پرندگان", "زمستان گذرانی پرندگان",
    "زمستان‌گذرانی پرندگان", "محل زادآوری پرندگان", "تلفات پرندگان",
    "مرگ پرندگان", "شکار پرندگان", "حفاظت از پرندگان", "سرشماری پرندگان",
    "جمعیت پرندگان", "پایش پرندگان", "پرندگان تالاب", "پرندگان دریاچه",
)

# آگهی، فایل و محتوای غیرخبری نباید در فهرست خبرها نمایش داده شود.
NON_NEWS_PATTERNS = (
    r"\.pdf\b", r"راهنمای میدانی", r"فهرست ساده", r"چک.?لیست",
    r"تور پرنده.?نگری", r"ثبت.?نام", r"وسایل مورد نیاز", r"ظرفیت محدود",
    r"هزینه شرکت", r"برنامه سفر", r"سفر پرنده.?نگری",
)


def is_news_item(item):
    text = iran_news_text(item)
    return not any(re.search(pattern, text, flags=re.I) for pattern in NON_NEWS_PATTERNS)


def is_recent_iran_item(item, now=None):
    """خبرهای بدون تاریخ یا قدیمی‌تر از ۱۴ روز وارد فهرست جاری نمی‌شوند."""
    raw = str(item.get("date", "")).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = now or datetime.now(timezone.utc)
        age_days = (now - dt.astimezone(timezone.utc)).total_seconds() / 86400
        return -1 <= age_days <= MAX_IRAN_NEWS_AGE_DAYS
    except (TypeError, ValueError, OverflowError):
        return False


# ---- فیلتر سخت‌گیرانه: ترجیح می‌دهیم خبری جا بیفتد تا خبر نامربوط نمایش داده شود ----
# واژه‌هایی که تقریباً همیشه درباره‌ی پرنده‌اند
STRONG_BIRD_TERMS = (
    "پرندگان", "پرنده نگر", "پرنده نگری", "پرنده شناس", "پرنده شناسی", "پرنده مهاجر",
    "فلامینگو", "پلیکان", "حواصیل", "هوبره", "دارکوب", "چکاوک", "سهره", "لک لک",
    "بوتیمار", "آبچلیک", "چنگر", "کشیم", "ماهی خورک", "صدف خوار", "مرغابی",
    "مرغ ماهی خوار", "اردک", "جغد", "گنجشک",
)
# واژه‌های چندمعنا (خودرو، پهپاد، هواپیمایی، نام اشخاص و ...): فقط همراه با زمینه‌ی طبیعت
AMBIGUOUS_BIRD_TERMS = (
    "پرنده", "عقاب", "هما", "درنا", "شاهین", "دال", "قو", "کبک", "غاز", "پرستو",
    "هدهد", "کرکس", "بلبل", "کبوتر", "بالابان", "سلیم طوقی", "سلیم کوچک", "سلیم بزرگ",
)
NATURE_CONTEXT_TERMS = (
    "پرندگان", "پرنده نگر", "پرنده نگری", "حیات وحش", "محیط زیست", "محیط بان", "تالاب",
    "گونه", "زیستگاه", "پناهگاه", "انقراض", "رهاسازی", "آشیانه", "زادآوری", "جوجه آوری",
)
# وجود هر کدام از این‌ها خبر را کاملاً حذف می‌کند
BLOCKED_TERMS = (
    "پهپاد", "ریز پرنده", "ریزپرنده", "موشک", "پدافند", "جنگنده", "بالگرد", "هواپیما",
    "هواپیمایی", "فرودگاه", "ارتش", "سپاه", "نظامی", "رزمایش", "صهیونیست", "صهیونیستی",
    "اسرائیل", "حزب الله", "انصارالله", "ترامپ", "انتخابات", "جاسوس", "جاسوسی",
    "خودرو", "سایپا", "ایران خودرو", "فوتبال", "لیگ", "تیم ملی", "بورس", "دلار", "سکه",
    "سینما", "سریال", "بشقاب پرنده", "پرنده آهنین", "پرندگان آهنین",
)


def find_farsi_terms(text, terms):
    """واژه‌ی کامل، با پسوندهای رایج (درنای، عقاب‌ها، پهپادی)."""
    found = []
    for term in terms:
        word = re.escape(normalize_farsi(term)).replace(r"\ ", r"\s+")
        if re.search(rf"(?<!\w){word}(?:ی|یی|\s+ها|\s+های|\s+هایی)?(?!\w)", text):
            found.append(term)
    return found


def is_relevant_iran_news(item):
    """موضوع پرنده باید در «عنوان» خبر باشد (جز کانال‌های تخصصی)."""
    if is_trusted_bird_post(item):
        return True
    if not is_news_item(item):
        return False
    text = iran_news_text(item)
    if find_farsi_terms(text, BLOCKED_TERMS):
        return False
    title = normalize_farsi(item.get("title", ""))
    if find_farsi_terms(title, STRONG_BIRD_TERMS):
        return True
    for name in find_farsi_terms(title, AMBIGUOUS_BIRD_TERMS):
        if any(c != name for c in find_farsi_terms(text, NATURE_CONTEXT_TERMS)):
            return True
    return False


# کانال‌های تخصصی پرنده: اشاره به پرنده در هر جای متن کافی است
TRUSTED_BIRD_SOURCES = ("کانال تلگرام آبچلیک",)
EXTRA_SPECIES_TERMS = (
    "نوک قیچی", "تلیله", "سنگ چشم", "کاکایی", "باکلان", "سسک", "زنبورخور",
    "سبزقبا", "تیهو", "دراج", "قرقاول", "آنقوت", "خوتکا", "اگرت", "سارگپه", "دلیجه",
)


def is_trusted_bird_post(item):
    if item.get("source") not in TRUSTED_BIRD_SOURCES or not is_news_item(item):
        return False
    terms = STRONG_BIRD_TERMS + AMBIGUOUS_BIRD_TERMS + EXTRA_SPECIES_TERMS
    return bool(find_farsi_terms(iran_news_text(item), terms))


def score_iran_importance(item):
    """امتیاز توضیح‌پذیر اهمیت حفاظتی؛ تاریخ فقط عامل کمکی است، نه معیار اصلی."""
    text = iran_news_text(item)
    score = 0
    reasons = []
    severe_hits = [w for w in SEVERE_TERMS if normalize_farsi(w) in text]
    urgent_hits = [w for w in URGENT_TERMS if normalize_farsi(w) in text]
    conservation_hits = [w for w in CONSERVATION_TERMS if normalize_farsi(w) in text]
    direct_hits = [w for w in IRAN_BIRD_KEYWORDS if has_farsi_keyword(text, w)]
    if severe_hits:
        score += min(5, len(severe_hits) * 2)
        reasons.append("تهدید یا آسیب مستقیم به حیات‌وحش/زیستگاه")
    if urgent_hits:
        score += 2
        reasons.append("فوریت یا هشدار حفاظتی")
    if conservation_hits:
        score += 1
        reasons.append("اقدام یا پایش حفاظتی")
    if direct_hits:
        score += 2
        reasons.append("ارتباط مستقیم با پرندگان")
    if find_farsi_terms(text, ("در معرض انقراض", "هوبره", "بالابان", "عقاب", "قو", "فلامینگو")):
        score += 2
        reasons.append("گونه حساس یا دارای اولویت حفاظتی")
    # تازگی با سقف محدود تا خبر تازه اما کم‌اهمیت بر خبر مهم غلبه نکند.
    try:
        dt = datetime.fromisoformat(str(item.get("date", "")).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_days = max(0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).days)
        if age_days <= 2: score += 2
        elif age_days <= 7: score += 1
    except (TypeError, ValueError):
        pass
    return score, "؛ ".join(dict.fromkeys(reasons)) or "ارتباط موضوعی با پرندگان و محیط‌زیست"


def is_relevant_global_news(item):
    """تطبیق واژه‌ی کامل؛ تا owl داخل knowledge یا tern داخل western پیدا نشود."""
    text = f"{item.get('title', '')} {item.get('summary', '')}".casefold()
    return any(
        re.search(rf"\b{re.escape(w)}{'' if w != 'ornitholog' else r'[a-z]*'}(?:s|es)?\b", text)
        for w in GLOBAL_BIRD_KEYWORDS
    )

def parse_telegram_channel(username, source_name, limit=15):
    url = f"https://t.me/s/{username}"
    try:
        page = fetch_url(url)
    except (URLError, HTTPError, TimeoutError, OSError) as exc:
        print(f"[WARN] Telegram fetch error for {username}: {exc}")
        return []

    results = []
    blocks = re.split(r'class="tgme_widget_message_wrap[^"]*"', page)
    for block in blocks[1:]:
        post_match = re.search(r'data-post="' + re.escape(username) + r'/(\d+)"', block)
        if not post_match:
            continue
        post_id = post_match.group(1)
        text_match = re.search(
            r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            block, re.DOTALL
        )
        message = strip_html(text_match.group(1) if text_match else "")
        if len(message) < 15:
            continue
        date_match = re.search(r'<time[^>]+datetime="([^"]+)"', block)
        date = parse_date(date_match.group(1)) if date_match else ""
        title = message[:110].rsplit(" ", 1)[0]
        summary = message[:420].rsplit(" ", 1)[0]
        results.append({
            "title": title,
            "summary": summary,
            "date": date,
            "url": f"https://t.me/{username}/{post_id}",
            "source": source_name,
        })
    # مرتب‌سازی بر اساس تاریخ؛ اگر تاریخ ناموجود بود ترتیب دریافت حفظ می‌شود.
    results.sort(key=lambda x: x.get("date", ""), reverse=True)
    return results[:limit]

def deduplicate(items):
    seen = set()
    out = []
    for item in items:
        key = item.get("url") or (item.get("title", "").strip().lower(), item.get("source"))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out

def translate_global(items):
    """ترجمه اختیاری؛ در صورت خرابی مدل، متن اصلی حفظ می‌شود."""
    if not items:
        return items
    try:
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        import torch

        model_name = "facebook/nllb-200-distilled-600M"
        tokenizer = AutoTokenizer.from_pretrained(model_name, src_lang="eng_Latn")
        model = AutoModelForSeq2SeqLM.from_pretrained(model_name)
        model.eval()
        fa_id = tokenizer.convert_tokens_to_ids("pes_Arab")

        def translate_text(value):
            if not value:
                return value
            encoded = tokenizer(value[:1200], return_tensors="pt", truncation=True, max_length=400)
            with torch.no_grad():
                generated = model.generate(
                    **encoded, forced_bos_token_id=fa_id,
                    max_length=300, num_beams=3
                )
            return tokenizer.batch_decode(generated, skip_special_tokens=True)[0]

        translated = []
        for item in items:
            copy = dict(item)
            copy["title"] = translate_text(item.get("title", ""))
            copy["summary"] = translate_text(item.get("summary", ""))
            translated.append(copy)
        return translated
    except Exception as exc:
        print(f"[WARN] Translation unavailable; keeping original global headlines: {exc}")
        return items

def main():
    global_news = []
    for feed in GLOBAL_FEEDS:
        try:
            print(f"[INFO] Fetching global: {feed['source']}")
            parsed = parse_feed(fetch_url(feed["url"]), feed["source"], limit=30)
            parsed = [item for item in parsed if is_relevant_global_news(item)]
            global_news.extend(parsed[:5])
            print(f"[OK] {feed['source']}: {len(parsed)} parsed")
        except Exception as exc:
            print(f"[WARN] Failed global feed {feed['source']}: {exc}")

    iran_news = []
    for feed in IRAN_RSS_FEEDS:
        try:
            print(f"[INFO] Fetching Iran RSS: {feed['source']}")
            parsed = parse_feed(fetch_url(feed["url"]), feed["source"], limit=70)
            environment_candidates = [item for item in parsed if is_environment_news(item) or is_relevant_iran_news(item)]
            relevant = [item for item in environment_candidates if is_relevant_iran_news(item)]
            iran_news.extend(relevant[:20])
            print(f"[OK] {feed['source']}: {len(environment_candidates)} environment candidates, {len(relevant)} bird-related")
        except Exception as exc:
            print(f"[WARN] Failed Iran RSS {feed['source']}: {exc}")

    for channel in TELEGRAM_CHANNELS:
        print(f"[INFO] Fetching Telegram: {channel['username']}")
        posts = parse_telegram_channel(channel["username"], channel["source"])
        # همهٔ کانال‌ها با فیلتر مستقیمِ مرتبط با پرندگان پالایش می‌شوند.
        posts = [item for item in posts if is_relevant_iran_news(item)]
        iran_news.extend(posts)
        print(f"[OK] {channel['username']}: {len(posts)} posts")

    global_news = deduplicate(global_news)
    iran_news = deduplicate(iran_news)
    global_news.sort(key=lambda x: x.get("date", ""), reverse=True)
    iran_news.sort(key=lambda x: x.get("date", ""), reverse=True)

    # اگر یک دسته در این نوبت خالی شد، داده موفق قبلی همان دسته را پاک نکن.
    previous = {}
    if OUTPUT.exists():
        try:
            previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
        except Exception:
            previous = {}

    previous_global = previous.get("global", [])
    # فقط خبرهای مرتبط و تازه نگه داشته می‌شوند؛ آرشیو قبلی نباید فهرست جاری را آلوده کند.
    previous_iran = [
        item for item in previous.get("recent", [])
        if is_relevant_iran_news(item) and is_recent_iran_item(item)
    ]
    iran_news = [
        item for item in iran_news
        if is_relevant_iran_news(item) and is_recent_iran_item(item)
    ]
    final_global = translate_global(global_news[:15]) if global_news else previous_global
    final_iran = deduplicate(iran_news + previous_iran)
    for item in final_iran:
        item["importance_score"], item["importance_reason"] = score_iran_importance(item)
    # فهرست عادی همیشه زمانی است؛ خبر منتخب جداگانه بر اساس اهمیت انتخاب می‌شود.
    final_iran.sort(key=lambda x: x.get("date", ""), reverse=True)
    featured_iran = max(
        final_iran,
        key=lambda x: (x.get("importance_score", 0), x.get("date", "")),
        default=None,
    )
    final_iran = final_iran[:50]

    if not final_global and not final_iran:
        raise SystemExit("No news fetched; keeping the existing news.json")

    output = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "global": final_global,
        "recent": final_iran,
        "featuredIran": featured_iran,
        "sources": {
            "global": [x["source"] for x in final_global if x.get("source")],
            "iran": sorted({x["source"] for x in final_iran if x.get("source")}),
        },
    }
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] news.json saved: global={len(final_global)}, iran={len(final_iran)}")

if __name__ == "__main__":
    main()

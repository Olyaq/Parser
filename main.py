import argparse
import datetime as dt
import time
from dataclasses import dataclass, asdict
from typing import List, Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE = "https://lenta.ru"
ARCHIVE_URL = BASE + "/news/{y:04d}/{m:02d}/{d:02d}/"
HEADERS = {"User-Agent": "Mozilla/5.0"}

@dataclass
class NewsItem:
    date: dt.date
    title: str
    url: str
    text: str
# Генератор дат от start до сегодняшнего дня включительно
def iter_days_back(start: dt.date):
    today = dt.date.today()
    cur = start
    while cur <= today:
        yield cur
        cur += dt.timedelta(days=1)

def fetch(url: str) -> Optional[requests.Response]:
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                return r
        except requests.RequestException:
            pass
        time.sleep(1 + attempt)
    return None
#Ссылки на все новости конкретного дня
def parse_day_index(day: dt.date) -> List[str]:
    url = ARCHIVE_URL.format(y=day.year, m=day.month, d=day.day)
    resp = fetch(url)
    if not resp:
        return []
    soup = BeautifulSoup(resp.text, "html.parser")
    links: List[str] = []
    prefix = f"/news/{day.year:04d}/{day.month:02d}/{day.day:02d}/"
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(prefix):
            full = href if href.startswith("http") else BASE + href
            if full not in links:
                links.append(full)
    return links
#Достаёт основной текст статьи
def parse_article_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    candidates = []
    candidates += soup.select('[itemprop="articleBody"]')
    candidates += soup.select(".topic-body__content-text")
    candidates += soup.select(".js-topic__text")
    candidates += soup.select("article .content")
    candidates += soup.select("article")

    paras: List[str] = []
    for block in candidates:
        for p in block.find_all("p"):
            txt = p.get_text(" ", strip=True)
            if txt and len(txt) > 40 and not txt.lower().startswith("подписывайтесь"):
                paras.append(txt)
        if paras:
            break
    return "\n\n".join(paras)
#Скачивает статью и собирает заголовок+текст+дату
def parse_article(url: str, fallback_date: dt.date) -> Optional[NewsItem]:
    resp = fetch(url)
    if not resp:
        return None
    soup = BeautifulSoup(resp.text, "html.parser")
    title_tag = soup.find("h1") or soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else "(без заголовка)"
    text = parse_article_text(resp.text)
    # Дата из URL /news/YYYY/MM/DD/
    try:
        parts = url.strip("/").split("/")
        y, m, d = int(parts[-5]), int(parts[-4]), int(parts[-3])
        art_date = dt.date(y, m, d)
    except Exception:
        art_date = fallback_date
    return NewsItem(date=art_date, title=title, url=url, text=text)

def collect_by_since(since: dt.date) -> List[NewsItem]:
    all_items: List[NewsItem] = []
    for day in iter_days_back(since):
        links = parse_day_index(day)
        for url in links:
            item = parse_article(url, day)
            if item:
                all_items.append(item)
        time.sleep(0.5)
    return all_items

#Собираем limit новостей, начиная с сегодняшнего дня назад по архивам
def collect_by_limit(limit: int) -> List[NewsItem]:
    items: List[NewsItem] = []
    day = dt.date.today()
    while len(items) < limit:
        links = parse_day_index(day)
        for url in links:
            if len(items) >= limit:
                break
            item = parse_article(url, day)
            if item:
                items.append(item)
        day -= dt.timedelta(days=1)
        time.sleep(0.5)
    return items


def to_dataframe(items: List[NewsItem]) -> pd.DataFrame:
    df = pd.DataFrame([asdict(x) for x in items])
    if not df.empty:
        df.sort_values(["date", "title"], inplace=True)
        df.reset_index(drop=True, inplace=True)
    return df


def main():
    parser = argparse.ArgumentParser(
        description="Простой парсер новостей Lenta.ru (BeautifulSoup + requests)"
    )
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--since", type=str, help="Дата в формате YYYY-MM-DD (включительно)")
    g.add_argument("--limit", type=int, help="Сколько новостей собрать (положительное число)")
    parser.add_argument("--csv", type=str, default=None,
                        help="Сохранить результат в CSV по указанному пути")

    args = parser.parse_args()

    if args.since:
        try:
            since_date = dt.datetime.strptime(args.since, "%Y-%m-%d").date()
        except ValueError:
            raise SystemExit("Неверный формат даты. Нужен YYYY-MM-DD, напр. 2025-10-20")
        items = collect_by_since(since_date)
    else:
        if args.limit <= 0:
            raise SystemExit("--limit должно быть > 0")
        items = collect_by_limit(args.limit)

    df = to_dataframe(items)
    print(df.head(10))

    if args.csv:
        df.to_csv(args.csv, index=False)
        print(f"Сохранено в {args.csv}. Всего строк: {len(df)}")
    else:
        print(f"Собрано новостей: {len(df)}")


if __name__ == "__main__":
    main()

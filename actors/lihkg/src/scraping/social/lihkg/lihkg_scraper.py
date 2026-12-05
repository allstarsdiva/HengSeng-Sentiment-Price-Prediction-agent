
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

from src.utils.assets import ASSETS
from src.utils.social_schema import normalize_social_post


BASE_URL = "https://lihkg.com"
CATEGORY_URL = f"{BASE_URL}/category/15"

HONG_KONG_TZ = ZoneInfo("Asia/Hong_Kong")
UTC = timezone.utc

DAYS_BACK = 10
MAX_THREADS = 60

OUTPUT_DIR = Path("data/raw/social")
OUTPUT_FILE = OUTPUT_DIR / "lihkg_posts.json"


def parse_timestamp(timestamp_text):
    if not timestamp_text:
        return None

    try:
        timestamp_hk = datetime.strptime(
            timestamp_text.strip(),
            "%Y年%m月%d日 %H:%M:%S"
        ).replace(tzinfo=HONG_KONG_TZ)

        return timestamp_hk.astimezone(UTC)

    except ValueError:
        return None


def find_matching_assets(post_text):
    matches = []

    normalized_text = post_text.lower()

    for asset in ASSETS["HKEX"]:
        for keyword in asset["keywords"]:
            if keyword.lower() in normalized_text:
                matches.append(asset)
                break

    return matches


def collect_thread_urls(page):
    results_by_keyword = []

    for asset in ASSETS["HKEX"]:
        for keyword in asset["keywords"]:
            search_url = f"{BASE_URL}/search?q={keyword}"
            keyword_urls = []

            try:
                page.goto(
                    search_url,
                    wait_until="domcontentloaded",
                    timeout=60000
                )
                page.wait_for_timeout(2000)

                links = page.locator('a[href*="/thread/"]')

                for i in range(links.count()):
                    href = links.nth(i).get_attribute("href")

                    if not href:
                        continue

                    thread_url = (
                        href if href.startswith("http")
                        else BASE_URL + href
                    )

                    if thread_url not in keyword_urls:
                        keyword_urls.append(thread_url)

            except Exception as error:
                print(f"Search failed for {keyword}: {error}")

            results_by_keyword.append(keyword_urls)

            print(
                f"Keyword: {keyword} | "
                f"Threads: {len(keyword_urls)}"
            )

    thread_urls = []
    seen = set()

    max_results = max(
        (len(results) for results in results_by_keyword),
        default=0
    )

    for index in range(max_results):
        for results in results_by_keyword:
            if index < len(results):
                url = results[index]

                if url not in seen:
                    seen.add(url)
                    thread_urls.append(url)

    print("Unique targeted threads:", len(thread_urls))

    return thread_urls


def extract_thread_posts(page, thread_url, cutoff):
    collected_posts = []

    page.goto(
        thread_url,
        wait_until="domcontentloaded",
        timeout=60000
    )

    page.wait_for_timeout(3000)

    post_containers = page.locator(
        'div[class*="_1Hi94Pa6lplJ436NQaMbEt"]'
    )

    for i in range(post_containers.count()):
        post = post_containers.nth(i)

        try:
            timestamp_element = post.locator("span[title]").first
            if timestamp_element.count() == 0:
                continue
            
            timestamp_text = timestamp_element.get_attribute("title")

            timestamp_utc = parse_timestamp(timestamp_text)

            if timestamp_utc is None:
                continue

            if timestamp_utc < cutoff:
                continue

            content = post.locator(
                'div[data-ast-root="true"]'
            ).first.inner_text(timeout=3000).strip()

            if not content:
                continue

            matching_assets = find_matching_assets(content)

            if not matching_assets:
                continue

            number = post.locator(
                'span[class*="_3SqN3"]'
            ).first.inner_text(timeout=3000).strip()

            author = post.locator(
                'a[href*="/profile/"]'
            ).first.inner_text(timeout=3000).strip()

            labels = post.locator(
                'label[class*="_1yxPOd"]'
            ).all_inner_texts()

            likes = labels[0].strip() if len(labels) > 0 else None
            dislikes = labels[1].strip() if len(labels) > 1 else None

            thread_id_match = re.search(
                r"/thread/(\d+)",
                thread_url
            )

            thread_id = (
                thread_id_match.group(1)
                if thread_id_match else "unknown"
            )

            post_id = f"{thread_id}_{number.replace('#', '')}"

            for asset in matching_assets:
                collected_posts.append(
                    normalize_social_post(
                        ticker=asset["ticker"],
                        asset_name=asset["name"],
                        exchange="HKEX",
                        source="LIHKG",
                        post_id=post_id,
                        author=author,
                        timestamp_utc=timestamp_utc.isoformat(),
                        text=content,
                        likes=likes,
                        dislikes=dislikes,
                        views=None,
                        url=thread_url
                    )
                )

        except Exception as error:
            print(f"Skipping a post in {thread_url}: {error}")
            continue

    return collected_posts


def scrape_lihkg():
    cutoff = datetime.now(UTC) - timedelta(days=DAYS_BACK)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_posts = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            thread_urls = collect_thread_urls(page)

            print("Threads discovered:", len(thread_urls))

            for index, thread_url in enumerate(thread_urls, start=1):
                print(
                    f"Processing thread {index}/{len(thread_urls)}"
                )

                posts = extract_thread_posts(
                    page,
                    thread_url,
                    cutoff
                )

                all_posts.extend(posts)

        finally:
            browser.close()

    unique_posts = {
        (
            post["ticker"],
            post["post_id"]
        ): post
        for post in all_posts
    }

    final_posts = list(unique_posts.values())

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(
            final_posts,
            file,
            ensure_ascii=False,
            indent=4
        )

    print("\nLIHKG collection completed")
    print("Matching posts:", len(final_posts))
    print("Saved to:", OUTPUT_FILE)

    return final_posts


if __name__ == "__main__":
    scrape_lihkg()

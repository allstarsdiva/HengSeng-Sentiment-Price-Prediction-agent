
import asyncio
from datetime import datetime, timedelta, timezone

from apify import Actor
from playwright.sync_api import sync_playwright

from src.scraping.social.lihkg.lihkg_scraper import (
    collect_thread_urls,
    extract_thread_posts
)


def collect_posts(days_back, max_threads):
    cutoff = datetime.now(timezone.utc) - timedelta(
        days=days_back
    )

    all_posts = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            thread_urls = collect_thread_urls(page)
            thread_urls = thread_urls[:max_threads]

            print("Threads discovered:", len(thread_urls))

            for index, thread_url in enumerate(
                thread_urls,
                start=1
            ):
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

    return all_posts


async def main():
    async with Actor:
        actor_input = await Actor.get_input() or {}

        days_back = actor_input.get("daysBack", 10)
        max_threads = actor_input.get("maxThreads", 60)

        print("Starting LIHKG Apify Actor")
        print("Days back:", days_back)
        print("Maximum threads:", max_threads)

        posts = await asyncio.to_thread(
            collect_posts,
            days_back,
            max_threads
        )

        if posts:
            await Actor.push_data(posts)

        print("Collection completed")
        print("Total records:", len(posts))


if __name__ == "__main__":
    asyncio.run(main())

"""Check Apify connectivity and show configured API-key values.

This utility intentionally prints the full EXA_API_KEY at the owner's request.
Do not run it while screen sharing or where terminal output is recorded.
"""

import os

from dotenv import load_dotenv
from apify_client import ApifyClient


def main():
    load_dotenv()
    apify_token = os.getenv("APIFY_API_TOKEN")
    exa_api_key = os.getenv("EXA_API_KEY")

    if not apify_token:
        print("Apify API token: missing (set APIFY_API_TOKEN in .env)")
    else:
        try:
            ApifyClient(apify_token).user("me").get()
            print("Apify connection: successful")
        except Exception as error:
            print("Apify connection: failed")
            print("Error:", error)

    print("EXA_API_KEY:", exa_api_key or "missing (set EXA_API_KEY in .env)")


if __name__ == "__main__":
    main()

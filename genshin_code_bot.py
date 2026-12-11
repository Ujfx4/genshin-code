#!/usr/bin/env python3
"""原神の新しい交換コードをDiscord Webhookに投稿する。外部パッケージ不要。"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

FEED = "https://raw.githubusercontent.com/babalae/genshin-redeem-code/main/codes.json"
WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
STATE = "seen.json"
GIFT = "https://genshin.hoyoverse.com/ja/gift"

# 国際服のコードは英数字8〜20桁。中国服の中国語コードはここで落ちる。
CODE_RE = re.compile(r"[A-Za-z0-9]{8,20}")


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "genshin-code-bot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def post(content):
    payload = json.dumps(
        {"content": content[:1900], "allowed_mentions": {"parse": []}}
    ).encode("utf-8")
    req = urllib.request.Request(
        WEBHOOK,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "genshin-code-bot/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def load_seen():
    try:
        with open(STATE, encoding="utf-8") as f:
            return set(json.load(f))
    except FileNotFoundError:
        return set()


def save_seen(seen):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=0)


def main():
    if not WEBHOOK:
        sys.exit("DISCORD_WEBHOOK_URL is not set")

    seen = load_seen()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    fresh = []
    pending = set()

    for item in get_json(FEED):
        valid = (item.get("valid") or "").strip()
        if valid and valid < today:
            continue  # 期限切れは無視

        for code in item.get("codes", []):
            code = code.strip()
            if not CODE_RE.fullmatch(code):
                continue  # 中国服のコードを除外
            key = code.lower()
            if key in seen or key in pending:
                continue
            pending.add(key)
            fresh.append((code, item.get("title", "")))

    if not fresh:
        print("no new codes")
        return

    lines = ["**新しい原神の交換コード**"]
    for code, title in fresh:
        suffix = f" ({title})" if title else ""
        lines.append(f"`{code}`{suffix}")
    lines.append("")
    lines.append(f"受け取りはこちら: <{GIFT}>")
    post("\n".join(lines))

    for code, _ in fresh:
        seen.add(code.lower())
    save_seen(seen)
    print(f"posted {len(fresh)} codes")


if __name__ == "__main__":
    main()

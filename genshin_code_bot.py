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

# 報酬内容は中国語で来るので、よく出るものだけ日本語に寄せる
CONTENT_JA = {
    "精锻用魔矿": "仕上げ用魔鉱",
    "精锻用良矿": "仕上げ用良鉱",
    "大英雄的经验": "大英雄の経験",
    "冒险家的经验": "冒険家の経験",
    "流浪者的经验": "流浪者の経験",
    "摩拉": "モラ",
    "脆弱树脂": "脆弱樹脂",
    "原粹树脂": "天然樹脂",
    "幸运币": "ラッキーメダル",
}


def content_ja(text):
    """「原石*100 精锻用魔矿*10」→「原石100個、仕上げ用魔鉱10個」"""
    items = []
    for part in text.split():
        m = re.fullmatch(r"(.+?)\*(\d+)", part)
        if m:
            name = CONTENT_JA.get(m.group(1), m.group(1))
            unit = "" if name == "モラ" else "個"
            items.append(f"{name}{m.group(2)}{unit}")
        elif part:
            items.append(CONTENT_JA.get(part, part))
    return "、".join(items)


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

    # 一回だけのテスト投稿（2026-12-16）。seen.jsonに印が残るので繰り返さない。
    if "test-post-20261216" not in seen:
        lines = ["【テスト投稿】既存の交換コードの確認です（下記は期限切れ）"]
        feed = get_json(FEED)
        # 報酬がコードごとに分かれている項目（中国服側）から報酬だけ借りる
        reward_pool = []
        for item in feed:
            codes = item.get("codes", [])
            parts = [p.strip() for p in (item.get("content") or "").split("+")]
            if len(parts) == len(codes) and parts:
                reward_pool = parts
        for item in feed:
            codes = [c.strip() for c in item.get("codes", [])]
            parts = [p.strip() for p in (item.get("content") or "").split("+")]
            if len(parts) == len(codes):
                paired = parts
            elif len(reward_pool) == len(codes):
                paired = reward_pool
            else:
                paired = [""] * len(codes)
            valid = (item.get("valid") or "").strip()
            for code, reward in zip(codes, paired):
                if not CODE_RE.fullmatch(code):
                    continue
                link = f"[{code}]({GIFT}?code={code})"
                ja = content_ja(reward)
                lines.append(f"**{ja}** {link}" if ja else link)
                if valid:
                    y, m, d = valid.split("-")
                    lines.append(f"-# 期限：{int(m)}月{int(d)}日まで")
                else:
                    lines.append("-# 期限：不明")
        post("\n".join(lines))
        seen.add("test-post-20261216")
        save_seen(seen)
        print("test posted")

    fresh = []
    pending = set()

    for item in get_json(FEED):
        valid = (item.get("valid") or "").strip()
        if valid and valid < today:
            continue  # 期限切れは無視

        codes = [c.strip() for c in item.get("codes", [])]
        # 報酬内容は「コード1の分 + コード2の分 + ...」の形で来ることが多い
        parts = [p.strip() for p in (item.get("content") or "").split("+")]
        paired = parts if len(parts) == len(codes) else [""] * len(codes)

        for code, reward in zip(codes, paired):
            if not CODE_RE.fullmatch(code):
                continue  # 中国服のコードを除外
            key = code.lower()
            if key in seen or key in pending:
                continue
            pending.add(key)
            fresh.append((code, content_ja(reward), valid))

    if not fresh:
        print("no new codes")
        return

    lines = ["**新しい原神の交換コード**（タップで入力済みページへ）"]
    for code, reward, valid in fresh:
        link = f"[{code}]({GIFT}?code={code})"
        lines.append(f"**{reward}** {link}" if reward else link)
        if valid:
            y, m, d = valid.split("-")
            lines.append(f"-# 期限：{int(m)}月{int(d)}日まで")
        else:
            lines.append("-# 期限：不明")
    post("\n".join(lines))

    for code, _, _ in fresh:
        seen.add(code.lower())
    save_seen(seen)
    print(f"posted {len(fresh)} codes")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""原神の新しい交換コードをDiscord Webhookに投稿する。外部パッケージ不要。

情報源は3つ。毎回全部確認し、先に載った所から投稿する。投稿済みは
seen.json で管理するので、後から他の情報源に載っても二重投稿しない。
- babalae/genshin-redeem-code の codes.json（予告番組コード中心、中国語）
- 原神Wiki（Fandom）Promotional Code の Active Codes 一覧（英語、幅広い）
- Game8「最新交換コード一覧」（日本語、更新が早い。報酬の個数は載っていない）
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone

FEED = "https://raw.githubusercontent.com/babalae/genshin-redeem-code/main/codes.json"
WIKI = (
    "https://genshin-impact.fandom.com/api.php?action=parse"
    "&page=Promotional_Code&prop=wikitext&format=json"
)
GAME8 = "https://game8.jp/genshin/356868"
SOURCES = {
    "feed": ("コードフィード", "https://github.com/babalae/genshin-redeem-code"),
    "wiki": ("原神Wiki", "https://genshin-impact.fandom.com/wiki/Promotional_Code"),
    "game8": ("Game8", GAME8),
}
WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
# 別サーバー用（任意）。未設定なら投稿先は1つだけ。
WEBHOOK_2 = os.environ.get("DISCORD_WEBHOOK_URL_2", "").strip()
ROLE_ID = "1582673231465283645"
ROLE_ID_2 = "1582905975302660186"  # 別サーバー側のメンション先。空ならメンションなし
STATE = "seen.json"
REMOTE_SEEN = "https://raw.githubusercontent.com/Ujfx4/genshin-code/main/seen.json"
GIFT = "https://genshin.hoyoverse.com/ja/gift"

# 国際服のコードは英数字8〜20桁。中国服の中国語コードはここで落ちる。
CODE_RE = re.compile(r"[A-Za-z0-9]{8,20}")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

# 報酬名を日本語に寄せる（中国語・英語の両方）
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
    "Primogem": "原石",
    "Primogems": "原石",
    "Mora": "モラ",
    "Hero's Wit": "大英雄の経験",
    "Adventurer's Experience": "冒険家の経験",
    "Wanderer's Advice": "流浪者の経験",
    "Mystic Enhancement Ore": "仕上げ用魔鉱",
    "Fine Enhancement Ore": "仕上げ用良鉱",
    "Fragile Resin": "脆弱樹脂",
    "Original Resin": "天然樹脂",
    "Geode of Replication": "Geodes of Replication",
}


def reward_ja(items):
    """[("原石", "100"), ...] → 「原石100個、...」"""
    out = []
    for name, num in items:
        ja = CONTENT_JA.get(name, name)
        unit = "" if ja == "モラ" else "個"
        out.append(f"{ja}{num}{unit}" if num else ja)
    return "、".join(out)


def content_ja(text):
    """フィード形式「原石*100 精锻用魔矿*10」を日本語の報酬表記へ"""
    items = []
    for part in text.split():
        m = re.fullmatch(r"(.+?)\*(\d+)", part)
        if m:
            items.append((m.group(1), m.group(2)))
        elif part:
            items.append((part, ""))
    return reward_ja(items)


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "genshin-code-bot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def feed_candidates():
    """(code, 報酬, 期限YYYY-MM-DD or '', 一緒に既読にするコード群) の一覧"""
    out = []
    for item in get_json(FEED):
        valid = (item.get("valid") or "").strip()
        if not DATE_RE.fullmatch(valid):
            valid = ""
        codes = [c.strip() for c in item.get("codes", [])]
        # 報酬内容は「コード1の分 + コード2の分 + ...」の形で来ることが多い
        parts = [p.strip() for p in (item.get("content") or "").split("+")]
        paired = parts if len(parts) == len(codes) else [""] * len(codes)
        for code, reward in zip(codes, paired):
            if CODE_RE.fullmatch(code):
                out.append((code, content_ja(reward), valid, [code], "feed"))
    return out


def wiki_candidates():
    """原神Wikiの Active Codes 一覧を解析する"""
    text = get_json(WIKI)["parse"]["wikitext"]["*"]
    start = text.find("==Active Codes==")
    if start < 0:
        return []
    end = text.find("\n==", start + 10)
    section = re.sub(r"<!--.*?-->", "", text[start:end], flags=re.S)

    out = []
    for block in section.split("{{Code Row")[1:]:
        parts = [p.strip() for p in block.split("|")]
        if len(parts) < 6:
            continue
        codes = [c.strip() for c in parts[1].split(";") if c.strip()]
        server = parts[2]
        if server not in ("G", "A"):
            continue  # 中国服専用などは除外
        items = []
        for part in parts[3].split(";"):
            m = re.fullmatch(r"(.+?)\*(\d+)", part.strip())
            if m:
                items.append((m.group(1).strip(), m.group(2)))
        m = DATE_RE.search(parts[5])
        valid = m.group(0) if m else ""
        # セミコロン区切りのコード群はどれか1つしか使えないので先頭だけ投稿し、
        # 残りも既読にして後から別々に投稿されないようにする
        codes = [c for c in codes if CODE_RE.fullmatch(c)]
        if codes:
            out.append((codes[0], reward_ja(items), valid, codes, "wiki"))
    return out


def game8_candidates():
    """Game8のコード一覧表を解析する（報酬は品名のみ、期限は不明扱い）"""
    req = urllib.request.Request(
        GAME8, headers={"User-Agent": "Mozilla/5.0 (genshin-code-bot/1.0)"}
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        html = r.read().decode("utf-8", errors="ignore")

    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", html, flags=re.S):
        m = re.search(r'a-clipboard__textInput" value="([^"]+)"', row)
        if not m or "記載日" not in row:
            continue  # 無期限コード表（GENSHINGIFT等）は対象外
        code = m.group(1).strip()
        if not CODE_RE.fullmatch(code):
            continue
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S)
        names = []
        if len(cells) > 1:
            for div in re.findall(r'<div class="align">(.*?)</div>', cells[1], flags=re.S):
                name = re.sub(r"<[^>]+>", "", div).strip()
                if name:
                    names.append(name)
        out.append((code, "、".join(names), "", [code], "game8"))
    return out


def post(webhook, payload_dict):
    payload = json.dumps(payload_dict).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "genshin-code-bot/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def remote_seen():
    """main の最新 seen.json を取る。

    遅れて同時に始まった定期実行が concurrency で直列化されても、
    後続の実行はトリガー時点の古いコミットを checkout するため、
    手元の seen.json だけ見ると先行実行が投稿済みのコードを
    もう一度投稿してしまう。投稿前に必ず最新の投稿済みと合わせる。
    """
    try:
        subprocess.run(
            ["git", "fetch", "--quiet", "origin", "main"],
            check=True, timeout=30, capture_output=True,
        )
        out = subprocess.run(
            ["git", "show", "origin/main:seen.json"],
            check=True, timeout=30, capture_output=True, text=True,
        ).stdout
        return {str(c).lower() for c in json.loads(out)}
    except Exception:
        pass
    try:
        now = int(datetime.now(timezone.utc).timestamp())
        return {str(c).lower() for c in get_json(f"{REMOTE_SEEN}?t={now}")}
    except Exception as e:
        print(f"remote seen check failed: {e}")
        return set()


def load_seen():
    try:
        with open(STATE, encoding="utf-8") as f:
            seen = {str(c).lower() for c in json.load(f)}
    except FileNotFoundError:
        seen = set()
    return seen | remote_seen()


def save_seen(seen):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=0)


def main():
    if not WEBHOOK:
        sys.exit("DISCORD_WEBHOOK_URL is not set")

    seen = load_seen()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # 情報源を統合（同じコードは報酬・期限が分かる方を優先）
    merged = {}
    for source in (feed_candidates, wiki_candidates, game8_candidates):
        try:
            candidates = source()
        except Exception as e:  # 片方が落ちてももう片方で続行
            print(f"{source.__name__} failed: {e}")
            continue
        for code, reward, valid, group, source in candidates:
            key = code.lower()
            if key in merged:
                old = merged[key]
                merged[key] = (old[0], old[1] or reward, old[2] or valid, old[3], old[4])
            else:
                merged[key] = (code, reward, valid, group, source)

    fresh = []
    claimed = set(seen)
    for code, reward, valid, group, source in merged.values():
        if valid and valid < today:
            continue  # 期限切れは無視
        keys = {code.lower()} | {c.lower() for c in group}
        if keys & claimed:
            continue  # 投稿済み、または同じコード群の別名
        fresh.append((code, reward, valid, group, source))
        claimed |= keys

    # 情報源の取得中に別の実行が投稿していた場合に備え、投稿直前にも確認
    seen |= remote_seen()
    fresh = [
        item for item in fresh
        if not ({item[0].lower()} | {c.lower() for c in item[3]}) & seen
    ]

    if not fresh:
        print("no new codes")
        return

    # Embed形式: コードが受け取りリンク、報酬は太文字
    lines = []
    for code, reward, valid, group, source in fresh:
        lines.append(f"[`{code}`](<{GIFT}?code={code}>)")
        if reward:
            lines.append(f"**{reward}**")
        if valid:
            y, m, d = valid.split("-")
            lines.append(f"-# 期限：{int(m)}月{int(d)}日まで")
        else:
            lines.append("-# 期限：不明")
    lines.append("")
    lines.append(f"[受け取りページ](<{GIFT}>)")
    used = []
    for *_, source in fresh:
        if source not in used:
            used.append(source)
    src_text = "、".join(f"[{SOURCES[s][0]}](<{SOURCES[s][1]}>)" for s in used)
    now = int(datetime.now(timezone.utc).timestamp())
    lines.append(f"-# 出典：{src_text} ・ <t:{now}:R>に確認")
    embed = {
        "title": "原神",
        "description": "\n".join(lines)[:4000],
        "color": 0xB29DD8,
    }
    # 投稿先ごとにメンション先が違う。片方が失敗してももう片方は送り、
    # seen は記録する（失敗側への再送で成功側に二重投稿しないため）。
    destinations = [(WEBHOOK, ROLE_ID)]
    if WEBHOOK_2:
        destinations.append((WEBHOOK_2, ROLE_ID_2))
    posted = 0
    for webhook, role_id in destinations:
        payload = {"embeds": [embed], "allowed_mentions": {"roles": []}}
        if role_id:
            payload["content"] = f"<@&{role_id}>"
            payload["allowed_mentions"] = {"roles": [role_id]}
        try:
            post(webhook, payload)
            posted += 1
        except Exception as e:
            print(f"post failed for one destination: {e}")
    if not posted:
        sys.exit("all Discord posts failed")

    for code, reward, valid, group, source in fresh:
        for c in group:
            seen.add(c.lower())
    seen |= remote_seen()
    save_seen(seen)
    print(f"posted {len(fresh)} codes")


if __name__ == "__main__":
    main()

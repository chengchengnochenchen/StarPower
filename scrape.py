#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import csv
import os
import time
import json
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

# 最新的活动页链接
URL = "https://i2.y.qq.com/n3/ocs/template/monthly_star/1Hu2t1/index.html?k=8338bd4d-8114-4248-849e-07ffb3cc6a2b_Yl3yl.Z1twxmk_page&ADTAG=nr_dfb_starpower&searchid=11658094526657496386,&hosteuin=oK6kowEAoK4z7K-5NKvPoeSk7n**"
CSV_FILE = "star_power_top10.csv"
HEADERS = ["时间", "排名", "排名变化", "歌曲", "歌手", "Power指数", "涨幅"]
BEIJING_TZ = timezone(timedelta(hours=8))

def fetch_data_from_api():
    """
    使用 Playwright 拦截真实请求，直接拿到纯净的 JSON 数据。
    """
    max_retries = 3
    for attempt in range(1, max_retries + 1):
        print(f"尝试加载页面 (第 {attempt}/{max_retries} 次)...")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 800}
            )
            # 拦截图片等无用资源
            context.route("**/*", lambda route: route.abort() if route.request.resource_type in ["image", "media", "font"] else route.continue_())

            page = context.new_page()
            try:
                # 核心：监听包含 GetRankList 的响应
                with page.expect_response(lambda response: "GetRankList" in response.url and response.status == 200, timeout=20000) as response_info:
                    page.goto(URL, wait_until="domcontentloaded", timeout=30000)
                
                response = response_info.value
                rank_json = response.json()

                if rank_json.get("code") == 0 and "req_0" in rank_json:
                    rank_list = rank_json["req_0"]["data"]["rankList"][:10] # 只要前10名
                    print("✅ 成功拦截榜单数据 (GetRankList)！")
                    
                    # 提取前10名的 songID
                    song_ids = [item["songID"] for item in rank_list]
                    
                    # 接下来，主动请求一次 GetTrackInfo 获取歌曲名和歌手
                    print("⏳ 正在获取歌曲详情...")
                    track_info_map = get_track_info(page, song_ids)
                    
                    # 把歌曲名和歌手合并到 rank_list 中
                    for item in rank_list:
                        sid = item["songID"]
                        if sid in track_info_map:
                            item["song"] = track_info_map[sid]["song"]
                            item["artist"] = track_info_map[sid]["artist"]
                        else:
                            item["song"] = f"未知歌曲_{sid}"
                            item["artist"] = "未知歌手"

                    browser.close()
                    return rank_list
                else:
                    print("⚠️ 拦截到了榜单接口，但数据结构不符。")

            except Exception as e:
                print(f"❌ 第 {attempt} 次失败: {e}")
            
            browser.close()
            time.sleep(3)
    return []

def get_track_info(page, song_ids):
    """
    利用浏览器环境，主动发起请求获取歌曲详情。
    """
    # 构造请求体，QQ音乐的 GET 接口通常将这些参数放在 url 或者 body 里
    # 这里我们利用浏览器的 fetch 来发起请求，这样会自动带上签名验证。
    # 因为签名逻辑太复杂，直接在页面里用原生的 fetch 是最稳妥的
    js_code = f"""
    async () => {{
        const songIds = {json.dumps(song_ids)};
        const reqData = {{
            "req_0": {{
                "module": "music.trackInfo.UniformRuleCtrl",
                "method": "CgiGetTrackInfo",
                "param": {{
                    "ids": songIds.map(id => parseInt(id) || id), // 部分接口可能要数字ID，部分要字符串
                    "types": [0]
                }}
            }}
        }};
        // 这里我们直接调用页面已有的请求方法去拿数据，或者直接用浏览器的 fetch 带上 cookie 请求。
        // 为保证稳妥，我们直接去页面已加载的数据里找（通常前端会缓存），或者通过页面的 API 模块。
        
        // 但最暴力的方法，是让 Playwright 拦截页面后续发出的请求。由于刚才页面刚加载，可能已经请求过了。
        // 如果没有，我们直接在页面内部用 fetch 重新请求一次：
        const url = "/cgi-bin/musics.fcg?_webcgikey=GetTrackInfo";
        const res = await fetch(url, {{
            method: "POST",
            headers: {{ "Content-Type": "application/x-www-form-urlencoded" }},
            body: "data=" + encodeURIComponent(JSON.stringify(reqData))
        }});
        return await res.json();
    }}
    """
    try:
        # 在页面上下文中执行 JS
        track_json = page.evaluate(js_code)
        
        info_map = {}
        if track_json and track_json.get("req_0", {}).get("code") == 0:
            track_list = track_json["req_0"]["data"]["tracks"]
            for track in track_list:
                mid = str(track.get("mid", ""))
                name = track.get("name", "未知")
                # 歌手可能有多位，拼起来
                singers = [s.get("name", "") for s in track.get("singer", [])]
                artist = "、".join(singers) if singers else "未知"
                info_map[mid] = {"song": name, "artist": artist}
        return info_map
    except Exception as e:
        print(f"⚠️ 获取歌曲详情失败: {e}")
        return {}

def load_last_snapshot():
    if not os.path.exists(CSV_FILE):
        return {}
    rows = []
    try:
        with open(CSV_FILE, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except UnicodeDecodeError:
        with open(CSV_FILE, encoding="gb18030", errors="ignore") as f:
            rows = list(csv.DictReader(f))
    if not rows:
        return {}
    try:
        last_ts = max(r["时间"] for r in rows if r.get("时间"))
    except Exception:
        return {}
    snapshot = {}
    for r in rows:
        if r.get("时间") == last_ts:
            try:
                snapshot[r["歌曲"]] = {"rank": int(r["排名"]), "power": int(r["Power指数"])}
            except:
                pass
    return snapshot

def main():
    print(f"[{datetime.now(BEIJING_TZ):%Y-%m-%d %H:%M:%S}] 开始抓取...")
    current_data = fetch_data_from_api()

    if not current_data:
        print("⚠️ 未解析到任何数据。")
        if not os.path.exists(CSV_FILE):
            with open(CSV_FILE, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(HEADERS)
        return

    last_snapshot = load_last_snapshot()
    enriched = []
    now_str = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M")

    for item in current_data:
        song = item.get("song", "未知")
        rank = item["rank"]
        power = item["power"]
        artist = item.get("artist", "未知")

        if song in last_snapshot:
            prev = last_snapshot[song]
            rank_change = prev["rank"] - rank
            rank_change_str = f"+{rank_change}" if rank_change > 0 else str(rank_change)
            if rank_change == 0: rank_change_str = "0"

            power_gain = power - prev["power"]
            power_gain_str = f"+{power_gain}" if power_gain > 0 else str(power_gain)
            if power_gain == 0: power_gain_str = "0"
        else:
            rank_change_str = "NEW"
            power_gain_str = "—"

        enriched.append({
            "时间": now_str,
            "排名": rank,
            "排名变化": rank_change_str,
            "歌曲": song,
            "歌手": artist,
            "Power指数": power,
            "涨幅": power_gain_str,
        })

    file_exists = os.path.exists(CSV_FILE) and os.path.getsize(CSV_FILE) > 0
    with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(enriched)

    print(f"✅ 成功追加 {len(enriched)} 条数据到 {CSV_FILE}")

if __name__ == "__main__":
    main()

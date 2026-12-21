# -*- coding: utf-8 -*-
"""已下架房源清理測試。

    python tests/test_prune.py

2026-12 備份檔累積到 4983 筆、9.8MB（4498 筆已下架），每次同步都整份 PUT 到 GitHub，
Render 免費方案 5GB 對外流量 12/10 就用完。prune_off_market() 刪掉
「已下架超過 7 天、而且沒評分」的房源，這裡確認刪對、也沒刪錯。
"""
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["GITHUB_REPO"] = ""
os.environ.pop("GITHUB_TOKEN", None)

BOX = os.path.join(tempfile.gettempdir(), "ourhome_prune_test")
shutil.rmtree(BOX, ignore_errors=True)
os.makedirs(BOX)
os.chdir(BOX)

old = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
recent = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")


def house(hid, status, rating, updated, price=20000, addr="中山區測試路{}號"):
    return {"house_id": hid, "title": f"物件 {hid}", "price": f"{price:,}元/月",
            "numeric_price": price, "address": addr.format(hid), "size": "10坪",
            "link": f"https://example.com/{hid}", "status": status,
            "user_rating": rating, "created_at": old, "updated_at": updated,
            "details_text": "管理費 1000 元/月"}


# 用備份檔餵資料：HousingDB() 建構時會還原它，並在啟動時就清理
with open("rentals_backup.json", "w", encoding="utf-8") as f:
    json.dump([
        house("GONE_OLD", "off_market", "none", old),        # 該刪
        house("GONE_OLD_NULL", "off_market", None, old),     # 沒評分的另一種寫法，也該刪
        house("GONE_LIKED", "off_market", "like", old),      # 有評分，留
        house("GONE_RECENT", "off_market", "none", recent),  # 剛下架，還在寬限期，留
        house("ALIVE", "active", "none", old),               # 在架，留
    ], f, ensure_ascii=False)

from db import HousingDB  # noqa: E402

failures = []


def check(label, cond, extra=""):
    print(("[OK]   " if cond else "[FAIL] ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)


db = HousingDB("prune_test.db")
ids = {h["house_id"] for h in db.get_all_houses()}
print("啟動後剩下:", sorted(ids))

check("已下架超過 7 天、沒評分的被刪掉", "GONE_OLD" not in ids)
check("user_rating 是 NULL 的也算沒評分", "GONE_OLD_NULL" not in ids)
check("有評分的已下架房源保留", "GONE_LIKED" in ids)
check("剛下架、還在寬限期內的保留", "GONE_RECENT" in ids)
check("在架房源保留", "ALIVE" in ids)

texts = {h["house_id"]: h.get("details_text") for h in db.get_all_houses()}
check("寬限期過後的已下架房源，內頁文字被清空", texts["GONE_LIKED"] == "", repr(texts["GONE_LIKED"]))
check("寬限期內的不清（誤判下架時還要靠它估費用）", texts["GONE_RECENT"] != "")
check("在架房源的內頁文字不動", texts["ALIVE"] != "")

# 再跑一次不能多刪
check("重複執行不會多刪", db.prune_off_market() == 0)

# 同步出去的備份檔也要變小（這才是省流量的地方）
db.sync_backup_json(force_push=True)
with open("rentals_backup.json", encoding="utf-8") as f:
    backup_ids = {h["house_id"] for h in json.load(f)}
check("同步出去的備份檔不含被刪的房源", backup_ids == ids, str(sorted(backup_ids)))

print("\n" + ("全部通過" if not failures else f"失敗 {len(failures)} 項: {failures}"))
sys.exit(1 if failures else 0)

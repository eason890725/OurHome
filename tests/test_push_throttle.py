# -*- coding: utf-8 -*-
"""巡邏推送 GitHub 每小時最多一次的測試。

    python tests/test_push_throttle.py

每次推送都是整份備份檔，GitHub API 呼叫又算 Render 的對外流量（免費方案每月 5GB）。
巡邏原本每輪都推（十二月一天約 45 次），改成最多每小時一次。
最怕的是「被延後的變更永遠沒推上去」，所以每個情境都模擬巡邏每輪是新的子程序。
"""
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["GITHUB_REPO"] = ""   # 建構時走純本機模式，不去下載真的備份
os.environ.pop("GITHUB_TOKEN", None)

BOX = os.path.join(tempfile.gettempdir(), "ourhome_throttle_test")
shutil.rmtree(BOX, ignore_errors=True)
os.makedirs(BOX)
os.chdir(BOX)

import db as dbmod  # noqa: E402
from db import HousingDB  # noqa: E402

failures = []


def check(label, cond, extra=""):
    print(("[OK]   " if cond else "[FAIL] ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)


pushes = []
HousingDB._push_to_github_api = lambda self, token, data: pushes.append(data) or True

db = HousingDB("throttle.db")
# 建構完再打開推送路徑
dbmod.GITHUB_REPO = "fake/repo"
os.environ["GITHUB_TOKEN"] = "fake"


def new_process():
    """巡邏每輪都是新的子程序：模組變數會歸零，只有檔案留得下來。"""
    dbmod._LAST_PUSHED_HASH = ""
    dbmod._PUSH_PENDING = False


def patrol(hid, price=20000):
    new_process()
    db.process_houses_batch([{
        "house_id": hid, "title": f"物件 {hid}", "price": f"{price:,}元/月",
        "address": f"中山區測試路{hid}號", "size": "10坪", "link": f"https://example.com/{hid}",
    }])


patrol("A")
check("第一次巡邏有新資料：立刻推", len(pushes) == 1, f"推了 {len(pushes)} 次")
check("推送後留下時間標記", os.path.exists(dbmod.LAST_PUSH_MARKER))

disk_before = open("rentals_backup.json", encoding="utf-8").read()
patrol("B")
check("一小時內又有新資料：先不推", len(pushes) == 1, f"推了 {len(pushes)} 次")
check("沒推的時候也不寫本地備份檔（否則之後會被誤判成已推過）",
      open("rentals_backup.json", encoding="utf-8").read() == disk_before)

new_process()
db.update_house_rating("A", "like")
check("使用者評分不受限制：立刻推", len(pushes) == 2, f"推了 {len(pushes)} 次")
check("評分那次推送也帶上了先前被延後的 B", b'"B"' in pushes[-1])

patrol("C")
check("評分剛推完，巡邏又進入一小時冷卻", len(pushes) == 2, f"推了 {len(pushes)} 次")

# 把時間標記往回撥兩小時，模擬一小時後的下一輪巡邏（這輪本身沒有新資料）
old = time.time() - 7200
os.utime(dbmod.LAST_PUSH_MARKER, (old, old))
patrol("A")
check("一小時後：被延後的變更自動補推", len(pushes) == 3, f"推了 {len(pushes)} 次")
check("補推的內容包含 C", b'"C"' in pushes[-1])

os.utime(dbmod.LAST_PUSH_MARKER, (old, old))
patrol("A")
check("內容沒變：就算超過一小時也不推", len(pushes) == 3, f"推了 {len(pushes)} 次")

print("\n" + ("全部通過" if not failures else f"失敗 {len(failures)} 項: {failures}"))
sys.exit(1 if failures else 0)

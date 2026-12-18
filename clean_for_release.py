import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "launcher_data"

FILES_TO_REMOVE = [
    "players.json",
    "modpacks.json",
    "settings.json",
    "launcher.log",
    "elyby_session.json",
    "ms_session.json",
]

DIRS_TO_REMOVE = [
    "cache_icons",
    "versions",
    "libraries",
    "assets",
    "mods",
    "resourcepacks",
    "saves",
    "logs",
    "crash-reports",
    "instances",
]


def main():
    if not DATA_DIR.exists():
        print("launcher_data غير موجود، لا شيء لحذفه.")
        return

    for fn in FILES_TO_REMOVE:
        p = DATA_DIR / fn
        if p.exists():
            p.unlink()
            print(f"حُذف الملف: {p}")

    for dn in DIRS_TO_REMOVE:
        p = DATA_DIR / dn
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
            print(f"حُذف المجلد: {p}")

    # تأكد من بقاء مجلد launcher_data نظيفاً للمستخدم الجديد
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print("تم تنظيف بيانات اللانشر بنجاح.")


if __name__ == "__main__":
    main()

import io
import os
import re
import sys
import uuid
import base64
import ctypes
import shutil
import tempfile
import threading
import webbrowser
import urllib.request
import customtkinter as ctk
from tkinter import messagebox, filedialog

try:
    from PIL import Image
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _BIDI_AVAILABLE = True
except Exception:
    _BIDI_AVAILABLE = False

import minecraft_launcher_lib

from launcher_core import (
    BASE_DIR,
    AUTHLIB_PATH,
    PLAYERS_FILE,
    MODPACKS_FILE,
    SETTINGS_FILE,
    LOG_FILE,
    tr,
    load_json,
    save_json,
    default_settings,
    get_installed_version_ids,
    delete_installed_version,
    prepare_game_version,
    ensure_authlib,
    load_elyby_session,
    clear_elyby_session,
    validate_or_refresh_elyby,
    login_elyby,
    load_ms_session,
    clear_ms_session,
    get_effective_ms_client_id,
    complete_microsoft_login,
    search_modrinth_items,
    download_icon_cached,
    fetch_modrinth_versions,
    install_modrinth_version,
    launch_minecraft_process,
    write_exception_log,
)

ACCOUNTS_FILE = os.path.join(BASE_DIR, "accounts.json")

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG_SIDEBAR = "#121024"
BG_MAIN = "#191533"
BG_CARD = "#231e47"
ACCENT = "#6c5ce7"
ACCENT_HOVER = "#5a4ad1"
PLAY_BTN = "#7c5cff"
PLAY_HOVER = "#6544f5"
DANGER_BTN = "#8f2d47"
DANGER_HOVER = "#6e1f35"

ALL_LOADERS = ["Vanilla", "Forge", "Fabric", "NeoForge"]


def ui_text(text: str, lang: str = "ar") -> str:
    if not text or lang != "ar":
        return text
    if _BIDI_AVAILABLE:
        try:
            reshaped = arabic_reshaper.reshape(text)
            return get_display(reshaped)
        except Exception:
            return text
    return text


def resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


def _register_windows_font(font_path: str) -> bool:
    if os.name != "nt" or not os.path.isfile(font_path):
        return False
    try:
        FR_PRIVATE = 0x10
        added = ctypes.windll.gdi32.AddFontResourceExW(font_path, FR_PRIVATE, 0)
        return bool(added)
    except Exception:
        return False


def resolve_minecraft_font() -> tuple[str, str | None]:
    try:
        from font_data import FONT_NAME, FONT_B64
        out_path = os.path.join(tempfile.gettempdir(), f"{FONT_NAME.replace(' ', '_')}_mc.ttf")
        if not os.path.isfile(out_path) or os.path.getsize(out_path) < 100:
            with open(out_path, "wb") as f:
                f.write(base64.b64decode(FONT_B64))
        _register_windows_font(out_path)
        return FONT_NAME, out_path
    except Exception:
        pass

    fonts_dir = resource_path("fonts")
    candidates = [
        ("Minecraftia", "Minecraftia-Regular.ttf"),
        ("Minecraftia", "Minecraftia.ttf"),
        ("Minecraft", "Minecraft.ttf"),
        ("Minecraft", "Minecraft-Regular.ttf"),
        ("Minecraft Seven", "MinecraftSeven.ttf"),
        ("Minecraft Ten", "MinecraftTen.ttf"),
        ("Silkscreen", "Silkscreen-Regular.ttf"),
        ("Press Start 2P", "PressStart2P-Regular.ttf"),
    ]
    if os.path.isdir(fonts_dir):
        for family, fname in candidates:
            fpath = os.path.join(fonts_dir, fname)
            if os.path.isfile(fpath):
                _register_windows_font(fpath)
                return family, fpath
        for fname in sorted(os.listdir(fonts_dir)):
            if fname.lower().endswith((".ttf", ".otf")):
                fpath = os.path.join(fonts_dir, fname)
                _register_windows_font(fpath)
                stem = os.path.splitext(fname)[0].replace("-", " ").replace("_", " ")
                return stem, fpath
    return "Segoe UI", None


MC_FONT_FAMILY, MC_FONT_PATH = resolve_minecraft_font()


def mc_font(size: int = 13, weight: str = "normal", mono: bool = False) -> ctk.CTkFont:
    family = "Consolas" if mono else MC_FONT_FAMILY
    return ctk.CTkFont(family=family, size=size, weight=weight)


def _parse_mc_version_tuple(version_str: str) -> tuple[int, ...] | None:
    if not version_str:
        return None
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", version_str.strip())
    if not m:
        return None
    major = int(m.group(1))
    minor = int(m.group(2))
    patch = int(m.group(3)) if m.group(3) is not None else 0
    return (major, minor, patch)


def is_loader_compatible_with_version(loader: str, version_str: str) -> bool:
    loader = (loader or "Vanilla").strip()
    if loader == "Vanilla":
        return True
    parsed = _parse_mc_version_tuple(version_str)
    if not parsed:
        vl = (version_str or "").lower()
        if loader == "Fabric":
            return "fabric" in vl
        if loader == "Forge":
            return "forge" in vl and "neoforge" not in vl
        if loader == "NeoForge":
            return "neoforge" in vl
        return False

    if loader == "Forge":
        return parsed >= (1, 5, 2)
    if loader == "Fabric":
        return parsed >= (1, 14, 0)
    if loader == "NeoForge":
        return parsed >= (1, 20, 2)
    return False


def get_compatible_loaders(version_str: str) -> list[str]:
    compat = [ld for ld in ALL_LOADERS if is_loader_compatible_with_version(ld, version_str)]
    return compat or ["Vanilla"]


def filter_versions_for_loader(versions: list[str], loader: str) -> list[str]:
    if not versions:
        return []
    return [v for v in versions if is_loader_compatible_with_version(loader, v)]


def _is_valid_image_file(path: str) -> bool:
    if not PIL_AVAILABLE or not path or not os.path.isfile(path) or os.path.getsize(path) < 32:
        return False
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def make_ctk_image(path: str, size=(42, 42)):
    if not _is_valid_image_file(path):
        return None
    try:
        with Image.open(path) as im:
            img = im.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
        return ctk.CTkImage(light_image=img, dark_image=img, size=size)
    except Exception:
        return None


class ScrollableVersionPicker(ctk.CTkToplevel):
    def __init__(self, parent, versions: list[str], on_pick, loader: str | None = None):
        super().__init__(parent)
        self.title("Select Version" if not loader else f"Select Version ({loader})")
        self.geometry("340x460")
        self.configure(fg_color=BG_MAIN)
        self.grab_set()

        base_list = list(dict.fromkeys(versions or ["1.21.4", "1.20.1", "1.8.9"]))
        if loader:
            filtered = filter_versions_for_loader(base_list, loader)
            self.all_versions = filtered if filtered else base_list
        else:
            self.all_versions = base_list
        self.on_pick = on_pick

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._render_list())

        entry = ctk.CTkEntry(
            self,
            textvariable=self.search_var,
            fg_color=BG_CARD,
            font=mc_font(12),
            placeholder_text="Filter (e.g. 1.20.1, 1.8.9)",
        )
        entry.pack(fill="x", padx=12, pady=(12, 8))
        entry.focus_set()

        self.scroll = ctk.CTkScrollableFrame(self, fg_color=BG_CARD)
        self.scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self._render_list()

    def _render_list(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        q = self.search_var.get().strip().lower()
        filtered = [v for v in self.all_versions if q in v.lower()] if q else self.all_versions
        for v in filtered[:250]:
            ctk.CTkButton(
                self.scroll,
                text=v,
                anchor="w",
                height=34,
                font=mc_font(12),
                fg_color=BG_MAIN,
                hover_color=ACCENT,
                command=lambda ver=v: self._choose(ver),
            ).pack(fill="x", padx=4, pady=2)

    def _choose(self, ver: str):
        self.on_pick(ver)
        self.destroy()


class VersionsDialog(ctk.CTkToplevel):
    def __init__(self, parent, title: str, project_id: str, project_type: str, icon_url: str, on_pick, lang: str):
        super().__init__(parent)
        self.title(f"{ui_text(tr(lang, 'versions'), lang)} - {title}")
        self.geometry("650x440")
        self.configure(fg_color=BG_MAIN)
        self.grab_set()

        self.title_text = title
        self.project_id = project_id
        self.project_type = project_type
        self.icon_url = icon_url
        self.on_pick = on_pick
        self.lang = lang

        ctk.CTkLabel(self, text=title, font=mc_font(16, "bold")).pack(padx=16, pady=(14, 6), anchor="w")

        self.box = ctk.CTkScrollableFrame(self, fg_color=BG_CARD)
        self.box.pack(padx=16, pady=8, fill="both", expand=True)

        self.lbl_loading = ctk.CTkLabel(self.box, text="...", font=mc_font(13))
        self.lbl_loading.pack(pady=24)

        threading.Thread(target=self._fetch, daemon=True).start()

    def _fetch(self):
        try:
            vers = fetch_modrinth_versions(self.project_id)
            self.after(0, lambda v=vers: self._render(v))
        except Exception as e:
            write_exception_log("VersionsDialog._fetch", e)
            self.after(0, lambda msg=str(e): self.lbl_loading.configure(text=msg))

    def _render(self, vers: list[dict]):
        for w in self.box.winfo_children():
            w.destroy()
        if not vers:
            ctk.CTkLabel(self.box, text="No versions", font=mc_font(13)).pack(pady=20)
            return

        for ver in vers:
            row = ctk.CTkFrame(self.box, fg_color=BG_MAIN, corner_radius=8)
            row.pack(fill="x", padx=6, pady=4)

            name = ver.get("name") or ver.get("version_number") or "Version"
            mc_list = ", ".join(ver.get("game_versions", [])[:6])
            loaders = ", ".join(ver.get("loaders", []))

            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            ctk.CTkLabel(left, text=name, font=mc_font(13, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(left, text=f"{mc_list}  •  {loaders}", text_color="#a59fd6", font=mc_font(11), anchor="w").pack(fill="x")

            ctk.CTkButton(
                row,
                text=ui_text(tr(self.lang, "install"), self.lang),
                width=90,
                font=mc_font(12, "bold"),
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                command=lambda v_obj=ver: self._select(v_obj),
            ).pack(side="right", padx=12, pady=10)

    def _select(self, v_obj: dict):
        self.destroy()
        self.on_pick(self.title_text, self.project_id, self.project_type, self.icon_url, v_obj)


class WhiteLauncher(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.geometry("1120x720")
        self.minsize(960, 640)
        self.configure(fg_color=BG_MAIN)

        self._apply_window_icon()

        self.settings = default_settings()
        self.settings.update(load_json(SETTINGS_FILE, default_settings()))
        self.lang = self.settings.get("language", "ar")
        if self.lang not in ("ar", "en", "fr"):
            self.lang = "ar"

        self.title(tr(self.lang, "app_title"))

        self.players = load_json(PLAYERS_FILE, ["Player"])
        if not isinstance(self.players, list) or not self.players:
            self.players = ["Player"]

        self.modpacks = load_json(MODPACKS_FILE, [])
        if not isinstance(self.modpacks, list):
            self.modpacks = []

        self.custom_versions = self.settings.get("custom_versions", [])
        if not isinstance(self.custom_versions, list):
            self.custom_versions = []

        self.instance_meta = self.settings.get("instance_meta", {})
        if not isinstance(self.instance_meta, dict):
            self.instance_meta = {}

        self.available_versions = ["1.21.4", "1.20.1", "1.19.4", "1.18.2", "1.16.5", "1.12.2", "1.8.9"]
        self.elyby_session = load_elyby_session()
        self.ms_session = load_ms_session()
        self.accounts = self._load_accounts()
        self.active_account_id = self.settings.get("active_account_id")
        if not any(a.get("id") == self.active_account_id for a in self.accounts):
            self.active_account_id = self.accounts[0]["id"] if self.accounts else None

        self._img_refs = []
        self._modrinth_loaded_once = False

        self._build_layout()
        self._apply_language()
        self._sync_version_lock()
        self._refresh_all_lists()
        self._render_accounts_list()
        self._switch_page("home")

        if MC_FONT_PATH:
            self._append_console(f"[Font] Loaded {MC_FONT_FAMILY} ({os.path.basename(MC_FONT_PATH)})")
        else:
            self._append_console(f"[Font] Fallback to {MC_FONT_FAMILY}")

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._sync_versions, daemon=True).start()

    def _load_accounts(self) -> list[dict]:
        data = load_json(ACCOUNTS_FILE, [])
        accounts = [a for a in data if isinstance(a, dict) and a.get("id") and a.get("username")] if isinstance(data, list) else []

        for p in self.players:
            p_clean = str(p).strip()
            if p_clean and not any(a.get("type") == "Player" and a.get("username") == p_clean for a in accounts):
                accounts.append({
                    "id": f"player:{p_clean.lower()}",
                    "type": "Player",
                    "username": p_clean,
                    "uuid": str(uuid.uuid3(uuid.NAMESPACE_DNS, p_clean)),
                    "token": "0",
                })

        if self.elyby_session and self.elyby_session.get("username"):
            eu = self.elyby_session["username"]
            eid = f"elyby:{eu.lower()}"
            existing = next((a for a in accounts if a.get("id") == eid), None)
            payload = {
                "id": eid,
                "type": "Ely.by",
                "username": eu,
                "uuid": self.elyby_session.get("uuid", ""),
                "token": self.elyby_session.get("token", ""),
                "email": self.settings.get("elyby_email", ""),
            }
            if existing:
                existing.update(payload)
            else:
                accounts.append(payload)

        if self.ms_session and self.ms_session.get("username"):
            mu = self.ms_session["username"]
            mid = f"ms:{mu.lower()}"
            existing = next((a for a in accounts if a.get("id") == mid), None)
            payload = {
                "id": mid,
                "type": "Microsoft",
                "username": mu,
                "uuid": self.ms_session.get("uuid", ""),
                "token": self.ms_session.get("token", ""),
                "session": self.ms_session,
            }
            if existing:
                existing.update(payload)
            else:
                accounts.append(payload)

        if not accounts:
            accounts = [{
                "id": "player:player",
                "type": "Player",
                "username": "Player",
                "uuid": str(uuid.uuid3(uuid.NAMESPACE_DNS, "Player")),
                "token": "0",
            }]

        save_json(ACCOUNTS_FILE, accounts)
        return accounts

    def _save_accounts(self):
        save_json(ACCOUNTS_FILE, self.accounts)

    def _get_active_account(self) -> dict:
        acc = next((a for a in self.accounts if a.get("id") == self.active_account_id), None)
        if acc:
            return acc
        return self.accounts[0]

    def _upsert_account(self, acc: dict):
        idx = next((i for i, a in enumerate(self.accounts) if a.get("id") == acc.get("id")), None)
        if idx is not None:
            self.accounts[idx].update(acc)
        else:
            self.accounts.append(acc)
        self.active_account_id = acc["id"]
        self.settings["active_account_id"] = self.active_account_id
        self.settings["auth_mode"] = acc["type"]
        if acc["type"] == "Player":
            self.settings["player"] = acc["username"]
            if acc["username"] not in self.players:
                self.players.append(acc["username"])
                save_json(PLAYERS_FILE, self.players)
        self._save_accounts()
        self._save_state()
        self._render_accounts_list()
        self._update_account_badge()

    def _select_account(self, acc_id: str):
        acc = next((a for a in self.accounts if a.get("id") == acc_id), None)
        if not acc:
            return
        self.active_account_id = acc["id"]
        self.settings["active_account_id"] = acc["id"]
        self.settings["auth_mode"] = acc["type"]
        self.auth_seg.set(acc["type"])
        self._toggle_auth(acc["type"])
        if acc["type"] == "Player":
            self.settings["player"] = acc["username"]
            if acc["username"] in self.players:
                self.player_menu.set(acc["username"])
        elif acc["type"] == "Ely.by":
            self.elyby_session = {
                "username": acc["username"],
                "uuid": acc.get("uuid", ""),
                "token": acc.get("token", ""),
            }
            if acc.get("email"):
                self.ely_email.delete(0, "end")
                self.ely_email.insert(0, acc["email"])
        elif acc["type"] == "Microsoft":
            if isinstance(acc.get("session"), dict):
                self.ms_session = acc["session"]
        self._save_accounts()
        self._save_state()
        self._render_accounts_list()
        self._update_account_badge()

    def _delete_account(self, acc_id: str):
        if len(self.accounts) <= 1:
            messagebox.showwarning("Accounts", ui_text("يجب أن يبقى حساب واحد على الأقل.", self.lang))
            return
        acc = next((a for a in self.accounts if a.get("id") == acc_id), None)
        if not acc:
            return
        if not messagebox.askyesno(ui_text("حذف الحساب", self.lang), ui_text(f"هل تريد حذف الحساب {acc['username']} ({acc['type']})؟", self.lang)):
            return
        self.accounts = [a for a in self.accounts if a.get("id") != acc_id]
        if self.active_account_id == acc_id:
            self.active_account_id = self.accounts[0]["id"]
            self._select_account(self.active_account_id)
        else:
            self._save_accounts()
            self._render_accounts_list()

    def _render_accounts_list(self):
        if not hasattr(self, "accounts_box"):
            return
        for w in self.accounts_box.winfo_children():
            w.destroy()

        for acc in self.accounts:
            is_active = acc.get("id") == self.active_account_id
            row = ctk.CTkFrame(
                self.accounts_box,
                fg_color="#2d265c" if is_active else BG_MAIN,
                corner_radius=8,
            )
            row.pack(fill="x", padx=4, pady=3)

            badge = "★ " if is_active else ""
            ctk.CTkLabel(
                row,
                text=f"{badge}{acc['username']}  •  {acc['type']}",
                font=mc_font(12, "bold" if is_active else "normal"),
                anchor="w",
            ).pack(side="left", padx=10, pady=6)

            ctk.CTkButton(
                row,
                text=ui_text("حذف", self.lang),
                width=65,
                height=28,
                font=mc_font(11, "bold"),
                fg_color=DANGER_BTN,
                hover_color=DANGER_HOVER,
                command=lambda aid=acc["id"]: self._delete_account(aid),
            ).pack(side="right", padx=(2, 8), pady=5)

            if not is_active:
                ctk.CTkButton(
                    row,
                    text=ui_text("تفعيل", self.lang),
                    width=72,
                    height=28,
                    font=mc_font(11, "bold"),
                    fg_color=ACCENT,
                    hover_color=ACCENT_HOVER,
                    command=lambda aid=acc["id"]: self._select_account(aid),
                ).pack(side="right", padx=2, pady=5)

    def _apply_window_icon(self):
        icon_ico = resource_path("app_icon.ico")
        if os.path.isfile(icon_ico):
            try:
                self.iconbitmap(icon_ico)
            except Exception:
                pass
            self.after(200, lambda p=icon_ico: self._safe_set_iconbitmap(p))

    def _safe_set_iconbitmap(self, icon_ico: str):
        try:
            if os.path.isfile(icon_ico):
                self.iconbitmap(icon_ico)
        except Exception:
            pass

    def _keep_img(self, img):
        if img:
            self._img_refs.append(img)
        return img

    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=235, fg_color=BG_SIDEBAR, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        self.lbl_brand = ctk.CTkLabel(self.sidebar, text="❖ WhiteLauncher", font=mc_font(17, "bold"), text_color="#dcd6ff")
        self.lbl_brand.pack(padx=14, pady=(16, 8), anchor="w")

        self.btn_new_inst = ctk.CTkButton(
            self.sidebar,
            text="+",
            height=34,
            font=mc_font(12, "bold"),
            fg_color=BG_CARD,
            hover_color=ACCENT_HOVER,
            command=lambda: self._switch_page("modrinth"),
        )
        self.btn_new_inst.pack(fill="x", padx=12, pady=(0, 8))

        self.inst_list_frame = ctk.CTkScrollableFrame(self.sidebar, fg_color="transparent")
        self.inst_list_frame.pack(fill="both", expand=True, padx=6, pady=4)

        self.main_area = ctk.CTkFrame(self, fg_color=BG_MAIN, corner_radius=0)
        self.main_area.grid(row=0, column=1, sticky="nsew")
        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_rowconfigure(1, weight=1)

        self.topbar = ctk.CTkFrame(self.main_area, height=52, fg_color=BG_SIDEBAR, corner_radius=0)
        self.topbar.grid(row=0, column=0, sticky="ew")

        self.nav_buttons = {}
        for key in ("home", "mods", "packs", "rp", "versions", "modrinth", "settings", "console"):
            btn = ctk.CTkButton(
                self.topbar,
                text=key,
                width=92,
                height=34,
                font=mc_font(11, "bold"),
                fg_color="transparent",
                hover_color=BG_CARD,
                command=lambda k=key: self._switch_page(k),
            )
            btn.pack(side="left", padx=3, pady=9)
            self.nav_buttons[key] = btn

        self.pages = {}
        for key in ("home", "mods", "packs", "rp", "versions", "modrinth", "settings", "console"):
            frame = ctk.CTkFrame(self.main_area, fg_color="transparent")
            self.pages[key] = frame

        self._build_home_page(self.pages["home"])
        self._build_file_list_page("mods", self.pages["mods"])
        self._build_packs_page(self.pages["packs"])
        self._build_file_list_page("rp", self.pages["rp"])
        self._build_versions_page(self.pages["versions"])
        self._build_modrinth_page(self.pages["modrinth"])
        self._build_settings_page(self.pages["settings"])
        self._build_console_page(self.pages["console"])

        self.status_bar = ctk.CTkFrame(self.main_area, height=34, fg_color=BG_SIDEBAR, corner_radius=0)
        self.status_bar.grid(row=2, column=0, sticky="ew")
        self.status_lbl = ctk.CTkLabel(self.status_bar, text="Ready", font=mc_font(11), text_color="#b8b2e6", anchor="w")
        self.status_lbl.pack(fill="x", padx=14, pady=6)

    def _build_home_page(self, parent):
        hero = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14)
        hero.pack(fill="x", padx=18, pady=(16, 10))

        hero_top = ctk.CTkFrame(hero, fg_color="transparent")
        hero_top.pack(fill="x", padx=20, pady=(16, 10))

        self.hero_icon_holder = ctk.CTkFrame(hero_top, width=64, height=64, fg_color=BG_MAIN, corner_radius=12)
        self.hero_icon_holder.pack(side="left", padx=(0, 14))
        self.hero_icon_holder.pack_propagate(False)
        self.hero_icon_lbl = ctk.CTkLabel(self.hero_icon_holder, text="❖", font=mc_font(22, "bold"))
        self.hero_icon_lbl.pack(expand=True)

        hero_text = ctk.CTkFrame(hero_top, fg_color="transparent")
        hero_text.pack(side="left", fill="x", expand=True)

        self.hero_title = ctk.CTkLabel(hero_text, text="Default", font=mc_font(24, "bold"), anchor="w")
        self.hero_title.pack(fill="x")

        self.hero_sub = ctk.CTkLabel(hero_text, text="", text_color="#b8b2e6", font=mc_font(11), anchor="w")
        self.hero_sub.pack(fill="x")

        hero_actions = ctk.CTkFrame(hero_top, fg_color="transparent")
        hero_actions.pack(side="right")

        self.btn_rename_inst = ctk.CTkButton(
            hero_actions,
            text="تغيير الاسم",
            width=120,
            height=34,
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=self._rename_active_instance,
        )
        self.btn_rename_inst.pack(side="left", padx=4)

        self.btn_icon_inst = ctk.CTkButton(
            hero_actions,
            text="تخصيص صورة",
            width=125,
            height=34,
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=self._pick_active_instance_icon,
        )
        self.btn_icon_inst.pack(side="left", padx=4)

        controls = ctk.CTkFrame(hero, fg_color="transparent")
        controls.pack(fill="x", padx=20, pady=(0, 16))

        self.play_btn = ctk.CTkButton(
            controls,
            text="▶ Play",
            width=155,
            height=44,
            font=mc_font(14, "bold"),
            fg_color=PLAY_BTN,
            hover_color=PLAY_HOVER,
            command=self._start_play,
        )
        self.play_btn.pack(side="left", padx=(0, 10))

        self.ver_menu = ctk.CTkOptionMenu(
            controls,
            values=self.available_versions,
            width=130,
            font=mc_font(12),
            fg_color=BG_MAIN,
            button_color=ACCENT,
            command=self._on_home_version_changed,
        )
        self.ver_menu.set(self.settings.get("version", "1.8.9"))
        self.ver_menu.pack(side="left", padx=4)

        self.loader_menu = ctk.CTkOptionMenu(
            controls,
            values=get_compatible_loaders(self.ver_menu.get()),
            width=120,
            font=mc_font(12),
            fg_color=BG_MAIN,
            button_color=ACCENT,
            command=self._on_home_loader_changed,
        )
        saved_loader = self.settings.get("loader", "Forge")
        compat_loaders = get_compatible_loaders(self.ver_menu.get())
        self.loader_menu.configure(values=compat_loaders)
        self.loader_menu.set(saved_loader if saved_loader in compat_loaders else compat_loaders[0])
        self.loader_menu.pack(side="left", padx=4)

        self.btn_home_add_ver = ctk.CTkButton(
            controls,
            text="+ Version",
            width=105,
            height=36,
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=lambda: self._switch_page("versions"),
        )
        self.btn_home_add_ver.pack(side="left", padx=6)

        self.btn_folder = ctk.CTkButton(
            controls,
            text="Folder",
            width=120,
            height=36,
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=self._open_active_folder,
        )
        self.btn_folder.pack(side="right")

        sub_card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14)
        sub_card.pack(fill="both", expand=True, padx=18, pady=(0, 14))

        self.lbl_acc_title = ctk.CTkLabel(sub_card, text="Account", font=mc_font(14, "bold"))
        self.lbl_acc_title.pack(padx=18, pady=(12, 6), anchor="w")

        mode_row = ctk.CTkFrame(sub_card, fg_color="transparent")
        mode_row.pack(fill="x", padx=18, pady=4)

        active_acc = self._get_active_account()
        self.auth_seg = ctk.CTkSegmentedButton(
            mode_row,
            values=["Player", "Ely.by", "Microsoft"],
            font=mc_font(11, "bold"),
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            command=lambda m: (self._toggle_auth(m), self._save_state()),
        )
        mode = active_acc.get("type") or self.settings.get("auth_mode", "Player")
        self.auth_seg.set(mode if mode in ("Player", "Ely.by", "Microsoft") else "Player")
        self.auth_seg.pack(side="left")

        self.acc_badge_lbl = ctk.CTkLabel(mode_row, text="", font=mc_font(11), text_color="#8ef0b8")
        self.acc_badge_lbl.pack(side="left", padx=14)

        self.auth_box = ctk.CTkFrame(sub_card, fg_color="transparent")
        self.auth_box.pack(fill="x", padx=18, pady=8)

        self.player_menu = ctk.CTkOptionMenu(
            self.auth_box,
            values=self.players,
            width=200,
            font=mc_font(12),
            command=lambda _: self._save_state(),
        )
        p_init = active_acc["username"] if active_acc.get("type") == "Player" else self.players[0]
        self.player_menu.set(p_init if p_init in self.players else self.players[0])
        self.new_player_entry = ctk.CTkEntry(self.auth_box, width=180, font=mc_font(12), fg_color=BG_MAIN)
        self.add_player_btn = ctk.CTkButton(self.auth_box, text="Add", width=90, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._add_player)

        self.ely_email = ctk.CTkEntry(self.auth_box, width=240, font=mc_font(12), fg_color=BG_MAIN)
        if self.settings.get("elyby_email"):
            self.ely_email.insert(0, self.settings["elyby_email"])
        self.ely_pass = ctk.CTkEntry(self.auth_box, width=200, show="*", font=mc_font(12), fg_color=BG_MAIN)
        self.ely_save_btn = ctk.CTkButton(self.auth_box, text="Save", width=130, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._save_elyby_now)
        self.ely_logout_btn = ctk.CTkButton(self.auth_box, text="Sign Out", width=110, font=mc_font(11, "bold"), fg_color=DANGER_BTN, command=self._logout_elyby)

        self.ms_client_entry = ctk.CTkEntry(self.auth_box, width=240, font=mc_font(12), fg_color=BG_MAIN, placeholder_text="Client ID")
        if self.settings.get("ms_client_id"):
            self.ms_client_entry.insert(0, self.settings["ms_client_id"])
        self.ms_login_btn = ctk.CTkButton(self.auth_box, text="MS Login", width=165, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._start_ms_login)
        self.ms_logout_btn = ctk.CTkButton(self.auth_box, text="Sign Out MS", width=120, font=mc_font(11, "bold"), fg_color=DANGER_BTN, command=self._logout_ms)

        self.accounts_box = ctk.CTkScrollableFrame(sub_card, height=130, fg_color=BG_MAIN, corner_radius=10)
        self.accounts_box.pack(fill="both", expand=True, padx=18, pady=(4, 14))

        self._toggle_auth(self.auth_seg.get())
        self._update_account_badge()

    def _on_home_version_changed(self, ver: str):
        compat_loaders = get_compatible_loaders(ver)
        current_loader = self.loader_menu.get()
        self.loader_menu.configure(values=compat_loaders)
        if current_loader not in compat_loaders:
            self.loader_menu.set(compat_loaders[0])
        self._save_state()

    def _on_home_loader_changed(self, loader: str):
        current_ver = self.ver_menu.get()
        if not is_loader_compatible_with_version(loader, current_ver):
            compat_vers = filter_versions_for_loader(list(self.ver_menu.cget("values")), loader)
            if compat_vers:
                self.ver_menu.set(compat_vers[0])
        self._save_state()

    def _get_instance_key(self) -> str:
        pack = self._get_selected_pack()
        if pack and pack.get("id"):
            return f"pack:{pack['id']}"
        inst = self.settings.get("instance", "Default")
        return f"inst:{inst}"

    def _get_instance_display_name(self) -> str:
        pack = self._get_selected_pack()
        if pack:
            return pack.get("title", "Pack")
        inst = self.settings.get("instance", "Default")
        meta = self.instance_meta.get(f"inst:{inst}", {})
        return meta.get("title") or inst

    def _get_instance_icon_path(self) -> str:
        pack = self._get_selected_pack()
        if pack:
            return pack.get("icon_path", "")
        inst = self.settings.get("instance", "Default")
        meta = self.instance_meta.get(f"inst:{inst}", {})
        return meta.get("icon_path", "")

    def _rename_active_instance(self):
        current_name = self._get_instance_display_name()
        new_name = ctk.CTkInputDialog(
            text=ui_text("اكتب الاسم الجديد للإصدار:", self.lang),
            title=ui_text("تغيير اسم الإصدار", self.lang),
        ).get_input()
        if not new_name or not new_name.strip():
            return
        new_name = new_name.strip()

        pack = self._get_selected_pack()
        if pack:
            pack["title"] = new_name
            self.settings["instance"] = f"[Pack] {new_name}"
            save_json(MODPACKS_FILE, self.modpacks)
        else:
            inst = self.settings.get("instance", "Default")
            key = f"inst:{inst}"
            meta = self.instance_meta.get(key, {})
            meta["title"] = new_name
            self.instance_meta[key] = meta
            self.settings["instance_meta"] = self.instance_meta

        self._save_state()
        self._refresh_all_lists()
        self.set_status(f"Renamed version: {current_name} -> {new_name}")

    def _pick_active_instance_icon(self):
        path = filedialog.askopenfilename(
            title=ui_text("اختر صورة للإصدار", self.lang),
            filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.webp;*.ico"), ("All files", "*.*")],
        )
        if not path:
            return
        if not _is_valid_image_file(path):
            messagebox.showerror("Icon", ui_text("الصورة غير صالحة أو تالفة.", self.lang))
            return

        icons_dir = os.path.join(BASE_DIR, "custom_icons")
        os.makedirs(icons_dir, exist_ok=True)
        key = self._get_instance_key()
        safe_key = "".join(c if c.isalnum() else "_" for c in key)
        dst_path = os.path.join(icons_dir, f"{safe_key}.png")

        try:
            with Image.open(path) as im:
                im.convert("RGBA").save(dst_path, format="PNG")
        except Exception as e:
            messagebox.showerror("Icon", str(e))
            return

        pack = self._get_selected_pack()
        if pack:
            pack["icon_path"] = dst_path
            save_json(MODPACKS_FILE, self.modpacks)
        else:
            meta = self.instance_meta.get(key, {})
            meta["icon_path"] = dst_path
            self.instance_meta[key] = meta
            self.settings["instance_meta"] = self.instance_meta

        self._save_state()
        self._refresh_all_lists()
        self.set_status("Updated version icon.")

    def _build_file_list_page(self, kind: str, parent):
        top = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12)
        top.pack(fill="x", padx=18, pady=(16, 10))
        lbl = ctk.CTkLabel(top, text=kind.upper(), font=mc_font(15, "bold"))
        lbl.pack(side="left", padx=14, pady=12)
        btn = ctk.CTkButton(top, text="Refresh", width=100, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._render_file_lists)
        btn.pack(side="right", padx=14, pady=12)

        box = ctk.CTkScrollableFrame(parent, fg_color=BG_CARD, corner_radius=12)
        box.pack(fill="both", expand=True, padx=18, pady=(0, 16))

        if kind == "mods":
            self.lbl_mods_hdr = lbl
            self.btn_mods_refresh = btn
            self.mods_box = box
        else:
            self.lbl_rp_hdr = lbl
            self.btn_rp_refresh = btn
            self.rp_box = box

    def _render_file_lists(self):
        pack = self._get_selected_pack()
        root = pack["game_dir"] if pack else BASE_DIR

        for w in self.mods_box.winfo_children():
            w.destroy()
        mods_dir = os.path.join(root, "mods")
        mod_files = sorted([f for f in os.listdir(mods_dir) if f.endswith((".jar", ".disabled"))]) if os.path.isdir(mods_dir) else []
        if not mod_files:
            ctk.CTkLabel(self.mods_box, text=ui_text(tr(self.lang, "no_mods"), self.lang), font=mc_font(12)).pack(pady=24)
        else:
            for fn in mod_files:
                row = ctk.CTkFrame(self.mods_box, fg_color=BG_MAIN, corner_radius=8)
                row.pack(fill="x", padx=8, pady=4)
                ctk.CTkLabel(row, text=fn, font=mc_font(12), anchor="w").pack(side="left", padx=12, pady=8)
                ctk.CTkButton(
                    row,
                    text=ui_text(tr(self.lang, "delete"), self.lang),
                    width=85,
                    font=mc_font(11, "bold"),
                    fg_color=DANGER_BTN,
                    hover_color=DANGER_HOVER,
                    command=lambda p=os.path.join(mods_dir, fn): self._delete_file_item(p),
                ).pack(side="right", padx=10, pady=6)

        for w in self.rp_box.winfo_children():
            w.destroy()
        rp_dir = os.path.join(root, "resourcepacks")
        rp_files = sorted([f for f in os.listdir(rp_dir) if os.path.isdir(os.path.join(rp_dir, f)) or f.endswith(".zip")]) if os.path.isdir(rp_dir) else []
        if not rp_files:
            ctk.CTkLabel(self.rp_box, text=ui_text(tr(self.lang, "no_rp"), self.lang), font=mc_font(12)).pack(pady=24)
        else:
            for fn in rp_files:
                row = ctk.CTkFrame(self.rp_box, fg_color=BG_MAIN, corner_radius=8)
                row.pack(fill="x", padx=8, pady=4)
                ctk.CTkLabel(row, text=fn, font=mc_font(12), anchor="w").pack(side="left", padx=12, pady=8)
                ctk.CTkButton(
                    row,
                    text=ui_text(tr(self.lang, "delete"), self.lang),
                    width=85,
                    font=mc_font(11, "bold"),
                    fg_color=DANGER_BTN,
                    hover_color=DANGER_HOVER,
                    command=lambda p=os.path.join(rp_dir, fn): self._delete_file_item(p),
                ).pack(side="right", padx=10, pady=6)

    def _delete_file_item(self, path: str):
        if not messagebox.askyesno(ui_text(tr(self.lang, "delete"), self.lang), os.path.basename(path)):
            return
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            elif os.path.isfile(path):
                os.remove(path)
            self._render_file_lists()
        except Exception as e:
            messagebox.showerror("Delete", str(e))

    def _build_packs_page(self, parent):
        top = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12)
        top.pack(fill="x", padx=18, pady=(16, 10))
        self.lbl_packs_hdr = ctk.CTkLabel(top, text="Modpacks", font=mc_font(15, "bold"))
        self.lbl_packs_hdr.pack(side="left", padx=14, pady=12)

        self.packs_box = ctk.CTkScrollableFrame(parent, fg_color=BG_CARD, corner_radius=12)
        self.packs_box.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _render_packs(self):
        for w in self.packs_box.winfo_children():
            w.destroy()
        if not self.modpacks:
            ctk.CTkLabel(self.packs_box, text=ui_text(tr(self.lang, "no_packs"), self.lang), font=mc_font(12)).pack(pady=24)
            return
        for mp in self.modpacks:
            row = ctk.CTkFrame(self.packs_box, fg_color=BG_MAIN, corner_radius=8)
            row.pack(fill="x", padx=8, pady=5)

            img = self._keep_img(make_ctk_image(mp.get("icon_path", ""), (44, 44)))
            if img:
                ctk.CTkLabel(row, image=img, text="").pack(side="left", padx=(10, 4), pady=8)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=10, pady=8)
            ctk.CTkLabel(info, text=mp["title"], font=mc_font(13, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(info, text=f"{mp['mc_version']} • {mp['loader']}", font=mc_font(11), text_color="#a59fd6", anchor="w").pack(fill="x")

            ctk.CTkButton(
                row,
                text=ui_text(tr(self.lang, "delete"), self.lang),
                width=85,
                font=mc_font(11, "bold"),
                fg_color=DANGER_BTN,
                hover_color=DANGER_HOVER,
                command=lambda item=mp: self._delete_modpack(item),
            ).pack(side="right", padx=(4, 12), pady=8)

            ctk.CTkButton(
                row,
                text=ui_text(tr(self.lang, "select"), self.lang),
                width=95,
                font=mc_font(11, "bold"),
                fg_color=ACCENT,
                command=lambda item=mp: self._select_pack(item),
            ).pack(side="right", padx=4, pady=8)

    def _delete_modpack(self, mp: dict):
        if not messagebox.askyesno(ui_text(tr(self.lang, "delete"), self.lang), mp["title"]):
            return
        gdir = mp.get("game_dir", "")
        if gdir and os.path.isdir(gdir):
            shutil.rmtree(gdir, ignore_errors=True)
        self.modpacks = [x for x in self.modpacks if x.get("id") != mp.get("id")]
        save_json(MODPACKS_FILE, self.modpacks)
        if self.settings.get("instance") == f"[Pack] {mp['title']}":
            self.settings["instance"] = "Default"
            self._sync_version_lock()
            self._save_state()
        self._refresh_all_lists()

    def _build_versions_page(self, parent):
        top = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12)
        top.pack(fill="x", padx=18, pady=(16, 10))
        self.lbl_vers_hdr = ctk.CTkLabel(top, text="Versions", font=mc_font(15, "bold"))
        self.lbl_vers_hdr.pack(side="left", padx=14, pady=12)
        self.btn_vers_refresh = ctk.CTkButton(top, text="Refresh", width=100, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._render_versions_list)
        self.btn_vers_refresh.pack(side="right", padx=14, pady=12)

        add_bar = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12)
        add_bar.pack(fill="x", padx=18, pady=(0, 10))

        self.custom_ver_entry = ctk.CTkEntry(add_bar, width=165, font=mc_font(12), fg_color=BG_MAIN, placeholder_text="Version (e.g. 1.20.1)")
        self.custom_ver_entry.pack(side="left", padx=(12, 4), pady=10)
        self.custom_ver_entry.bind("<KeyRelease>", lambda _e: self._sync_add_loader_options())

        self.btn_pick_ver = ctk.CTkButton(
            add_bar,
            text="▾",
            width=38,
            font=mc_font(12, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=self._open_version_picker,
        )
        self.btn_pick_ver.pack(side="left", padx=(0, 8), pady=10)

        self.add_loader_menu = ctk.CTkOptionMenu(
            add_bar,
            values=ALL_LOADERS,
            width=125,
            font=mc_font(12),
            fg_color=BG_MAIN,
            button_color=ACCENT,
            command=self._on_add_loader_changed,
        )
        self.add_loader_menu.set("Fabric")
        self.add_loader_menu.pack(side="left", padx=4, pady=10)

        self.btn_install_custom = ctk.CTkButton(
            add_bar,
            text="+ Install",
            width=125,
            font=mc_font(11, "bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=self._install_custom_version_thread,
        )
        self.btn_install_custom.pack(side="left", padx=6, pady=10)

        self.btn_import_version = ctk.CTkButton(
            add_bar,
            text="Import Folder",
            width=130,
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=self._import_local_version_folder,
        )
        self.btn_import_version.pack(side="right", padx=12, pady=10)

        self.vers_box = ctk.CTkScrollableFrame(parent, fg_color=BG_CARD, corner_radius=12)
        self.vers_box.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _sync_add_loader_options(self):
        vid = self.custom_ver_entry.get().strip()
        if not vid:
            self.add_loader_menu.configure(values=ALL_LOADERS)
            return
        compat = get_compatible_loaders(vid)
        self.add_loader_menu.configure(values=compat)
        if self.add_loader_menu.get() not in compat:
            self.add_loader_menu.set(compat[0])

    def _on_add_loader_changed(self, loader: str):
        vid = self.custom_ver_entry.get().strip()
        if vid and not is_loader_compatible_with_version(loader, vid):
            compat_vers = filter_versions_for_loader(self.available_versions, loader)
            if compat_vers:
                self.custom_ver_entry.delete(0, "end")
                self.custom_ver_entry.insert(0, compat_vers[0])

    def _open_version_picker(self):
        loader = self.add_loader_menu.get()
        ScrollableVersionPicker(
            self,
            versions=self.available_versions,
            loader=loader,
            on_pick=lambda ver: (
                self.custom_ver_entry.delete(0, "end"),
                self.custom_ver_entry.insert(0, ver),
                self._sync_add_loader_options(),
            ),
        )

    def _install_custom_version_thread(self):
        vid = self.custom_ver_entry.get().strip() or self.ver_menu.get().strip()
        loader = self.add_loader_menu.get()
        if not vid:
            return
        if not is_loader_compatible_with_version(loader, vid):
            messagebox.showwarning("Unsupported", ui_text(f"{loader} غير مدعوم مع الإصدار {vid}.", self.lang))
            self._sync_add_loader_options()
            return
        self.btn_install_custom.configure(state="disabled")

        def _worker():
            try:
                installed_id = prepare_game_version(loader, vid, self.set_status, skip_if_installed=False)
                entry = f"{loader}:{installed_id}"
                if entry not in self.custom_versions:
                    self.custom_versions.append(entry)
                self.settings["custom_versions"] = self.custom_versions
                self.after(0, lambda: (self._save_state(), self._sync_versions(), self._render_versions_list()))
                self.set_status(f"Installed {loader}: {installed_id}")
            except Exception as e:
                write_exception_log("_install_custom_version_thread", e)
                self.after(0, lambda msg=str(e): messagebox.showerror(loader, msg))
            finally:
                self.after(0, lambda: self.btn_install_custom.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def _import_local_version_folder(self):
        src_dir = filedialog.askdirectory(title="Select version folder (containing <id>.json)")
        if not src_dir:
            return
        vid = os.path.basename(os.path.normpath(src_dir))
        json_path = os.path.join(src_dir, f"{vid}.json")
        if not os.path.isfile(json_path):
            messagebox.showerror("Import", f"Missing {vid}.json in selected folder.")
            return
        dst_dir = os.path.join(BASE_DIR, "versions", vid)
        try:
            if os.path.exists(dst_dir):
                shutil.rmtree(dst_dir)
            shutil.copytree(src_dir, dst_dir)
            entry = f"Custom:{vid}"
            if entry not in self.custom_versions:
                self.custom_versions.append(entry)
            self.settings["custom_versions"] = self.custom_versions
            self._save_state()
            self._sync_versions()
            self._render_versions_list()
            self.set_status(f"Imported version: {vid}")
        except Exception as e:
            messagebox.showerror("Import", str(e))

    def _detect_version_loader(self, vid: str) -> str:
        vl = vid.lower()
        if "neoforge" in vl:
            return "NeoForge"
        if "forge" in vl:
            return "Forge"
        if "fabric" in vl:
            return "Fabric"
        return "Vanilla"

    def _render_versions_list(self):
        for w in self.vers_box.winfo_children():
            w.destroy()
        ids = get_installed_version_ids()
        if not ids:
            ctk.CTkLabel(self.vers_box, text=ui_text(tr(self.lang, "no_versions"), self.lang), font=mc_font(12)).pack(pady=24)
            return
        custom_ids = {x.split(":", 1)[-1] for x in self.custom_versions}
        for vid in ids:
            row = ctk.CTkFrame(self.vers_box, fg_color=BG_MAIN, corner_radius=8)
            row.pack(fill="x", padx=8, pady=4)
            loader = self._detect_version_loader(vid)
            tag = "  [Custom]" if vid in custom_ids else ""
            ctk.CTkLabel(row, text=f"{vid}  •  {loader}{tag}", font=mc_font(12), anchor="w").pack(side="left", padx=12, pady=8)
            ctk.CTkButton(
                row,
                text=ui_text(tr(self.lang, "delete"), self.lang),
                width=85,
                font=mc_font(11, "bold"),
                fg_color=DANGER_BTN,
                hover_color=DANGER_HOVER,
                command=lambda v=vid: self._delete_version(v),
            ).pack(side="right", padx=10, pady=6)

            ctk.CTkButton(
                row,
                text=ui_text(tr(self.lang, "select"), self.lang),
                width=85,
                font=mc_font(11, "bold"),
                fg_color=ACCENT,
                command=lambda v=vid, ld=loader: self._use_installed_version(v, ld),
            ).pack(side="right", padx=4, pady=6)

    def _use_installed_version(self, vid: str, loader: str):
        self.settings["instance"] = "Default"
        self._sync_version_lock()
        compat_loaders = get_compatible_loaders(vid)
        self.loader_menu.configure(values=compat_loaders)
        self.loader_menu.set(loader if loader in compat_loaders else compat_loaders[0])
        vals = list(self.ver_menu.cget("values"))
        if vid not in vals:
            vals.insert(0, vid)
            self.ver_menu.configure(values=vals)
        self.ver_menu.set(vid)
        self._save_state()
        self._refresh_all_lists()
        self._switch_page("home")

    def _delete_version(self, vid: str):
        if not messagebox.askyesno(ui_text(tr(self.lang, "delete"), self.lang), vid):
            return
        try:
            delete_installed_version(vid)
            self.custom_versions = [x for x in self.custom_versions if x.split(":", 1)[-1] != vid]
            self.settings["custom_versions"] = self.custom_versions
            self.instance_meta.pop(f"inst:[Ver] {vid}", None)
            self.settings["instance_meta"] = self.instance_meta

            remaining = get_installed_version_ids()
            vals = [v for v in self.ver_menu.cget("values") if v != vid]
            if not vals:
                vals = remaining or ["1.21.4", "1.20.1", "1.8.9"]
            self.ver_menu.configure(values=vals)

            if self.ver_menu.get() == vid or self.settings.get("version") == vid:
                next_ver = remaining[0] if remaining else vals[0]
                self.ver_menu.set(next_ver)
                self.settings["version"] = next_ver
                self._sync_version_lock()

            self._save_state()
            self._refresh_all_lists()
            self.set_status(f"Deleted version: {vid}")
        except Exception as e:
            messagebox.showerror("Delete", str(e))

    def _build_modrinth_page(self, parent):
        top = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12)
        top.pack(fill="x", padx=18, pady=(16, 10))

        self.search_entry = ctk.CTkEntry(top, width=260, font=mc_font(12), fg_color=BG_MAIN, placeholder_text="sodium, fps, cobblemon...")
        self.search_entry.pack(side="left", padx=10, pady=12)

        self.type_menu = ctk.CTkOptionMenu(top, values=["modpack", "mod", "resourcepack"], width=130, font=mc_font(12), fg_color=BG_MAIN)
        self.type_menu.set("modpack")
        self.type_menu.pack(side="left", padx=4)

        self.lib_ver_menu = ctk.CTkOptionMenu(top, values=["All"] + self.available_versions, width=110, font=mc_font(12), fg_color=BG_MAIN)
        self.lib_ver_menu.set("All")
        self.lib_ver_menu.pack(side="left", padx=4)

        self.btn_search = ctk.CTkButton(
            top,
            text="Search",
            width=95,
            font=mc_font(11, "bold"),
            fg_color=ACCENT,
            command=lambda: threading.Thread(target=self._do_search, daemon=True).start(),
        )
        self.btn_search.pack(side="left", padx=8)

        self.results_box = ctk.CTkScrollableFrame(parent, fg_color=BG_CARD, corner_radius=12)
        self.results_box.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _build_settings_page(self, parent):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14)
        card.pack(fill="both", expand=True, padx=18, pady=16)

        row_lang = ctk.CTkFrame(card, fg_color="transparent")
        row_lang.pack(fill="x", padx=20, pady=(18, 10))
        self.lbl_lang = ctk.CTkLabel(row_lang, text="Language", width=180, font=mc_font(12), anchor="w")
        self.lbl_lang.pack(side="left")
        self.lang_menu = ctk.CTkOptionMenu(
            row_lang,
            values=["العربية (ar)", "English (en)", "Français (fr)"],
            width=200,
            font=mc_font(12),
            fg_color=BG_MAIN,
            command=self._on_lang_changed,
        )
        cur_label = {"ar": "العربية (ar)", "en": "English (en)", "fr": "Français (fr)"}[self.lang]
        self.lang_menu.set(cur_label)
        self.lang_menu.pack(side="left")

        row_ram = ctk.CTkFrame(card, fg_color="transparent")
        row_ram.pack(fill="x", padx=20, pady=10)
        self.lbl_ram = ctk.CTkLabel(row_ram, text="RAM", width=180, font=mc_font(12), anchor="w")
        self.lbl_ram.pack(side="left")
        ram = max(1, min(12, int(self.settings.get("ram_gb", 3))))
        self.ram_slider = ctk.CTkSlider(
            row_ram,
            from_=1,
            to=12,
            number_of_steps=11,
            width=260,
            button_color=ACCENT,
            command=lambda v: (self.ram_lbl.configure(text=f"{int(v)} GB"), self._save_state()),
        )
        self.ram_slider.set(ram)
        self.ram_slider.pack(side="left", padx=6)
        self.ram_lbl = ctk.CTkLabel(row_ram, text=f"{ram} GB", font=mc_font(12))
        self.ram_lbl.pack(side="left", padx=10)

        row_java = ctk.CTkFrame(card, fg_color="transparent")
        row_java.pack(fill="x", padx=20, pady=10)
        self.lbl_java = ctk.CTkLabel(row_java, text="Java", width=180, font=mc_font(12), anchor="w")
        self.lbl_java.pack(side="left")
        self.java_entry = ctk.CTkEntry(row_java, width=360, font=mc_font(12), fg_color=BG_MAIN)
        if self.settings.get("java_path"):
            self.java_entry.insert(0, self.settings["java_path"])
        self.java_entry.pack(side="left", padx=6)
        self.btn_browse_java = ctk.CTkButton(row_java, text="Browse", width=95, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._pick_java)
        self.btn_browse_java.pack(side="left", padx=6)

        row_skip = ctk.CTkFrame(card, fg_color="transparent")
        row_skip.pack(fill="x", padx=20, pady=10)
        self.skip_var = ctk.BooleanVar(value=bool(self.settings.get("skip_if_installed", True)))
        self.chk_skip = ctk.CTkCheckBox(row_skip, text="Skip", variable=self.skip_var, font=mc_font(12), fg_color=ACCENT, command=self._save_state)
        self.chk_skip.pack(side="left")

        row_dirs = ctk.CTkFrame(card, fg_color="transparent")
        row_dirs.pack(fill="x", padx=20, pady=16)
        self.btn_open_base = ctk.CTkButton(
            row_dirs,
            text="Base Folder",
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=lambda: os.startfile(BASE_DIR) if os.path.exists(BASE_DIR) else None,
        )
        self.btn_open_base.pack(side="left", padx=(0, 10))
        self.btn_open_log = ctk.CTkButton(
            row_dirs,
            text="Log",
            font=mc_font(11, "bold"),
            fg_color=BG_MAIN,
            hover_color=ACCENT_HOVER,
            command=lambda: os.startfile(LOG_FILE) if os.path.exists(LOG_FILE) else None,
        )
        self.btn_open_log.pack(side="left")

    def _build_console_page(self, parent):
        top = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12)
        top.pack(fill="x", padx=18, pady=(16, 10))
        self.btn_clear_console = ctk.CTkButton(top, text="Clear", width=110, font=mc_font(11, "bold"), fg_color=ACCENT, command=self._clear_console)
        self.btn_clear_console.pack(side="right", padx=12, pady=10)

        self.console_box = ctk.CTkTextbox(parent, fg_color="#0d0b1a", text_color="#d8d4f5", font=mc_font(11, mono=True))
        self.console_box.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _append_console(self, text: str):
        def _do():
            self.console_box.insert("end", text + "\n")
            self.console_box.see("end")
        self.after(0, _do)

    def _clear_console(self):
        self.console_box.delete("1.0", "end")

    def _on_lang_changed(self, choice: str):
        if "(en)" in choice:
            self.lang = "en"
        elif "(fr)" in choice:
            self.lang = "fr"
        else:
            self.lang = "ar"
        self.settings["language"] = self.lang
        self._apply_language()
        self._refresh_all_lists()
        self._save_state()

    def _apply_language(self):
        L = self.lang
        self.title(tr(L, "app_title"))
        for key in ("home", "mods", "packs", "rp", "versions", "modrinth", "settings", "console"):
            self.nav_buttons[key].configure(text=ui_text(tr(L, f"nav_{key}"), L))

        self.btn_new_inst.configure(text=ui_text(f"+ {tr(L, 'new_instance')}", L))
        self.btn_rename_inst.configure(text=ui_text("تغيير الاسم", L))
        self.btn_icon_inst.configure(text=ui_text("تخصيص صورة", L))
        self.play_btn.configure(text=ui_text(f"▶  {tr(L, 'play')}", L))
        self.btn_folder.configure(text=ui_text(tr(L, "folder"), L))
        self.lbl_acc_title.configure(text=ui_text(tr(L, "account_type"), L))
        self.new_player_entry.configure(placeholder_text=ui_text(tr(L, "new_player"), L))
        self.add_player_btn.configure(text=ui_text(tr(L, "add"), L))
        self.ely_email.configure(placeholder_text=ui_text(tr(L, "elyby_email"), L))
        self.ely_pass.configure(placeholder_text=ui_text(tr(L, "password"), L))
        self.ely_save_btn.configure(text=ui_text(tr(L, "save_elyby"), L))
        self.ely_logout_btn.configure(text=ui_text(tr(L, "logout_elyby"), L))
        self.ms_client_entry.configure(placeholder_text=ui_text("Client ID", L))
        self.ms_login_btn.configure(text=ui_text("فتح تسجيل Microsoft", L))
        self.ms_logout_btn.configure(text=ui_text(tr(L, "ms_logout"), L))

        self.lbl_mods_hdr.configure(text=ui_text(tr(L, "nav_mods"), L))
        self.btn_mods_refresh.configure(text=ui_text(tr(L, "refresh"), L))
        self.lbl_packs_hdr.configure(text=ui_text(tr(L, "nav_packs"), L))
        self.lbl_rp_hdr.configure(text=ui_text(tr(L, "nav_rp"), L))
        self.btn_rp_refresh.configure(text=ui_text(tr(L, "refresh"), L))
        self.lbl_vers_hdr.configure(text=ui_text(tr(L, "nav_versions"), L))
        self.btn_vers_refresh.configure(text=ui_text(tr(L, "refresh"), L))
        self.btn_search.configure(text=ui_text(tr(L, "search"), L))

        self.lbl_lang.configure(text=ui_text(tr(L, "language"), L))
        self.lbl_ram.configure(text=ui_text(tr(L, "ram"), L))
        self.lbl_java.configure(text=ui_text(tr(L, "java_path"), L))
        self.java_entry.configure(placeholder_text=ui_text(tr(L, "auto_java"), L))
        self.btn_browse_java.configure(text=ui_text(tr(L, "browse"), L))
        self.chk_skip.configure(text=ui_text(tr(L, "skip_reinstall"), L))
        self.btn_open_base.configure(text=ui_text(tr(L, "game_dir"), L))
        self.btn_open_log.configure(text=ui_text(tr(L, "open_log"), L))
        self.btn_clear_console.configure(text=ui_text(tr(L, "clear_log"), L))
        self.status_lbl.configure(text=ui_text(tr(L, "ready"), L))
        self._update_account_badge()

    def _switch_page(self, key: str):
        for k, frame in self.pages.items():
            frame.grid_forget()
        self.pages[key].grid(row=1, column=0, sticky="nsew")
        for k, btn in self.nav_buttons.items():
            btn.configure(fg_color=ACCENT if k == key else "transparent")
        self._refresh_all_lists()
        if key == "modrinth" and not self._modrinth_loaded_once:
            self._modrinth_loaded_once = True
            threading.Thread(target=self._do_search, daemon=True).start()

    def _refresh_all_lists(self):
        self._refresh_sidebar_instances()
        self._render_file_lists()
        self._render_packs()
        self._render_versions_list()
        self._render_accounts_list()

    def _refresh_sidebar_instances(self):
        for w in self.inst_list_frame.winfo_children():
            w.destroy()

        saved_inst = self.settings.get("instance", "Default")
        default_meta = self.instance_meta.get("inst:Default", {})
        default_label = default_meta.get("title") or "Default"
        default_icon = default_meta.get("icon_path", "")

        items = [("Default", default_label, default_icon, None)] + [
            (f"[Pack] {mp['title']}", f"[Pack] {mp['title']}", mp.get("icon_path", ""), mp)
            for mp in self.modpacks
        ]
        for raw_label, shown_label, icon_path, mp in items:
            active = (raw_label == saved_inst)
            img = self._keep_img(make_ctk_image(icon_path, (22, 22))) if icon_path else None
            btn = ctk.CTkButton(
                self.inst_list_frame,
                text=ui_text(shown_label, self.lang),
                image=img,
                compound="left",
                anchor="w",
                height=38,
                font=mc_font(11, "bold" if active else "normal"),
                fg_color=ACCENT if active else "transparent",
                hover_color=BG_CARD,
                command=lambda lbl=raw_label, pack=mp: self._select_sidebar_instance(lbl, pack),
            )
            btn.pack(fill="x", pady=2)

        installed_set = set(get_installed_version_ids())
        custom_ids = [x.split(":", 1)[-1] for x in self.custom_versions if x.split(":", 1)[-1] in installed_set]
        for vid in custom_ids:
            lbl = f"[Ver] {vid}"
            loader = self._detect_version_loader(vid)
            v_icon = self.instance_meta.get(f"inst:{lbl}", {}).get("icon_path", "")
            v_img = self._keep_img(make_ctk_image(v_icon, (22, 22))) if v_icon else None
            btn = ctk.CTkButton(
                self.inst_list_frame,
                text=lbl,
                image=v_img,
                compound="left",
                anchor="w",
                height=34,
                font=mc_font(11),
                fg_color="transparent",
                hover_color=BG_CARD,
                command=lambda v=vid, ld=loader: self._use_installed_version(v, ld),
            )
            btn.pack(fill="x", pady=1)

        hero_name = self._get_instance_display_name()
        self.hero_title.configure(text=ui_text(hero_name, self.lang))
        self.hero_sub.configure(text=f"{self.loader_menu.get()}  •  {self.ver_menu.get()}")

        for w in self.hero_icon_holder.winfo_children():
            w.destroy()
        hero_img = self._keep_img(make_ctk_image(self._get_instance_icon_path(), (56, 56)))
        if hero_img:
            ctk.CTkLabel(self.hero_icon_holder, image=hero_img, text="").pack(expand=True)
        else:
            ctk.CTkLabel(self.hero_icon_holder, text="❖", font=mc_font(22, "bold")).pack(expand=True)

    def _sync_version_lock(self):
        pack = self._get_selected_pack()
        if pack:
            vals = list(self.ver_menu.cget("values"))
            if pack["mc_version"] not in vals:
                vals.insert(0, pack["mc_version"])
                self.ver_menu.configure(values=vals)
            self.ver_menu.set(pack["mc_version"])
            self.loader_menu.configure(values=[pack["loader"]])
            self.loader_menu.set(pack["loader"])
            self.ver_menu.configure(state="disabled")
            self.loader_menu.configure(state="disabled")
            self.btn_home_add_ver.configure(state="disabled")
        else:
            self.ver_menu.configure(state="normal")
            self.loader_menu.configure(state="normal")
            self.btn_home_add_ver.configure(state="normal")
            compat = get_compatible_loaders(self.ver_menu.get())
            self.loader_menu.configure(values=compat)
            if self.loader_menu.get() not in compat:
                self.loader_menu.set(compat[0])

    def _select_sidebar_instance(self, label: str, pack: dict | None):
        self.settings["instance"] = label
        self._sync_version_lock()
        self._save_state()
        self._refresh_all_lists()
        self._switch_page("home")

    def _get_selected_pack(self) -> dict | None:
        inst = self.settings.get("instance", "Default")
        for mp in self.modpacks:
            if f"[Pack] {mp['title']}" == inst:
                return mp
        return None

    def _select_pack(self, mp: dict):
        self._select_sidebar_instance(f"[Pack] {mp['title']}", mp)

    def _open_active_folder(self):
        pack = self._get_selected_pack()
        target = pack["game_dir"] if pack else BASE_DIR
        os.makedirs(target, exist_ok=True)
        if os.name == "nt":
            os.startfile(target)

    def _toggle_auth(self, mode: str):
        for w in (
            self.player_menu, self.new_player_entry, self.add_player_btn,
            self.ely_email, self.ely_pass, self.ely_save_btn, self.ely_logout_btn,
            self.ms_client_entry, self.ms_login_btn, self.ms_logout_btn,
        ):
            w.pack_forget()
        if mode == "Player":
            self.player_menu.pack(side="left", padx=(0, 8))
            self.new_player_entry.pack(side="left", padx=4)
            self.add_player_btn.pack(side="left", padx=4)
        elif mode == "Ely.by":
            self.ely_email.pack(side="left", padx=(0, 8))
            self.ely_pass.pack(side="left", padx=4)
            self.ely_save_btn.pack(side="left", padx=4)
            self.ely_logout_btn.pack(side="left", padx=4)
        else:
            self.ms_client_entry.pack(side="left", padx=(0, 8))
            self.ms_login_btn.pack(side="left", padx=4)
            self.ms_logout_btn.pack(side="left", padx=4)

    def _update_account_badge(self):
        acc = self._get_active_account()
        mode = acc.get("type", self.auth_seg.get())
        user = acc.get("username", "")
        if mode == "Ely.by" and user:
            self.acc_badge_lbl.configure(text=ui_text(tr(self.lang, "elyby_saved", user=user), self.lang))
        elif mode == "Microsoft" and user:
            self.acc_badge_lbl.configure(text=ui_text(tr(self.lang, "ms_saved", user=user), self.lang))
        elif user:
            self.acc_badge_lbl.configure(text=f"Player: {user}")
        else:
            self.acc_badge_lbl.configure(text="")

    def _save_elyby_now(self):
        email = self.ely_email.get().strip()
        pw = self.ely_pass.get()
        if not email or not pw:
            return
        def _worker():
            try:
                sess = login_elyby(email, pw, save_session=True)
                self.elyby_session = sess
                self.settings["elyby_email"] = email
                acc = {
                    "id": f"elyby:{sess['username'].lower()}",
                    "type": "Ely.by",
                    "username": sess["username"],
                    "uuid": sess.get("uuid", ""),
                    "token": sess.get("token", ""),
                    "email": email,
                }
                self.after(0, lambda a=acc: self._upsert_account(a))
                self.set_status(f"Saved Ely.by: {sess['username']}")
            except Exception as e:
                write_exception_log("_save_elyby_now", e)
                self.after(0, lambda msg=str(e): messagebox.showerror("Ely.by", msg))
        threading.Thread(target=_worker, daemon=True).start()

    def _logout_elyby(self):
        clear_elyby_session()
        self.elyby_session = None
        self._update_account_badge()

    def _start_ms_login(self):
        client_id = get_effective_ms_client_id(self.ms_client_entry.get())
        if not client_id:
            messagebox.showerror("Microsoft", "Enter Microsoft Client ID first.")
            return
        self.settings["ms_client_id"] = self.ms_client_entry.get().strip()
        self._save_state()
        login_url, state, code_verifier = minecraft_launcher_lib.microsoft_account.get_secure_login_data(
            client_id, "http://localhost"
        )
        try:
            webbrowser.open(login_url)
        except Exception:
            pass
        code_url = ctk.CTkInputDialog(
            text=ui_text(f"تم فتح صفحة Microsoft في المتصفح. بعد التسجيل الصق رابط التحويل هنا:\n{login_url[:80]}...", self.lang),
            title="Microsoft Auth",
        ).get_input()
        if not code_url:
            return
        def _worker():
            try:
                sess = complete_microsoft_login(client_id, code_url, state, code_verifier)
                self.ms_session = sess
                acc = {
                    "id": f"ms:{sess['username'].lower()}",
                    "type": "Microsoft",
                    "username": sess["username"],
                    "uuid": sess.get("uuid", ""),
                    "token": sess.get("token", ""),
                    "session": sess,
                }
                self.after(0, lambda a=acc: self._upsert_account(a))
                self.set_status(f"Microsoft: {sess['username']}")
            except Exception as e:
                write_exception_log("_start_ms_login", e)
                self.after(0, lambda msg=str(e): messagebox.showerror("Microsoft", msg))
        threading.Thread(target=_worker, daemon=True).start()

    def _logout_ms(self):
        clear_ms_session()
        self.ms_session = None
        self._update_account_badge()

    def _add_player(self):
        name = self.new_player_entry.get().strip()
        if not name:
            return
        if name not in self.players:
            self.players.append(name)
            save_json(PLAYERS_FILE, self.players)
        self.player_menu.configure(values=self.players)
        self.player_menu.set(name)
        self.new_player_entry.delete(0, "end")
        acc = {
            "id": f"player:{name.lower()}",
            "type": "Player",
            "username": name,
            "uuid": str(uuid.uuid3(uuid.NAMESPACE_DNS, name)),
            "token": "0",
        }
        self._upsert_account(acc)

    def _pick_java(self):
        path = filedialog.askopenfilename(title="java.exe")
        if path:
            self.java_entry.delete(0, "end")
            self.java_entry.insert(0, path)
            self._save_state()

    def _save_state(self):
        self.settings["language"] = self.lang
        self.settings["version"] = self.ver_menu.get()
        self.settings["loader"] = self.loader_menu.get()
        self.settings["ram_gb"] = int(self.ram_slider.get())
        self.settings["auth_mode"] = self.auth_seg.get()
        self.settings["player"] = self.player_menu.get()
        self.settings["active_account_id"] = self.active_account_id
        self.settings["elyby_email"] = self.ely_email.get().strip()
        self.settings["ms_client_id"] = self.ms_client_entry.get().strip()
        self.settings["java_path"] = self.java_entry.get().strip()
        self.settings["skip_if_installed"] = bool(self.skip_var.get())
        self.settings["custom_versions"] = self.custom_versions
        self.settings["instance_meta"] = self.instance_meta
        save_json(SETTINGS_FILE, self.settings)
        self.hero_sub.configure(text=f"{self.loader_menu.get()}  •  {self.ver_menu.get()}")
        self._update_account_badge()

    def _on_close(self):
        self._save_accounts()
        self._save_state()
        self.destroy()

    def set_status(self, text: str):
        self.after(0, lambda t=text: self.status_lbl.configure(text=t))
        self._append_console(text)

    def _sync_versions(self):
        local_ids = get_installed_version_ids()
        remote_ids = []
        try:
            all_v = minecraft_launcher_lib.utils.get_version_list()
            remote_ids = [v["id"] for v in all_v if v.get("type") == "release"] or [v["id"] for v in all_v]
        except Exception as e:
            write_exception_log("_sync_versions", e)
        custom_clean = [x.split(":", 1)[-1] for x in self.custom_versions]
        merged = []
        for vid in custom_clean + local_ids + remote_ids:
            if vid not in merged:
                merged.append(vid)
        if merged:
            self.available_versions = merged
            self.after(0, lambda ids=merged: self._apply_versions(ids))

    def _apply_versions(self, ids: list[str]):
        saved = self.settings.get("version") or self.ver_menu.get()
        if saved and saved not in ids:
            ids = [saved] + ids
        self.ver_menu.configure(values=ids[:120])
        self.lib_ver_menu.configure(values=["All"] + ids[:120])
        self.ver_menu.set(saved if saved in ids else ids[0])
        self._sync_version_lock()
        self._render_versions_list()

    def _start_play(self):
        pack = self._get_selected_pack()
        mc_version = pack["mc_version"] if pack else self.ver_menu.get().strip()
        loader = pack["loader"] if pack else self.loader_menu.get()
        if not is_loader_compatible_with_version(loader, mc_version):
            messagebox.showwarning("Unsupported", ui_text(f"{loader} غير مدعوم مع الإصدار {mc_version}.", self.lang))
            self._sync_version_lock()
            return
        self._save_accounts()
        self._save_state()
        self.play_btn.configure(state="disabled")
        threading.Thread(target=self._play_worker, daemon=True).start()

    def _play_worker(self):
        try:
            acc = self._get_active_account()
            mode = acc.get("type") or self.auth_seg.get()
            pack = self._get_selected_pack()
            mc_version = pack["mc_version"] if pack else self.ver_menu.get().strip()
            loader = pack["loader"] if pack else self.loader_menu.get()
            ram_gb = int(self.ram_slider.get())
            java_path = self.java_entry.get().strip()
            skip = bool(self.skip_var.get())
            game_dir = pack["game_dir"] if pack else BASE_DIR

            extra_jvm = []
            if mode == "Player":
                p_name = (acc.get("username") or self.player_menu.get()).strip()
                if not p_name:
                    raise RuntimeError("Player name required.")
                account = {
                    "username": p_name,
                    "uuid": acc.get("uuid") or str(uuid.uuid3(uuid.NAMESPACE_DNS, p_name)),
                    "token": "0",
                }
            elif mode == "Ely.by":
                sess = {
                    "username": acc.get("username", ""),
                    "uuid": acc.get("uuid", ""),
                    "token": acc.get("token", ""),
                } if acc.get("token") else (self.elyby_session or load_elyby_session())
                if sess:
                    refreshed = validate_or_refresh_elyby(sess)
                    sess = refreshed if refreshed else None
                    self.elyby_session = sess
                if not sess:
                    email = acc.get("email") or self.ely_email.get().strip()
                    pw = self.ely_pass.get()
                    if not email or not pw:
                        raise RuntimeError("Ely.by session expired or missing credentials.")
                    sess = login_elyby(email, pw, save_session=True)
                    self.elyby_session = sess
                self.after(0, self._update_account_badge)
                account = sess
                ensure_authlib()
                extra_jvm.append(f"-javaagent:{AUTHLIB_PATH}=ely.by")
            else:
                sess = acc.get("session") if isinstance(acc.get("session"), dict) else (self.ms_session or load_ms_session())
                if not sess:
                    raise RuntimeError("Login with Microsoft first.")
                account = sess

            version_id = prepare_game_version(loader, mc_version, self.set_status, skip_if_installed=skip)
            self.set_status(f"Launching {version_id}...")
            launch_minecraft_process(
                version_id=version_id,
                account=account,
                ram_gb=ram_gb,
                game_dir=game_dir,
                java_path=java_path,
                extra_jvm_args=extra_jvm,
                on_output=self._append_console,
            )
            self.after(0, self._refresh_all_lists)
            self.set_status("Running.")
        except Exception as e:
            write_exception_log("_play_worker", e)
            self.set_status(f"Error: {e}")
            self.after(0, lambda msg=f"{e}\n\n{LOG_FILE}": messagebox.showerror("Error", msg))
        finally:
            self.after(0, lambda: self.play_btn.configure(state="normal"))

    def _do_search(self):
        q = self.search_entry.get().strip()
        pt = self.type_menu.get()
        mv = self.lib_ver_menu.get().strip()
        self.set_status("Searching...")
        try:
            hits = search_modrinth_items(q, pt, mv)
            self.after(0, lambda h=hits, t=pt: self._render_results(h, t))
            self.set_status(f"Found {len(hits)}")
        except Exception as e:
            write_exception_log("_do_search", e)
            self.set_status(str(e))

    def _pil_to_png_bytes(self, pil_img) -> bytes:
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        return buf.getvalue()

    def _download_icon_bytes(self, icon_url: str, pid: str) -> str | None:
        base_dir = os.path.dirname(AUTHLIB_PATH) if AUTHLIB_PATH else BASE_DIR
        cache_dir = os.path.join(base_dir, "cache_icons")
        os.makedirs(cache_dir, exist_ok=True)

        out_path = os.path.join(cache_dir, f"{pid}.png")
        if _is_valid_image_file(out_path):
            return out_path
        if os.path.exists(out_path):
            try:
                os.remove(out_path)
            except Exception:
                pass

        if not icon_url:
            return None

        try:
            req = urllib.request.Request(
                icon_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) WhiteLauncher/1.0",
                    "Accept": "image/*,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = resp.read()
            if not data or not PIL_AVAILABLE:
                return None

            with Image.open(io.BytesIO(data)) as im:
                img = im.convert("RGBA")
                img.save(out_path, format="PNG")
            return out_path if _is_valid_image_file(out_path) else None
        except Exception as e:
            self._append_console(f"[Icon {pid}] download error: {e}")
            return None

    def _load_icon_into_label(self, holder: ctk.CTkFrame, icon_url: str, pid: str):
        def _worker():
            cached_path = self._download_icon_bytes(icon_url, pid)
            if not cached_path:
                return

            def _apply():
                if not holder.winfo_exists():
                    return
                for w in holder.winfo_children():
                    w.destroy()

                img = self._keep_img(make_ctk_image(cached_path, (46, 46)))
                if img:
                    lbl = ctk.CTkLabel(holder, image=img, text="", width=46, height=46)
                    lbl._img_ref = img
                    lbl.pack(expand=True)
                    return

                try:
                    import tkinter as tk
                    with Image.open(cached_path) as im:
                        pil_img = im.convert("RGBA").resize((46, 46), Image.Resampling.LANCZOS)
                    tk_img = tk.PhotoImage(master=holder, data=self._pil_to_png_bytes(pil_img))
                    lbl = tk.Label(holder, image=tk_img, bg=BG_CARD, bd=0)
                    lbl.image = tk_img
                    self._keep_img(tk_img)
                    lbl.pack(expand=True)
                except Exception as e:
                    self._append_console(f"[Icon fallback {pid}] {e}")

            self.after(0, _apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _render_results(self, hits: list[dict], p_type: str):
        for w in self.results_box.winfo_children():
            w.destroy()
        for item in hits:
            row = ctk.CTkFrame(self.results_box, fg_color=BG_MAIN, corner_radius=8)
            row.pack(fill="x", padx=6, pady=4)

            title = item.get("title", "Unknown")
            desc = item.get("description", "")
            pid = item.get("project_id")
            icon_url = item.get("icon_url", "")

            holder = ctk.CTkFrame(row, width=54, height=54, fg_color=BG_CARD, corner_radius=8)
            holder.pack(side="left", padx=(10, 4), pady=8)
            holder.pack_propagate(False)
            ctk.CTkLabel(holder, text="❖", font=mc_font(18, "bold")).pack(expand=True)

            btn_ver = ctk.CTkButton(
                row,
                text=ui_text(tr(self.lang, "versions"), self.lang),
                width=105,
                font=mc_font(11, "bold"),
                fg_color=ACCENT,
                command=lambda t=title, p=pid, typ=p_type, ic=icon_url: VersionsDialog(
                    self,
                    title=t,
                    project_id=p,
                    project_type=typ,
                    icon_url=ic,
                    lang=self.lang,
                    on_pick=lambda tt, pp, ty, icu, vo: threading.Thread(
                        target=self._install_pack_worker, args=(tt, pp, ty, icu, vo), daemon=True
                    ).start(),
                ),
            )
            btn_ver.pack(side="right", padx=12, pady=10)

            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=10, pady=8)
            ctk.CTkLabel(left, text=title, font=mc_font(13, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(left, text=desc[:105], font=mc_font(11), text_color="#a59fd6", anchor="w").pack(fill="x")

            if pid and icon_url:
                self._load_icon_into_label(holder, icon_url, pid)

    def _install_pack_worker(self, title: str, pid: str, p_type: str, icon_url: str, v_obj: dict):
        try:
            rec = install_modrinth_version(title, pid, p_type, v_obj, self.set_status, icon_url=icon_url)
            if rec:
                self.modpacks.append(rec)
                save_json(MODPACKS_FILE, self.modpacks)
            self.after(0, self._refresh_all_lists)
        except Exception as e:
            write_exception_log("_install_pack_worker", e)
            self.after(0, lambda msg=str(e): messagebox.showerror("Install", msg))


if __name__ == "__main__":
    WhiteLauncher().mainloop()

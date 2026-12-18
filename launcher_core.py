import os
import re
import json
import uuid
import glob
import shutil
import zipfile
import threading
import traceback
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
import minecraft_launcher_lib

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.join(SCRIPT_DIR, "launcher_data")
INSTANCES_DIR = os.path.join(BASE_DIR, "instances")
ICONS_CACHE_DIR = os.path.join(BASE_DIR, "cache_icons")
AUTHLIB_PATH = os.path.join(BASE_DIR, "authlib-injector.jar")
PLAYERS_FILE = os.path.join(BASE_DIR, "players.json")
MODPACKS_FILE = os.path.join(BASE_DIR, "installed_modpacks.json")
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")
ELYBY_SESSION_FILE = os.path.join(BASE_DIR, "elyby_session.json")
MS_SESSION_FILE = os.path.join(BASE_DIR, "microsoft_session.json")
LOG_FILE = os.path.join(BASE_DIR, "launcher.log")

os.makedirs(BASE_DIR, exist_ok=True)
os.makedirs(INSTANCES_DIR, exist_ok=True)
os.makedirs(ICONS_CACHE_DIR, exist_ok=True)

MS_CLIENT_ID = ""
MS_REDIRECT_URL = "http://localhost"

MODRINTH_HEADERS = {"User-Agent": "WhiteLauncher/3.2"}

TRANSLATIONS = {
    "ar": {
        "app_title": "WhiteLauncher",
        "nav_home": "الرئيسية",
        "nav_mods": "المودات",
        "nav_packs": "المودباكات",
        "nav_rp": "الريسورس باك",
        "nav_versions": "الإصدارات",
        "nav_modrinth": "مكتبة Modrinth",
        "nav_settings": "الإعدادات",
        "nav_console": "الكونسول",
        "play": "تشغيل",
        "folder": "فتح المجلد",
        "game_dir": "مجلد اللعبة الرئيسي",
        "version": "الإصدار",
        "loader": "المُحمّل",
        "ram": "الرام (GB)",
        "java_path": "مسار Java",
        "browse": "استعراض",
        "auto_java": "تلقائي (أو مسار java.exe)",
        "account_type": "نوع الحساب",
        "player_name": "اسم اللاعب",
        "add": "إضافة",
        "new_player": "اسم لاعب جديد",
        "elyby_email": "إيميل Ely.by",
        "password": "كلمة المرور",
        "save_elyby": "حفظ جلسة Ely.by",
        "logout_elyby": "تسجيل خروج",
        "elyby_saved": "محفوظ: {user}",
        "ms_client_id": "Microsoft Client ID",
        "ms_login": "دخول Microsoft",
        "ms_logout": "خروج Microsoft",
        "ms_saved": "حساب أصلي: {user}",
        "language": "اللغة",
        "skip_reinstall": "تخطي إعادة التثبيت إذا كانت موجودة",
        "search": "بحث",
        "install": "تثبيت",
        "versions": "الإصدارات",
        "select": "اختيار",
        "delete": "حذف",
        "refresh": "تحديث",
        "ready": "جاهز",
        "no_packs": "لا توجد مودباكات مثبتة بعد.",
        "no_mods": "لا توجد ملفات مودات في هذا المجلد.",
        "no_rp": "لا توجد ملفات ريسورس باك في هذا المجلد.",
        "no_versions": "لا توجد نسخ مثبتة في مجلد versions.",
        "open_log": "فتح سجل الأخطاء",
        "clear_log": "مسح الكونسول",
        "new_instance": "نسخة جديدة",
    },
    "en": {
        "app_title": "WhiteLauncher",
        "nav_home": "Home",
        "nav_mods": "Mods",
        "nav_packs": "Modpacks",
        "nav_rp": "Resource Packs",
        "nav_versions": "Versions",
        "nav_modrinth": "Modrinth",
        "nav_settings": "Settings",
        "nav_console": "Console",
        "play": "Play",
        "folder": "Open Folder",
        "game_dir": "Base Game Folder",
        "version": "Version",
        "loader": "Loader",
        "ram": "RAM (GB)",
        "java_path": "Java Path",
        "browse": "Browse",
        "auto_java": "Auto (or path to java.exe)",
        "account_type": "Account Type",
        "player_name": "Player Name",
        "add": "Add",
        "new_player": "New player name",
        "elyby_email": "Ely.by Email",
        "password": "Password",
        "save_elyby": "Save Ely.by Session",
        "logout_elyby": "Sign Out",
        "elyby_saved": "Saved: {user}",
        "ms_client_id": "Microsoft Client ID",
        "ms_login": "Microsoft Login",
        "ms_logout": "Sign Out MS",
        "ms_saved": "Microsoft: {user}",
        "language": "Language",
        "skip_reinstall": "Skip reinstall if present",
        "search": "Search",
        "install": "Install",
        "versions": "Versions",
        "select": "Select",
        "delete": "Delete",
        "refresh": "Refresh",
        "ready": "Ready",
        "no_packs": "No modpacks installed yet.",
        "no_mods": "No mod files found in this folder.",
        "no_rp": "No resource packs found in this folder.",
        "no_versions": "No installed versions found.",
        "open_log": "Open Log",
        "clear_log": "Clear Console",
        "new_instance": "New Instance",
    },
    "fr": {
        "app_title": "WhiteLauncher",
        "nav_home": "Accueil",
        "nav_mods": "Mods",
        "nav_packs": "Modpacks",
        "nav_rp": "Packs de ressources",
        "nav_versions": "Versions",
        "nav_modrinth": "Modrinth",
        "nav_settings": "Paramètres",
        "nav_console": "Console",
        "play": "Jouer",
        "folder": "Ouvrir dossier",
        "game_dir": "Dossier principal",
        "version": "Version",
        "loader": "Chargeur",
        "ram": "RAM (Go)",
        "java_path": "Chemin Java",
        "browse": "Parcourir",
        "auto_java": "Auto (ou chemin java.exe)",
        "account_type": "Type de compte",
        "player_name": "Pseudo",
        "add": "Ajouter",
        "new_player": "Nouveau pseudo",
        "elyby_email": "E-mail Ely.by",
        "password": "Mot de passe",
        "save_elyby": "Enregistrer Ely.by",
        "logout_elyby": "Déconnexion",
        "elyby_saved": "Enregistré : {user}",
        "ms_client_id": "Microsoft Client ID",
        "ms_login": "Connexion MS",
        "ms_logout": "Déconnexion MS",
        "ms_saved": "Microsoft : {user}",
        "language": "Langue",
        "skip_reinstall": "Ignorer si déjà installé",
        "search": "Rechercher",
        "install": "Installer",
        "versions": "Versions",
        "select": "Choisir",
        "delete": "Supprimer",
        "refresh": "Actualiser",
        "ready": "Prêt",
        "no_packs": "Aucun modpack installé.",
        "no_mods": "Aucun mod trouvé.",
        "no_rp": "Aucun pack de ressources trouvé.",
        "no_versions": "Aucune version installée.",
        "open_log": "Ouvrir log",
        "clear_log": "Effacer",
        "new_instance": "Nouvelle instance",
    },
}


def tr(lang: str, key: str, **kwargs) -> str:
    table = TRANSLATIONS.get(lang, TRANSLATIONS["ar"])
    text = table.get(key, TRANSLATIONS["en"].get(key, key))
    return text.format(**kwargs) if kwargs else text


def write_log(message: str):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(message.rstrip() + "\n")
    except Exception:
        pass


def write_exception_log(context: str, exc: Exception):
    write_log(f"=== [{context}] {type(exc).__name__}: {exc} ===")
    write_log(traceback.format_exc())


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            write_exception_log(f"load_json:{os.path.basename(path)}", e)
    save_json(path, default)
    return json.loads(json.dumps(default))


def save_json(path: str, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        write_exception_log(f"save_json:{os.path.basename(path)}", e)


def default_settings() -> dict:
    return {
        "language": "ar",
        "version": "1.8.9",
        "loader": "Forge",
        "ram_gb": 3,
        "auth_mode": "Player",
        "player": "WhiteCraft",
        "elyby_email": "",
        "ms_client_id": "",
        "java_path": "",
        "instance": "Default",
        "skip_if_installed": True,
    }


def detect_java_candidates() -> list[str]:
    candidates = []
    patterns = [
        r"C:\Program Files\Java\*\bin\java.exe",
        r"C:\Program Files (x86)\Java\*\bin\java.exe",
        r"C:\Program Files\Eclipse Adoptium\*\bin\java.exe",
        r"C:\Program Files\Zulu\*\bin\java.exe",
        r"C:\Program Files\Microsoft\*\bin\java.exe",
    ]
    for pat in patterns:
        for p in sorted(glob.glob(pat), reverse=True):
            if os.path.isfile(p) and p not in candidates:
                candidates.append(p)
    return candidates


def pick_java_for_version(mc_version: str, explicit_java: str = "") -> str:
    if explicit_java and os.path.isfile(explicit_java):
        return explicit_java
    candidates = detect_java_candidates()
    if mc_version.startswith(("1.7", "1.8", "1.12")):
        for c in candidates:
            cl = c.lower()
            if "1.8" in cl or "jdk8" in cl or "jre8" in cl or "8." in cl:
                return c
    return candidates[0] if candidates else ""


def get_installed_version_ids() -> list[str]:
    ids = []
    try:
        versions = minecraft_launcher_lib.utils.get_installed_versions(BASE_DIR)
        for v in versions:
            if isinstance(v, dict) and v.get("id") and v["id"] not in ids:
                ids.append(v["id"])
    except Exception as e:
        write_exception_log("get_installed_version_ids", e)

    versions_dir = os.path.join(BASE_DIR, "versions")
    if os.path.isdir(versions_dir):
        for name in sorted(os.listdir(versions_dir)):
            folder = os.path.join(versions_dir, name)
            if os.path.isdir(folder) and os.path.isfile(os.path.join(folder, f"{name}.json")):
                if name not in ids:
                    ids.append(name)
    return ids


def delete_installed_version(version_id: str):
    target = os.path.join(BASE_DIR, "versions", version_id)
    if os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=False)


def has_version_json(version_id: str) -> bool:
    return bool(version_id) and os.path.isfile(
        os.path.join(BASE_DIR, "versions", version_id, f"{version_id}.json")
    )


def find_existing_version(loader: str, mc_version: str) -> str | None:
    ids = get_installed_version_ids()
    if loader == "Vanilla" and mc_version in ids and has_version_json(mc_version):
        return mc_version

    key = loader.lower()
    for vid in ids:
        if not has_version_json(vid):
            continue
        vl = vid.lower()
        if loader == "Vanilla" and vid == mc_version:
            return vid
        if key != "vanilla" and key in vl and mc_version in vid:
            return vid
    return None


def _call_lib_installer(fn, *args, status_cb=None):
    if status_cb:
        try:
            return fn(*args, callback=status_cb)
        except Exception as e:
            write_log(f"Callback skipped for {fn.__name__}: {e}")
    return fn(*args)


def prepare_game_version(loader: str, mc_version: str, status_cb, skip_if_installed: bool = True) -> str:
    mc_version = (mc_version or "").strip()
    if not mc_version:
        raise ValueError("لم يتم تحديد إصدار Minecraft.")

    if skip_if_installed:
        existing = find_existing_version(loader, mc_version)
        if existing:
            status_cb(f"Using installed: {existing}")
            return existing

    before = set(get_installed_version_ids())

    if loader == "Vanilla":
        status_cb(f"Installing Vanilla {mc_version}...")
        _call_lib_installer(minecraft_launcher_lib.install.install_minecraft_version, mc_version, BASE_DIR)
        if not has_version_json(mc_version):
            raise RuntimeError(f"Missing {mc_version}.json after install.")
        return mc_version

    if loader == "Fabric":
        status_cb(f"Installing Fabric {mc_version}...")
        _call_lib_installer(minecraft_launcher_lib.fabric.install_fabric, mc_version, BASE_DIR)
        for vid in get_installed_version_ids():
            if vid not in before and "fabric" in vid.lower() and has_version_json(vid):
                return vid
        found = find_existing_version("Fabric", mc_version)
        if found:
            return found
        raise RuntimeError(f"Fabric profile not found for {mc_version}.")

    if loader == "Forge":
        if not has_version_json(mc_version):
            status_cb(f"Installing base Vanilla {mc_version} for Forge...")
            _call_lib_installer(minecraft_launcher_lib.install.install_minecraft_version, mc_version, BASE_DIR)

        forge_ver = minecraft_launcher_lib.forge.find_forge_version(mc_version)
        if not forge_ver:
            raise RuntimeError(f"No Forge version found for {mc_version}.")
        status_cb(f"Installing Forge {forge_ver}...")
        try:
            _call_lib_installer(minecraft_launcher_lib.forge.install_forge_version, forge_ver, BASE_DIR)
        except Exception as e:
            write_exception_log("install_forge_version", e)

        for vid in get_installed_version_ids():
            if vid not in before and "forge" in vid.lower() and has_version_json(vid):
                return vid
        found = find_existing_version("Forge", mc_version)
        if found:
            return found
        raise RuntimeError(f"Forge {mc_version} did not generate its version JSON. Install Java 8 for 1.8.9.")

    if loader == "NeoForge":
        neoforge_ver = minecraft_launcher_lib.neoforge.find_neoforge_version(mc_version)
        if not neoforge_ver:
            raise RuntimeError(f"No NeoForge version found for {mc_version}.")
        status_cb(f"Installing NeoForge {neoforge_ver}...")
        _call_lib_installer(minecraft_launcher_lib.neoforge.install_neoforge_version, neoforge_ver, BASE_DIR)
        for vid in get_installed_version_ids():
            if vid not in before and "neoforge" in vid.lower() and has_version_json(vid):
                return vid
        found = find_existing_version("NeoForge", mc_version)
        if found:
            return found
        raise RuntimeError(f"NeoForge JSON missing for {mc_version}.")

    raise ValueError(f"Unsupported loader: {loader}")


def ensure_authlib():
    if not os.path.exists(AUTHLIB_PATH):
        info = requests.get("https://authlib-injector.yushi.moe/artifact/latest.json", timeout=15).json()
        resp = requests.get(info["download_url"], timeout=30)
        resp.raise_for_status()
        with open(AUTHLIB_PATH, "wb") as f:
            f.write(resp.content)


def load_elyby_session() -> dict | None:
    if os.path.exists(ELYBY_SESSION_FILE):
        data = load_json(ELYBY_SESSION_FILE, {})
        if isinstance(data, dict) and data.get("username") and data.get("token") and data.get("uuid"):
            return data
    return None


def clear_elyby_session():
    if os.path.exists(ELYBY_SESSION_FILE):
        os.remove(ELYBY_SESSION_FILE)


def validate_or_refresh_elyby(session: dict) -> dict | None:
    try:
        r = requests.post(
            "https://authserver.ely.by/auth/validate",
            json={"accessToken": session["token"], "clientToken": session.get("clientToken", "")},
            timeout=10,
        )
        if r.status_code == 204:
            return session
    except Exception:
        pass
    try:
        r = requests.post(
            "https://authserver.ely.by/auth/refresh",
            json={"accessToken": session["token"], "clientToken": session.get("clientToken", "")},
            timeout=10,
        )
        if r.status_code == 200:
            data = r.json()
            if "accessToken" in data:
                updated = dict(session)
                updated["token"] = data["accessToken"]
                if "selectedProfile" in data:
                    updated["username"] = data["selectedProfile"]["name"]
                    updated["uuid"] = data["selectedProfile"]["id"]
                save_json(ELYBY_SESSION_FILE, updated)
                return updated
    except Exception:
        pass
    return None


def login_elyby(email: str, password: str, save_session: bool = True) -> dict:
    client_token = str(uuid.uuid4())
    resp = requests.post(
        "https://authserver.ely.by/auth/authenticate",
        json={
            "agent": {"name": "Minecraft", "version": 1},
            "username": email,
            "password": password,
            "clientToken": client_token,
        },
        timeout=15,
    )
    data = resp.json()
    if resp.status_code == 200 and "selectedProfile" in data:
        session = {
            "email": email,
            "username": data["selectedProfile"]["name"],
            "uuid": data["selectedProfile"]["id"],
            "token": data["accessToken"],
            "clientToken": data.get("clientToken", client_token),
        }
        if save_session:
            save_json(ELYBY_SESSION_FILE, session)
        return session
    raise RuntimeError(data.get("errorMessage", "Ely.by login failed"))


def load_ms_session() -> dict | None:
    if os.path.exists(MS_SESSION_FILE):
        data = load_json(MS_SESSION_FILE, {})
        if isinstance(data, dict) and data.get("username") and data.get("token") and data.get("uuid"):
            return data
    return None


def clear_ms_session():
    if os.path.exists(MS_SESSION_FILE):
        os.remove(MS_SESSION_FILE)


def get_effective_ms_client_id(settings_client_id: str = "") -> str:
    return (settings_client_id or MS_CLIENT_ID or "").strip()


def complete_microsoft_login(client_id: str, code_url: str, state: str, code_verifier: str) -> dict:
    auth_code = minecraft_launcher_lib.microsoft_account.parse_auth_code_url(code_url, state)
    login_data = minecraft_launcher_lib.microsoft_account.complete_login(
        client_id, None, MS_REDIRECT_URL, auth_code, code_verifier
    )
    session = {
        "username": login_data["name"],
        "uuid": login_data["id"],
        "token": login_data["access_token"],
        "refresh_token": login_data.get("refresh_token", ""),
    }
    save_json(MS_SESSION_FILE, session)
    return session


def search_modrinth_items(query: str, project_type: str = "modpack", mc_version: str = "All") -> list[dict]:
    facets = [[f"project_type:{project_type}"]]
    if mc_version and mc_version != "All":
        facets.append([f"versions:{mc_version}"])
    if project_type == "mod":
        facets.append(["categories:fabric", "categories:forge", "categories:neoforge"])

    r = requests.get(
        "https://api.modrinth.com/v2/search",
        params={
            "query": query,
            "facets": json.dumps(facets),
            "limit": 20,
            "index": "relevance" if query else "downloads",
        },
        headers=MODRINTH_HEADERS,
        timeout=15,
    )
    r.raise_for_status()
    return r.json().get("hits", [])


def download_icon_cached(icon_url: str, project_id: str) -> str | None:
    if not icon_url or not project_id:
        return None
    ext = ".png"
    if ".jpg" in icon_url.lower() or ".jpeg" in icon_url.lower():
        ext = ".jpg"
    elif ".webp" in icon_url.lower():
        ext = ".webp"
    dest = os.path.join(ICONS_CACHE_DIR, f"{project_id}{ext}")
    if os.path.isfile(dest) and os.path.getsize(dest) > 0:
        return dest
    try:
        r = requests.get(icon_url, headers=MODRINTH_HEADERS, timeout=12)
        r.raise_for_status()
        with open(dest, "wb") as f:
            f.write(r.content)
        return dest
    except Exception:
        return None


def fetch_modrinth_versions(project_id: str) -> list[dict]:
    r = requests.get(
        f"https://api.modrinth.com/v2/project/{project_id}/version",
        headers=MODRINTH_HEADERS,
        timeout=20,
    )
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else []


def _download_single_file(url: str, dest: str):
    with requests.get(url, stream=True, headers=MODRINTH_HEADERS, timeout=60) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=131072):
                if chunk:
                    f.write(chunk)


def _detect_loader(deps: dict) -> str:
    keys = {k.lower(): v for k, v in (deps or {}).items()}
    if "neoforge" in keys:
        return "NeoForge"
    if "forge" in keys:
        return "Forge"
    if "fabric-loader" in keys or "fabric" in keys:
        return "Fabric"
    return "Vanilla"


def install_modrinth_version(
    title: str,
    project_id: str,
    project_type: str,
    version_obj: dict,
    status_cb,
    icon_url: str = "",
) -> dict | None:
    files = version_obj.get("files", [])
    if not files:
        raise RuntimeError("No downloadable files in this version.")

    primary = next((f for f in files if f.get("primary")), files[0])
    url = primary["url"]
    filename = primary["filename"]
    icon_path = download_icon_cached(icon_url, project_id) if icon_url else None

    if project_type == "mod":
        mods_dir = os.path.join(BASE_DIR, "mods")
        os.makedirs(mods_dir, exist_ok=True)
        status_cb(f"Downloading {filename}...")
        _download_single_file(url, os.path.join(mods_dir, filename))
        status_cb(f"Installed mod: {filename}")
        return None

    if project_type == "resourcepack":
        rp_dir = os.path.join(BASE_DIR, "resourcepacks")
        os.makedirs(rp_dir, exist_ok=True)
        status_cb(f"Downloading {filename}...")
        _download_single_file(url, os.path.join(rp_dir, filename))
        status_cb(f"Installed pack: {filename}")
        return None

    if project_type == "modpack":
        folder_name = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{title}_{version_obj.get('version_number', '')}").strip("_")
        if not folder_name:
            folder_name = f"pack_{uuid.uuid4().hex[:8]}"
        instance_dir = os.path.join(INSTANCES_DIR, folder_name)
        os.makedirs(instance_dir, exist_ok=True)
        temp_file = os.path.join(BASE_DIR, filename)

        status_cb(f"Downloading {filename}...")
        _download_single_file(url, temp_file)

        with zipfile.ZipFile(temp_file, "r") as zf:
            index = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
            entries = index.get("files", [])
            total = len(entries)
            done = 0

            def _fetch_entry(entry: dict):
                rel = entry["path"]
                dl = entry["downloads"][0]
                out = os.path.join(instance_dir, rel)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                if not (os.path.exists(out) and os.path.getsize(out) > 0):
                    _download_single_file(dl, out)
                return os.path.basename(out)

            if total > 0:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    futs = [pool.submit(_fetch_entry, e) for e in entries]
                    for fut in as_completed(futs):
                        name = fut.result()
                        done += 1
                        status_cb(f"Pack files ({done}/{total}): {name}")

            for member in zf.namelist():
                if member.startswith("overrides/"):
                    rel = member[len("overrides/"):]
                    if not rel:
                        continue
                    out = os.path.join(instance_dir, rel)
                    if member.endswith("/"):
                        os.makedirs(out, exist_ok=True)
                    else:
                        os.makedirs(os.path.dirname(out), exist_ok=True)
                        with open(out, "wb") as f:
                            f.write(zf.read(member))

        if os.path.exists(temp_file):
            os.remove(temp_file)

        deps = index.get("dependencies", {})
        rec = {
            "id": f"{project_id}_{version_obj.get('id')}_{uuid.uuid4().hex[:6]}",
            "title": title,
            "version_name": version_obj.get("name") or version_obj.get("version_number") or "Release",
            "mc_version": deps.get("minecraft", "1.20.1"),
            "loader": _detect_loader(deps),
            "game_dir": instance_dir,
            "icon_path": icon_path or "",
        }
        status_cb(f"Installed modpack: {rec['title']}")
        return rec

    return None


def launch_minecraft_process(
    version_id: str,
    account: dict,
    ram_gb: int,
    game_dir: str,
    java_path: str = "",
    extra_jvm_args: list[str] | None = None,
    on_output=None,
):
    if not has_version_json(version_id):
        raise FileNotFoundError(f"Missing {version_id}.json in {BASE_DIR}\\versions\\{version_id}")

    jvm_args = [f"-Xmx{int(ram_gb)}G", "-Xms1G"]
    if extra_jvm_args:
        jvm_args.extend(extra_jvm_args)

    options = {
        "username": account["username"],
        "uuid": account["uuid"],
        "token": account["token"],
        "jvmArguments": jvm_args,
    }
    resolved_java = pick_java_for_version(version_id, java_path)
    if resolved_java:
        options["executablePath"] = resolved_java

    cmd = minecraft_launcher_lib.command.get_minecraft_command(version_id, BASE_DIR, options)
    os.makedirs(game_dir, exist_ok=True)
    proc = subprocess.Popen(
        cmd,
        cwd=game_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )

    if on_output and proc.stdout:
        def _reader():
            try:
                for line in proc.stdout:
                    write_log(line.rstrip())
                    on_output(line.rstrip())
            except Exception:
                pass
        threading.Thread(target=_reader, daemon=True).start()

    return proc

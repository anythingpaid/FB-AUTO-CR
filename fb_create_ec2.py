import base64
import datetime
import hashlib
import json
import os
import platform
import random
import re
import secrets
import shutil
import socket
import string
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import zipfile
from contextlib import nullcontext
from pathlib import Path

try:
    import pyotp
except ImportError:
    pyotp = None

try:
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:
    Fernet = None
    InvalidToken = Exception

try:
    from faker import Faker as _Faker
    _FAKER_AVAILABLE = True
except ImportError:
    _Faker = None
    _FAKER_AVAILABLE = False

try:
    import keyring
except ImportError:
    keyring = None

for _utf8_stream in (sys.stdout, sys.stderr):
    try:
        if _utf8_stream is not None:
            _utf8_stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PASSWORD = os.environ.get("FB_ID_PASSWORD", "aass1122")
PASSWORD_MODE = "generated"
TWO_FA_MODE = "disable"
GENDER_MODE = "random"
PAGE_CREATE_MODE = "id_only"
_USED_PASSWORDS = set()
_USED_PASSWORDS_LOADED = False
_CUSTOM_PASSWORD = None
_PWD_SYMBOLS = "!@#$%^&*"


def generate_strong_password():
    alphabet = string.ascii_letters + string.digits + _PWD_SYMBOLS
    global _USED_PASSWORDS_LOADED
    if not _USED_PASSWORDS_LOADED:
        _USED_PASSWORDS_LOADED = True
        try:
            _USED_PASSWORDS.update(
                line.strip()
                for line in (BASE_DIR / "used_passwords.txt").read_text().splitlines()
                if line.strip()
            )
        except Exception:
            pass
    while True:
        chars = [secrets.choice(string.ascii_uppercase),
                 secrets.choice(string.ascii_lowercase),
                 secrets.choice(string.digits),
                 secrets.choice(_PWD_SYMBOLS)]
        chars += [secrets.choice(alphabet) for _ in range(12)]
        secrets.SystemRandom().shuffle(chars)
        pwd = "".join(chars)
        if pwd not in _USED_PASSWORDS:
            _USED_PASSWORDS.add(pwd)
            try:
                with open(BASE_DIR / "used_passwords.txt", "a") as _f:
                    print(pwd, file=_f)
            except Exception:
                pass
            return pwd


def _prompt_custom_password():
    global _CUSTOM_PASSWORD
    if _CUSTOM_PASSWORD is not None:
        return _CUSTOM_PASSWORD
    try:
        ui()
        ui(_c("2;36", _UI_RULE))
        ui("  " + _c("1;36", "CUSTOM PASSWORD"))
        ui(_c("2;36", _UI_RULE))
        while True:
            pwd = input("  › type your password (min 6 chars): ").strip()
            if len(pwd) >= 6:
                _CUSTOM_PASSWORD = pwd
                return pwd
            ui(_c("31", "  Password must be at least 6 characters!"))
    except KeyboardInterrupt:
        raise
    except Exception as e:
        log(f"  custom password: no terminal to ask on ({e}) — falling "
            f"back to Generated (strong unique password per ID)")
        return None


def _password_for_candidate(idx):
    if PASSWORD_MODE == "custom":
        env_pwd = os.environ.get("FB_ID_PASSWORD", "").strip()
        if env_pwd:
            return env_pwd
        pwd = _prompt_custom_password()
        if pwd is not None:
            return pwd
        return generate_strong_password()
    return generate_strong_password()
def has_real_display():
    system = platform.system()
    if system in ("Windows", "Darwin"):
        return True
    if system == "Linux":
        disp = os.environ.get("DISPLAY", "")
        if disp and disp != ":99":
            return True
        if os.environ.get("WAYLAND_DISPLAY", ""):
            return True
    return False


LOCAL_MODE = has_real_display()
CONTACT_METHOD = "tmailor"
_HEADED_ENV = os.environ.get("FB_HEADED")
HEADED = (_HEADED_ENV == "1") or (_HEADED_ENV is None and LOCAL_MODE)
PLAIN_MODE = os.environ.get("FB_PLAIN_MODE", "").strip().lower() in ("1", "true", "yes", "on")
LAPTOP_BROWSER = "chromium"
_BROWSER_CHOICE_DONE = [False]
LOCAL_ARGS = ["--no-sandbox", "--disable-dev-shm-usage",
              "--disable-gpu", "--use-gl=swiftshader",
              "--disable-software-rasterizer",
              "--disable-blink-features=AutomationControlled",
              "--window-size=1366,768", "--no-first-run"]

def _tool_root():
    _compiled = getattr(sys, "frozen", False) or "__compiled__" in globals()
    if _compiled:
        _exe_dir = Path(sys.executable).resolve().parent
        if _exe_dir.name == "worker":
            return _exe_dir.parent
        return _exe_dir
    return Path(__file__).resolve().parent


_TOOL_ROOT = _tool_root()
_CHROMIUM126_DIR = _TOOL_ROOT / "browsers" / "chromium-126"
_CHROMIUM126_URL = (
    "https://storage.googleapis.com/chrome-for-testing-public/"
    "126.0.6478.182/win64/chrome-win64.zip"
)
_FP_DIR = _TOOL_ROOT / "browsers" / "fingerprint-chromium"
_FP_URL = (
    "https://github.com/adryfish/fingerprint-chromium/releases/"
    "download/150.0.7871.186/"
    "ungoogled-chromium_150.0.7871.186-1.1_windows_x64.zip"
)

ROTATION_BROWSERS = ["chromium126", "clearcote", "fingerprint", "apostate"]


def _find_chromium126():
    """Return the tool's Chromium 126 chrome.exe path, or None."""
    for _candidate in (
        _CHROMIUM126_DIR / "chrome.exe",
        _CHROMIUM126_DIR / "chrome-win64" / "chrome.exe",
    ):
        if _candidate.exists():
            return str(_candidate)
    return None


def _ensure_chromium126():
    """Return the Chromium 126 chrome.exe path, downloading and
    extracting the official build automatically on first run.
    Raises RuntimeError if the download or extract fails."""
    _exe = _find_chromium126()
    if _exe:
        return _exe
    _CHROMIUM126_DIR.mkdir(parents=True, exist_ok=True)
    _zip_path = _CHROMIUM126_DIR / "chrome-win64.zip"
    log("[Browser] Chromium 126 not found - downloading it now (one time, ~180 MB)...")
    try:
        urllib.request.urlretrieve(_CHROMIUM126_URL, _zip_path)
        log("[Browser] Download complete - extracting...")
        with zipfile.ZipFile(_zip_path) as _zip:
            _zip.extractall(_CHROMIUM126_DIR)
    except Exception as e:
        raise RuntimeError(
            f"Chromium 126 automatic download failed: {e}. "
            "Check your internet connection and run again."
        )
    finally:
        try:
            _zip_path.unlink()
        except Exception:
            pass
    _exe = _find_chromium126()
    if not _exe:
        raise RuntimeError(
            "Chromium 126 was downloaded but chrome.exe was not found after extracting."
        )
    log("[Browser] Chromium 126 ready")
    return _exe


_FP_EXE_CACHE = [None]


def _find_fingerprint_chromium():
    """Return the fingerprint-chromium chrome.exe path, or None.
    The found path is cached for the process: the extracted tree
    is large, and walking it on every launch made the browser
    slow to open."""
    if _FP_EXE_CACHE[0]:
        return _FP_EXE_CACHE[0]
    if not _FP_DIR.exists():
        return None
    _candidate = next(_FP_DIR.rglob("chrome.exe"), None)
    if _candidate is None:
        return None
    _FP_EXE_CACHE[0] = str(_candidate)
    return _FP_EXE_CACHE[0]


def _ensure_fingerprint_chromium():
    """Return the fingerprint-chromium chrome.exe path, downloading
    and extracting the official build automatically on first run.
    Raises RuntimeError if the download or extract fails."""
    _exe = _find_fingerprint_chromium()
    if _exe:
        return _exe
    _FP_DIR.mkdir(parents=True, exist_ok=True)
    _zip_path = _FP_DIR / "fingerprint-chromium.zip"
    log("[Browser] fingerprint-chromium not found - downloading it now (one time, ~180 MB)...")
    try:
        urllib.request.urlretrieve(_FP_URL, _zip_path)
        log("[Browser] Download complete - extracting...")
        with zipfile.ZipFile(_zip_path) as _zip:
            _zip.extractall(_FP_DIR)
    except Exception as e:
        raise RuntimeError(
            f"fingerprint-chromium automatic download failed: {e}. "
            "Check your internet connection and run again."
        )
    finally:
        try:
            _zip_path.unlink()
        except Exception:
            pass
    _exe = _find_fingerprint_chromium()
    if not _exe:
        raise RuntimeError(
            "fingerprint-chromium was downloaded but chrome.exe was not found after extracting."
        )
    log("[Browser] fingerprint-chromium ready")
    return _exe


def _launch_chromium126(p, headless, extra_args):
    _exe = _ensure_chromium126()
    args = ["--disable-blink-features=AutomationControlled"]
    if extra_args:
        args = args + list(extra_args)
    browser = p.chromium.launch(
        executable_path=_exe, headless=headless, args=args
    )
    _version = str(browser.version)
    if not _version.startswith("126."):
        try:
            browser.close()
        except Exception:
            pass
        raise RuntimeError(
            f"Wrong browser version: {_version}. "
            "Put the Chromium 126 build in " + str(_CHROMIUM126_DIR)
        )
    log(f"[Browser] Chromium {_version} launched")
    return browser, False


def _launch_clearcote(p, headless, extra_args):
    try:
        from clearcote import executable_path as _cc_executable_path
    except ImportError:
        raise RuntimeError(
            "Clearcote is not installed. Run: pip install clearcote"
        )
    _exe = _cc_executable_path()
    _seed = random.randint(1, 2**31 - 1)
    args = [f"--fingerprint={_seed}"]
    if extra_args:
        args = args + list(extra_args)
    browser = p.chromium.launch(
        executable_path=_exe, headless=headless, args=args
    )
    log(f"[Browser] Clearcote launched (seed {_seed})")
    return browser, True


def _launch_fingerprint(p, headless, extra_args):
    _exe = _ensure_fingerprint_chromium()
    _seed = random.randint(1, 2**31 - 1)
    args = [
        f"--fingerprint={_seed}",
        "--fingerprint-platform=windows",
        "--fingerprint-brand=Chrome",
        "--no-first-run",
        "--disable-default-apps",
        "--disable-background-networking",
        "--disable-component-update",
        "--mute-audio",
    ]
    if extra_args:
        args = args + list(extra_args)
    browser = p.chromium.launch(
        executable_path=_exe, headless=headless, args=args
    )
    log(f"[Browser] fingerprint-chromium launched (seed {_seed})")
    return browser, True


def _find_apostate():
    """Return the Apostate chrome.exe path, or None."""
    import os

    _roots = []
    _local = os.environ.get("LOCALAPPDATA")
    if _local:
        _roots.append(Path(_local) / "apostate")
    _roots.append(Path.home() / ".cache" / "apostate")
    for _root in _roots:
        if _root.exists():
            for _candidate in sorted(_root.rglob("chrome.exe")):
                return str(_candidate)
    return None


def _ensure_apostate_manifest(exe):
    """Apostate's Windows build ships without the side-by-side assembly
    manifest its chrome.exe depends on, so Windows refuses to start it
    ("side-by-side configuration is incorrect"). Write the manifest
    next to chrome.exe when it is missing."""
    import re

    _exe_path = Path(exe)
    _version = _exe_path.parent.parent.parent.name
    if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", _version):
        return
    _manifest = _exe_path.parent / f"{_version}.manifest"
    if _manifest.exists():
        return
    _dlls = [
        "chrome.dll",
        "chrome_elf.dll",
        "d3dcompiler_47.dll",
        "libEGL.dll",
        "libGLESv2.dll",
        "vk_swiftshader.dll",
        "vulkan-1.dll",
        "mojo_core.dll",
    ]
    _files = "\n".join(
        f'  <file name="{_dll}"/>'
        for _dll in _dlls
        if (_exe_path.parent / _dll).exists()
    )
    _manifest.write_text(
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<assembly xmlns="urn:schemas-microsoft-com:asm.v1" '
        'manifestVersion="1.0">\n'
        f'  <assemblyIdentity name="{_version}" version="{_version}" '
        'type="win32"/>\n'
        f"{_files}\n"
        "</assembly>\n",
        encoding="utf-8",
    )


def _ensure_apostate():
    """Return the Apostate chrome.exe path, downloading the build
    automatically on first run (python -m apostate install).
    Raises RuntimeError if the install fails."""
    _exe = _find_apostate()
    if _exe:
        _ensure_apostate_manifest(_exe)
        return _exe
    try:
        import apostate  # noqa: F401
    except ImportError:
        raise RuntimeError(
            "Apostate is not installed. Run: pip install apostate"
        )
    import subprocess
    import sys

    _sys_py = _system_python()
    if not _sys_py:
        raise RuntimeError(
            "Apostate is not downloaded yet and no Python was found "
            "to install it. Install Python from python.org and run again."
        )
    log("[Browser] Apostate not found - downloading it now (one time, ~180 MB)...")
    _result = subprocess.run(
        [_sys_py, "-m", "apostate", "install"],
        capture_output=True,
        text=True,
    )
    _exe = _find_apostate()
    if not _exe:
        raise RuntimeError(
            "Apostate automatic download failed. "
            "Check your internet connection and run again. "
            f"Installer said: {(_result.stderr or _result.stdout or '')[-300:]}"
        )
    _ensure_apostate_manifest(_exe)
    log("[Browser] Apostate ready")
    return _exe


def _launch_apostate(p, headless, extra_args):
    _exe = _ensure_apostate()
    _seed = random.randint(1, 2**31 - 1)
    args = [
        f"--fingerprint={_seed}",
        "--fingerprint-platform=windows",
    ]
    if extra_args:
        args = args + list(extra_args)
    browser = p.chromium.launch(
        executable_path=_exe, headless=headless, args=args
    )
    log(f"[Browser] Apostate launched (seed {_seed})")
    return browser, True


def launch_browser(p, browser_type="chromium126", headless=False, extra_args=None):
    """
    Launch the chosen browser.
    Returns (browser, is_spoofed) - is_spoofed is True when the
    browser manages its own fingerprint (the caller must then
    use a plain context with no UA/viewport overrides).
    Raises RuntimeError if the browser cannot start. No fallback.
    """
    _bt = (browser_type or "chromium126").lower()
    if _bt in ("chromium126", "chromium"):
        return _launch_chromium126(p, headless, extra_args)
    if _bt == "clearcote":
        return _launch_clearcote(p, headless, extra_args)
    if _bt == "fingerprint":
        return _launch_fingerprint(p, headless, extra_args)
    if _bt == "apostate":
        return _launch_apostate(p, headless, extra_args)
    raise RuntimeError(f"Unknown browser type: {browser_type}")


def _check_edge():
    if shutil.which("msedge") or shutil.which("msedge.exe"):
        return True
    _paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/microsoft-edge",
        "/usr/bin/microsoft-edge-stable",
        "/opt/microsoft/msedge/msedge",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    _local = os.environ.get("LOCALAPPDATA", "")
    if _local:
        _paths.append(os.path.join(
            _local, "Microsoft", "Edge", "Application", "msedge.exe"))
    return any(os.path.isfile(p) for p in _paths)


def _find_brave():
    for _name in ("brave", "brave-browser"):
        _p = shutil.which(_name)
        if _p:
            return _p
    _paths = [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        "/usr/bin/brave-browser",
        "/usr/bin/brave",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    ]
    _local = os.environ.get("LOCALAPPDATA", "")
    if _local:
        _paths.append(os.path.join(
            _local, "BraveSoftware", "Brave-Browser", "Application",
            "brave.exe"))
    for _p in _paths:
        if os.path.isfile(_p):
            return _p
    return None


def get_browser_choice():
    _ui_menu("BROWSER", [
        ("1", "Chromium 126", ""),
        ("2", "Clearcote", ""),
        ("3", "Fingerprint-Chromium", ""),
        ("4", "Apostate", ""),
        ("5", "Browser Rotation", ""),
    ])
    choice = _ui_prompt("1/2/3/4/5", "5")
    _map = {
        "1": "chromium126",
        "2": "clearcote",
        "3": "fingerprint",
        "4": "apostate",
        "5": "rotation",
    }
    _key = _map.get(choice, "rotation")
    _ui_crumb_add("Browser", _BROWSER_DISPLAY[_key])
    return _key


def _ensure_playwright_chromium(browser_or_p):
    try:
        exe = browser_or_p.chromium.executable_path
    except Exception:
        exe = None
    if exe and os.path.exists(exe):
        return True
    log("  [Browser] Chromium not installed — downloading it now (one time, ~150 MB)...")
    try:
        from playwright._impl._driver import compute_driver_executable, get_driver_env
        node, cli = compute_driver_executable()
        r = subprocess.run([node, cli, "install", "chromium"],
                           env=get_driver_env(), timeout=600,
                           capture_output=True, text=True)
        if r.returncode != 0:
            log(f"  [Browser] Chromium install failed (rc={r.returncode})")
            return False
    except Exception as e:
        log(f"  [Browser] Chromium install failed ({e})")
        return False
    try:
        exe = browser_or_p.chromium.executable_path
    except Exception:
        exe = None
    if exe and os.path.exists(exe):
        log("  [Browser] Chromium installed")
        return True
    log("  [Browser] Chromium install finished but binary still missing")
    return False


def _ensure_chromium_binary():
    for _bin in _chrome_binary_candidates():
        if _binary_usable(_bin):
            return True
    log("  [Browser] No Chrome/Chromium found — downloading Chromium now (one time, ~150 MB)...")
    try:
        from playwright._impl._driver import compute_driver_executable, get_driver_env
        node, cli = compute_driver_executable()
        r = subprocess.run([node, cli, "install", "chromium"],
                           env=get_driver_env(), timeout=600,
                           capture_output=True, text=True)
        if r.returncode != 0:
            log(f"  [Browser] Chromium install failed (rc={r.returncode})")
            return False
    except Exception as e:
        log(f"  [Browser] Chromium install failed ({e})")
        return False
    for _bin in _chrome_binary_candidates():
        if _binary_usable(_bin):
            log("  [Browser] Chromium installed")
            return True
    log("  [Browser] Chromium install finished but binary still missing")
    return False


def launch_local_browser(browser_or_p, headless=False, idx=1):
    if platform.system() == "Windows":
        return launch_browser(browser_or_p, _resolved_browser_for_idx(idx),
                              headless=headless)
    _ensure_playwright_chromium(browser_or_p)
    try:
        browser = browser_or_p.chromium.launch(headless=headless, args=LOCAL_ARGS)
    except Exception:
        if _ensure_playwright_chromium(browser_or_p):
            browser = browser_or_p.chromium.launch(headless=headless, args=LOCAL_ARGS)
        else:
            raise
    log("  [Browser] Chromium launched")
    return browser, False


def _resolved_browser_for_idx(idx):
    if LAPTOP_BROWSER == "rotation":
        return ROTATION_BROWSERS[(idx - 1) % len(ROTATION_BROWSERS)]
    return LAPTOP_BROWSER


def _system_python():
    """Return a real Python interpreter path for venv/pip work.
    Inside the compiled .exe, sys.executable is the .exe itself,
    so fall back to a Python found on PATH."""
    if not getattr(sys, "frozen", False) and "__compiled__" not in globals():
        return sys.executable
    for _name in ("py", "python", "python3"):
        _found = shutil.which(_name)
        if _found:
            return _found
    return None


def _ensure_worker_python():
    """Return the fingerprint worker venv python, creating the venv
    with Playwright 1.62 on first use and healing an incomplete
    venv. None if setup fails."""
    _venv = BASE_DIR / "pw162-venv"
    if platform.system() == "Windows":
        _py = _venv / "Scripts" / "python.exe"
    else:
        _py = _venv / "bin" / "python"
    _req = Path(__file__).resolve().parent / "requirements.txt"
    _req_text = ""
    if _req.exists():
        try:
            _req_text = _req.read_text(encoding="utf-8")
        except Exception:
            _req_text = ""
    _deps_hash = hashlib.sha256(
        ("playwright==1.62.0\n" + _req_text).encode("utf-8")).hexdigest()
    _sentinel = _venv / ".deps_ok"
    if _py.exists():
        try:
            if _sentinel.read_text(encoding="utf-8").strip() == _deps_hash:
                return str(_py)
        except Exception:
            pass
    _sys_py = _system_python()
    if not _sys_py:
        log("[Worker] no Python found for the worker environment")
        return None
    log("[Worker] setting up fingerprint worker environment...")
    try:
        if not _py.exists():
            subprocess.run([_sys_py, "-m", "venv", str(_venv)],
                           check=True, capture_output=True, text=True)
        _pkgs = ["playwright==1.62.0"]
        for _line in _req_text.splitlines():
            _s = _line.strip()
            if (_s and not _s.startswith("#")
                    and not _s.lower().startswith("playwright")):
                _pkgs.append(_s)
        subprocess.run([str(_py), "-m", "pip", "install", "--quiet"] + _pkgs,
                       check=True, capture_output=True, text=True)
        _sentinel.write_text(_deps_hash, encoding="utf-8")
    except Exception as e:
        log(f"[Worker] environment setup failed ({e})")
        return None
    if _py.exists():
        log("[Worker] fingerprint worker environment ready")
        return str(_py)
    return None


def _spawn_worker(job, timeout=1800, extra_env=None):
    """Launch the Playwright 1.62 worker for one job dict and
    return its parsed WORKER_RESULT dict, or None. In the compiled
    exe the worker is the bundled fb_worker.exe (built with
    Playwright 1.62); from source it is the worker venv python
    running this script."""
    _script = Path(__file__).resolve()
    _compiled = getattr(sys, "frozen", False) or "__compiled__" in globals()
    if _compiled:
        _cmd = [str(Path(sys.executable).resolve().parent
                    / "worker" / "fb_worker.exe")]
    else:
        _py = _ensure_worker_python()
        if not _py:
            return None
        _cmd = [_py, str(_script)]
    _job_path = BASE_DIR / f"worker_job_{job.get('idx', job.get('task', 'mode'))}.json"
    _job_path.write_text(json.dumps(job), encoding="utf-8")
    _env = dict(os.environ)
    _env["FB_WORKER"] = "1"
    _env["FB_WORKER_JOB"] = str(_job_path)
    if extra_env:
        _env.update(extra_env)
    _result = None
    try:
        _proc = subprocess.Popen(
            _cmd,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=_env)
        _timer = threading.Timer(timeout, _proc.kill)
        _timer.daemon = True
        _timer.start()
        try:
            for _line in _proc.stdout:
                _line = _line.rstrip("\n")
                if _line.startswith("WORKER_RESULT "):
                    try:
                        _result = json.loads(_line[len("WORKER_RESULT "):])
                    except Exception:
                        pass
                elif _line.strip():
                    print(_line, flush=True)
        finally:
            _timer.cancel()
        _proc.wait()
    except Exception as e:
        log(f"  worker error: {e}")
    finally:
        try:
            _job_path.unlink()
        except Exception:
            pass
    return _result


def _worker_job_globals():
    return {
        "headed": HEADED,
        "contact_method": CONTACT_METHOD,
        "selected_country": SELECTED_COUNTRY,
        "location_country": LOCATION_COUNTRY,
        "two_fa_mode": TWO_FA_MODE,
        "gender_mode": GENDER_MODE,
        "page_create_mode": PAGE_CREATE_MODE,
        "mailgun_api_key": MAILGUN_API_KEY,
        "mailgun_domain": MAILGUN_DOMAIN,
    }


def _run_outlook_worker(idx, ident, password, recovery_email):
    """Run one Outlook creation in the Playwright 1.62 worker.
    Returns (email, password, note)."""
    _job = {
        "task": "outlook",
        "idx": idx,
        "ident": list(ident),
        "password": password,
        "recovery_email": recovery_email,
    }
    _job.update(_worker_job_globals())
    log(f"  outlook worker running account {idx} "
        "(separate Playwright 1.62 process)")
    _result = _spawn_worker(_job)
    if _result is None:
        return None, None, "worker-failed"
    return (_result.get("email"), _result.get("password"),
            _result.get("note", "worker-error"))


def _delegate_mode_to_worker(task, extra_env=None):
    """When fingerprint is the selected browser, run a whole mode
    (reviews/cookie/dp) in the Playwright 1.62 worker process.
    Returns True when the mode ran in the worker."""
    global LAPTOP_BROWSER
    if not LOCAL_MODE or os.environ.get("FB_WORKER") == "1":
        return False
    if not _BROWSER_CHOICE_DONE[0]:
        LAPTOP_BROWSER = get_browser_choice()
        _BROWSER_CHOICE_DONE[0] = True
    if LAPTOP_BROWSER != "fingerprint":
        return False
    _job = {"task": task}
    _job.update(_worker_job_globals())
    log(f"  {task}: running in fingerprint worker "
        "(separate Playwright 1.62 process)")
    _spawn_worker(_job, timeout=21600, extra_env=extra_env)
    return True


def _run_candidate_fingerprint_worker(idx, ident, api_key, number,
                                      sms_url, email, email_password,
                                      fb_password):
    """Run one candidate in the Playwright 1.62 worker process.
    Returns (uid, note)."""
    _job = {
        "task": "create",
        "idx": idx,
        "ident": list(ident),
        "api_key": api_key,
        "number": number,
        "sms_url": sms_url,
        "email": email,
        "email_password": email_password,
        "fb_password": fb_password,
        "contact_method": CONTACT_METHOD,
        "selected_country": SELECTED_COUNTRY,
        "location_country": LOCATION_COUNTRY,
        "two_fa_mode": TWO_FA_MODE,
        "gender_mode": GENDER_MODE,
        "page_create_mode": PAGE_CREATE_MODE,
        "headed": HEADED,
        "mailgun_api_key": MAILGUN_API_KEY,
        "mailgun_domain": MAILGUN_DOMAIN,
    }
    log(f"  fingerprint worker running candidate {idx} "
        "(separate Playwright 1.62 process)")
    _result = _spawn_worker(_job)
    if _result is None:
        return None, "worker-failed"
    if _result.get("note") == "tmailor-cap":
        raise TmailorCapHit("tmailor daily cap hit in fingerprint worker")
    return _result.get("uid"), _result.get("note", "worker-error")


def _worker_main():
    """Worker entry: run exactly one candidate from the job file."""
    global CONTACT_METHOD, SELECTED_COUNTRY, LOCATION_COUNTRY
    global TWO_FA_MODE, GENDER_MODE, PAGE_CREATE_MODE, HEADED, LAPTOP_BROWSER
    global MAILGUN_API_KEY, MAILGUN_DOMAIN
    _job = json.loads(Path(os.environ["FB_WORKER_JOB"]).read_text(
        encoding="utf-8"))
    CONTACT_METHOD = _job["contact_method"]
    SELECTED_COUNTRY = _job["selected_country"]
    LOCATION_COUNTRY = _job["location_country"]
    TWO_FA_MODE = _job["two_fa_mode"]
    GENDER_MODE = _job.get("gender_mode") or "random"
    PAGE_CREATE_MODE = _job["page_create_mode"]
    HEADED = bool(_job["headed"])
    LAPTOP_BROWSER = "fingerprint"
    _BROWSER_CHOICE_DONE[0] = True
    MAILGUN_API_KEY = _job.get("mailgun_api_key") or MAILGUN_API_KEY
    MAILGUN_DOMAIN = _job.get("mailgun_domain") or MAILGUN_DOMAIN
    _task = _job.get("task", "create")
    if _task == "outlook":
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as p:
                _email, _pw, _note = create_outlook_account(
                    p, _job["idx"], tuple(_job["ident"]),
                    _job.get("password"), _job.get("recovery_email"))
        except Exception as e:
            _email, _pw, _note = None, None, f"exception {e}"[:120]
        print("WORKER_RESULT " + json.dumps(
            {"email": _email, "password": _pw, "note": _note}),
            flush=True)
        return
    if _task in ("reviews", "cookie", "dp"):
        try:
            if _task == "reviews":
                run_reviews_mode()
            elif _task == "cookie":
                run_cookie_mode()
            else:
                run_dp_only()
            _note = "done"
        except Exception as e:
            _note = f"exception {e}"[:120]
        print("WORKER_RESULT " + json.dumps({"note": _note}),
              flush=True)
        return
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            uid, note = run_candidate(
                p, _job["idx"], tuple(_job["ident"]), _job["api_key"],
                number=_job["number"], sms_url=_job["sms_url"],
                email=_job["email"],
                email_password=_job["email_password"],
                fb_password=_job["fb_password"])
    except TmailorCapHit:
        uid, note = None, "tmailor-cap"
    except Exception as e:
        uid, note = None, f"exception {e}"[:120]
    print("WORKER_RESULT " + json.dumps({"uid": uid, "note": note}),
          flush=True)


STEALTH_ARGS = ["--disable-blink-features=AutomationControlled"]
_visible_browser = None
_visible_ctx = None


def _close_visible_chrome():
    global _visible_browser, _visible_ctx
    try:
        if _visible_ctx is not None:
            _visible_ctx.close()
    except Exception:
        pass
    try:
        if _visible_browser is not None:
            _visible_browser.close()
    except Exception:
        pass
    _visible_browser = None
    _visible_ctx = None
BASE_DIR = Path.home() / "fb-ec2"
PROFILES_DIR = BASE_DIR / "profiles"
OUT_FILE = BASE_DIR / "ec2_ids.txt"
GENDERS_FILE = BASE_DIR / "ec2_genders.txt"
EMAILS_FILE = BASE_DIR / "emails.txt"
OUTLOOK_ACCOUNTS_FILE = BASE_DIR / "outlook_accounts.txt"
OUTLOOK_PROFILES_DIR = BASE_DIR / "outlook_profiles"
OUTLOOK_DAILY_FILE = BASE_DIR / "outlook_daily.json"
OUTLOOK_UNLIMITED = 999
OUTLOOK_BLOCK_HOURS = 24
OUTLOOK_GAP_MIN_MINUTES = 60
OUTLOOK_GAP_MAX_MINUTES = 180
OUTLOOK_RECOVERY_DOMAINS = ("outlook.com", "hotmail.com", "live.com")
PROGRESS = BASE_DIR / "progress.log"
KEY_FILE = Path.home() / ".tmailor_api_key"

DRIVER_VERSION = "3.0.6"

FB_SIGNUP_URLS = [
    "https://www.facebook.com/reg/",
    "https://www.facebook.com/r.php",
    "https://www.facebook.com/",
]

IN_MALE_FIRST = [
    "Aarav", "Rohan", "Vikram", "Aditya", "Kabir", "Arjun", "Rahul",
    "Sanjay", "Deepak", "Suresh", "Faisal", "Gaurav", "Siddharth",
    "Abhay", "Abhishek", "Adarsh", "Ajay", "Akash", "Alok", "Anand",
    "Anmol", "Ansh", "Anurag", "Deepesh", "Dinesh", "Hemant",
    "Jayesh", "Neil", "Om", "Dev", "Yash", "Karan", "Varun",
    "Nikhil", "Manav", "Aryan", "Vihaan", "Arnav", "Ayaan", "Dhruv",
    "Ishaan", "Krish", "Nakul", "Pranav", "Raj", "Sahil", "Sameer",
    "Tarun", "Uday", "Vikas", "Vivek", "Zaid", "Farhan", "Imran",
    "Kunal", "Mohit", "Nitin", "Pankaj", "Ritesh", "Rohit", "Sachin",
    "Sagar", "Shyam", "Tejas", "Vishal", "Yuvraj", "Aman", "Chetan",
    "Harsh", "Lalit",
    "Reyansh", "Advik", "Shaurya", "Veer", "Rudra", "Aarush",
    "Atharv", "Daksh", "Parth", "Vivaan",
]
IN_FEMALE_FIRST = [
    "Ananya", "Priya", "Kavya", "Diya", "Sana", "Meera", "Aisha",
    "Riya", "Nisha", "Simran", "Tanvi", "Shreya", "Ritika", "Ayesha",
    "Fatima", "Mariam", "Noor", "Hina", "Amina", "Saba", "Mahnoor",
    "Ira", "Navya", "Tanya", "Naina", "Sanya", "Jiya", "Nia", "Avni",
    "Pari", "Aanya", "Zara", "Lara", "Ishita", "Elina", "Tara",
    "Anaya", "Sofia", "Kiara", "Amara", "Aditi", "Anjali", "Bhavna",
    "Divya", "Gauri", "Jyoti", "Kajal", "Lakshmi", "Madhuri", "Neha",
    "Pooja", "Radha", "Shilpa", "Sneha", "Uma", "Vandana", "Vidya",
    "Anita", "Chitra", "Deepa", "Geeta", "Harini", "Kamala", "Lalita",
    "Manju", "Nandini", "Preeti", "Rekha", "Sunita", "Meena",
    "Anika", "Myra", "Sara", "Aadhya", "Trisha", "Aarohi",
    "Prisha", "Rhea", "Ishani", "Saanvi",
]
IN_SURNAMES = [
    "Sharma", "Verma", "Patel", "Gupta", "Mehta", "Iyer", "Nair",
    "Reddy", "Rao", "Kapoor", "Malhotra", "Singh", "Das", "Khan",
    "Dutta", "Chopra", "Bhatt", "Joshi", "Yadav", "Mishra",
    "Mukherjee", "Pandey", "Prasad", "Rana", "Rathore", "Roy",
    "Sethi", "Awasthi", "Bagchi", "Banerjee", "Bhasin", "Bisht",
    "Chandra", "Choudhury", "Dwivedi", "Gandhi", "Mehra", "Mittal",
    "Rajput", "Saini", "Acharya", "Pillai", "Chawla", "Jain", "Jha",
    "Kaul", "Kohli", "Ali", "Shah", "Desai", "Trivedi", "Kulkarni",
    "Bhattacharya", "Chatterjee", "Agarwal", "Bose", "Ghosh", "Saxena",
    "Tiwari", "Dubey", "Nanda", "Qureshi", "Menon", "Oberoi",
    "Khanna", "Sood", "Fernandez", "D'Souza", "Pereira", "Shetty",
    "Hegde", "Costa", "Bhat", "Naik", "Pai", "Kamath", "Sinha",
    "Tripathi", "Shukla", "Arora", "Kaur", "Bhatnagar", "Agrawal",
    "Vohra", "Chadha", "Sehgal", "Grover", "Khurana", "Bedi", "Dhawan",
    "Chauhan", "Thakur", "Gill", "Sandhu", "Dhillon", "Bajwa",
    "Bhatia", "Malik", "Siddiqui", "Ansari",
]
US_MALE_FIRST = [
    "James", "John", "Michael", "David", "Robert", "William",
    "Richard", "Joseph", "Thomas", "Charles", "Daniel", "Matthew",
    "Anthony", "Mark", "Donald", "Steven", "Paul", "Andrew",
    "Joshua", "Kevin", "Brian", "George", "Edward", "Ronald",
    "Timothy", "Christopher", "Ryan", "Jason", "Justin", "Brandon",
    "Adam", "Nathan", "Eric", "Jonathan", "Stephen", "Kyle", "Sean",
    "Aaron", "Patrick", "Jeffrey", "Benjamin", "Samuel", "Gregory",
    "Alexander", "Frank", "Raymond", "Jack", "Dennis", "Jerry",
    "Tyler", "Jose", "Henry", "Douglas", "Peter", "Ethan", "Noah",
    "Lucas", "Mason", "Logan", "Jacob", "Liam", "Owen", "Caleb",
    "Dylan", "Christian",
    "Elijah", "Mateo", "Ezra", "Asher", "Levi", "Wyatt", "Julian",
    "Grayson", "Isaac", "Jayden",
]
US_FEMALE_FIRST = [
    "Mary", "Patricia", "Jennifer", "Linda", "Elizabeth", "Barbara",
    "Susan", "Jessica", "Sarah", "Karen", "Nancy", "Lisa", "Betty",
    "Margaret", "Sandra", "Ashley", "Kimberly", "Emily", "Michelle",
    "Dorothy", "Amanda", "Deborah", "Stephanie", "Rebecca", "Laura",
    "Emma", "Olivia", "Sophia", "Ava", "Isabella", "Mia", "Charlotte",
    "Amelia", "Harper", "Evelyn", "Abigail", "Ella", "Scarlett",
    "Grace", "Chloe", "Victoria", "Madison", "Eleanor", "Luna",
    "Penelope", "Layla", "Riley", "Zoey", "Nora", "Lily", "Hannah",
    "Anna", "Natalie", "Leah", "Zoe", "Stella", "Hazel", "Violet",
    "Aurora", "Savannah", "Audrey", "Brooklyn", "Bella", "Claire",
    "Samantha",
    "Aria", "Ellie", "Camila", "Elena", "Eva", "Maya", "Athena",
    "Isla", "Freya", "Jade",
]
US_SURNAMES = [
    "Smith", "Johnson", "Brown", "Wilson", "Jones", "Garcia",
    "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez",
    "Gonzalez", "Anderson", "Thomas", "Taylor", "Moore", "Jackson",
    "Martin", "Thompson", "White", "Harris", "Clark", "Lewis",
    "Walker", "Lee", "Perez", "Sanchez", "Ramirez", "Robinson",
    "Young", "Allen", "King", "Wright", "Scott", "Torres", "Nguyen",
    "Hill", "Flores", "Green", "Adams", "Nelson", "Baker", "Hall",
    "Rivera", "Campbell", "Mitchell", "Carter", "Roberts", "Gomez",
    "Phillips", "Evans", "Turner", "Diaz", "Parker", "Cruz",
    "Edwards", "Collins", "Reyes", "Stewart", "Morris", "Morales",
    "Murphy", "Cook", "Rogers", "Gutierrez", "Ortiz", "Morgan",
    "Cooper", "Peterson", "Bailey", "Reed", "Kelly", "Howard",
    "Ramos", "Kim", "Cox", "Ward", "Richardson", "Watson", "Brooks",
    "Chavez", "Wood", "James", "Bennett",
    "Hughes", "Price", "Barnes", "Fisher", "Simmons", "Patterson",
    "Butler", "Henderson", "Coleman", "Sullivan",
]
UK_MALE_FIRST = [
    "Oliver", "George", "Harry", "Jack", "Jacob", "Charlie", "Thomas",
    "James", "William", "Daniel", "Matthew", "Joseph", "Samuel",
    "Benjamin", "Alexander", "Henry", "Leo", "Freddie", "Archie",
    "Joshua", "Luke", "Ethan", "Ryan", "Callum", "Aaron", "Alfie",
    "Arthur", "Theo", "Oscar", "Noah", "Reuben", "Edward", "Finley",
    "Hugo", "Max", "Isaac", "Toby", "Elliot", "Louis", "Nathan",
    "Gabriel", "Dylan", "Sebastian", "Felix", "Jude", "Rowan",
    "Rory", "Angus", "Hamish", "Ewan", "Fraser", "Alistair",
    "Duncan", "Cameron", "Connor", "Liam", "Owen", "Rhys", "Gareth",
    "Emrys", "Morgan", "Declan", "Patrick", "Sean", "Finn",
    "Arlo", "Jasper", "Otto", "Ralph", "Stanley", "Reggie",
    "Teddy", "Barnaby", "Rupert", "Monty",
]
UK_FEMALE_FIRST = [
    "Amelia", "Olivia", "Isla", "Ava", "Emily", "Grace", "Sophie",
    "Ella", "Mia", "Freya", "Ivy", "Charlotte", "Evie", "Daisy",
    "Florence", "Alice", "Elsie", "Poppy", "Matilda", "Phoebe",
    "Imogen", "Ruby", "Eleanor", "Beatrice", "Harriet", "Willow",
    "Esme", "Maisie", "Lottie", "Millie", "Rosie", "Tilly", "Betsy",
    "Cora", "Edith", "Mabel", "Nellie", "Pearl", "Rosa", "Sadie",
    "Vera", "Willa", "Ada", "Agnes", "Clara", "Flora", "Hazel",
    "Iris", "June", "Kitty", "Lillian", "Olive", "Rose", "Sylvia",
    "Violet", "Abigail", "Bethany", "Chloe", "Danielle", "Emma",
    "Francesca", "Gemma", "Hannah", "Jasmine", "Katrina",
    "Arabella", "Ottilie", "Beatrix", "Clementine", "Delilah",
    "Eliza", "Josephine", "Penelope", "Tabitha", "Verity",
]
UK_SURNAMES = [
    "Smith", "Jones", "Taylor", "Brown", "Wilson", "Davies", "Evans",
    "Thomas", "Roberts", "Walker", "Wright", "Thompson", "White",
    "Harris", "Martin", "Clark", "Robinson", "Lewis", "Young",
    "King", "Scott", "Green", "Adams", "Baker", "Hill", "Turner",
    "Parker", "Collins", "Edwards", "Stewart", "Morris", "Cook",
    "Rogers", "Morgan", "Cooper", "Bailey", "Reed", "Kelly",
    "Howard", "Cox", "Ward", "Richardson", "Watson", "Brooks",
    "Wood", "James", "Bennett", "Gray", "Hughes", "Price", "Sanders",
    "Myers", "Long", "Ross", "Foster", "Powell", "Jenkins", "Perry",
    "Russell", "Sullivan", "Bell", "Coleman", "Butler", "Henderson",
    "Barnes", "Fisher", "Simmons", "Patterson", "Hunt", "Palmer",
    "Holmes", "Mills", "Grant", "Dunn", "Lloyd", "Marshall",
    "Harrison", "Fletcher", "Webb", "Rose",
    "Barker", "Chapman", "Harvey", "Carter", "Gibson", "Murray",
    "Wallace", "Reid", "Hamilton", "Kerr",
]

_NAME_PARTS = {
    "IN": (IN_MALE_FIRST, IN_FEMALE_FIRST, IN_SURNAMES),
    "US": (US_MALE_FIRST, US_FEMALE_FIRST, US_SURNAMES),
    "UK": (UK_MALE_FIRST, UK_FEMALE_FIRST, UK_SURNAMES),
}
_NAME_PARTS_LOWER = {
    c: (frozenset(n.lower() for n in m),
        frozenset(n.lower() for n in f))
    for c, (m, f, _s) in _NAME_PARTS.items()
}
_GENDER_MALE_EXTRA = frozenset(frozenset({'fahad', 'haroon', 'bilal', 'ali', 'anil', 'farhan', 'rudra', 'muneeb', 'advik', 'huzaifa', 'sanjay', 'ankur', 'naveen', 'sameer', 'sourav', 'manish', 'varun', 'deepak', 'junaid', 'akash', 'nitin', 'hamza', 'amit', 'rishabh', 'yash', 'adeel', 'kashif', 'vikram', 'prateek', 'yousuf', 'aamir', 'nikhil', 'rashid', 'shabbir', 'khalid', 'sahil', 'siddharth', 'shubham', 'tanveer', 'parth', 'aryan', 'adnan', 'irfan', 'usman', 'reyansh', 'umair', 'rohit', 'kamran', 'karan', 'vivek', 'maaz', 'suresh', 'harsh', 'zeeshan', 'dhruv', 'ramesh', 'saad', 'anas', 'kartik', 'waqar', 'rayan', 'shayan', 'arsalan', 'arham', 'aditya', 'asad', 'yuvraj', 'ayan', 'hammad', 'ankit', 'danish', 'ashish', 'tariq', 'rehan', 'laksh', 'talha', 'hemant', 'ibrahim', 'vikas', 'piyush', 'kunal', 'sajid', 'zafar', 'dawood', 'rizwan', 'ayush', 'yusuf', 'omar', 'shahid', 'qasim', 'rohan', 'vishal', 'devansh', 'shafqat', 'krish', 'amir', 'mohit', 'afnan', 'salman', 'arun', 'raj', 'rajesh', 'pervez', 'nadeem', 'javed', 'ashok', 'gaurav', 'vijay', 'ishaan', 'ahmed', 'jatin', 'faisal', 'pankaj', 'ravi', 'musa', 'waqas', 'zaid', 'raza', 'kabir', 'hassan', 'rakesh', 'aman', 'osama', 'nasir', 'zain', 'manoj', 'abhishek', 'dev', 'imran', 'veer', 'arjun'}))
_GENDER_FEMALE_EXTRA = frozenset(frozenset({'pooja', 'vidya', 'olivia', 'samantha', 'maya', 'isabella', 'aurora', 'nora', 'pamela', 'joan', 'elizabeth', 'cynthia', 'rachel', 'jean', 'heather', 'janice', 'dua', 'megan', 'amina', 'gloria', 'penelope', 'rosa', 'evelyn', 'caroline', 'shreya', 'regina', 'virginia', 'madison', 'amber', 'amna', 'joyce', 'mahnoor', 'betty', 'linda', 'tina', 'sonal', 'nicole', 'anjali', 'natasha', 'jessica', 'kathryn', 'naomi', 'ayesha', 'anika', 'lakshmi', 'hazel', 'ritu', 'amara', 'neha', 'carol', 'ruby', 'patricia', 'naina', 'kimberly', 'susan', 'diana', 'vandana', 'arpita', 'ankita', 'nova', 'everly', 'andrea', 'wanda', 'karen', 'zoe', 'aria', 'ella', 'kennedy', 'amanda', 'maria', 'tanvi', 'audrey', 'wendy', 'charlotte', 'alice', 'kavya', 'riya', 'allison', 'claire', 'mia', 'emilia', 'margaret', 'jaya', 'helen', 'scarlett', 'khushi', 'fatima', 'alia', 'minahil', 'janet', 'veronica', 'gauri', 'avni', 'ashley', 'paisley', 'kelly', 'shazia', 'aaliyah', 'sharon', 'hina', 'breanna', 'donna', 'kayla', 'anna', 'anaya', 'sandra', 'sara', 'areeba', 'layla', 'emily', 'hira', 'simran', 'dorothy', 'nidhi', 'michelle', 'denise', 'noor', 'sakshi', 'kathy', 'erin', 'nisha', 'judy', 'tiffany', 'rabia', 'savannah', 'maryam', 'norma', 'adriana', 'sarah', 'yvonne', 'vanessa', 'elena', 'hannah', 'judith', 'amelia', 'iqra', 'meera', 'marie', 'laura', 'lynn', 'ruth', 'stephanie', 'paula', 'violet', 'anita', 'melissa', 'nadia', 'diane', 'julie', 'brooklyn', 'jacqueline', 'genesis', 'skylar', 'doris', 'riley', 'camila', 'mary', 'kriti', 'harper', 'sophia', 'chloe', 'julia', 'ishita', 'farah', 'elina', 'laila', 'amy', 'lisa', 'huda', 'aisha', 'lily', 'catherine', 'lucy', 'lauren', 'divya', 'emma', 'rhonda', 'zoya', 'madhuri', 'bella', 'angela', 'luna', 'valerie', 'nitya', 'victoria', 'rebecca', 'ava', 'brittany', 'saba', 'gianna', 'danielle', 'kristin', 'grace', 'frances', 'katherine', 'theresa', 'warda', 'rita', 'jennifer', 'lori', 'martha', 'teresa', 'eman', 'shirley', 'brenda', 'alina', 'christina', 'nancy', 'asha', 'zara', 'rose', 'deborah', 'eliana', 'barbara', 'bhavna'}))


def _name_parts_for_country():
    if SELECTED_COUNTRY == "US":
        return _NAME_PARTS["US"]
    if SELECTED_COUNTRY in ("UK", "EU", "AU"):
        return _NAME_PARTS["UK"]
    return _NAME_PARTS["IN"]


def _name_space_size():
    m, f, s = _name_parts_for_country()
    return (len(m) + len(f)) * len(s)

BLOCKED_NAMES = {"king", "queen", "love", "kingdom", "prince", "princess",
                 "angel", "devil", "baby", "sweet", "cute", "hot", "sexy",
                 "star", "moon", "sun", "dark", "light", "dragon", "tiger",
                 "lion", "wolf", "boss", "admin", "test", "demo", "user",
                 "facebook", "fb", "meta", "official", "real", "fake"}


def gender_from_first_name(first_name):
    name = (first_name or "").strip().lower()
    if not name:
        return None
    for _c in (SELECTED_COUNTRY, "IN", "US", "UK"):
        _m, _f = _NAME_PARTS_LOWER.get(_c, (frozenset(), frozenset()))
        if name in _m:
            return "M"
        if name in _f:
            return "F"
    if name in _GENDER_MALE_EXTRA:
        return "M"
    if name in _GENDER_FEMALE_EXTRA:
        return "F"
    return None


def resolve_gender(first, gender):
    if gender:
        g = str(gender).strip()
        if g in ("M", "F"):
            return g
        if g.lower().startswith("f"):
            return "F"
        if g.lower().startswith("m"):
            return "M"
        return gender
    return "F" if gender_from_first_name(first) == "F" else "M"



_REAL_CHROME_VERSION = None
_REAL_CHROME_BINARY_USED = None
_REAL_CHROME_VERSION_BY_BINARY = {}


def _chrome_binary_candidates():
    _cands = []
    if platform.system() == "Windows":
        _cands += [shutil.which("chrome"),
                   shutil.which("chrome.exe"),
                   shutil.which("google-chrome"),
                   shutil.which("google-chrome-stable"),
                   shutil.which("chromium"),
                   shutil.which("chromium.exe")]
        for _base in (os.environ.get("ProgramFiles"),
                      os.environ.get("ProgramFiles(x86)"),
                      os.environ.get("LOCALAPPDATA")):
            if _base:
                _cands.append(str(Path(_base) / "Google" / "Chrome" /
                                  "Application" / "chrome.exe"))
        _local = os.environ.get("LOCALAPPDATA")
        if _local:
            _cands.append(str(Path(_local) / "Chromium" / "Application" /
                              "chrome.exe"))
        try:
            _pw = sorted(Path.home().glob(
                "AppData/Local/ms-playwright/chromium-*/chrome-win/chrome.exe"),
                reverse=True)
            _cands += [str(_p) for _p in _pw]
        except Exception:
            pass
        return [c for c in _cands if c]
    _lap_chromium = LOCAL_MODE and LAPTOP_BROWSER == "chromium"
    if _lap_chromium:
        _cands += [shutil.which("chromium"),
                   shutil.which("chromium-browser"),
                   shutil.which("chromium-browser-stable")]
    _cands += [shutil.which("google-chrome"),
               shutil.which("google-chrome-stable"),
               "/usr/bin/google-chrome"]
    if not _lap_chromium:
        _cands += [shutil.which("chromium"),
                   shutil.which("chromium-browser")]
    try:
        _pw = sorted(Path.home().glob(
            ".cache/ms-playwright/chromium-*/chrome-linux*/chrome"),
            reverse=True)
        _cands += [str(_p) for _p in _pw]
    except Exception:
        pass
    return [c for c in _cands if c]


def _read_chrome_version(binary):
    try:
        _out = subprocess.run([binary, "--version"], capture_output=True,
                              text=True, timeout=10).stdout.strip()
        _m = re.search(r"(\d+\.\d+\.\d+\.\d+)", _out)
        return _m.group(1) if _m else None
    except Exception:
        return None


def _real_chrome_version(binary=None):
    global _REAL_CHROME_VERSION, _REAL_CHROME_BINARY_USED
    if binary:
        if binary in _REAL_CHROME_VERSION_BY_BINARY:
            return _REAL_CHROME_VERSION_BY_BINARY[binary]
        _ver = _read_chrome_version(binary)
        if _ver:
            _REAL_CHROME_VERSION_BY_BINARY[binary] = _ver
            _REAL_CHROME_BINARY_USED = binary
        return _ver
    if _REAL_CHROME_VERSION:
        return _REAL_CHROME_VERSION
    for _bin in _chrome_binary_candidates():
        _ver = _read_chrome_version(_bin)
        if _ver:
            _REAL_CHROME_VERSION = _ver
            _REAL_CHROME_BINARY_USED = _bin
            return _ver
    return None


def _real_chrome_ua(binary=None):
    ver = _real_chrome_version(binary)
    if not ver:
        return None
    _sys = platform.system()
    if _sys == "Darwin":
        _plat = "Macintosh; Intel Mac OS X 10_15_7"
    elif _sys == "Windows":
        _plat = "Windows NT 10.0; Win64; x64"
    else:
        _plat = f"X11; Linux {platform.machine()}"
    return (f"Mozilla/5.0 ({_plat}) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{ver} Safari/537.36")


_CHROME_VERSIONS = [
    (120, "120.0.6099.109",
     "https://storage.googleapis.com/chrome-for-testing-public/120.0.6099.109/linux64/chrome-linux64.zip",
     "https://storage.googleapis.com/chrome-for-testing-public/120.0.6099.109/win64/chrome-win64.zip"),
    (131, "131.0.6778.264",
     "https://storage.googleapis.com/chrome-for-testing-public/131.0.6778.264/linux64/chrome-linux64.zip",
     "https://storage.googleapis.com/chrome-for-testing-public/131.0.6778.264/win64/chrome-win64.zip"),
    (140, "140.0.7339.207",
     "https://storage.googleapis.com/chrome-for-testing-public/140.0.7339.207/linux64/chrome-linux64.zip",
     "https://storage.googleapis.com/chrome-for-testing-public/140.0.7339.207/win64/chrome-win64.zip"),
    (150, "150.0.7871.124",
     "https://storage.googleapis.com/chrome-for-testing-public/150.0.7871.124/linux64/chrome-linux64.zip",
     "https://storage.googleapis.com/chrome-for-testing-public/150.0.7871.124/win64/chrome-win64.zip"),
    (156, "156.0.8078.80",
     "https://storage.googleapis.com/chrome-for-testing-public/156.0.8078.80/linux64/chrome-linux64.zip",
     "https://storage.googleapis.com/chrome-for-testing-public/156.0.8078.80/win64/chrome-win64.zip"),
]
_CHROME_VERSIONS_DIR = "/opt/chrome-versions"


def _chrome_versions_dir():
    _env = os.environ.get("FB_CHROME_VERSIONS_ROOT", "").strip()
    if _env:
        return _env
    if platform.system() == "Windows":
        return r"C:\chrome-versions"
    return _CHROME_VERSIONS_DIR


def _default_chrome_binary():
    if platform.system() == "Windows":
        for _c in _chrome_binary_candidates():
            if _binary_usable(_c):
                return _c
        return None
    return shutil.which("google-chrome") or "/usr/bin/google-chrome"


def _chrome_rotation_binaries():
    _env = os.environ.get("FB_CHROME_VERSIONS", "").strip()
    if _env:
        _paths = [p.strip() for p in _env.split(",") if p.strip()]
        if _paths:
            return _paths
    _name = "chrome.exe" if platform.system() == "Windows" else "chrome"
    return [str(Path(_chrome_versions_dir()) / str(_major) / _name)
            for _major, _ver, _url, _win_url in _CHROME_VERSIONS]


def _binary_usable(path):
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def _chrome_major_of(binary):
    _ver = _real_chrome_version(binary)
    if not _ver:
        return None
    try:
        return int(_ver.split(".")[0])
    except Exception:
        return None


def _chrome_binary_for_index(idx):
    _paths = _chrome_rotation_binaries()
    _binary = _paths[(idx - 1) % len(_paths)] if _paths else None
    if _binary_usable(_binary):
        return _binary, _chrome_major_of(_binary)
    _fallback = _default_chrome_binary()
    log(f"  WARNING: Chrome version binary missing/not executable: "
        f"{_binary} — falling back to system Chrome {_fallback} "
        f"for candidate {idx} (no fake UA; install the versioned "
        f"binaries under {_chrome_versions_dir()})")
    return _fallback, _chrome_major_of(_fallback)


def _launch_headless_candidate_browser(p, device):
    _binary = device.get("chrome_binary") or _default_chrome_binary()
    return p.chromium.launch(
        executable_path=_binary,
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"] + STEALTH_ARGS,
    )


def _launch_headed_no_cdp(p, win_profile, device):
    _launch_kwargs = {
        "headless": False,
        "args": ["--no-sandbox", "--disable-dev-shm-usage",
                 "--display=:99", "--window-size=1940,1200",
                 "--no-first-run", "--no-default-browser-check"] + STEALTH_ARGS,
    }
    _binary = device.get("chrome_binary")
    if _binary:
        _launch_kwargs["executable_path"] = _binary
    else:
        _launch_kwargs["channel"] = "chrome"
    return p.chromium.launch_persistent_context(
        str(win_profile), **_launch_kwargs,
        **_device_context_kwargs(device))



VIEWPORTS = [
    {"width": 1366, "height": 768},
    {"width": 1920, "height": 1080},
    {"width": 1440, "height": 900},
    {"width": 1536, "height": 864},
    {"width": 1280, "height": 720},
]


SELECTED_COUNTRY = "IN"
LOCATION_COUNTRY = "IN"

_COUNTRIES = {
    "IN": "India",
    "US": "USA",
    "UK": "UK",
    "EU": "Europe",
    "AU": "Australia",
    "SG": "Singapore",
}

_FB_COUNTRY_ALIASES = {
    "in": "IN", "india": "IN",
    "us": "US", "usa": "US", "america": "US", "united states": "US",
    "uk": "UK", "britain": "UK", "great britain": "UK", "england": "UK",
    "eu": "EU", "europe": "EU",
    "au": "AU", "australia": "AU",
    "sg": "SG", "singapore": "SG",
}



_COUNTRY_CITIES = {
    "US": [("New York", 40.7128, -74.0060, "America/New_York"),
           ("Los Angeles", 34.0522, -118.2437, "America/Los_Angeles"),
           ("Chicago", 41.8781, -87.6298, "America/Chicago"),
           ("Houston", 29.7604, -95.3698, "America/Chicago"),
           ("Phoenix", 33.4484, -112.0740, "America/Phoenix"),
           ("San Francisco", 37.7749, -122.4194, "America/Los_Angeles"),
           ("Seattle", 47.6062, -122.3321, "America/Los_Angeles"),
           ("Boston", 42.3601, -71.0589, "America/New_York"),
           ("Miami", 25.7617, -80.1918, "America/New_York"),
           ("Denver", 39.7392, -104.9903, "America/Denver"),
           ("Atlanta", 33.7490, -84.3880, "America/New_York"),
           ("Dallas", 32.7767, -96.7970, "America/Chicago"),
           ("Philadelphia", 39.9526, -75.1652, "America/New_York"),
           ("San Antonio", 29.4241, -98.4936, "America/Chicago"),
           ("San Diego", 32.7157, -117.1611, "America/Los_Angeles"),
           ("San Jose", 37.3382, -121.8863, "America/Los_Angeles"),
           ("Austin", 30.2672, -97.7431, "America/Chicago"),
           ("Jacksonville", 30.3322, -81.6557, "America/New_York"),
           ("Fort Worth", 32.7555, -97.3308, "America/Chicago"),
           ("Columbus", 39.9612, -82.9988, "America/New_York"),
           ("Charlotte", 35.2271, -80.8431, "America/New_York"),
           ("Indianapolis", 39.7684, -86.1581, "America/New_York"),
           ("Nashville", 36.1627, -86.7816, "America/Chicago"),
           ("Portland", 45.5152, -122.6784, "America/Los_Angeles"),
           ("Las Vegas", 36.1699, -115.1398, "America/Los_Angeles"),
           ("Memphis", 35.1495, -90.0490, "America/Chicago"),
           ("Louisville", 38.2527, -85.7585, "America/New_York"),
           ("Baltimore", 39.2904, -76.6122, "America/New_York"),
           ("Milwaukee", 43.0389, -87.9065, "America/Chicago"),
           ("Albuquerque", 35.0844, -106.6504, "America/Denver"),
           ("Tucson", 32.2217, -110.9265, "America/Phoenix"),
           ("Sacramento", 38.5816, -121.4944, "America/Los_Angeles"),
           ("Kansas City", 39.0997, -94.5786, "America/Chicago"),
           ("Detroit", 42.3314, -83.0458, "America/New_York"),
           ("Minneapolis", 44.9778, -93.2650, "America/Chicago"),
           ("Tampa", 27.9506, -82.4572, "America/New_York"),
           ("New Orleans", 29.9511, -90.0715, "America/Chicago"),
           ("Cleveland", 41.4993, -81.6944, "America/New_York"),
           ("Pittsburgh", 40.4406, -79.9959, "America/New_York"),
           ("Cincinnati", 39.1031, -84.5120, "America/New_York"),
           ("St. Louis", 38.6270, -90.1994, "America/Chicago"),
           ("Orlando", 28.5383, -81.3792, "America/New_York"),
           ("Salt Lake City", 40.7608, -111.8910, "America/Denver"),
           ("Raleigh", 35.7796, -78.6382, "America/New_York"),
           ("Richmond", 37.5407, -77.4360, "America/New_York"),
           ("Buffalo", 42.8864, -78.8784, "America/New_York"),
           ("Hartford", 41.7658, -72.6734, "America/New_York"),
           ("Providence", 41.8240, -71.4128, "America/New_York"),
           ("Honolulu", 21.3069, -157.8583, "Pacific/Honolulu"),
           ("Anchorage", 61.2181, -149.9003, "America/Anchorage"),
           ("Boise", 43.6150, -116.2023, "America/Denver"),
           ("Reno", 39.5296, -119.8138, "America/Los_Angeles"),
           ("Spokane", 47.6588, -117.4260, "America/Los_Angeles"),
           ("Fresno", 36.7378, -119.7871, "America/Los_Angeles"),
           ("Mesa", 33.4152, -111.8315, "America/Phoenix"),
           ("Oklahoma City", 35.4676, -97.5164, "America/Chicago"),
           ("El Paso", 31.7619, -106.4850, "America/Denver"),
           ("Omaha", 41.2565, -95.9345, "America/Chicago"),
           ("Tulsa", 36.1540, -95.9928, "America/Chicago"),
           ("Baton Rouge", 30.4515, -91.1871, "America/Chicago"),
           ("Little Rock", 34.7465, -92.2896, "America/Chicago"),
           ("Birmingham", 33.5207, -86.8025, "America/Chicago")],
    "UK": [("London", 51.5074, -0.1278, "Europe/London"),
           ("Birmingham", 52.4862, -1.8904, "Europe/London"),
           ("Manchester", 53.4808, -2.2426, "Europe/London"),
           ("Leeds", 53.8008, -1.5491, "Europe/London"),
           ("Glasgow", 55.8642, -4.2518, "Europe/London"),
           ("Edinburgh", 55.9533, -3.1883, "Europe/London"),
           ("Liverpool", 53.4084, -2.9916, "Europe/London"),
           ("Bristol", 51.4545, -2.5879, "Europe/London"),
           ("Sheffield", 53.3811, -1.4701, "Europe/London"),
           ("Newcastle", 54.9781, -1.6178, "Europe/London"),
           ("Cardiff", 51.4816, -3.1791, "Europe/London"),
           ("Belfast", 54.5973, -5.9301, "Europe/London"),
           ("Leicester", 52.6369, -1.1398, "Europe/London"),
           ("Coventry", 52.4068, -1.5197, "Europe/London"),
           ("Nottingham", 52.9548, -1.1581, "Europe/London"),
           ("York", 53.9590, -1.0815, "Europe/London"),
           ("Oxford", 51.7520, -1.2577, "Europe/London"),
           ("Cambridge", 52.2053, 0.1218, "Europe/London"),
           ("Brighton", 50.8225, -0.1372, "Europe/London"),
           ("Southampton", 50.9039, -1.4043, "Europe/London"),
           ("Plymouth", 50.3755, -4.1427, "Europe/London"),
           ("Aberdeen", 57.1497, -2.0943, "Europe/London"),
           ("Dundee", 56.4620, -2.9707, "Europe/London"),
           ("Swansea", 51.6214, -3.9436, "Europe/London"),
           ("Reading", 51.4543, -0.9781, "Europe/London"),
           ("Derby", 52.9225, -1.4780, "Europe/London"),
           ("Stoke-on-Trent", 53.0027, -2.1794, "Europe/London"),
           ("Sunderland", 54.9069, -1.3838, "Europe/London"),
           ("Portsmouth", 50.7989, -1.0912, "Europe/London"),
           ("Norwich", 52.6309, 1.2974, "Europe/London"),
           ("Exeter", 50.7184, -3.5339, "Europe/London"),
           ("Bath", 51.3758, -2.3599, "Europe/London")],
    "IN": [("Mumbai", 19.0760, 72.8777, "Asia/Kolkata"),
           ("Delhi", 28.6139, 77.2090, "Asia/Kolkata"),
           ("Bengaluru", 12.9716, 77.5946, "Asia/Kolkata"),
           ("Chennai", 13.0827, 80.2707, "Asia/Kolkata"),
           ("Kolkata", 22.5726, 88.3639, "Asia/Kolkata"),
           ("Hyderabad", 17.3850, 78.4867, "Asia/Kolkata"),
           ("Pune", 18.5204, 73.8567, "Asia/Kolkata"),
           ("Ahmedabad", 23.0225, 72.5714, "Asia/Kolkata"),
           ("Jaipur", 26.9124, 75.7873, "Asia/Kolkata"),
           ("Lucknow", 26.8467, 80.9462, "Asia/Kolkata"),
           ("Kanpur", 26.4499, 80.3319, "Asia/Kolkata"),
           ("Nagpur", 21.1458, 79.0882, "Asia/Kolkata"),
           ("Indore", 22.7196, 75.8577, "Asia/Kolkata"),
           ("Bhopal", 23.2599, 77.4126, "Asia/Kolkata"),
           ("Patna", 25.5941, 85.1376, "Asia/Kolkata"),
           ("Surat", 21.1702, 72.8311, "Asia/Kolkata"),
           ("Vadodara", 22.3072, 73.1812, "Asia/Kolkata"),
           ("Coimbatore", 11.0168, 76.9558, "Asia/Kolkata"),
           ("Kochi", 9.9312, 76.2673, "Asia/Kolkata"),
           ("Chandigarh", 30.7333, 76.7794, "Asia/Kolkata"),
           ("Amritsar", 31.6340, 74.8723, "Asia/Kolkata"),
           ("Ludhiana", 30.9010, 75.8573, "Asia/Kolkata"),
           ("Varanasi", 25.3176, 82.9739, "Asia/Kolkata"),
           ("Agra", 27.1767, 78.0081, "Asia/Kolkata"),
           ("Meerut", 28.9845, 77.7064, "Asia/Kolkata"),
           ("Nashik", 19.9975, 73.7898, "Asia/Kolkata"),
           ("Aurangabad", 19.8762, 75.3433, "Asia/Kolkata"),
           ("Mysuru", 12.2958, 76.6394, "Asia/Kolkata"),
           ("Thiruvananthapuram", 8.5241, 76.9366, "Asia/Kolkata"),
           ("Guwahati", 26.1445, 91.7362, "Asia/Kolkata"),
           ("Dehradun", 30.3165, 78.0322, "Asia/Kolkata"),
           ("Jodhpur", 26.2389, 73.0243, "Asia/Kolkata"),
           ("Udaipur", 24.5854, 73.7125, "Asia/Kolkata"),
           ("Rajkot", 22.3039, 70.8022, "Asia/Kolkata"),
           ("Gwalior", 26.2183, 78.1828, "Asia/Kolkata"),
           ("Jabalpur", 23.1815, 79.9864, "Asia/Kolkata"),
           ("Raipur", 21.2514, 81.6296, "Asia/Kolkata"),
           ("Ranchi", 23.3441, 85.3094, "Asia/Kolkata"),
           ("Bhubaneswar", 20.2961, 85.8245, "Asia/Kolkata"),
           ("Vijayawada", 16.5062, 80.6480, "Asia/Kolkata"),
           ("Visakhapatnam", 17.6868, 83.2185, "Asia/Kolkata"),
           ("Madurai", 9.9252, 78.1198, "Asia/Kolkata")],
    "EU": [("Berlin", 52.5200, 13.4050, "Europe/Berlin"),
           ("Paris", 48.8566, 2.3522, "Europe/Paris"),
           ("Madrid", 40.4168, -3.7038, "Europe/Madrid"),
           ("Rome", 41.9028, 12.4964, "Europe/Rome"),
           ("Amsterdam", 52.3676, 4.9041, "Europe/Amsterdam"),
           ("Vienna", 48.2082, 16.3738, "Europe/Vienna"),
           ("Dublin", 53.3498, -6.2603, "Europe/Dublin"),
           ("Lisbon", 38.7223, -9.1393, "Europe/Lisbon"),
           ("Athens", 37.9838, 23.7275, "Europe/Athens"),
           ("Warsaw", 52.2297, 21.0122, "Europe/Warsaw"),
           ("Prague", 50.0755, 14.4378, "Europe/Prague"),
           ("Budapest", 47.4979, 19.0402, "Europe/Budapest"),
           ("Copenhagen", 55.6761, 12.5683, "Europe/Copenhagen"),
           ("Helsinki", 60.1699, 24.9384, "Europe/Helsinki"),
           ("Stockholm", 59.3293, 18.0686, "Europe/Stockholm"),
           ("Brussels", 50.8503, 4.3517, "Europe/Brussels"),
           ("Munich", 48.1351, 11.5820, "Europe/Berlin"),
           ("Hamburg", 53.5511, 9.9937, "Europe/Berlin"),
           ("Milan", 45.4642, 9.1900, "Europe/Rome"),
           ("Barcelona", 41.3874, 2.1686, "Europe/Madrid"),
           ("Zurich", 47.3769, 8.5417, "Europe/Zurich"),
           ("Oslo", 59.9139, 10.7522, "Europe/Oslo"),
           ("Lyon", 45.7640, 4.8357, "Europe/Paris"),
           ("Marseille", 43.2965, 5.3698, "Europe/Paris"),
           ("Valencia", 39.4699, -0.3763, "Europe/Madrid"),
           ("Seville", 37.3891, -5.9845, "Europe/Madrid"),
           ("Naples", 40.8518, 14.2681, "Europe/Rome"),
           ("Turin", 45.0703, 7.6869, "Europe/Rome"),
           ("Krakow", 50.0647, 19.9450, "Europe/Warsaw"),
           ("Rotterdam", 51.9244, 4.4777, "Europe/Amsterdam"),
           ("Antwerp", 51.2194, 4.4025, "Europe/Brussels"),
           ("Gothenburg", 57.7089, 11.9746, "Europe/Stockholm")],
    "AU": [("Sydney", -33.8688, 151.2093, "Australia/Sydney"),
           ("Melbourne", -37.8136, 144.9631, "Australia/Melbourne"),
           ("Brisbane", -27.4698, 153.0251, "Australia/Brisbane"),
           ("Perth", -31.9505, 115.8605, "Australia/Perth"),
           ("Adelaide", -34.9285, 138.6007, "Australia/Adelaide"),
           ("Canberra", -35.2809, 149.1300, "Australia/Sydney"),
           ("Hobart", -42.8821, 147.3272, "Australia/Hobart"),
           ("Darwin", -12.4634, 130.8456, "Australia/Darwin"),
           ("Gold Coast", -28.0167, 153.4000, "Australia/Brisbane"),
           ("Newcastle", -32.9283, 151.7817, "Australia/Sydney"),
           ("Wollongong", -34.4278, 150.8931, "Australia/Sydney"),
           ("Geelong", -38.1499, 144.3617, "Australia/Melbourne"),
           ("Cairns", -16.9186, 145.7781, "Australia/Brisbane"),
           ("Townsville", -19.2590, 146.8169, "Australia/Brisbane"),
           ("Alice Springs", -23.6980, 133.8807, "Australia/Darwin"),
           ("Ballarat", -37.5622, 143.8503, "Australia/Melbourne"),
           ("Bendigo", -36.7570, 144.2794, "Australia/Melbourne"),
           ("Launceston", -41.4332, 147.1441, "Australia/Hobart"),
           ("Toowoomba", -27.5598, 151.9507, "Australia/Brisbane"),
           ("Rockhampton", -23.3791, 150.5100, "Australia/Brisbane"),
           ("Mackay", -21.1412, 149.1864, "Australia/Brisbane"),
           ("Bunbury", -33.3267, 115.6375, "Australia/Perth"),
           ("Mandurah", -32.5294, 115.7239, "Australia/Perth"),
           ("Albury", -36.0737, 146.9135, "Australia/Sydney"),
           ("Wagga Wagga", -35.1150, 147.3538, "Australia/Sydney"),
           ("Coffs Harbour", -30.2962, 153.1139, "Australia/Sydney"),
           ("Sunshine Coast", -26.6500, 153.0667, "Australia/Brisbane"),
           ("Ipswich", -27.6145, 152.7609, "Australia/Brisbane"),
           ("Logan", -27.6396, 153.1094, "Australia/Brisbane"),
           ("Maitland", -32.7317, 151.5530, "Australia/Sydney"),
           ("Tamworth", -31.0929, 150.9320, "Australia/Sydney"),
           ("Orange", -33.2833, 149.1000, "Australia/Sydney"),
           ("Dubbo", -32.2569, 148.6011, "Australia/Sydney"),
           ("Bathurst", -33.4190, 149.5776, "Australia/Sydney"),
           ("Port Macquarie", -31.4300, 152.9085, "Australia/Sydney"),
           ("Lismore", -28.8085, 153.2841, "Australia/Sydney"),
           ("Goulburn", -34.7545, 149.7188, "Australia/Sydney"),
           ("Nowra", -34.8848, 150.6000, "Australia/Sydney"),
           ("Armidale", -30.5120, 151.6690, "Australia/Sydney"),
           ("Griffith", -34.2833, 146.0500, "Australia/Sydney"),
           ("Broken Hill", -31.9559, 141.4651, "Australia/Sydney"),
           ("Mount Gambier", -37.8284, 140.7800, "Australia/Adelaide"),
           ("Whyalla", -33.0390, 137.5813, "Australia/Adelaide"),
           ("Devonport", -41.1930, 146.3540, "Australia/Hobart"),
           ("Burnie", -41.0540, 145.9090, "Australia/Hobart"),
           ("Geraldton", -28.7783, 114.6147, "Australia/Perth"),
           ("Kalgoorlie", -30.7490, 121.4660, "Australia/Perth"),
           ("Broome", -17.9614, 122.2359, "Australia/Perth"),
           ("Hervey Bay", -25.2889, 152.8578, "Australia/Brisbane"),
           ("Gladstone", -23.8426, 151.2560, "Australia/Brisbane"),
           ("Bundaberg", -24.8667, 152.3500, "Australia/Brisbane"),
           ("Mildura", -34.2082, 142.1245, "Australia/Melbourne"),
           ("Shepparton", -36.3805, 145.3985, "Australia/Melbourne"),
           ("Warrnambool", -38.3820, 142.4860, "Australia/Melbourne"),
           ("Traralgon", -38.1950, 146.5350, "Australia/Melbourne")],
    "SG": [("Singapore", 1.3521, 103.8198, "Asia/Singapore")],
}

_REGION_LOCALE_TZ = {
    "US": (["en-US"], ["America/New_York", "America/Los_Angeles",
                       "America/Chicago", "America/Denver",
                       "America/Phoenix", "America/Anchorage",
                       "Pacific/Honolulu"]),
    "UK": (["en-GB"], ["Europe/London"]),
    "IN": (["en-IN"], ["Asia/Kolkata"]),
    "EU": (["en-GB"], ["Europe/Berlin", "Europe/Paris",
                       "Europe/Madrid", "Europe/Rome",
                       "Europe/Amsterdam", "Europe/Vienna",
                       "Europe/Dublin", "Europe/Lisbon",
                       "Europe/Athens", "Europe/Warsaw",
                       "Europe/Prague", "Europe/Budapest",
                       "Europe/Copenhagen", "Europe/Helsinki",
                       "Europe/Stockholm", "Europe/Brussels",
                       "Europe/Zurich", "Europe/Oslo"]),
    "AU": (["en-US"], ["Australia/Sydney", "Australia/Melbourne",
                       "Australia/Brisbane", "Australia/Perth",
                       "Australia/Adelaide", "Australia/Hobart",
                       "Australia/Darwin"]),
    "SG": (["en-US"], ["Asia/Singapore"]),
}

_ERA_VIEWPORTS = {
    "modern": VIEWPORTS,
}

_DIVERSITY = {"uas": set(), "seeds": set(), "timezones": set(),
              "viewports": set(), "locales": set(),
              "chrome_versions": set()}


def _ua_era(ua):
    u = ua or ""
    if ("Windows NT 5." in u or "MSIE 7.0" in u or "MSIE 8.0" in u
            or "Presto/" in u):
        return "xp"
    if "Windows NT 6." in u:
        return "win7"
    return "modern"


def _diversity_summary():
    return (f"devices: {len(_DIVERSITY['uas'])} distinct UAs, "
            f"{len(_DIVERSITY['seeds'])} distinct seeds, "
            f"{len(_DIVERSITY['chrome_versions'])} Chrome versions, "
            f"{len(_DIVERSITY['timezones'])} timezones, "
            f"{len(_DIVERSITY['viewports'])} viewports, "
            f"{len(_DIVERSITY['locales'])} locales")

GATE_WORDS = [
    "checkpoint", "captcha", "confirm your identity", "confirm you're",
    "suspicious", "unusual activity", "verify your identity",
    "we need to verify", "security check", "identify yourself",
]


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _strip_ansi(s):
    return _ANSI_RE.sub("", s or "")


_USE_COLOR = (sys.stdout.isatty()
              and os.environ.get("NO_COLOR") is None
              and os.environ.get("TERM") != "dumb")


def _c(code, text):
    if not _USE_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


_LOGO_ART = [
    r" _____    ____   ____  ",
    r"| ____|  / ___| |___ \ ",
    r"|  _|   | |       __) |",
    r"| |___  | |___   / __/ ",
    r"|_____|  \____| |_____|",
]
_LOGO_FRAME_COLOURS = ["1;38;5;51", "1;38;5;99", "1;38;5;220"]
_LOGO_STATIC_COLOUR = "1;38;5;51"


def _append_log(text):
    try:
        with open(PROGRESS, "a", encoding="utf-8", errors="replace") as f:
            f.write(text + "\n")
    except Exception:
        pass


def _clear_log():
    try:
        with open(PROGRESS, "w", encoding="utf-8") as f:
            f.write("")
    except Exception:
        pass


def log(msg):
    _append_log(f"[{time.strftime('%H:%M')}] {msg}")


def ui(msg=""):
    global _BLINK_ACTIVE
    _BLINK_ACTIVE = False
    with _TERM_LOCK:
        print(msg, flush=True)
    _append_log(_strip_ansi(msg))


_UI_WIDTH = 54
_UI_RULE = "─" * _UI_WIDTH


def _box_line(text):
    inner = _UI_WIDTH - 2
    vis = len(_strip_ansi(text))
    return "│" + text + " " * max(inner - vis, 0) + "│"


def _banner_info_rows():
    rows = [
        ("TOOL OWNER", "@anythingpaid"),
        ("TOOL", "EC2 ID CREATOR"),
        ("TOOL STATUS", "PAID"),
    ]
    if _LICENSE_EXPIRY:
        rows.append(("LICENSE",
                     f"until {_LICENSE_EXPIRY}"
                     if _LICENSE_EXPIRY != "never" else "no expiry"))
    return rows


def _banner_info_line(label, value):
    marker = _c("1;32", "[") + _c("1;31", "●") + _c("1;32", "]")
    return (f" {marker} {_c('1;32', f'{label:<11}')} "
            f"{_c('1;96', ':')} {_c('37', value)}")


def _banner_lines(colour=_LOGO_STATIC_COLOUR):
    lines = [""]
    for art_line in _LOGO_ART:
        lines.append("   " + _c(colour, art_line))
    lines.append("         " + _c("1;38;5;220", "ID CREATOR"))
    lines.append("   " + _c("38;5;220",
                            f"v{DRIVER_VERSION} · by Afnan · @anythingpaid"))
    lines.append(_c("1;96", "•" + "━" * 52 + "•"))
    for label, value in _banner_info_rows():
        lines.append(_banner_info_line(label, value))
    lines.append(_c("1;96", "•" + "━" * 52 + "•"))
    return lines


def print_banner():
    for line in _banner_lines():
        ui(line)


def print_animated_banner():
    global _BANNER_TOP_ROW
    if not (_USE_COLOR and sys.stdout.isatty()):
        print_banner()
        return
    if os.name == "nt":
        _ui_clear_legacy()
    else:
        sys.stdout.write("\033[H\033[2J")
        sys.stdout.flush()
    _BANNER_TOP_ROW = 1
    n_lines = len(_banner_lines())
    try:
        for colour in _LOGO_FRAME_COLOURS:
            for line in _banner_lines(colour):
                print(line, flush=True)
            time.sleep(0.3)
            sys.stdout.write(f"\033[{n_lines}A")
            sys.stdout.flush()
    except Exception:
        pass
    for line in _banner_lines():
        print(line, flush=True)
    for line in _banner_lines():
        _append_log(_strip_ansi(line))


_UI_CRUMBS = []

_JOB_DISPLAY = {"create": "Create IDs", "reviews": "FB Feedback",
                "outlook": "Create Outlook emails",
                "graph": "Graph API (Pages)", "cookie": "Cookie Extract"}
_CONTACT_DISPLAY = {"tmailor": "Tmailor", "numbers": "Phone numbers",
                    "emails": "Emails", "mailgun": "Mailgun"}
_ENGINE_DISPLAY = {"browser": "Browser", "http": "HTTP"}
_PASSWORD_DISPLAY = {"generated": "Generated", "custom": "Custom"}
_2FA_DISPLAY = {"enable": "Enabled", "disable": "Disabled"}
_GENDER_DISPLAY = {"male": "Male", "female": "Female", "random": "Random"}
_PAGE_DISPLAY = {"id_only": "ID only", "id+page": "ID + Page"}
_BROWSER_DISPLAY = {"chromium126": "Chromium 126", "clearcote": "Clearcote",
                    "fingerprint": "Fingerprint-Chromium",
                    "apostate": "Apostate", "rotation": "Browser Rotation"}


def _ui_crumb_add(label, value):
    for i, (lab, _val) in enumerate(_UI_CRUMBS):
        if lab == label:
            _UI_CRUMBS[i] = (label, value)
            return
    _UI_CRUMBS.append((label, value))


def _ui_crumb_lines():
    if not _UI_CRUMBS:
        return []
    width = max(len(label) for label, _value in _UI_CRUMBS)
    return [f"  {_c('36', '●')} {_c('1', label.ljust(width))}  {value}"
            for label, value in _UI_CRUMBS]


_VT_OK = None


def _enable_vt():
    global _VT_OK
    if _VT_OK is not None:
        return _VT_OK
    if os.name != "nt":
        _VT_OK = True
        return True
    try:
        os.system("")
    except Exception:
        pass
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong(0)
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            if kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                _VT_OK = True
                return True
    except Exception:
        pass
    _VT_OK = False
    return False


def _ui_clear_legacy():
    if os.name == "nt":
        os.system("cls")


_BLINK_COLOURS = [
    "1;38;5;51",
    "1;38;5;99",
    "1;38;5;220",
    "1;38;5;46",
    "1;38;5;201",
    "1;38;5;33",
]
_BLINK_HOLD_S = 1.0
_BANNER_TOP_ROW = 1
_BLINK_ACTIVE = True

_TERM_LOCK = threading.Lock()

_BANNER_BLINK_STARTED = False


def _banner_blink_loop():
    idx = 0
    while True:
        try:
            time.sleep(_BLINK_HOLD_S)
        except Exception:
            return
        try:
            if not _BLINK_ACTIVE:
                continue
            idx = (idx + 1) % len(_BLINK_COLOURS)
            art = ["   " + _c(_BLINK_COLOURS[idx], ln)
                   for ln in _LOGO_ART]
            art.append("         " + _c("1;38;5;220", "ID CREATOR"))
            with _TERM_LOCK:
                sys.stdout.write("\033[s\033[" + str(_BANNER_TOP_ROW + 1) + ";1H"
                                 + "\n".join(art) + "\n\033[u")
                sys.stdout.flush()
        except Exception:
            pass


def _start_banner_blink():
    global _BANNER_BLINK_STARTED
    if _BANNER_BLINK_STARTED:
        return
    _BANNER_BLINK_STARTED = True
    try:
        is_tty = sys.stdout.isatty()
    except Exception:
        is_tty = False
    if not is_tty or not _USE_COLOR:
        return
    if _VT_OK is False and os.name == "nt":
        return
    try:
        t = threading.Thread(target=_banner_blink_loop, daemon=True,
                             name="banner-blink")
        t.start()
    except Exception:
        pass


_UI_CLEAR_SEQ = "\033[H\033[2J"


def _ui_emit(header_lines, body_lines):
    global _BANNER_TOP_ROW, _BLINK_ACTIVE
    try:
        is_tty = sys.stdout.isatty()
    except Exception:
        is_tty = False
    if is_tty:
        if os.name == "nt":
            _ui_clear_legacy()
            screen_text = "\n".join(header_lines + body_lines) + "\n"
            with _TERM_LOCK:
                sys.stdout.write(screen_text)
                sys.stdout.flush()
                _BANNER_TOP_ROW = 1
                _BLINK_ACTIVE = True
        else:
            screen_text = "\n".join(header_lines + body_lines) + "\n"
            with _TERM_LOCK:
                sys.stdout.write(_UI_CLEAR_SEQ + screen_text)
                sys.stdout.flush()
                _BANNER_TOP_ROW = 1
                _BLINK_ACTIVE = True
    else:
        for line in body_lines:
            print(line, flush=True)
    for line in body_lines:
        _append_log(_strip_ansi(line))


def _ui_screen_lines():
    header = _banner_lines()
    return header, _ui_crumb_lines()


def _ui_screen():
    header, body = _ui_screen_lines()
    _ui_emit(header, body)


def _gradient_text(text):
    out = []
    for i, ch in enumerate(text):
        if ch == " ":
            out.append(ch)
            continue
        out.append(_c(_BLINK_COLOURS[i % len(_BLINK_COLOURS)], ch))
    return "".join(out)


def _ui_menu(title, rows):
    header, body = _ui_screen_lines()
    body.append("")
    body.append(_gradient_text(_UI_RULE))
    body.append("  " + _gradient_text(title))
    for idx, (num, name, hint) in enumerate(rows):
        name_field = f"{name:<15}" if hint else name
        name_colour = _BLINK_COLOURS[(idx + 1) % len(_BLINK_COLOURS)]
        line = (f"    {_gradient_text(num)}  "
                f"{_c(name_colour, name_field)}")
        if hint:
            line += _c("90", hint)
        body.append(line)
    body.append(_gradient_text(_UI_RULE))
    _ui_emit(header, body)


def _ui_prompt(valid, default):
    try:
        if default:
            _ans = input(f"  {_c('32', '›')} {valid} [{default}]: ").strip()
        else:
            _ans = input(f"  {_c('32', '›')} {valid}: ").strip()
    except Exception:
        return ""
    _ui_screen()
    return _ans


_LICENSE_OBF_KEY = b"FB-EC2-Creator"
LICENSE_PUBLIC_KEY_OBF = "DhtjIDFkQHQnCA0TVgAWBFoLBGtoNRMOKSEtOjd7HhYcVhkhOlcXJysjNX8="


def _deobf_key():
    enc = base64.b64decode(LICENSE_PUBLIC_KEY_OBF)
    return bytes(b ^ _LICENSE_OBF_KEY[i % len(_LICENSE_OBF_KEY)]
                 for i, b in enumerate(enc)).decode("ascii")


def _anti_tamper_check():
    try:
        if sys.gettrace() is not None:
            sys.exit(1)
    except SystemExit:
        raise
    except Exception:
        pass
    try:
        for _fn in (verify_activation_code, get_device_key):
            if _fn.__module__ != __name__:
                sys.exit(1)
            _fn_file = getattr(_fn.__code__, "co_filename", "")
            _base = _fn_file.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
            if not _base.startswith("fb_create_ec2"):
                sys.exit(1)
    except SystemExit:
        raise
    except Exception:
        pass
LICENSE_FILE = BASE_DIR / "license.json"
_LICENSE_EXPIRY = None
_LICENCE_SERVER_URL = "https://anythingpaid.pythonanywhere.com"
_LICENCE_GRACE_DAYS = 3
_LICENCE_STATE_FILE = BASE_DIR / "licence_state.json"
_LICENCE_LOCK_REASON = None


def _license_machine_id():
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Cryptography") as k:
                val, _ = winreg.QueryValueEx(k, "MachineGuid")
                return str(val).strip()
        except Exception:
            return ""
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(path) as f:
                val = f.read().strip()
                if val:
                    return val
        except Exception:
            continue
    return ""


LICENSE_TOOL_NAME = "FB-EC2-Creator"


def get_device_key():
    material = "|".join([
        LICENSE_TOOL_NAME,
        _license_machine_id(),
    ])
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    chars = base64.b32encode(digest[:12]).decode("ascii").rstrip("=")
    return "-".join(chars[i:i + 4] for i in range(0, 20, 4))


def _license_public_key(public_key_b64=None):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PublicKey)
    raw_b64 = public_key_b64 or _deobf_key()
    raw = base64.urlsafe_b64decode(
        raw_b64 + "=" * (-len(raw_b64) % 4))
    return Ed25519PublicKey.from_public_bytes(raw)


def verify_activation_code(code, public_key_b64=None):
    code = (code or "").strip()
    if not code:
        return False, None, "empty code"
    try:
        raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))
    except Exception:
        return False, None, "not valid base64"
    if len(raw) <= 64:
        return False, None, "code too short"
    payload, sig = raw[:-64], raw[-64:]
    try:
        device_key, expiry = payload.decode("ascii").rsplit("|", 1)
    except Exception:
        return False, None, "bad payload"
    try:
        pub = _license_public_key(public_key_b64)
    except ImportError:
        return False, None, ("cryptography package missing — "
                             "pip install -r requirements.txt")
    except Exception:
        return False, None, "bad public key"
    try:
        pub.verify(sig, payload)
    except Exception:
        return False, None, "bad signature"
    if device_key != get_device_key():
        return False, None, "device key mismatch (code is for a different device)"
    if expiry != "never":
        try:
            exp_date = datetime.date.fromisoformat(expiry)
        except Exception:
            return False, None, "bad expiry date"
        if exp_date < datetime.date.today():
            return False, None, f"expired on {expiry}"
    return True, expiry, None


def save_license(code, expiry):
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        with open(LICENSE_FILE, "w") as f:
            json.dump({"device_key": get_device_key(),
                       "expiry": expiry,
                       "code": code.strip()}, f, indent=2)
        try:
            os.chmod(LICENSE_FILE, 0o600)
        except Exception:
            log("  WARNING: could not restrict license.json permissions")
        return True
    except Exception:
        return False


def load_license():
    try:
        with open(LICENSE_FILE) as f:
            data = json.load(f)
    except Exception:
        return None, "no saved activation"
    code = data.get("code", "") if isinstance(data, dict) else ""
    ok, expiry, err = verify_activation_code(code)
    if not ok:
        return None, err or "invalid saved activation"
    return expiry, None


def _licence_state_load():
    try:
        with open(_LICENCE_STATE_FILE) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _licence_state_save(state):
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        with open(_LICENCE_STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


def _parse_server_ts(value):
    try:
        return datetime.datetime.strptime(
            value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def _verify_session_signature(session, signature):
    try:
        canonical = json.dumps(session, sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        sig = base64.urlsafe_b64decode(
            signature + "=" * (-len(signature) % 4))
        _license_public_key().verify(sig, canonical)
        return True
    except Exception:
        return False


def _server_licence_check(device_key):
    """Ask the licence server about this device.

    Returns (status, server_now): status is approved / revoked /
    expired / pending / unreachable; server_now is an aware UTC
    datetime from the server, or None.
    """
    try:
        import requests
        resp = requests.post(
            _LICENCE_SERVER_URL + "/api/v1/activate_session",
            json={"device_key": device_key}, timeout=10)
        data = resp.json()
    except Exception:
        return "unreachable", None
    if not isinstance(data, dict):
        return "unreachable", None
    server_now = _parse_server_ts(data.get("server_time", ""))
    session = data.get("session")
    signature = data.get("signature")
    if isinstance(session, dict) and signature:
        if session.get("device_key") != device_key:
            return "unreachable", server_now
        if not _verify_session_signature(session, signature):
            return "unreachable", server_now
        expires_at = session.get("expires_at")
        if expires_at:
            exp = _parse_server_ts(expires_at)
            if exp is not None and server_now is not None \
                    and exp <= server_now:
                return "expired", server_now
        return "approved", server_now
    status = data.get("status")
    if status in ("revoked", "expired", "pending"):
        return status, server_now
    return "unreachable", server_now


def _plan_name_for_expiry(expiry):
    if expiry == "never":
        return "Life Time"
    try:
        exp_date = datetime.date.fromisoformat(expiry)
    except Exception:
        return None
    days = (exp_date - datetime.date.today()).days
    if 5 <= days <= 9:
        return "Weekly"
    if 13 <= days <= 17:
        return "15 Day"
    if 28 <= days <= 33:
        return "Monthly"
    if days > 0:
        return f"{days} Day"
    return None


def _toast_activation(plan, expiry):
    try:
        from winotify import Notification
    except Exception:
        return
    try:
        title = (f"Your EC2 {plan} Plan Activated" if plan
                 else "Your EC2 Plan Activated")
        valid = ("no expiry" if expiry == "never"
                 else f"valid until {expiry}")
        toast = Notification(app_id="FB-EC2-Creator",
                             title=title,
                             msg=f"FB-EC2-Creator is ready to use ({valid}).",
                             duration="short")
        toast.show()
    except Exception:
        pass


def _print_locked():
    key = get_device_key()
    ui()
    ui(_c("2;36", _UI_RULE))
    ui("  " + _c("1;31", "LOCKED — NO VALID ACTIVATION"))
    ui(_c("2;36", _UI_RULE))
    ui("  This tool is PAID. It will not run until it is activated.")
    ui("")
    ui("  " + _c("36", "Your device key:"))
    ui("  " + _c("1;38;5;220", f"  {key}"))
    ui("")
    ui("  1. Give this device key to the admin (Afnan).")
    ui("  2. The admin will give you an activation code.")
    ui("")
    ui("  " + _c("36", "PAID PLANS:"))
    ui("  " + _c("1;38;5;220", "  Week       500 PKR   ($3)"))
    ui("  " + _c("1;38;5;220", "  15 Day     800 PKR   ($4)"))
    ui("  " + _c("1;38;5;220", "  Month      1500 PKR  ($6)"))
    ui("  " + _c("1;38;5;220", "  Life Time  25000 PKR ($92)"))
    ui("")
    ui("  " + _c("36", "PAYMENT METHODS:"))
    ui("  " + _c("1;38;5;99", "  ✴ Raqami Islamic Bank - PK97RQMI0000023671036108"))
    ui("  " + _c("36", "  💳 Sadapay - 03062182264 (Khalida Parveen)"))
    ui("  " + _c("38;5;208", "  📱 Upaisa - 03062182264 (Kashif Aziz)"))
    ui("  " + _c("1;38;5;220", "  ◆ Binance - promotionservice1994@gmail.com"))
    ui("  Send the payment, then share the screenshot with the")
    ui("  admin to get your activation code.")
    ui(_c("2;36", _UI_RULE))


def _prompt_activation_code():
    try:
        code = input("  › Paste activation code (or press Enter to exit): ").strip()
    except Exception:
        return None
    if not code:
        return None
    ok, expiry, err = verify_activation_code(code)
    if not ok:
        ui(_c("31", f"  Invalid activation code ({err})."))
        return None
    if save_license(code, expiry):
        plan = _plan_name_for_expiry(expiry)
        if plan:
            ui(_c("1;32", f"  Your EC2 {plan} Plan Activated"))
        ui(_c("32", "  Activated — licence valid until "
               f"{expiry if expiry != 'never' else 'no expiry'}."))
        _toast_activation(plan, expiry)
        return expiry
    ui(_c("31", "  Could not save the activation — check the "
               "fb-ec2 folder permissions."))
    return None


def check_license():
    global _LICENSE_EXPIRY, _LICENCE_LOCK_REASON
    expiry, _err = load_license()
    if expiry is None:
        return None
    today = datetime.date.today()
    state = _licence_state_load()
    last_seen = state.get("last_seen_date", "")
    rolled_back = bool(last_seen and today.isoformat() < last_seen)
    status, server_now = _server_licence_check(get_device_key())
    if status == "revoked":
        _LICENCE_LOCK_REASON = "this device has been revoked by the admin"
        return None
    if status == "expired":
        _LICENCE_LOCK_REASON = "licence expired on the server"
        return None
    if status in ("approved", "pending"):
        if server_now is not None:
            server_date = server_now.date()
            if expiry != "never":
                try:
                    if datetime.date.fromisoformat(expiry) < server_date:
                        _LICENCE_LOCK_REASON = f"expired on {expiry}"
                        return None
                except Exception:
                    pass
            state["last_server_check"] = server_date.isoformat()
            state["last_seen_date"] = max(server_date.isoformat(),
                                          last_seen)
        else:
            state["last_seen_date"] = max(today.isoformat(), last_seen)
        _licence_state_save(state)
        _LICENSE_EXPIRY = expiry
        return expiry
    if rolled_back:
        _LICENCE_LOCK_REASON = (
            "system date moved backwards — connect to the "
            "internet and run the tool again")
        return None
    last_check = state.get("last_server_check", "")
    if last_check:
        try:
            gap = (today - datetime.date.fromisoformat(last_check)).days
        except Exception:
            gap = _LICENCE_GRACE_DAYS + 1
        if gap <= _LICENCE_GRACE_DAYS:
            state["last_seen_date"] = max(today.isoformat(), last_seen)
            _licence_state_save(state)
            _LICENSE_EXPIRY = expiry
            return expiry
    _LICENCE_LOCK_REASON = (
        "could not reach the licence server — connect to the "
        "internet and run the tool again")
    return None


def check_license_or_exit():
    global _LICENSE_EXPIRY
    expiry = check_license()
    if expiry is not None:
        return expiry
    if _LICENCE_LOCK_REASON:
        ui(_c("1;31", f"  LOCKED — {_LICENCE_LOCK_REASON}."))
        ui(_c("31", "  Exiting — contact the admin (Afnan) if this "
                    "is wrong."))
        sys.exit(1)
    _print_locked()
    expiry = _prompt_activation_code()
    if expiry is not None:
        status, _now = _server_licence_check(get_device_key())
        if status in ("revoked", "expired"):
            try:
                LICENSE_FILE.unlink()
            except Exception:
                pass
            ui(_c("1;31", f"  LOCKED — this device is {status} on "
                          "the server."))
            sys.exit(1)
        _LICENSE_EXPIRY = expiry
        return expiry
    ui(_c("31", "  Exiting — the tool stays locked without activation."))
    sys.exit(1)


def handle_activate_cli(argv):
    code = None
    for i, arg in enumerate(argv):
        if arg == "--activate":
            if i + 1 < len(argv):
                code = argv[i + 1]
            else:
                try:
                    code = input("  › Paste activation code: ")
                except Exception:
                    code = ""
            break
        if arg.startswith("--activate="):
            code = arg[len("--activate="):]
            break
    if code is None:
        return None
    code = code.strip()
    ok, expiry, err = verify_activation_code(code)
    if not ok:
        print(f"Invalid activation code ({err}).")
        return 1
    if not save_license(code, expiry):
        print("Could not save the activation — check the fb-ec2 folder permissions.")
        return 1
    plan = _plan_name_for_expiry(expiry)
    if plan:
        print(f"Your EC2 {plan} Plan Activated")
    print(f"Activated — licence valid until "
          f"{expiry if expiry != 'never' else 'no expiry'}.")
    _toast_activation(plan, expiry)
    return 0


_STATUS = {"checked": 0, "successful": 0, "failed": 0, "error": 0,
           "skipped": 0, "idx": 0, "total": 0}
_STATUS_LEN = [0]


_RUN = {"phase": "idle", "phase_at": 0.0, "id_started_at": 0.0}


def set_phase(name):
    _RUN["phase"] = name
    _RUN["phase_at"] = time.time()
    log(f"  phase: {name}")


def _status_text():
    pos = (f"  [{_STATUS['idx']}/{_STATUS['total']}]"
           if _STATUS["total"] else "")
    left = ""
    if _STATUS["total"]:
        left = f" · left {_STATUS['total'] - _STATUS['idx']}"
    phase = ""
    if _RUN["phase"] != "idle":
        phase = f" · {_RUN['phase']}"
    return (f"CHECKED {_STATUS['checked']} · Successful {_STATUS['successful']} · "
            f"FAILED {_STATUS['failed']} · ERROR {_STATUS['error']}{pos}{left}{phase}")


def _show_status():
    plain = _status_text()
    if _USE_COLOR and sys.stdout.isatty():
        coloured = (f"{_c('36', 'CHECKED')} {_STATUS['checked']} · "
                    f"{_c('32', 'Successful')} {_c('32', str(_STATUS['successful']))} · "
                    f"{_c('33', 'FAILED')} {_c('33', str(_STATUS['failed']))} · "
                    f"{_c('31', 'ERROR')} {_c('31', str(_STATUS['error']))}")
        if _STATUS["total"]:
            coloured += _c("90", f"  [{_STATUS['idx']}/{_STATUS['total']}]")
            coloured += _c("90", f" · left {_STATUS['total'] - _STATUS['idx']}")
        if _RUN["phase"] != "idle":
            coloured += _c("90", f" · {_RUN['phase']}")
        pad = " " * max(_STATUS_LEN[0] - len(plain), 0)
        with _TERM_LOCK:
            sys.stdout.write("\r" + coloured + pad)
            sys.stdout.flush()
        _STATUS_LEN[0] = len(plain)
    else:
        ui(plain)


def _end_status_line():
    if _USE_COLOR and sys.stdout.isatty() and _STATUS_LEN[0]:
        with _TERM_LOCK:
            sys.stdout.write("\n")
            sys.stdout.flush()
        _STATUS_LEN[0] = 0


_CREATE_ERROR_NOTES = ("headless-browser-dead", "http-post-failed",
                       "outlook-failed")


def _classify_create_outcome(uid, note):
    note = (note or "failed").strip()
    if uid and note in ("created", "created-nv"):
        return "successful"
    if note in _CREATE_ERROR_NOTES or note.startswith(("error", "exception")):
        return "error"
    return "failed"


def _clear_status_line():
    if _USE_COLOR and sys.stdout.isatty() and _STATUS_LEN[0]:
        with _TERM_LOCK:
            sys.stdout.write("\r" + " " * 80 + "\r")
            sys.stdout.flush()
        _STATUS_LEN[0] = 0


def _human_reason(note):
    note = (note or "failed").strip()
    if note in ("no-code-from-tmailor", "no-code-from-mailgun",
                "otp_not_received", "no-code-input-and-not-logged-in",
                "email-code-not-entered"):
        return "OTP not received"
    return note[:60]


def _ui_outcome(idx, name, uid, note, job="create", contact=None):
    _clear_status_line()
    note = (note or "failed").strip()
    if job == "reviews":
        if note == "posted":
            result = _c("32", "POSTED")
        elif note == "posted-unverified":
            result = _c("33", "POSTED — NOT VERIFIED")
        elif note == "already-reviewed":
            result = _c("36", "ALREADY REVIEWED")
        elif note == "gated":
            result = _c("33", "GATED")
        else:
            result = _c("31", f"FAILED ({note[:60]})")
        ui(f"  [{idx}] {uid} — {result}")
        return
    if job == "outlook":
        shown = uid or name
        if note == "created":
            result = _c("32", "Successful")
        else:
            result = _c("31", f"FAILED ({note[:60]})")
        ui(f"  [{idx}] {shown} — {result}")
        return
    cls = _classify_create_outcome(uid, note)
    tail = f" · {contact}" if contact else ""
    if cls == "successful":
        if note == "created-nv":
            result = _c("33", f"Successful — NOT VERIFIED (UID {uid})")
        else:
            result = _c("32", f"Successful (UID {uid})")
    elif uid and note == "profile_verification_pending":
        result = _c("33", f"FAILED — NEEDS VERIFICATION (UID {uid})")
    elif cls == "error":
        result = _c("31", f"ERROR ({_human_reason(note)})")
    elif note == "gated":
        result = _c("33", "FAILED (gated)")
    else:
        result = _c("31", f"FAILED ({_human_reason(note)})")
    ui(f"  [{idx}] {name} — {result}{tail}")


def print_final_results(successful, failed, error):
    _end_status_line()
    ui(_gradient_text(_UI_RULE))
    ui(f"  {_c('36', '●')} {_c('1', 'Completed')}   {_STATUS['checked']} IDs")
    ui(f"  {_c('32', '●')} {_c('1', 'Successful')}  {_c('32', str(successful))}")
    ui(f"  {_c('33', '●')} {_c('1', 'Failed')}      {_c('33', str(failed))}")
    ui(f"  {_c('31', '●')} {_c('1', 'Error')}       {_c('31', str(error))}")
    if _STATUS["skipped"]:
        ui(f"  {_c('36', '●')} {_c('1', 'Skipped')}     {_STATUS['skipped']} (already have IDs)")
    if _STATUS["checked"] == 0:
        if _STATUS["skipped"]:
            ui("  No IDs were attempted — every entry already has an ID.")
        elif _STATUS["total"]:
            ui("  No IDs were attempted.")
        else:
            ui("  No entries to run.")
    ui(_gradient_text(_UI_RULE))


_PACE = {"type": 1.0, "pause": 1.0, "mouse": 1.0, "typo": 0.005}


def set_pace_for_id(idx):
    _PACE["type"] = random.uniform(0.7, 1.6)
    _PACE["pause"] = random.uniform(0.7, 1.5)
    _PACE["mouse"] = random.uniform(0.7, 1.4)
    _PACE["typo"] = random.uniform(0.002, 0.010)
    log(f"  pace: type x{_PACE['type']:.2f}, pause x{_PACE['pause']:.2f}, "
        f"mouse x{_PACE['mouse']:.2f}, typo {_PACE['typo']:.3f}")


def human_pause(a=1.5, b=2.5):
    time.sleep(random.uniform(a, b) * _PACE["pause"])


def _bezier_points(x0, y0, x3, y3, num_points=20):
    dx = abs(x3 - x0) * 0.3
    dy = abs(y3 - y0) * 0.3
    x1 = x0 + (x3 - x0) * 0.3 + random.uniform(-dx, dx)
    y1 = y0 + (y3 - y0) * 0.3 + random.uniform(-dy, dy)
    x2 = x0 + (x3 - x0) * 0.7 + random.uniform(-dx, dx)
    y2 = y0 + (y3 - y0) * 0.7 + random.uniform(-dy, dy)
    points = []
    for i in range(num_points):
        t = i / max(num_points - 1, 1)
        xt = (1-t)**3*x0 + 3*(1-t)**2*t*x1 + 3*(1-t)*t**2*x2 + t**3*x3
        yt = (1-t)**3*y0 + 3*(1-t)**2*t*y1 + 3*(1-t)*t**2*y2 + t**3*y3
        points.append((int(xt), int(yt)))
    return points


_LAST_MOUSE = [None, None]


def human_mouse_move(page, x, y, from_x=None, from_y=None):
    try:
        if from_x is None or from_y is None:
            if _LAST_MOUSE[0] is not None:
                from_x, from_y = _LAST_MOUSE[0], _LAST_MOUSE[1]
            else:
                from_x = x + random.randint(-200, 200)
                from_y = y + random.randint(-150, 150)
        points = _bezier_points(from_x, from_y, x, y)
        for px, py in points:
            page.mouse.move(px, py)
            time.sleep(random.uniform(0.005, 0.02) * _PACE["mouse"])
        _LAST_MOUSE[0], _LAST_MOUSE[1] = x, y
    except Exception:
        try:
            page.mouse.move(x, y)
            _LAST_MOUSE[0], _LAST_MOUSE[1] = x, y
        except Exception:
            pass


def human_scroll(page, min_scrolls=1, max_scrolls=3):
    scrolls = random.randint(min_scrolls, max_scrolls)
    for _ in range(scrolls):
        direction = 1 if random.random() > 0.2 else -1
        distance = random.randint(100, 500) * direction
        try:
            page.mouse.wheel(0, distance)
        except Exception:
            pass
        time.sleep(random.uniform(0.8, 2.0) * _PACE["pause"])


def human_click(page, locator):
    try:
        box = locator.bounding_box(timeout=5000)
        if box:
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            human_mouse_move(page, cx, cy)
            time.sleep(random.uniform(0.1, 0.3) * _PACE["pause"])
        locator.click(timeout=10000)
    except Exception:
        try:
            locator.click(force=True, timeout=5000)
        except Exception:
            pass


_NEIGHBORS = {
    'a': 'qwsz', 'b': 'vghn', 'c': 'xdfv', 'd': 'serfcx', 'e': 'wsdr',
    'f': 'drtgv', 'g': 'ftyhb', 'h': 'gyujn', 'i': 'ujko', 'j': 'huikm',
    'k': 'jiolm', 'l': 'kop', 'm': 'njk', 'n': 'bjmh', 'o': 'iklp',
    'p': 'ol', 'q': 'wa', 'r': 'edft', 's': 'awedxz', 't': 'rfgy',
    'u': 'yhji', 'v': 'cfgb', 'w': 'qase', 'x': 'zsdc', 'y': 'tghu',
    'z': 'asx',
}


def human_type(page, locator, text):
    try:
        box = locator.bounding_box(timeout=4000)
        if box:
            human_mouse_move(page, box["x"] + box["width"] / 2,
                             box["y"] + box["height"] / 2)
            time.sleep(random.uniform(0.1, 0.3) * _PACE["pause"])
    except Exception:
        pass
    try:
        locator.click(timeout=8000)
    except Exception as e1:
        log(f"  human_type: first click timed out ({str(e1)[:80]}); retrying after scroll-into-view")
        try:
            locator.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        time.sleep(random.uniform(1.0, 2.0))
        locator.click(timeout=8000)
    time.sleep(random.uniform(0.2, 0.6) * _PACE["pause"])
    for i, ch in enumerate(text):
        if ch.isalpha() and random.random() < _PACE["typo"]:
            _nb = _NEIGHBORS.get(ch.lower(),
                                 'qwertyuiopasdfghjklzxcvbnm')
            wrong = random.choice(_nb)
            if ch.isupper():
                wrong = wrong.upper()
            try:
                locator.type(wrong, delay=random.randint(30, 80))
            except Exception:
                pass
            time.sleep(random.uniform(0.2, 0.4) * _PACE["pause"])
            try:
                locator.press('Backspace')
            except Exception:
                pass
            time.sleep(random.uniform(0.1, 0.2) * _PACE["pause"])
        if ch == ' ':
            delay = random.uniform(0.08, 0.20)
        elif ch.isdigit():
            delay = random.uniform(0.06, 0.12)
        elif ch.isupper():
            delay = random.uniform(0.07, 0.13)
        elif not ch.isalnum():
            delay = random.uniform(0.07, 0.14)
        else:
            delay = random.uniform(0.04, 0.09)
        delay = delay * _PACE["type"]
        if i == 0 or i == len(text) - 1:
            delay += random.uniform(0.03, 0.08) * _PACE["type"]
        locator.type(ch, delay=int(delay * 1000))
        time.sleep(delay)
        if random.random() < 0.03:
            time.sleep(random.uniform(0.3, 0.8) * _PACE["pause"])
    time.sleep(random.uniform(0.5, 1.5) * _PACE["pause"])


def make_device_profile(idx):
    if LOCAL_MODE:
        ua = _real_chrome_ua()
        if not ua:
            _ensure_chromium_binary()
            ua = _real_chrome_ua()
        _binary = _REAL_CHROME_BINARY_USED or _default_chrome_binary()
        _major = _chrome_major_of(_binary) if ua else None
    else:
        _binary, _major = _chrome_binary_for_index(idx)
        ua = _real_chrome_ua(_binary)
    if not ua:
        log("  ERROR: no Chrome/Chromium binary found and the Chromium install "
            "did not provide one — cannot present a real UA, so this candidate "
            "is refused (never a fake UA). Install Google Chrome or check your "
            "internet connection and try again.")
        raise RuntimeError("no browser binary found — real UA unavailable")
    _version = _real_chrome_version(_binary)
    era = _ua_era(ua)
    _drng = random.Random(idx * 1000003 + 7)
    vp = dict(_drng.choice(_ERA_VIEWPORTS.get(era, "modern")))
    vp["width"] = max(800, vp["width"] + _drng.randint(-20, 20))
    vp["height"] = max(1000, vp["height"] + _drng.randint(-15, 15))
    if LOCAL_MODE:
        vp["width"] = min(vp["width"], 1350)
        vp["height"] = min(vp["height"], 678)
    else:
        vp["width"] = min(vp["width"], 1924)
        vp["height"] = min(vp["height"], 1110)
    _region = LOCATION_COUNTRY if LOCATION_COUNTRY in _REGION_LOCALE_TZ else "IN"
    _locales, _tzs = _REGION_LOCALE_TZ[_region]
    _locale = _locales[idx % len(_locales)]
    _cities = _COUNTRY_CITIES.get(_region, []) or _COUNTRY_CITIES.get("IN", [])
    _city = _cities[(idx - 1) % len(_cities)] if _cities else None
    _tz = _city[3] if _city else _tzs[idx % len(_tzs)]
    _geo = ({"latitude": _city[1], "longitude": _city[2]}
            if _city else None)
    _DIVERSITY["uas"].add(ua)
    _DIVERSITY["seeds"].add(idx)
    _DIVERSITY["chrome_versions"].add(_major)
    _DIVERSITY["timezones"].add(_tz)
    _DIVERSITY["viewports"].add((vp["width"], vp["height"]))
    _DIVERSITY["locales"].add(_locale)
    return {
        "idx": idx,
        "seed": idx,
        "chrome_binary": _binary,
        "chrome_version": _version,
        "chrome_major": _major,
        "user_agent": ua,
        "viewport": vp,
        "locale": _locale,
        "timezone_id": _tz,
        "country": _region,
        "geolocation": _geo,
        "geo_city": _city[0] if _city else "",
        "is_mobile": False,
        "has_touch": False,
        "device_scale_factor": 1.0,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }



def _languages_for_locale(locale):
    loc = (locale or "en-US").strip() or "en-US"
    return [loc, "en"] if loc != "en" else ["en"]


def apply_stealth(page, languages=None):
    try:
        from playwright_stealth import Stealth
        try:
            stealth = Stealth(languages=languages) if languages else Stealth()
        except TypeError:
            stealth = Stealth()
        applied = False
        if hasattr(stealth, "apply_stealth_sync"):
            stealth.apply_stealth_sync(page)
            applied = True
        elif hasattr(stealth, "apply_stealth"):
            stealth.apply_stealth(page)
            applied = True
        if not applied:
            log("  stealth: Stealth class has no recognised apply method; continuing without cloak")
            return False
        if languages:
            try:
                page.add_init_script(
                    "Object.defineProperty(navigator, 'languages', "
                    "{get: () => %s});" % json.dumps(languages))
            except Exception:
                pass
        return True
    except Exception as e:
        log(f"  stealth: could not apply cloak ({e}); continuing without it")
        return False


def _apply_trace_removal(page):
    try:
        page.add_init_script("""
    // Remove Playwright/Selenium automation traces.
    ['__playwright', '__pw_manual', '_playwrightBinding',
     '__playwright__binding__', '__webdriver_evaluate',
     '__selenium_evaluate', '__webdriver_script_function',
     'cdc_adoQpoasnfa76pfcZLmcfl_Array', 'cdc_adoQpoasnfa76pfcZLmcfl_Promise',
     'cdc_adoQpoasnfa76pfcZLmcfl_Symbol', 'domAutomation',
     'domAutomationController', '_selenium', 'calledSelenium'
    ].forEach(k => { try { delete window[k]; } catch(_) {} });
    // Fake a chrome runtime when the page has none (sites check this).
    if (!window.chrome) {
        window.chrome = { runtime: {}, loadTimes: function(){}, csi: function(){} };
    }
    """)
        return True
    except Exception as e:
        log(f"  stealth: trace-removal init script failed ({e}); continuing")
        return False


def _apply_fingerprint_spoof(page, device):
    try:
        seed = device.get("seed", device.get("idx", 1))
        page.add_init_script("""
    (() => {
        const seed = %d;
        // Deterministic per-pixel hash — a PURE function of (seed,
        // pixel index), so the same canvas returns the SAME pixels
        // on every re-read. (A stateful RNG made re-reads differ,
        // which is exactly what a bot check detects.)
        const _hash01 = (n) => {
            let h = (seed ^ Math.imul((n + 1) >>> 0, 0x9E3779B1)) >>> 0;
            h = Math.imul(h ^ (h >>> 16), 0x21F0AAAD) >>> 0;
            h ^= h >>> 15;
            h = Math.imul(h, 0x735A2D97) >>> 0;
            h ^= h >>> 15;
            return (h >>> 0) / 4294967296;
        };
        // Canvas noise: a few pixels shifted by +-1 in getImageData.
        // Positions and directions come from _hash01 (pure) — never
        // from a stateful RNG, so identical reads give identical pixels.
        const _origGetImageData = CanvasRenderingContext2D.prototype.getImageData;
        CanvasRenderingContext2D.prototype.getImageData = function(x, y, w, h) {
            const img = _origGetImageData.call(this, x, y, w, h);
            const d = img.data;
            const total = d.length / 4;
            for (let k = 0; k < 12; k++) {
                const p = Math.floor(_hash01(k) * total) * 4;
                d[p] = Math.max(0, Math.min(255, d[p] + (_hash01(k + 1000003) < 0.5 ? -1 : 1)));
            }
            return img;
        };
        // navigator.webdriver hidden (real plugins / fonts untouched —
        // the WebGL GPU spoof, plugins override and fonts.check
        // override were REMOVED 2026-11-04: each contradicted the
        // real browser, and stealth already keeps one GPU per context).
        try {
            Object.defineProperty(navigator, "webdriver", {get: () => false});
        } catch (_) {}
    })();
    """ % seed)
        return True
    except Exception as e:
        log(f"  stealth: fingerprint-spoof init script failed ({e}); continuing")
        return False


def _ua_chrome_major(ua):
    m = re.search(r"Chrome/(\d+)\.", ua or "")
    return m.group(1) if m else None


def _ua_platform(ua):
    u = ua or ""
    if "Linux" in u:
        return "Linux"
    if "Macintosh" in u:
        return "macOS"
    return "Windows"


def _sec_ch_ua_brand(ua):
    if "Edg/" in (ua or ""):
        return "Microsoft Edge"
    if "OPR/" in (ua or ""):
        return "Opera"
    if "Chrome/" in (ua or ""):
        return "Google Chrome"
    return None


def _sec_ch_ua_brand_major(ua):
    m = re.search(r"(?:Edg|OPR)/(\d+)\.", ua or "")
    if m:
        return m.group(1)
    return _ua_chrome_major(ua)


def _device_context_kwargs(device):
    kwargs = {
        "user_agent": device["user_agent"],
        "viewport": device["viewport"],
        "locale": device["locale"],
        "timezone_id": device["timezone_id"],
        "is_mobile": device["is_mobile"],
        "has_touch": device["has_touch"],
        "device_scale_factor": device["device_scale_factor"],
        "ignore_https_errors": True,
    }
    _geo = device.get("geolocation")
    if _geo:
        kwargs["geolocation"] = _geo
        kwargs["permissions"] = ["geolocation"]
    brand = _sec_ch_ua_brand(device["user_agent"])
    if brand:
        major = _sec_ch_ua_brand_major(device["user_agent"])
        chromium_major = _ua_chrome_major(device["user_agent"]) or major
        kwargs["extra_http_headers"] = {
            "sec-ch-ua": (f'"{brand}";v="{major}", '
                         f'"Chromium";v="{chromium_major}", "Not_A Brand";v="24"'),
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": f'"{_ua_platform(device["user_agent"])}"',
        }
    return kwargs



def _kwargs_for_browser(browser, device):
    _major = str(browser.version).split(".")[0]
    _dev = dict(device)
    _dev["user_agent"] = re.sub(
        r"Chrome/\d+", f"Chrome/{_major}", device["user_agent"])
    return _device_context_kwargs(_dev)


def load_api_key():
    key = os.environ.get("TMAILOR_API_KEY", "").strip()
    if key:
        return key
    try:
        key = KEY_FILE.read_text().strip()
    except Exception as e:
        raise RuntimeError(f"cannot read Tmailor API key from {KEY_FILE}: {e}")
    if not key:
        raise RuntimeError("Tmailor API key file is empty")
    return key


def page_has_gate(page):
    try:
        text = page.locator("body").inner_text(timeout=4000).lower()
    except Exception:
        return False
    return any(w in text for w in GATE_WORDS)


def extract_five_digit(text):
    if not text:
        return None
    m = re.search(
        r"(?:code is|code:|confirmation code is|verification code is)\s*(\d{5})",
        text, re.I)
    return m.group(1) if m else None


class TmailorCapHit(Exception):
    pass


def _is_tmailor_cap_error(exc):
    low = str(exc).lower()
    return ("dailycapreached" in low or "http 429" in low
            or "daily cap" in low)


def _tmailor_existing_code(box):
    try:
        summaries = list(box.messages(limit=5))
    except Exception as e:
        if _is_tmailor_cap_error(e):
            log("  CAP-HIT: Tmailor daily cap reached (DailyCapReached/429) — stopping the whole run")
            raise TmailorCapHit(str(e))
        log(f"  tmailor: existing-inbox check failed: {str(e)[:100]}")
        return None
    for summary in summaries:
        try:
            msg = box.message(summary.id)
        except Exception as e:
            if _is_tmailor_cap_error(e):
                log("  CAP-HIT: Tmailor daily cap reached (DailyCapReached/429) — stopping the whole run")
                raise TmailorCapHit(str(e))
            continue
        blob = ""
        for attr in ("subject", "text", "html"):
            try:
                v = getattr(msg, attr, None)
                if isinstance(v, str):
                    blob += " " + v
            except Exception:
                pass
        code = _extract_sms_code(blob)
        if code:
            log("  tmailor: FB code already in inbox (arrived before the wait started)")
            return code
    return None


def wait_for_tmailor_code(box, timeout=60, page=None):
    _existing = _tmailor_existing_code(box)
    if _existing:
        return _existing
    t0 = time.time()
    last_move = t0
    while time.time() - t0 < timeout:
        if page is not None and time.time() - last_move >= 15:
            try:
                vp = page.viewport_size or {"width": 1366, "height": 768}
                human_mouse_move(page, random.randint(0, vp["width"] - 1),
                                 random.randint(0, vp["height"] - 1))
            except Exception:
                pass
            last_move = time.time()
        if page is not None:
            _st = _fb_confirm_state(page)
            if _st == "gate":
                log("  tmailor: Facebook page hit a gate while waiting for the code — stopping the wait")
                return None
            if _st == "confirmed":
                log("  tmailor: Facebook page already left the confirm state — no code needed")
                return None
        try:
            msg = box.wait_for_message(timeout=30)
        except Exception as e:
            if _is_tmailor_cap_error(e):
                log("  CAP-HIT: Tmailor daily cap reached (DailyCapReached/429) — stopping the whole run")
                raise TmailorCapHit(str(e))
            log(f"  tmailor: wait_for_message error: {str(e)[:100]}")
            log(f"  tmailor: wait_for_message full error: {e}")
            time.sleep(5)
            continue
        if msg is None:
            time.sleep(5)
            continue
        code = None
        try:
            code = msg.otp()
        except Exception:
            code = None
        if code and re.fullmatch(r"\d{5}", str(code).strip()):
            log("  tmailor: FB code arrived in inbox")
            return str(code).strip()
        blob = ""
        for attr in ("body", "text", "html", "subject"):
            try:
                v = getattr(msg, attr, None)
                if callable(v):
                    v = v()
                if isinstance(v, str):
                    blob += " " + v
            except Exception:
                pass
        code = _extract_sms_code(blob)
        if code:
            log("  tmailor: FB code arrived in inbox")
            return code
        time.sleep(5)
    log("  tmailor: code poll timed out after 180s")
    return None



MAILGUN_API_BASE = "https://api.mailgun.net/v3"
MAILGUN_DOMAINS = ['moddyjin.mooo.com']
MAILGUN_DOMAIN = MAILGUN_DOMAINS[0]
_MAILGUN_NEXT = [0]
MAILGUN_KEY_FILE = Path.home() / ".mailgun_api_key"
MAILGUN_API_KEY = None


def load_mailgun_api_key():
    key = os.environ.get("MAILGUN_API_KEY", "").strip()
    if key:
        return key
    try:
        key = MAILGUN_KEY_FILE.read_text().strip()
    except Exception as e:
        raise RuntimeError(f"cannot read Mailgun API key from {MAILGUN_KEY_FILE}: {e}")
    if not key:
        raise RuntimeError("Mailgun API key file is empty")
    return key


def mailgun_new_address(domain=None):
    if domain is None:
        domain = MAILGUN_DOMAINS[_MAILGUN_NEXT[0] % len(MAILGUN_DOMAINS)]
        _MAILGUN_NEXT[0] += 1
    local = "fb" + "".join(random.choice(string.ascii_lowercase + string.digits)
                           for _ in range(10))
    return f"{local}@{domain}"


def _mailgun_get(api_key, url, timeout=15):
    import requests
    r = requests.get(url, auth=("api", api_key), timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"mailgun GET {url.split('/v3/')[-1]} -> HTTP {r.status_code}")
    return r.json()


def _mailgun_list(api_key, domain, limit=10):
    data = _mailgun_get(api_key, f"{MAILGUN_API_BASE}/{domain}/messages?limit={limit}")
    if not isinstance(data, dict):
        raise RuntimeError("mailgun list: unexpected response")
    return data.get("items") or []


def _mailgun_fetch(api_key, storage_url):
    import requests
    r = requests.get(storage_url, auth=("api", api_key),
                     headers={"Accept": "application/json"}, timeout=15)
    if r.status_code != 200:
        raise RuntimeError("mailgun fetch stored message -> HTTP " + str(r.status_code))
    return r.json()


def _mailgun_recipient_hit(obj, address):
    addr = (address or "").lower()
    found_any = False
    for key in ("recipients", "to", "To"):
        try:
            v = obj.get(key)
        except Exception:
            continue
        if v is None:
            continue
        found_any = True
        if isinstance(v, str) and addr in v.lower():
            return True
        if isinstance(v, (list, tuple)):
            for x in v:
                if isinstance(x, str) and addr in x.lower():
                    return True
    return None if not found_any else False


def _mailgun_scan_item(api_key, item, address):
    try:
        msg = _mailgun_fetch(api_key, item["storage"]["url"])
    except Exception as e:
        log(f"  mailgun: fetch stored message failed: {str(e)[:100]}")
        return None
    hit = _mailgun_recipient_hit(msg, address)
    if hit is False:
        return None
    blob = ""
    for key in ("subject", "body-plain", "body-html", "stripped-text", "stripped-html"):
        try:
            v = msg.get(key)
            if isinstance(v, str):
                blob += " " + v
        except Exception:
            pass
    return _extract_sms_code(blob)


def wait_for_mailgun_code(api_key, domain, address, timeout=60, page=None):
    seen = set()
    t0 = time.time()
    last_move = t0
    while time.time() - t0 < timeout:
        if page is not None and time.time() - last_move >= 15:
            try:
                vp = page.viewport_size or {"width": 1366, "height": 768}
                human_mouse_move(page, random.randint(0, vp["width"] - 1),
                                 random.randint(0, vp["height"] - 1))
            except Exception:
                pass
            last_move = time.time()
        if page is not None:
            try:
                _st = _fb_confirm_state(page)
            except Exception:
                _st = None
            if _st == "gate":
                log("  mailgun: Facebook page hit a gate while waiting for the code — stopping the wait")
                return None
            if _st == "confirmed":
                log("  mailgun: Facebook page already left the confirm state — no code needed")
                return None
        try:
            items = _mailgun_list(api_key, domain, limit=10)
        except Exception as e:
            log(f"  mailgun: list messages error: {str(e)[:100]}")
            time.sleep(5)
            continue
        for item in items:
            try:
                key = (item.get("storage") or {}).get("key")
            except Exception:
                key = None
            if not key:
                continue
            if key in seen:
                continue
            seen.add(key)
            if _mailgun_recipient_hit(item, address) is False:
                continue
            code = _mailgun_scan_item(api_key, item, address)
            if code:
                log("  mailgun: FB code arrived in inbox")
                return code
        time.sleep(5)
    log("  mailgun: code poll timed out after 180s")
    return None
def _input_with_timeout(prompt, timeout=10):
    result = [None]

    def _get():
        try:
            result[0] = input(prompt)
        except Exception:
            pass

    t = threading.Thread(target=_get, daemon=True)
    t.start()
    t.join(timeout)
    return result[0]


def _otp_from_json(text):
    try:
        data = json.loads(text)
    except Exception:
        return None
    keys = ("otp_code", "sms_code", "parsedCode", "code")
    stack = [data]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k in keys:
                v = cur.get(k)
                if v is not None:
                    s = str(v).strip()
                    if re.fullmatch(r"\d{5}", s):
                        return s
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def _extract_sms_code(text):
    if not text:
        return None
    m = re.search(r"\|?(?<!\d)(\d{5})\s+is your Facebook confirmation code", text)
    if m:
        return m.group(1)
    m = re.search(r"STATUS_OK:(\d{5})(?!\d)", text)
    if m:
        return m.group(1)
    code = _otp_from_json(text)
    if code:
        return code
    m = re.search(r"(?:code|otp|verification|confirm)[^0-9]{0,40}?(\d{5})(?!\d)",
                  text, re.I)
    if m:
        return m.group(1)
    if re.fullmatch(r"\d{5}", text.strip()):
        return text.strip()
    return None


_OTP_API_CACHE = {}


def _otp_get_text(url, timeout=8):
    import requests
    r = requests.get(_sms_url_fresh(url), timeout=timeout,
                     headers={"User-Agent": "Mozilla/5.0",
                              "Cache-Control": "no-cache",
                              "Pragma": "no-cache"})
    return r.text or ""


def _discover_otp_api_url(sms_url, html):
    try:
        from urllib.parse import urlparse, urljoin
        token = urlparse(sms_url).path.rstrip("/").rsplit("/", 1)[-1]
        if not token:
            return None
        srcs = re.findall(r'src="([^"]+\.js[^"]*)"', html)
        for src in srcs[:8]:
            try:
                js = _otp_get_text(urljoin(sms_url, src), 8)
            except Exception:
                continue
            if not js:
                continue
            for pat in (r'fetch\(\s*["\'](/api/[^"\']+)["\']',
                        r'["\'](/api/[a-zA-Z0-9/_-]*/?)["\']\s*\.concat',
                        r'["\'](/api/[a-zA-Z0-9/_-]*/?)["\']\s*\+'):
                m = re.search(pat, js)
                if m:
                    return urljoin(sms_url, m.group(1) + token)
    except Exception:
        pass
    return None


def _sms_url_fresh(sms_url):
    try:
        from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse
        u = urlparse(sms_url)
        q = dict(parse_qsl(u.query, keep_blank_values=True))
        q["_t"] = str(int(time.time() * 1000))
        return urlunparse(u._replace(query=urlencode(q)))
    except Exception:
        sep = "&" if "?" in sms_url else "?"
        return "%s%s_t=%d" % (sms_url, sep, int(time.time() * 1000))


def _fetch_otp_from_url(sms_url, timeout=20, interval=1):
    import re
    import requests

    target = _OTP_API_CACHE.get(sms_url) or sms_url
    discovered = target != sms_url
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(_sms_url_fresh(target), timeout=5,
                             headers={"Cache-Control": "no-cache",
                                      "Pragma": "no-cache"})
            text = r.text.strip()
            if text and not text.lower().startswith("no"):
                code = _extract_sms_code(text)
                if code:
                    return code
                m = re.search(r'\|(\d{5})\s+is your Facebook confirmation code', text)
                if m:
                    return m.group(1)
                head = text.lower()[:200]
                if not discovered and ("<html" in head or "<!doctype" in head):
                    api = _discover_otp_api_url(sms_url, text)
                    discovered = True
                    if api:
                        _OTP_API_CACHE[sms_url] = api
                        target = api
                        continue
                m = re.search(r"\b\d{5}\b", text)
                if m:
                    return m.group(0)
        except Exception:
            pass
        time.sleep(interval)
    return None


def _fb_confirm_state(page):
    try:
        if page.get_by_label("Confirmation code", exact=True).count() > 0:
            return "needs-code"
    except Exception:
        pass
    try:
        url = (page.url or "").lower()
    except Exception:
        return "unknown"
    if "/r.php" in url or "/reg" in url:
        return "unknown"
    if "confirmemail" in url or "checkpoint" in url or "confirm" in url:
        return "needs-code"
    try:
        _code_input = page.locator('input[name="code"]').first
        if _code_input.count() > 0 and _code_input.is_visible():
            return "needs-code"
    except Exception:
        pass
    try:
        _body = page.locator("body").inner_text(timeout=4000).lower()
    except Exception:
        return "unknown"
    if "enter the confirmation code" in _body:
        return "needs-code"
    if any(w in _body for w in GATE_WORDS):
        return "gate"
    return "confirmed"


def _poll_sms_once(sms_url):
    if not sms_url:
        return None
    target = _OTP_API_CACHE.get(sms_url) or sms_url
    text = ""
    status = None
    try:
        import requests
        r = requests.get(_sms_url_fresh(target), timeout=8,
                         headers={"Cache-Control": "no-cache",
                                  "Pragma": "no-cache"})
        status = r.status_code
        if status == 200:
            text = (r.text or "").strip()
    except Exception:
        try:
            req = urllib.request.Request(_sms_url_fresh(target), headers={
                "User-Agent": "Mozilla/5.0",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache"})
            with urllib.request.urlopen(req, timeout=8) as r:
                status = r.getcode()
                if status == 200:
                    text = r.read().decode("utf-8", "ignore").strip()
        except Exception:
            return None
    if status != 200 or not text or text.lower().startswith("no"):
        return None
    code = _extract_sms_code(text)
    if code and re.fullmatch(r"\d{5}", code):
        return code
    return None


def _click_resend_once(page):
    expander_selectors = [
        'button:has-text("Didn\'t get the code")',
        'a:has-text("Didn\'t get the code")',
        '[role="button"]:has-text("Didn\'t get the code")',
        'button:has-text("Need another way")',
        'a:has-text("Need another way")',
        'button:has-text("Try another way")',
        'a:has-text("Try another way")',
        'button:has-text("More options")',
    ]
    for sel in expander_selectors:
        try:
            btn = page.locator(sel).first
            if btn.count() > 0 and btn.is_visible(timeout=500):
                btn.click()
                log("  otp: expander clicked to reveal resend")
                break
        except Exception:
            continue

    resend_selectors = [
        'button:has-text("Resend")',
        'a:has-text("Resend")',
        '[role="button"]:has-text("Resend")',
        'button:has-text("Send code again")',
        'a:has-text("Send again")',
        '[role="button"]:has-text("Send again")',
        'button:has-text("Resend SMS")',
        'a:has-text("Resend SMS")',
        'button:has-text("Resend code")',
        'a:has-text("Resend code")',
    ]
    for _ in range(7):
        for sel in resend_selectors:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible(timeout=500):
                    btn.click()
                    log("  otp: resend clicked (once)")
                    return 1
            except Exception:
                continue
        time.sleep(0.3)
    return 0


def _confirm_state_machine(page, sms_url=None, timeout=60):
    deadline = time.time() + timeout
    early_code = None
    last_sms_poll = 0
    while time.time() < deadline:
        state = _fb_confirm_state(page)
        if state != "unknown":
            log(f"  confirm: state={state} (after submit)")
            return state, early_code
        if sms_url and time.time() - last_sms_poll >= 3:
            last_sms_poll = time.time()
            try:
                _c = _poll_sms_once(sms_url)
            except Exception:
                _c = None
            if _c:
                if early_code is None:
                    log("  confirm: a code is already waiting in the SMS inbox (early catch)")
                early_code = _c
        time.sleep(0.5)
    log(f"  confirm: state still unknown after {timeout}s")
    return "unknown", early_code


def _click_resend_twice(page):
    """Click the resend code button ONCE (triggers OTP delivery)."""
    # Brief human pause - a person reads the confirm page first
    human_pause(0.4, 1.0)
    # First: click the expander below Continue to reveal resend option
    expander_selectors = [
        'button:has-text("Didn\'t get the code")',
        'a:has-text("Didn\'t get the code")',
        '[role="button"]:has-text("Didn\'t get the code")',
        'button:has-text("Need another way")',
        'a:has-text("Need another way")',
        'button:has-text("Try another way")',
        'a:has-text("Try another way")',
        'button:has-text("More options")',
    ]
    for sel in expander_selectors:
        try:
            btn = page.locator(sel).first
            if btn.count() > 0 and btn.is_visible(timeout=100):
                human_click(page, btn)
                log("  otp: expander clicked to reveal resend")
                break
        except Exception:
            continue

    resend_selectors = [
        'button:has-text("Resend")',
        'a:has-text("Resend")',
        '[role="button"]:has-text("Resend")',
        'button:has-text("Send code again")',
        'a:has-text("Send again")',
        '[role="button"]:has-text("Send again")',
        'button:has-text("Resend SMS")',
        'a:has-text("Resend SMS")',
        'button:has-text("Resend code")',
        'a:has-text("Resend code")',
    ]
    # Poll briefly for the resend button to appear, click it ONCE.
    for _ in range(10):  # up to ~2s for it to appear
        for sel in resend_selectors:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible(timeout=100):
                    human_click(page, btn)
                    log("  otp: resend clicked (once)")
                    return 1
            except Exception:
                continue
        time.sleep(0.2)
    return 0



def _auto_fetch_cycle_numbers(page, sms_url, early_code=None):
    if not sms_url:
        log(" otp: no SMS URL for this number — manual window only")
        return None
    human_pause(2.0, 2.0)
    _click_resend_twice(page)
    log(" otp: auto-fetching OTP from SMS link...")
    code = _fetch_otp_from_url(sms_url, timeout=25)
    if code:
        log(" otp: OTP received from the SMS URL")
        return code
    if early_code and re.fullmatch(r"\d{5}", str(early_code)):
        log(" otp: post-resend fetch empty — falling back to the code already waiting in the inbox")
        return str(early_code)
    log(" otp: auto-fetch failed, manual input needed")
    return None


_MICROSOFT_EMAIL_DOMAINS = (
    "outlook.com", "hotmail.com", "live.com", "msn.com",
)

_OUTLOOK_GATE_PHRASES = (
    "captcha", "verify your identity", "unusual activity",
    "can't sign in", "couldn't find an account", "doesn't exist",
    "your account or password is incorrect", "incorrect password",
    "account has been locked", "is locked", "enter the code",
    "verification code", "we need to verify", "help us protect",
    "something went wrong", "try again",
)


def _is_microsoft_email(email):
    if not email or "@" not in email:
        return False
    dom = email.rsplit("@", 1)[1].strip().lower()
    return any(dom == d or dom.startswith(d.split(".")[0] + ".")
               for d in _MICROSOFT_EMAIL_DOMAINS)


def _outlook_gate_text(page):
    try:
        body = page.locator("body").inner_text(timeout=4000).lower()
    except Exception:
        return None
    for phrase in _OUTLOOK_GATE_PHRASES:
        if phrase in body:
            return phrase
    return None


def _outlook_click_submit(page):
    for sel in ('input[type="submit"]', 'button[type="submit"]'):
        try:
            btn = page.locator(sel).first
            if btn.count() > 0:
                btn.wait_for(state="visible", timeout=3000)
                btn.click(timeout=8000)
                return True
        except Exception:
            continue
    for name in ("Next", "Sign in"):
        try:
            btn = page.get_by_role("button", name=name, exact=True).first
            if btn.count() > 0:
                btn.wait_for(state="visible", timeout=3000)
                btn.click(timeout=8000)
                return True
        except Exception:
            continue
    return False


def _outlook_profile_dir(email):
    local = (email or "").split("@", 1)[0].lower()
    clean = "".join(c if c.isalnum() else "_" for c in local)[:24].strip("_") or "mail"
    digest = hashlib.sha1((email or "").strip().lower().encode("utf-8")).hexdigest()[:8]
    return OUTLOOK_PROFILES_DIR / f"{clean}_{digest}"


def _save_outlook_profile(email, device, storage_state):
    try:
        d = _outlook_profile_dir(email)
        d.mkdir(parents=True, exist_ok=True)
        (d / "storage_state.json").write_text(json.dumps(storage_state, indent=2))
        (d / "info.txt").write_text(
            f"email: {email}\ncreated: {time.strftime('%Y-%m-%d %H:%M')}\n")
        return True
    except Exception as e:
        log(f"  outlook: could not save the Outlook profile for {email}: {str(e)[:100]}")
        return False


def _load_outlook_profile(email):
    try:
        d = _outlook_profile_dir(email)
        state_path = d / "storage_state.json"
        if not state_path.is_file() or state_path.stat().st_size == 0:
            return None, None
        state = json.loads(state_path.read_text())
        if not isinstance(state, dict) or not state.get("cookies"):
            log(f"  outlook: saved profile for {email} is empty/corrupt — will log in once and re-save")
            return None, None
        return None, state_path
    except Exception:
        return None, None


def _save_outlook_session(email, ctx, device):
    try:
        state = ctx.storage_state()
    except Exception as e:
        log(f"  outlook: could not read the session for {email}: {str(e)[:100]}")
        return False
    return _save_outlook_profile(email, device, state)


def _outlook_login(page, email, password):
    try:
        page.goto("https://outlook.live.com/mail/0/inbox",
                  wait_until="domcontentloaded", timeout=30000)
    except Exception:
        return False
    human_pause(2.0, 3.0)
    gate = _outlook_gate_text(page)
    if gate:
        log(f"  outlook: gate on the login page ({gate}) — no submit, manual fallback")
        return False
    try:
        if "outlook.live.com/mail" in (page.url or ""):
            return True
    except Exception:
        pass
    email_filled = False
    for sel in ('input[name="loginfmt"]', 'input[type="email"]'):
        try:
            field = page.locator(sel).first
            if field.count() > 0:
                field.wait_for(state="visible", timeout=5000)
                human_type(page, field, email)
                email_filled = True
                break
        except Exception:
            continue
    if not email_filled:
        try:
            field = page.get_by_role("textbox", name="Email").first
            field.wait_for(state="visible", timeout=5000)
            human_type(page, field, email)
            email_filled = True
        except Exception:
            email_filled = False
    if not email_filled:
        log("  outlook: email field not found — manual fallback")
        return False
    human_pause(1.0, 2.0)
    if not _outlook_click_submit(page):
        log("  outlook: Next button not found — manual fallback")
        return False
    human_pause(2.0, 3.0)
    gate = _outlook_gate_text(page)
    if gate:
        log(f"  outlook: gate after the email step ({gate}) — no submit, manual fallback")
        return False
    pwd_field = None
    _deadline = time.time() + 15
    while time.time() < _deadline and pwd_field is None:
        try:
            if "outlook.live.com/mail" in (page.url or ""):
                return True
        except Exception:
            pass
        for sel in ('input[name="passwd"]', 'input[type="password"]'):
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    pwd_field = loc
                    break
            except Exception:
                continue
        if pwd_field is None:
            time.sleep(0.5)
    if pwd_field is None:
        gate = _outlook_gate_text(page)
        log(f"  outlook: password field never appeared"
            f"{' (gate: ' + gate + ')' if gate else ''} — manual fallback")
        return False
    try:
        human_type(page, pwd_field, password)
    except Exception:
        log("  outlook: password field not fillable — manual fallback")
        return False
    human_pause(1.0, 2.0)
    if not _outlook_click_submit(page):
        log("  outlook: Sign in button not found — manual fallback")
        return False
    human_pause(2.0, 3.0)
    try:
        yes_btn = page.get_by_role("button", name="Yes", exact=True).first
        if yes_btn.count() > 0 and yes_btn.is_visible():
            yes_btn.click(timeout=5000)
            human_pause(1.0, 2.0)
    except Exception:
        pass
    _deadline = time.time() + 20
    while time.time() < _deadline:
        try:
            if "outlook.live.com/mail" in (page.url or ""):
                return True
        except Exception:
            pass
        gate = _outlook_gate_text(page)
        if gate:
            log(f"  outlook: gate after sign-in ({gate}) — manual fallback")
            return False
        time.sleep(0.5)
    log("  outlook: inbox never loaded after sign-in — manual fallback")
    return False


def _outlook_find_facebook_code(page):
    row = None
    for sel in ('[role="option"]:has-text("Facebook")',
                '[aria-label*="Facebook" i]'):
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                row = loc
                break
        except Exception:
            continue
    if row is None:
        return None
    try:
        row.click(timeout=5000)
    except Exception:
        return None
    human_pause(1.5, 2.5)
    blob = ""
    for sel in ('[aria-label*="Message body" i]',
                '[aria-label*="Reading pane" i]', '[role="main"]'):
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                txt = loc.inner_text(timeout=4000)
                if txt and "facebook" in txt.lower():
                    blob = txt
                    break
        except Exception:
            continue
    if not blob:
        try:
            blob = page.locator("body").inner_text(timeout=4000)
        except Exception:
            return None
    if "facebook" not in blob.lower():
        return None
    code = _extract_sms_code(blob)
    if code and re.fullmatch(r"\d{5}", code):
        return code
    return None


def wait_for_outlook_code(browser, email, password, timeout=60,
                          fb_page=None, device=None, is_spoofed=False):
    if not browser or not email:
        return None
    if not _is_microsoft_email(email):
        log("  outlook: not a Microsoft email — skipping inbox auto-read, manual window instead")
        return None
    _t_start = time.time()
    _saved_device, _state_path = _load_outlook_profile(email)
    _use_saved = _state_path is not None
    if _use_saved:
        log("  outlook: saved Outlook profile found — opening the inbox directly, no login")
    elif not password:
        log("  outlook: no saved Outlook profile and no password — manual window instead")
        return None
    else:
        log("  outlook: no saved Outlook profile — one login, then the session is saved (60s, separate context)...")
    octx = None
    try:
        try:
            if is_spoofed:
                kwargs = {}
            elif _use_saved and _saved_device:
                kwargs = _device_context_kwargs(_saved_device)
            elif device:
                kwargs = _device_context_kwargs(device)
            else:
                kwargs = {}
        except Exception:
            try:
                kwargs = _device_context_kwargs(device) if device else {}
            except Exception:
                kwargs = {}
        if _use_saved:
            kwargs["storage_state"] = str(_state_path)
        octx = browser.new_context(**kwargs)
        page = octx.new_page()
        try:
            page.set_default_timeout(15000)
        except Exception:
            pass
        if not is_spoofed:
            apply_stealth(page, _languages_for_locale(device["locale"]) if device else None)
        try:
            page.goto("https://outlook.live.com/mail/0/inbox",
                      wait_until="domcontentloaded", timeout=30000)
        except Exception:
            if _use_saved and password:
                log("  outlook: saved profile did not load the inbox — falling back to one login")
                _use_saved = False
            else:
                return None
        if _use_saved:
            time.sleep(2)
            try:
                _u = (page.url or "").lower()
            except Exception:
                _u = ""
            if "login.live.com" in _u or _outlook_gate_text(page):
                if not password:
                    log("  outlook: saved Outlook session expired and no password — manual window instead")
                    return None
                log("  outlook: saved Outlook session expired — one login to refresh it")
                _use_saved = False
        if not _use_saved:
            try:
                octx.close()
            except Exception:
                pass
            try:
                _login_kwargs = {} if is_spoofed else (
                    _device_context_kwargs(device) if device else {})
            except Exception:
                _login_kwargs = {}
            octx = browser.new_context(**_login_kwargs)
            page = octx.new_page()
            try:
                page.set_default_timeout(15000)
            except Exception:
                pass
            if not is_spoofed:
                apply_stealth(page, _languages_for_locale(device["locale"]) if device else None)
            if not _outlook_login(page, email, password):
                return None
            _save_outlook_session(email, octx, device or {})
            log("  outlook: session saved to the Outlook profile — next use needs no login")
        t0 = time.time()
        last_move = t0
        last_refresh = t0
        last_fb_check = t0
        while time.time() - t0 < timeout:
            if fb_page is not None and time.time() - last_move >= 15:
                try:
                    vp = fb_page.viewport_size or {"width": 1366, "height": 768}
                    human_mouse_move(fb_page, random.randint(0, vp["width"] - 1),
                                     random.randint(0, vp["height"] - 1))
                except Exception:
                    pass
                last_move = time.time()
            if fb_page is not None and time.time() - last_fb_check >= 10:
                last_fb_check = time.time()
                _st = _fb_confirm_state(fb_page)
                if _st == "gate":
                    log("  outlook: Facebook page hit a gate while waiting for the code — falling back to the manual window")
                    return None
                if _st == "confirmed":
                    log("  outlook: Facebook page already left the confirm state — no code needed")
                    return None
            code = _outlook_find_facebook_code(page)
            if code:
                _re_dev = _saved_device if _saved_device else (device or {})
                if _re_dev:
                    try:
                        _save_outlook_session(email, octx, _re_dev)
                    except Exception:
                        pass
                log(f"  outlook: FB code fetched from the inbox in {time.time() - _t_start:.1f}s"
                    f" ({'saved profile, no login' if _use_saved else 'one login, session saved'})")
                return code
            if _outlook_gate_text(page):
                log("  outlook: gate/checkpoint appeared in the inbox — falling back to the manual window")
                return None
            if time.time() - last_refresh >= 10:
                try:
                    page.goto("https://outlook.live.com/mail/0/inbox",
                              wait_until="domcontentloaded", timeout=20000)
                except Exception:
                    pass
                last_refresh = time.time()
            time.sleep(1)
        log(f"  outlook: no Facebook code in the inbox after {timeout}s — falling back to the manual window")
        return None
    except Exception as e:
        log(f"  outlook: inbox auto-read error ({str(e)[:80]}) — falling back to the manual window")
        log(f"  outlook: inbox auto-read full error: {e}")
        return None
    finally:
        try:
            if octx is not None:
                octx.close()
        except Exception:
            pass


def _find_continue_button(page, timeout_s=12):
    selectors = [
        'button:has-text("Continue")',
        'a:has-text("Continue")',
        '[role="button"]:has-text("Continue")',
        'button:has-text("Confirm")',
        'a:has-text("Confirm")',
        '[role="button"]:has-text("Confirm")',
        'button:has-text("Next")',
        'a:has-text("Next")',
        '[role="button"]:has-text("Next")',
        'button:has-text("Submit")',
        'a:has-text("Submit")',
        '[role="button"]:has-text("Submit")',
    ]
    deadline = time.time() + timeout_s
    while True:
        for sel in selectors:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0:
                    btn.wait_for(state="visible", timeout=500)
                    return btn
            except Exception:
                continue
        if time.time() >= deadline:
            return None
        time.sleep(0.5)


def _show_profile_in_view(page, c_user):
    """Open the profile, bring it to the front, and keep it in
    view for a short human moment (3-5s, random, never more) so
    the profile feed is actually seen before the next account."""
    _hold = random.uniform(3.0, 5.0)
    _start = time.time()
    try:
        _on_profile = f"/{c_user}" in page.url.lower()
    except Exception:
        _on_profile = True
    if not _on_profile:
        try:
            page.goto(f"https://www.facebook.com/{c_user}",
                      wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass
    try:
        page.bring_to_front()
    except Exception:
        pass
    # Let the feed render inside the hold window
    while time.time() - _start < _hold:
        try:
            _ready = page.evaluate("""() => {
                const m = document.querySelector('[role="main"]');
                if (!m) return false;
                const r = m.getBoundingClientRect();
                return r.height > 200 && (m.innerText || '').trim().length > 50;
            }""")
            if _ready:
                break
        except Exception:
            pass
        time.sleep(0.5)
    _left = _hold - (time.time() - _start)
    if _left > 0:
        time.sleep(_left)
    log(f"  fb: Profile feed shown ({_hold:.1f}s)")



def get_contact_choice(default):
    _num = {"tmailor": "1", "numbers": "2", "emails": "3",
            "mailgun": "4"}[default]
    _ui_menu("CONTACT", [
        ("1", "Tmailor", ""),
        ("2", "Phone numbers", ""),
        ("3", "Emails", ""),
        ("4", "Mailgun", ""),
    ])
    choice = _ui_prompt("1/2/3/4", _num)
    if choice == "1":
        return "tmailor"
    if choice == "2":
        return "numbers"
    if choice == "3":
        return "emails"
    if choice == "4":
        return "mailgun"
    return default


def resolve_contact_method():
    env = os.environ.get("FB_CONTACT", "").strip().lower()
    if env == "outlook":
        env = "emails"
    if env in ("tmailor", "numbers", "emails", "mailgun"):
        log(f"  contact method: {env} (from FB_CONTACT)")
        _ui_crumb_add("Contact", _CONTACT_DISPLAY[env])
        return env
    if env:
        log(f"  FB_CONTACT={env!r} not recognised (want tmailor|numbers|emails|mailgun); using default")
    default = "numbers" if LOCAL_MODE else "tmailor"
    try:
        if sys.stdin.isatty():
            _method = get_contact_choice(default)
            _ui_crumb_add("Contact", _CONTACT_DISPLAY[_method])
            return _method
    except Exception:
        pass
    _ui_crumb_add("Contact", _CONTACT_DISPLAY[default])
    return default


def get_country_choice():
    while True:
        _ui_menu("COUNTRY", [
            ("1", "India", ""),
            ("2", "USA", ""),
            ("3", "UK", ""),
            ("4", "Europe", ""),
            ("5", "Australia", ""),
            ("6", "Singapore", ""),
        ])
        choice = _ui_prompt("1-6", "")
        region = {"1": "IN", "2": "US", "3": "UK", "4": "EU", "5": "AU",
                  "6": "SG"}.get(choice)
        if region:
            return region
        ui(_c("33", "  Invalid choice — pick 1-6."))


_IP_GEO_CACHE = {}
_IP_COUNTRY_MAP = {
    "AU": "AU", "US": "US", "GB": "UK", "IN": "IN", "SG": "SG",
}
_IP_EU_COUNTRY_CODES = frozenset({
    "DE", "FR", "ES", "IT", "NL", "AT", "BE", "IE", "PT", "GR",
    "PL", "CZ", "SK", "HU", "SI", "HR", "RO", "BG", "EE", "LV",
    "LT", "LU", "MT", "CY", "SE", "DK", "FI",
})


def _detect_ip_country():
    if "region" in _IP_GEO_CACHE:
        return _IP_GEO_CACHE["region"]
    region = None
    try:
        import requests
        r = requests.get("http://ip-api.com/json/", timeout=5)
        if r.status_code == 200:
            d = r.json()
            if isinstance(d, dict) and d.get("status") == "success":
                cc = (d.get("countryCode") or "").upper()
                region = _IP_COUNTRY_MAP.get(cc)
                if region is None and cc in _IP_EU_COUNTRY_CODES:
                    region = "EU"
                _IP_GEO_CACHE["country"] = d.get("country", "") or ""
                _IP_GEO_CACHE["city"] = d.get("city", "") or ""
                _IP_GEO_CACHE["ip_hash"] = (
                    hashlib.sha256((d.get("query") or "").encode("utf-8")
                                   ).hexdigest()[:16]
                    if d.get("query") else None)
                _IP_GEO_CACHE["hosting"] = bool(d.get("hosting"))
                _IP_GEO_CACHE["proxy"] = bool(d.get("proxy"))
    except Exception as e:
        log(f"  ip-detect: lookup failed ({e}); continuing without IP country")
    _IP_GEO_CACHE["region"] = region
    return region


def resolve_location_country():
    global LOCATION_COUNTRY
    ip_region = _detect_ip_country()
    if ip_region:
        LOCATION_COUNTRY = ip_region
        log(f"  location country: {ip_region} ({_COUNTRIES[ip_region]}) "
            f"(IP-detected: {_IP_GEO_CACHE.get('country', '')} — "
            f"{_IP_GEO_CACHE.get('city', '')})")
        _ui_crumb_add("Location", _COUNTRIES[ip_region])
        return ip_region
    LOCATION_COUNTRY = SELECTED_COUNTRY
    log(f"  location country: {SELECTED_COUNTRY} ({_COUNTRIES[SELECTED_COUNTRY]}) "
        f"(IP detection unavailable — using selected country)")
    _ui_crumb_add("Location", _COUNTRIES[SELECTED_COUNTRY])
    return SELECTED_COUNTRY


def resolve_country():
    global SELECTED_COUNTRY
    env = os.environ.get("FB_COUNTRY", "").strip().lower()
    if env:
        region = _FB_COUNTRY_ALIASES.get(env)
        if region:
            SELECTED_COUNTRY = region
            log(f"  country: {region} ({_COUNTRIES[region]}) (from FB_COUNTRY)")
            _ui_crumb_add("Country", _COUNTRIES[region])
            return region
        log(f"  FB_COUNTRY={env!r} not recognised (want USA|UK|IN|EU|AU|SG); asking on the terminal")
    try:
        if sys.stdin.isatty():
            region = get_country_choice()
            SELECTED_COUNTRY = region
            log(f"  country: {region} ({_COUNTRIES[region]}) (picked on the menu)")
            _ui_crumb_add("Country", _COUNTRIES[region])
            return region
    except Exception:
        pass
    msg = ("  ERROR: no country resolved — no FB_COUNTRY set and no "
           "terminal to ask on. Set FB_COUNTRY (USA|UK|IN|EU|AU|SG) "
           "or run on a terminal and pick a country. Stopping — no "
           "country is ever assumed, and the country is never taken "
           "from the IP.")
    log(msg)
    with _TERM_LOCK:
        print(_c("31", msg), flush=True)
    sys.exit(1)


def get_c_user_uid(ctx):
    try:
        for c in ctx.cookies():
            if c.get("name") == "c_user" and c.get("value", "").isdigit():
                return c["value"]
    except Exception:
        pass
    return None


MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def visible_text_inputs(page):
    try:
        return page.locator("input[type='text']:visible").all()
    except Exception:
        return []


def visible_password_input(page):
    try:
        loc = page.locator("input[type='password']:visible").first
        loc.wait_for(state="visible", timeout=2000)
        return loc
    except Exception:
        return None


def text_input_by_index(page, n):
    try:
        inputs = visible_text_inputs(page)
        if len(inputs) >= n:
            loc = inputs[n - 1]
            loc.wait_for(state="visible", timeout=2000)
            return loc
        return None
    except Exception:
        return None


def wait_for_new_signup_form(page, timeout=30000):
    deadline = time.time() + timeout / 1000.0
    last_counts = None
    while time.time() < deadline:
        try:
            n_text = page.locator("input[type='text']:visible").count()
            n_pass = page.locator("input[type='password']:visible").count()
            counts = (n_text, n_pass)
            if counts != last_counts:
                log(f"  form-poll: text={n_text} password={n_pass} url={page.url}")
                last_counts = counts
            if n_text >= 3 and n_pass >= 1:
                return True
        except Exception as e:
            log(f"  form-poll: count error: {str(e)[:100]}")
        time.sleep(0.3)
    try:
        state = page.evaluate("document.readyState")
    except Exception:
        state = "?"
    try:
        log(f"  form-poll: TIMEOUT after {timeout/1000:.0f}s; last counts={last_counts}; readyState={state}; url={page.url}; title={page.title()!r}")
    except Exception:
        pass
    return False


def click_option_by_text(page, value, timeout=5000):
    options = page.get_by_role("option", name=value, exact=True)
    for attempt in (1, 2):
        try:
            options.first.wait_for(state="attached", timeout=timeout)
        except Exception:
            log(f"  option: '{value}' not attached after {timeout}ms (attempt {attempt})")
            if attempt == 1:
                time.sleep(random.uniform(0.8, 1.5))
                continue
            return False
        try:
            n_matches = options.count()
        except Exception:
            n_matches = "?"
        log(f"  option: '{value}' attached, matches={n_matches} (attempt {attempt})")

        for opt in options.all():
            try:
                opt.scroll_into_view_if_needed(timeout=5000)
            except Exception:
                pass
            try:
                if opt.is_visible():
                    opt.click(timeout=10000)
                    log(f"  option: '{value}' clicked (scrolled into view, attempt {attempt})")
                    return True
            except Exception:
                continue

        try:
            for key in (["ArrowDown"] * 40 + ["End"]):
                try:
                    page.keyboard.press(key)
                except Exception:
                    break
                time.sleep(0.15)
                for opt in options.all():
                    try:
                        if opt.is_visible():
                            opt.click(timeout=10000)
                            log(f"  option: '{value}' clicked (key-navigated via {key}, attempt {attempt})")
                            return True
                    except Exception:
                        continue
        except Exception:
            pass

        try:
            options.first.click(timeout=5000, force=True)
            log(f"  option: '{value}' clicked (force-click, attempt {attempt})")
            return True
        except Exception as e:
            log(f"  option: '{value}' force-click failed (attempt {attempt}): {str(e)[:80]}")

        if attempt == 1:
            log(f"  option: '{value}' not clickable yet, waiting and retrying once")
            time.sleep(random.uniform(0.8, 1.5))
    return False


def _combobox_shows(page, combo, wanted):
    try:
        txt = (combo.inner_text(timeout=3000) or "").strip()
    except Exception:
        return True
    if not txt:
        return True
    if wanted.lower() in txt.lower():
        return True
    opposite = "male" if wanted.lower() == "female" else "female"
    if opposite in txt.lower():
        return False
    return True


def set_combobox_value(page, combo_index, value, label):
    combo = None
    try:
        named = page.get_by_role("combobox", name=f"Select {label}", exact=True).first
        named.wait_for(state="attached", timeout=3000)
        combo = named
    except Exception:
        combo = None
    if combo is None:
        combo = page.get_by_role("combobox").nth(combo_index)
    try:
        combo.click(timeout=8000)
    except Exception as e:
        log(f"  combobox: FAILED to open {label} (index {combo_index}): {str(e)[:100]}")
        return False
    time.sleep(random.uniform(0.5, 1.5))
    if click_option_by_text(page, value):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        if _combobox_shows(page, combo, value):
            log(f"  combobox: {label}={value} set")
            return True
        log(f"  combobox: {label} click landed but the box shows another value — re-opening")
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    time.sleep(random.uniform(0.5, 1.0))
    try:
        combo.click(timeout=8000)
    except Exception as e:
        log(f"  combobox: FAILED to re-open {label}: {str(e)[:100]}")
        return False
    time.sleep(random.uniform(0.5, 1.5))
    if click_option_by_text(page, value):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        if _combobox_shows(page, combo, value):
            log(f"  combobox: {label}={value} set (after re-open)")
            return True
        log(f"  combobox: {label} still shows another value after re-open")
    log(f"  combobox: FAILED to set {label}={value} (option not found)")
    return False


def set_dob_comboboxes(page, day, month, year):
    _fb_months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    _month_abbr = _fb_months[month - 1]
    ok = True
    for combo_name, opt_name, use_exact in [
        ("Select Month", _month_abbr, False),
        ("Select Day", str(day), True),
        ("Select Year", str(year), True),
    ]:
        try:
            combo = page.get_by_role("combobox", name=combo_name)
            human_click(page, combo)
            listbox = page.get_by_role("listbox").first
            listbox.wait_for(state="visible", timeout=5000)
            human_click(page, page.get_by_role(
                "option", name=opt_name, exact=use_exact))
            try:
                listbox.wait_for(state="hidden", timeout=3000)
            except Exception:
                pass
            log(f"  Birthday {combo_name} -> {opt_name}")
            human_pause(0.5, 1.0)
        except Exception as e:
            log(f"  Birthday {combo_name} FAILED: {str(e)[:120]}")
            ok = False
    return ok


def set_gender_new(page, gender):
    wanted = "Female" if gender == "F" else "Male"
    ok = False
    try:
        combo = page.locator('[role="combobox"]:has-text("Select your gender")').first
        try:
            combo.wait_for(timeout=3000)
        except Exception:
            log("  Gender by text not found, trying 4th combobox")
            combo = page.get_by_role("combobox").nth(3)
            combo.wait_for(timeout=5000)
        human_click(page, combo)
        listbox = page.get_by_role("listbox").first
        listbox.wait_for(state="visible", timeout=5000)
        option = page.get_by_role("option", name=wanted, exact=True)
        human_click(page, option)
        try:
            listbox.wait_for(state="hidden", timeout=3000)
        except Exception:
            pass
        human_pause(0.3, 0.6)
        combo_text = combo.inner_text()
        if wanted.lower() in combo_text.lower():
            log(f"  Gender -> {wanted} (verified)")
            ok = True
        else:
            log(f"  Gender click done but not verified: {combo_text}")
            ok = True
    except Exception as e:
        log(f"  Gender FAILED: {str(e)[:120]}")
    human_pause(0.5, 1.0)
    return ok


def _ensure_submit_in_view(page, submit_locator, label="submit"):
    try:
        _vp = page.viewport_size or {"width": 1366, "height": 768}
    except Exception:
        _vp = {"width": 1366, "height": 768}
    _vw = _vp.get("width") or 1366
    _vh = _vp.get("height") or 768

    def _fully_in_view(box):
        return (box is not None
                and box.get("x", 0) >= 0 and box.get("y", 0) >= 0
                and box.get("x", 0) + box.get("width", 0) <= _vw
                and box.get("y", 0) + box.get("height", 0) <= _vh)

    for _attempt in (1, 2):
        try:
            _box = submit_locator.bounding_box(timeout=5000)
        except Exception as e:
            log(f"  submit-view: {label} bounding box unreadable "
                f"(attempt {_attempt}): {str(e)[:80]}")
            return False
        if _box is None:
            log(f"  submit-view: {label} has no bounding box "
                f"(attempt {_attempt})")
            return False
        log(f"  submit-view: {label} box x={_box['x']:.0f} "
            f"y={_box['y']:.0f} w={_box['width']:.0f} "
            f"h={_box['height']:.0f} viewport={_vw}x{_vh} "
            f"(attempt {_attempt})")
        if _fully_in_view(_box):
            return True
        try:
            submit_locator.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        try:
            submit_locator.evaluate(
                """(el) => { const r = el.getBoundingClientRect();
                    const target = r.top + window.scrollY
                        - (window.innerHeight / 2) + (r.height / 2);
                    window.scrollTo({top: target, behavior: 'instant'}); }""")
        except Exception:
            pass
        time.sleep(random.uniform(0.4, 0.8))
    try:
        _box = submit_locator.bounding_box(timeout=5000)
    except Exception:
        _box = None
    if _box is not None:
        log(f"  submit-view: {label} box x={_box['x']:.0f} "
            f"y={_box['y']:.0f} w={_box['width']:.0f} "
            f"h={_box['height']:.0f} viewport={_vw}x{_vh} (final)")
        if _fully_in_view(_box):
            return True
    log(f"  submit-view: LOUD — {label} could NOT be brought into "
        f"view after 2 scroll attempts; box={_box} viewport={_vw}x{_vh}; "
        f"NOT clicking (a below-fold click silently does nothing)")
    return False


def click_submit_new(page):
    try:
        btn = page.get_by_role("button", name="Submit", exact=True)
        btn.wait_for(state="visible", timeout=10000)
        if _ensure_submit_in_view(page, btn, label="Submit"):
            human_pause(0.5, 1.0)
            try:
                btn.click(timeout=10000)
            except Exception:
                log("  submit: Normal click failed, trying JS click")
                btn.evaluate("el => el.click()")
        else:
            log("  submit: not in view after scroll, using JS click")
            btn.evaluate("el => el.click()")
        log("  submit: clicked role=button Submit")
        return True
    except Exception as e:
        log(f"  submit: FAILED: {str(e)[:120]}")
        return False


def click_text_action(page, texts):
    for t in texts:
        try:
            btn = page.get_by_role("button", name=t, exact=True).first
            btn.wait_for(state="visible", timeout=2000)
            btn.click(timeout=8000)
            return True
        except Exception:
            pass
        try:
            el = page.get_by_text(t, exact=True).first
            el.wait_for(state="visible", timeout=2000)
            el.click(timeout=8000)
            return True
        except Exception:
            continue
    return False


def _is_mobile_interstitial(url):
    u = (url or "").lower()
    return ("m.facebook.com" in u or "mbasic.facebook.com" in u
            or "login_via" in u)


def _goto_settle(page, url):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("load", timeout=15000)
        except Exception:
            pass
        return True
    except Exception as e:
        log(f"  nav: goto {url} failed ({str(e)[:120]})")
        return False


def _reload_on_error_page(page, max_reloads=2):
    for _try in range(max_reloads + 1):
        try:
            body = page.locator("body").inner_text(timeout=1500).lower()
        except Exception:
            body = ""
        if "something went wrong" not in body:
            return True
        if _try < max_reloads:
            log(f"  nav: Facebook showed an error screen — trying again ({_try + 1}/{max_reloads})")
            try:
                page.reload(wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            human_pause(2.0, 3.5)
    log("  nav: Facebook error page persists after reloads")
    return False


def _wait_left_reg_page(page, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            url = (page.url or "").lower()
            if "/r.php" not in url and "/reg" not in url:
                return True
        except Exception:
            pass
        try:
            if page.get_by_label("Confirmation code", exact=True).count() > 0:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def _submit_retry_ladder(page):
    if _wait_left_reg_page(page, timeout=2):
        return True
    try:
        btn = page.get_by_role("button", name="Submit", exact=True).first
        btn.wait_for(state="visible", timeout=4000)
        if not _ensure_submit_in_view(page, btn, label="Submit (retry 1)"):
            log("  submit: retry 1 skipped — Submit not in view")
        else:
            human_click(page, btn)
            log("  submit: retry 1 — human (Bezier) click on Submit")
    except Exception as e:
        log(f"  submit: retry 1 failed ({str(e)[:80]})")
    if _wait_left_reg_page(page, timeout=5):
        return True
    try:
        el = page.get_by_text("Submit", exact=True).first
        el.wait_for(state="attached", timeout=4000)
        if not _ensure_submit_in_view(page, el, label="Submit (retry 2)"):
            log("  submit: retry 2 skipped — Submit not in view")
        else:
            el.evaluate("el => el.click()")
            log("  submit: retry 2 — JS click on exact-text Submit")
    except Exception as e:
        log(f"  submit: retry 2 failed ({str(e)[:80]})")
    if _wait_left_reg_page(page, timeout=5):
        return True
    _focused = False
    try:
        btn = page.get_by_role("button", name="Submit", exact=True).first
        btn.wait_for(state="visible", timeout=4000)
        if not _ensure_submit_in_view(page, btn, label="Submit (retry 3)"):
            log("  submit: retry 3 skipped — Submit not in view")
        else:
            btn.focus(timeout=4000)
            _focused = True
            page.keyboard.press("Enter")
            log("  submit: retry 3 — focus + Enter on Submit")
    except Exception as e:
        log(f"  submit: retry 3 failed ({str(e)[:80]})")
    if _wait_left_reg_page(page, timeout=5):
        return True
    if _focused:
        try:
            page.keyboard.press("Space")
            log("  submit: retry 3b — Space on focused Submit")
        except Exception:
            pass
        if _wait_left_reg_page(page, timeout=5):
            return True
    return False


def fb_signup(ctx, page, first, last, gender, dob, contact, otp,
            browser=None, device=None, is_spoofed=False, fb_password=None):
    day, month, year = dob
    fb_password = fb_password or PASSWORD
    form_open = False
    for url in FB_SIGNUP_URLS:
        if not _goto_settle(page, url):
            continue
        if not _reload_on_error_page(page):
            return None, "facebook-error-page"
        try:
            cur = page.url or ""
        except Exception:
            cur = ""
        if _is_mobile_interstitial(cur):
            log(f"  nav: mobile redirect detected ({cur[:100]}); returning to desktop /reg/")
            _goto_settle(page, "https://www.facebook.com/reg/")
            try:
                cur = page.url or ""
            except Exception:
                cur = ""
            if _is_mobile_interstitial(cur):
                log(f"  nav: still on mobile/interstitial URL ({cur[:100]}); trying alternate desktop URL https://www.facebook.com/r.php")
                _goto_settle(page, "https://www.facebook.com/r.php")
                try:
                    cur = page.url or ""
                except Exception:
                    cur = ""
                if _is_mobile_interstitial(cur):
                    log(f"  nav: mobile redirect PERSISTENT ({cur[:100]}); failing this candidate cleanly")
                    return None, "mobile-redirect-persistent"
                log(f"  nav: alternate desktop URL landed on {cur[:100]}")
            else:
                log(f"  nav: desktop /reg/ recovered ({cur[:100]})")
        if wait_for_new_signup_form(page, timeout=30000):
            form_open = True
            break
    if not form_open:
        try:
            page.screenshot(path=str(BASE_DIR / "fb_form_debug.png"))
            log("  form: debug screenshot saved to fb_form_debug.png")
        except Exception:
            pass
        try:
            log(f"  form: NOT FOUND (nav/detection branch — poll never found the form on any URL); final url={page.url}; title={page.title()!r}")
        except Exception:
            pass
        if page_has_gate(page):
            return None, "gated"
        return None, "signup-form-not-found"

    human_pause(1.0, 2.5)
    _warm = random.uniform(2.0, 5.0)
    log(f"  warming up (reading page) {_warm:.1f}s")
    time.sleep(_warm)
    try:
        human_mouse_move(page, random.randint(200, 800),
                         random.randint(200, 500))
        human_scroll(page, 1, 2)
        page.evaluate("window.scrollBy(0, 200)")
        time.sleep(random.uniform(0.8, 1.8))
        page.evaluate("window.scrollBy(0, -200)")
        time.sleep(random.uniform(0.5, 1.0))
    except Exception:
        pass
    try:
        def _resolve_fill_inputs():
            return (
                text_input_by_index(page, 1),
                text_input_by_index(page, 2),
                text_input_by_index(page, 3),
                visible_password_input(page),
            )

        first_input, last_input, email_input, pwd_input = _resolve_fill_inputs()
        if (first_input is None or last_input is None
                or email_input is None or pwd_input is None):
            missing = [name for name, loc in (
                ("first-name", first_input), ("last-name", last_input),
                ("email", email_input), ("password", pwd_input))
                if loc is None]
            log(f"  fill: inputs missing on first check: {','.join(missing)}; re-checking once after 2s")
            for _ in range(4):
                time.sleep(0.5)
                first_input, last_input, email_input, pwd_input = _resolve_fill_inputs()
                if not (first_input is None or last_input is None
                        or email_input is None or pwd_input is None):
                    break
        if (first_input is None or last_input is None
                or email_input is None or pwd_input is None):
            if first_input is None:
                note = "fill-first-name-missing"
            elif last_input is None:
                note = "fill-last-name-missing"
            elif email_input is None:
                note = "fill-email-missing"
            else:
                note = "fill-password-missing"
            try:
                n_text = len(visible_text_inputs(page))
                n_pass = 1 if visible_password_input(page) is not None else 0
                log(f"  fill: FAILED note={note}; visible text={n_text} password={n_pass} url={page.url}")
            except Exception:
                log(f"  fill: FAILED note={note}")
            if page_has_gate(page):
                return None, "gated"
            return None, note
        try:
            _vp0 = page.viewport_size or {}
            for _fname, _floc in (("email", email_input),
                                  ("password", pwd_input)):
                try:
                    _fbox = _floc.bounding_box(timeout=3000)
                    log(f"  fill: {_fname} box={_fbox} viewport={_vp0}")
                except Exception as _be:
                    log(f"  fill: {_fname} box unreadable ({str(_be)[:60]})")
        except Exception:
            pass
        _fields = [(first_input, first), (last_input, last),
                   (email_input, contact)]
        if random.random() < 0.3:
            random.shuffle(_fields)
        for _loc, _val in _fields:
            human_type(page, _loc, _val)
            if random.random() < 0.40:
                _think = random.uniform(1.0, 2.5)
                log(f"  thinking pause {_think:.1f}s")
                time.sleep(_think)
            else:
                human_pause(0.3, 1.0)
        human_pause(0.5, 1.2)
        try:
            after = visible_text_inputs(page)
            if len(after) > 3:
                extra = after[3]
                try:
                    extra.wait_for(state="visible", timeout=2000)
                except Exception:
                    extra = None
                if extra is not None and not extra.input_value(timeout=2000):
                    human_type(page, extra, contact)
                    human_pause(0.3, 0.8)
        except Exception:
            pass
        human_type(page, pwd_input, fb_password)
        human_pause(0.3, 1.0)
        try:
            _vals = [first_input.input_value(timeout=2000),
                     last_input.input_value(timeout=2000),
                     email_input.input_value(timeout=2000)]
            _pwd_len = len(pwd_input.input_value(timeout=2000))
            _match = (_vals == [first, last, contact]
                      and _pwd_len == len(fb_password))
            if not all(_vals) or _pwd_len == 0 or not _match:
                log(f"  fill: WARNING — field values differ from typed "
                    f"(first_ok={_vals[0] == first} "
                    f"last_ok={_vals[1] == last} "
                    f"contact_ok={_vals[2] == contact} "
                    f"pwd_len={_pwd_len}/{len(fb_password)})")
        except Exception:
            pass
    except Exception as e:
        if page_has_gate(page):
            return None, "gated"
        return None, f"form-fill-failed: {e}"[:120]

    if not set_dob_comboboxes(page, day, month, year):
        return None, "dob-not-set"
    human_pause(0.3, 0.8)

    if not set_gender_new(page, gender):
        return None, "gender-not-set"

    try:
        page.evaluate("window.scrollTo(0, 0)")
        human_pause(0.8, 1.5)
        page.mouse.wheel(0, random.randint(200, 350))
        human_pause(0.6, 1.2)
    except Exception:
        pass
    human_pause(0.8, 2.0)
    _think_submit = random.uniform(1.5, 4.0)
    log(f"  thinking before submit {_think_submit:.1f}s")
    time.sleep(_think_submit)
    try:
        if not click_submit_new(page):
            try:
                page.screenshot(path=str(BASE_DIR / "fb_submit_debug.png"))
                log("  submit: debug screenshot saved to fb_submit_debug.png")
            except Exception:
                pass
            return None, "submit-not-found"
    except Exception as e:
        return None, f"submit-failed: {e}"[:120]

    _navigated = False
    try:
        page.wait_for_url(lambda url: "/r.php" not in url and "/reg" not in url, timeout=10000)
        _navigated = True
    except Exception:
        pass
    if not _navigated:
        log("  submit: Click didn't navigate, trying Enter key")
        try:
            pwd_input.click(timeout=5000)
            human_pause(0.3, 0.6)
            page.keyboard.press("Enter")
            page.wait_for_url(lambda url: "/r.php" not in url and "/reg" not in url, timeout=10000)
            _navigated = True
        except Exception:
            pass
    log(f"  submit: done (navigated: {_navigated})")

    try:
        page.wait_for_load_state("domcontentloaded", timeout=15000)
    except Exception:
        pass

    for _ in range(16):
        try:
            _u = page.url.lower()
            if "confirm" in _u or "checkpoint" in _u or "otp" in _u:
                break
            if page.get_by_label("Confirmation code", exact=True).count() > 0:
                break
        except Exception:
            pass
        time.sleep(0.4)
    time.sleep(random.uniform(0.3, 0.8))

    try:
        current_url = page.url
        log(f"  submit: after submit URL: {current_url}")
    except Exception:
        for _ in range(8):
            try:
                _probe = page.url
                break
            except Exception:
                time.sleep(0.5)
        try:
            current_url = page.url
        except Exception:
            current_url = ""
        log(f"  submit: after navigation URL: {current_url}")
    try:
        if ("/reg" in current_url or "/r.php" in current_url) and "checkpoint" not in current_url:
            try:
                page.screenshot(path=str(BASE_DIR / "fb_submit_debug.png"))
                errors = page.evaluate("""() => {
                    return Array.from(document.querySelectorAll('[role="alert"]'))
                        .map(e => e.innerText).filter(t => t.length > 0).slice(0, 5);
                }""")
            except Exception:
                errors = ["page navigating"]
            log(f"  submit: still on reg page. Errors: {errors}")
            try:
                invalids = page.evaluate("""() => {
                    return Array.from(document.querySelectorAll('input')).map(i => ({
                        label: i.getAttribute('aria-label') || i.type,
                        invalid: i.getAttribute('aria-invalid'),
                        value: i.value.slice(0, 20)
                    })).filter(x => x.invalid === 'true');
                }""")
                log(f"  submit: invalid fields: {invalids}")
            except Exception:
                pass
            return None, f"submit failed: {errors}"[:120]
    except Exception as e:
        log(f"  submit: URL check skipped (navigating): {e}")

    # Settle poll: wait until the confirm/success state is
    # actually in view before judging the ID. Early SMS polling
    # runs during the wait so a code that lands is captured on
    # first sight (a later refresh can clear it from the inbox).
    _sms_for_state = otp[1] if (otp[0] == "sms" and otp[1]) else None
    set_phase("waiting for OTP")
    _early_code = None
    _last_sms_poll = 0
    _settle_start = time.time()
    while time.time() - _settle_start < 10:
        try:
            _u = page.url
        except Exception:
            _u = ""
        try:
            _cf = page.get_by_label("Confirmation code", exact=True).count() > 0
        except Exception:
            _cf = False
        if _sms_for_state and time.time() - _last_sms_poll >= 1:
            _last_sms_poll = time.time()
            try:
                _c = _poll_sms_once(_sms_for_state)
            except Exception:
                _c = None
            if _c and _early_code is None:
                log("  confirm: a code is already waiting in the SMS inbox (early catch)")
                _early_code = _c
        if _cf or "confirmemail" in _u or "checkpoint" in _u or "confirm" in _u:
            current_url = _u
            break
        if _u and "/reg" not in _u and "/r.php" not in _u:
            current_url = _u
            break
        time.sleep(0.25)

    _has_code_field = False
    try:
        _has_code_field = page.get_by_label("Confirmation code", exact=True).count() > 0
    except Exception:
        pass
    try:
        current_url = page.url.lower()
    except Exception:
        current_url = ""
    on_confirm_page = "confirmemail" in current_url or "checkpoint" in current_url or "confirm" in current_url or _has_code_field

    uid = get_c_user_uid(ctx)
    if uid and not on_confirm_page:
        return uid, "created"

    if not on_confirm_page:
        try:
            _txt = page.locator("body").inner_text(timeout=4000).lower()
        except Exception:
            _txt = ""
        if any(p in _txt for p in ("confirmation link", "confirm your email",
                                   "click the link", "we sent you an email",
                                   "check your email")):
            log("  fb: Facebook sent an email-confirmation LINK (not a code) — no link-click flow in this driver; failing cleanly")
            return None, "email-confirmation-link-sent"
        if _fb_confirm_state(page) == "confirmed":
            uid = get_c_user_uid(ctx)
            if uid:
                return uid, "created"
        return None, "no-code-input-and-not-logged-in"


    if otp[0] == "tmailor":
        log("  fb: code page shown, waiting for the Tmailor code...")
        code = wait_for_tmailor_code(otp[1], timeout=60, page=page)
        if not code:
            if _fb_confirm_state(page) == "confirmed":
                uid = get_c_user_uid(ctx)
                if uid:
                    return uid, "created"
            return None, "no-code-from-tmailor"
    elif otp[0] == "mailgun":
        log("  fb: code page shown, waiting for the Mailgun code...")
        _mg_key, _mg_addr = otp[1]
        _mg_domain = _mg_addr.split("@")[-1] if "@" in _mg_addr else MAILGUN_DOMAIN
        code = wait_for_mailgun_code(_mg_key, _mg_domain, _mg_addr, timeout=60, page=page)
        if not code:
            if _fb_confirm_state(page) == "confirmed":
                uid = get_c_user_uid(ctx)
                if uid:
                    return uid, "created"
            return None, "no-code-from-mailgun"
    elif otp[0] == "manual":
        code = None
        _em, _pw = otp[1] if isinstance(otp[1], (tuple, list)) else (None, None)
        if _em:
            _br = browser
            if _br is None:
                try:
                    _br = ctx.browser
                except Exception:
                    _br = None
            code = wait_for_outlook_code(_br, _em, _pw, timeout=60,
                                         fb_page=page, device=device,
                                         is_spoofed=is_spoofed)
        if not code:
            _manual = _input_with_timeout("  › Facebook confirmation code (5 digits): ", 180)
            if _manual and re.fullmatch(r"\d{5}", _manual.strip()):
                code = _manual.strip()
                log("  fb: manual code entered")
            if not code:
                log("  fb: email code not received (auto-read + manual wait) — failing this ID and moving to the next")
                if _fb_confirm_state(page) == "confirmed":
                    uid = get_c_user_uid(ctx)
                    if uid:
                        return uid, "created"
                return None, "email-code-not-entered"
    else:
        if _early_code:
            code = _early_code
            log("  fb: using the code captured by early polling")
        else:
            log("  fb: code page shown, running the auto-fetch cycle (panel-aware resend + SMS poll)...")
            code = _auto_fetch_cycle_numbers(page, otp[1])
            if not code:
                log("  fb: round 1 got no code — one more resend + SMS poll...")
                code = _auto_fetch_cycle_numbers(page, otp[1])
            if not code:
                log("  fb: OTP not received. Enter manually within 10s (or wait to skip):")
                _manual = _input_with_timeout("  › Code (10s): ", 10)
                if _manual and re.fullmatch(r"\d{5}", _manual.strip()):
                    code = _manual.strip()
                    log("  fb: manual code entered")
            if not code:
                log("  fb: OTP not received by auto-fetch — failing this ID and moving to the next")
                if _fb_confirm_state(page) == "confirmed":
                    uid = get_c_user_uid(ctx)
                    if uid:
                        return uid, "created"
                return None, "otp_not_received"

    try:
        code_field = page.get_by_label("Confirmation code", exact=True)
        code_field.wait_for(state="visible", timeout=15000)
        code_field.fill(code)
        human_pause(1.0, 1.0)
        try:
            continue_btn = _find_continue_button(page)
            if continue_btn is None:
                raise Exception("Continue/Confirm/Next/Submit button not found")
            continue_btn.wait_for(state="visible", timeout=5000)
            log("  fb: clicking Continue")
            human_click(page, continue_btn)
            human_pause(1.5, 2.5)
            for _ in range(12):
                try:
                    _cu = page.url.lower()
                    if "facebook.com" in _cu and \
                            "confirm" not in _cu and \
                            "checkpoint" not in _cu:
                        break
                except Exception:
                    pass
                time.sleep(0.5)
        except Exception as e:
            log(f"  fb: Continue click failed: {e}")
    except Exception as e:
        return None, f"code-submit-failed: {e}"[:120]
    human_pause(2.0, 3.0)

    uid = get_c_user_uid(ctx)
    if uid:
        _profile_ok = False
        try:
            _final_url = page.url.lower()
            if "confirmemail" in _final_url or "checkpoint" in _final_url:
                log("  fb: Trying feed open...")
                page.goto("https://www.facebook.com/",
                          wait_until="domcontentloaded", timeout=30000)
                _last = None
                for _ in range(8):
                    _now = page.url.lower()
                    if "confirmemail" not in _now and \
                            "checkpoint" not in _now:
                        break
                    if _now == _last:
                        break
                    _last = _now
                    time.sleep(0.5)
                _final_url = page.url.lower()
            log(f"  fb: Feed URL: {page.url}")
            if "confirmemail" in _final_url or "checkpoint" in _final_url:
                log("  fb: Feed blocked - still on verification page")
            else:
                _profile_ok = True
                log("  fb: Feed opened OK")
        except Exception as e:
            log(f"  fb: Feed open skipped: {e}")
        if _profile_ok:
            return uid, "created"
        log(f"  fb: account {uid} needs manual verification")
        return uid, "profile_verification_pending"
    if _fb_confirm_state(page) == "needs-code":
        return None, "code-submitted-but-still-gated"
    return None, "code-submitted-but-not-logged-in"


def cookie_string(storage_state):
    try:
        cookies = storage_state.get("cookies", [])
        by_name = {c.get("name"): c.get("value", "") for c in cookies
                   if c.get("name")}
        order = ["datr", "wd", "c_user", "sb", "xs", "fr"]
        parts = [f"{n}={by_name[n]}" for n in order if n in by_name]
        for n, v in by_name.items():
            if n not in order:
                parts.append(f"{n}={v}")
        return "; ".join(parts)
    except Exception:
        return ""


def save_id(profile_dir, uid, device, storage_state, name, email, password=None):
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "storage_state.json").write_text(json.dumps(storage_state, indent=2))
    _label = "email" if "@" in (email or "") else "number"
    (profile_dir / "info.txt").write_text(
        f"name: {name}\n{_label}: {email}\nuid: {uid}\n"
        + (f"password: {password}\n" if password else ""))


def _dir_size(path):
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass
    except Exception:
        pass
    return total


def _fmt_mb(nbytes):
    return f"{nbytes / (1024 * 1024):.1f} MB"


def clean_old_win_profiles(keep=None):
    count = 0
    freed = 0
    failed = []
    try:
        if not PROFILES_DIR.is_dir():
            return 0, 0, []
        keep_name = None
        if keep is not None:
            keep_name = Path(keep).name
        for d in PROFILES_DIR.iterdir():
            if not d.is_dir() or not d.name.startswith("win_"):
                continue
            if d.name == "outlook_profiles":
                continue
            if keep_name is not None and d.name == keep_name:
                continue
            _size = _dir_size(d)
            _gone = False
            for _attempt in range(3):
                try:
                    shutil.rmtree(d, ignore_errors=True)
                except Exception:
                    pass
                if not d.exists():
                    _gone = True
                    break
                time.sleep(0.5)
            if _gone:
                freed += _size
                count += 1
            else:
                failed.append(d.name)
    except Exception:
        pass
    return count, freed, failed


def _clear_browser_cache(browser):
    try:
        if browser is None:
            return False
        _session = browser.new_browser_cdp_session()
        try:
            _session.send("Network.clearBrowserCache")
        finally:
            try:
                _session.detach()
            except Exception:
                pass
        return True
    except Exception:
        return False


def saved_profiles_report():
    count = 0
    total = 0
    try:
        if PROFILES_DIR.is_dir():
            for d in PROFILES_DIR.iterdir():
                if d.is_dir() and not d.name.startswith("win_"):
                    count += 1
                    total += _dir_size(d)
    except Exception:
        pass
    return count, total


def cookie_summary(storage_state):
    try:
        cookies = storage_state.get("cookies", [])
        names = [c.get("name") for c in cookies if c.get("name")]
        return f"cookies={len(cookies)}:" + ",".join(names[:8])
    except Exception:
        return "cookies=?"


def _verify_profile_open(page, uid):
    # Feed-visible check on the current page only — the profile is
    # never opened; a visible feed with no gate is the proof.
    try:
        _url = (page.url or "").lower()
    except Exception:
        _url = ""
    if "confirmemail" in _url or "checkpoint" in _url:
        log("  verify: rejected — confirmation gate in URL")
        return False
    try:
        if page.get_by_label("Confirmation code", exact=True).count() > 0:
            log("  verify: rejected — confirmation-code field present")
            return False
        if page_has_gate(page):
            return False
        body = page.locator("body").inner_text(timeout=4000).lower()
        if "enter the confirmation code" in body:
            log("  verify: rejected — confirmation-code heading present")
            return False
        if "something went wrong" in body or "this content isn't available" in body:
            return False
    except Exception:
        pass
    return True


def _save_id_gender(uid, gender):
    if not uid or gender not in ("male", "female"):
        return
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        if GENDERS_FILE.exists():
            for line in GENDERS_FILE.read_text().splitlines():
                if line.split("|", 1)[0].strip() == str(uid):
                    return
        with open(GENDERS_FILE, "a") as f:
            f.write(f"{uid}|{gender}\n")
    except Exception:
        pass


def _load_id_gender(uid):
    if not uid:
        return ""
    try:
        if not GENDERS_FILE.exists():
            return ""
        for line in GENDERS_FILE.read_text().splitlines():
            parts = line.split("|", 1)
            if len(parts) == 2 and parts[0].strip() == str(uid):
                g = parts[1].strip().lower()
                if g in ("male", "female"):
                    return g
                return ""
    except Exception:
        pass
    return ""


def _save_created_id(name, contact, uid, device, storage_state, svc, domain, password=None, gender=None, sms_url=None):
    profile_dir = PROFILES_DIR / uid
    save_id(profile_dir, uid, device, storage_state, name, contact, password=password)
    cstr = cookie_string(storage_state)
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_FILE, "a") as f:
        f.write(f"{uid}|{password or ''}|{contact}|{cstr}\n")
    if sms_url:
        _otp_backup_save(contact, sms_url)
    if gender in ("M", "F"):
        _save_id_gender(uid, "male" if gender == "M" else "female")


def _warm_up_new_id(page, uid):
    try:
        if page_has_gate(page):
            return False
        page.goto("https://www.facebook.com/",
                  wait_until="domcontentloaded", timeout=30000)
        human_pause(0.8, 1.8)
        if page_has_gate(page):
            return False
        human_scroll(page, 1, 2)
        human_pause(0.6, 1.5)
        page.goto(f"https://www.facebook.com/{uid}",
                  wait_until="domcontentloaded", timeout=30000)
        human_pause(0.8, 1.8)
        if page_has_gate(page):
            return False
        human_scroll(page, 1, 1)
        log("  warm-up: feed + own profile visited (new-user session)")
        return True
    except Exception:
        return False





VAULT_SERVICE = "FB-EC2-Creator-2FA"
VAULT_KEY_ACCOUNT = "fernet-key"

DEFAULT_VAULT_NAME = "fb_2fa_vault.json"

CODE_MIN_REMAINING_S = 5

_OTPAUTH_RE = re.compile(r"^otpauth://totp/[^?]+\?(.*)$")



def totp_now(secret):
    if not secret or pyotp is None:
        return None
    try:
        return pyotp.TOTP(str(secret).strip().replace(" ", "")).now()
    except Exception:
        return None


def totp_seconds_remaining():
    return 30 - (int(time.time()) % 30)


def totp_fresh_code(secret):
    if not secret or pyotp is None:
        return None
    try:
        remaining = totp_seconds_remaining()
        if remaining < CODE_MIN_REMAINING_S:
            time.sleep(remaining + 1)
        return pyotp.TOTP(str(secret).strip().replace(" ", "")).now()
    except Exception:
        return None


def parse_otpauth_uri(uri):
    if not uri:
        return None
    try:
        from urllib.parse import parse_qs, urlparse
        parsed = urlparse(str(uri).strip())
        if parsed.scheme != "otpauth":
            return None
        params = parse_qs(parsed.query)
        secrets = params.get("secret")
        if not secrets or not secrets[0]:
            return None
        secret = secrets[0].strip().replace(" ", "")
        if not re.fullmatch(r"[A-Z2-7]{16,}", secret):
            return None
        return secret
    except Exception:
        return None


def is_valid_secret(secret):
    if not secret:
        return False
    s = str(secret).strip().replace(" ", "")
    if not re.fullmatch(r"[A-Z2-7]{16,}", s):
        return False
    if pyotp is None:
        return True
    try:
        pyotp.TOTP(s).now()
        return True
    except Exception:
        return False



def _fernet_key_from_keyring():
    if keyring is None:
        return None
    try:
        stored = keyring.get_password(VAULT_SERVICE, VAULT_KEY_ACCOUNT)
        if not stored:
            return None
        return base64.urlsafe_b64decode(stored.encode())
    except Exception:
        return None


def _fernet_key_store_keyring(key_bytes):
    if keyring is None:
        return False
    try:
        keyring.set_password(
            VAULT_SERVICE, VAULT_KEY_ACCOUNT,
            base64.urlsafe_b64encode(key_bytes).decode())
        return True
    except Exception:
        return False


def _fernet_key_from_passphrase(passphrase, salt):
    try:
        dk = hashlib.pbkdf2_hmac(
            "sha256", str(passphrase).encode(), bytes(salt),
            600_000, dklen=32)
    except Exception:
        dk = hashlib.sha256(
            str(passphrase).encode() + bytes(salt)).digest()
    return base64.urlsafe_b64encode(dk)


def get_or_create_fernet(vault_dir, passphrase=None):
    if Fernet is None:
        return None, "cryptography (Fernet) is not installed"
    vault_dir = Path(vault_dir)
    try:
        vault_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return None, f"cannot create vault dir: {e}"

    key = _fernet_key_from_keyring()
    if key:
        try:
            return Fernet(key), None
        except Exception:
            pass

    if passphrase:
        salt_file = vault_dir / ".2fa_salt"
        try:
            if salt_file.exists():
                salt = salt_file.read_bytes()
            else:
                salt = os.urandom(16)
                salt_file.write_bytes(salt)
                try:
                    os.chmod(salt_file, 0o600)
                except Exception:
                    pass
            key = _fernet_key_from_passphrase(passphrase, salt)
            _fernet_key_store_keyring(key)
            return Fernet(key), None
        except Exception as e:
            return None, f"passphrase key derivation failed: {e}"

    key_file = vault_dir / ".2fa_key"
    try:
        if key_file.exists():
            key = key_file.read_bytes().strip()
            return Fernet(key), (
                "Fernet key is stored in a local file (.2fa_key). "
                "Prefer Windows Credential Manager (keyring) or a "
                "master passphrase — anyone with this file can decrypt "
                "the vault.")
        key = Fernet.generate_key()
        key_file.write_bytes(key)
        try:
            os.chmod(key_file, 0o600)
        except Exception:
            pass
        _fernet_key_store_keyring(key)
        return Fernet(key), (
            "Fernet key was created in a local file (.2fa_key). "
            "Prefer Windows Credential Manager (keyring) or a master "
            "passphrase — anyone with this file can decrypt the vault.")
    except Exception as e:
        return None, f"cannot create Fernet key: {e}"



class TwoFactorVault:

    def __init__(self, vault_path, passphrase=None):
        self.path = Path(vault_path)
        self.fernet, warning = get_or_create_fernet(
            self.path.parent, passphrase=passphrase)
        if self.fernet is None:
            raise ValueError(f"cannot open 2FA vault: {warning}")
        self.warning = warning
        self._data = {"version": 1, "accounts": {}}
        self._load()

    def _load(self):
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(
                        raw.get("accounts"), dict):
                    self._data = raw
        except Exception:
            self._data = {"version": 1, "accounts": {}}

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self._data, indent=2), encoding="utf-8")
            tmp.replace(self.path)
            try:
                os.chmod(self.path, 0o600)
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _enc(self, plaintext):
        return self.fernet.encrypt(str(plaintext).encode()).decode()

    def _dec(self, token):
        try:
            return self.fernet.decrypt(str(token).encode()).decode()
        except Exception:
            return None

    def set_secret(self, uid, secret, recovery_codes=None):
        if not uid or not is_valid_secret(secret):
            return False
        entry = {
            "secret": self._enc(str(secret).strip().replace(" ", "")),
            "updated_utc": int(time.time()),
        }
        if recovery_codes:
            entry["recovery_codes"] = [
                self._enc(str(c).strip()) for c in recovery_codes
                if str(c).strip()
            ]
        self._data.setdefault("accounts", {})[str(uid)] = entry
        return self._save()

    def get_secret(self, uid):
        entry = self._data.get("accounts", {}).get(str(uid))
        if not entry:
            return None
        return self._dec(entry.get("secret", ""))

    def has_secret(self, uid):
        return self.get_secret(uid) is not None

    def get_recovery_codes(self, uid):
        entry = self._data.get("accounts", {}).get(str(uid))
        if not entry:
            return None
        codes = []
        for token in entry.get("recovery_codes", []):
            plain = self._dec(token)
            if plain:
                codes.append(plain)
        return codes

    def set_recovery_codes(self, uid, recovery_codes):
        entry = self._data.get("accounts", {}).get(str(uid))
        if not entry:
            return False
        entry["recovery_codes"] = [
            self._enc(str(c).strip()) for c in recovery_codes
            if str(c).strip()
        ]
        entry["updated_utc"] = int(time.time())
        return self._save()

    def remove(self, uid):
        accounts = self._data.get("accounts", {})
        if str(uid) in accounts:
            del accounts[str(uid)]
            return self._save()
        return False

    def list_uids(self):
        return sorted(self._data.get("accounts", {}).keys())

    def count(self):
        return len(self._data.get("accounts", {}))



def code_for_uid(vault, uid):
    try:
        secret = vault.get_secret(uid)
        if not secret:
            return None
        return totp_now(secret)
    except Exception:
        return None


def fresh_code_for_uid(vault, uid):
    try:
        secret = vault.get_secret(uid)
        if not secret:
            return None
        return totp_fresh_code(secret)
    except Exception:
        return None

_TWOFA_INPUT_SELECTORS = (
    'input[name="approvals_code"]',
    'input[name="2fa_code"]',
    'input[name="code"]',
    'input[inputmode="numeric"]',
    'input[aria-label*="code" i]',
    'input[aria-label*="Code" i]',
    'input[type="text"][maxlength="6"]',
)

_TWOFA_SCREEN_TEXT = (
    "two-factor authentication",
    "two factor authentication",
    "enter the code",
    "enter your code",
    "authentication code",
    "login code",
    "security code",
    "approve your login",
    "checkpoint",
)

_TWOFA_ON_TEXT = (
    "two-factor authentication is on",
    "two factor authentication is on",
    "two-factor authentication turned on",
    "two-factor authentication has been set up",
    "two factor authentication has been set up",
)



def _page_text(page):
    try:
        return (page.inner_text("body") or "").lower()
    except Exception:
        return ""


def _looks_like_2fa_screen(page):
    try:
        url = (page.url or "").lower()
        if "checkpoint" in url or "two_factor" in url or "2fa" in url:
            return True
    except Exception:
        pass
    text = _page_text(page)
    return any(t in text for t in _TWOFA_SCREEN_TEXT)


def _wait_password_gate(page, pw, next_markers):
    """Poll until the password gate is visible OR a next-step marker
    is on the page (whichever comes first). Returns True only when
    the gate is actually there. No fixed wait: the loop ends on the
    first real event, or when the page text stops changing."""
    _stable = 0
    _last_text = None
    while True:
        try:
            if pw.is_visible():
                return True
        except Exception:
            pass
        _t = _page_text(page)
        if any(m in _t for m in next_markers):
            return False
        if _t == _last_text:
            _stable += 1
            if _stable >= 4:
                return False
        else:
            _stable = 0
            _last_text = _t
        time.sleep(0.25)


def _find_2fa_input(page, timeout_ms=8000):
    deadline = time.time() + timeout_ms / 1000.0
    while True:
        for sel in _TWOFA_INPUT_SELECTORS:
            try:
                loc = page.locator(sel).first
                loc.wait_for(state="visible", timeout=300)
                return loc
            except Exception:
                continue
        if time.time() >= deadline:
            return None
        time.sleep(0.2)


def _click_by_role_or_text(page, role, name, timeout_ms=8000):
    try:
        btn = page.get_by_role(role, name=name, exact=False).first
        btn.wait_for(state="visible", timeout=timeout_ms)
        btn.click(timeout=timeout_ms)
        return True
    except Exception:
        pass
    try:
        btn = page.locator(f"text={name}").first
        btn.wait_for(state="visible", timeout=timeout_ms)
        btn.click(timeout=timeout_ms)
        return True
    except Exception:
        return False


def _is_error_page(page):
    try:
        text = _page_text(page)
        return "this page isn't available" in text
    except Exception:
        return False


def _on_2fa_page(page):
    if _is_error_page(page):
        return False
    try:
        url = (page.url or "").lower()
        if "two_factor" in url or "two-factor" in url:
            return True
    except Exception:
        pass
    text = _page_text(page)
    return ("two-factor authentication" in text or
            "two factor authentication" in text)


def _is_2fa_chooser(page):
    if _is_error_page(page):
        return False
    try:
        url = (page.url or "").lower()
        if "two_factor" in url or "two-factor" in url:
            return True
    except Exception:
        pass
    text = _page_text(page)
    return ("authentication app" in text or
            "authenticator app" in text)


def _click_text_row(page, label, timeout_ms=5000):
    try:
        before = page.url or ""
    except Exception:
        before = ""
    clicked = _click_by_role_or_text(page, "link", label, timeout_ms)
    if not clicked:
        clicked = _click_by_role_or_text(page, "button", label, timeout_ms)
    if not clicked:
        return False
    _deadline = time.time() + 3
    while time.time() < _deadline:
        try:
            if (page.url or "") != before:
                break
        except Exception:
            break
        time.sleep(0.25)
    human_pause(0.3, 1.0)
    try:
        after = page.url or ""
    except Exception:
        after = ""
    if after and after != before:
        return not _is_error_page(page)
    return not _is_error_page(page)


def _noop_log(msg):
    return None


def _navigate_to_2fa(page, log=None):
    log = log or _noop_log

    def _from_ac_home():
        if not _click_text_row(page, "Login and security", 5000):
            log("nav: Login and security click FAILED")
            return False
        human_pause(0.3, 1.0)
        log("nav: clicked Login and security, url=%s chooser=%s" % (
            (page.url or "")[:120], _is_2fa_chooser(page)))
        if _is_2fa_chooser(page):
            return True
        if _click_text_row(page, "Two-factor authentication", 5000):
            human_pause(0.3, 1.0)
            log("nav: clicked Two-factor authentication, url=%s chooser=%s" % (
                (page.url or "")[:120], _is_2fa_chooser(page)))
            if _is_2fa_chooser(page):
                return True
        else:
            log("nav: Two-factor authentication click FAILED")
        if _click_text_row(page, "Password and security", 5000):
            human_pause(0.3, 1.0)
            if _click_text_row(page, "Two-factor authentication", 5000):
                human_pause(0.3, 1.0)
                log("nav: via Password and security, url=%s chooser=%s" % (
                    (page.url or "")[:120], _is_2fa_chooser(page)))
                if _is_2fa_chooser(page):
                    return True
        return False

    try:
        page.goto(
            "https://accountscenter.facebook.com/password_and_security/"
            "two_factor",
            wait_until="domcontentloaded", timeout=30000)
        human_pause(0.3, 1.0)
        if _is_2fa_chooser(page) or _on_2fa_page(page):
            log("nav: direct 2FA URL loaded, url=%s" % (page.url or "")[:120])
            return True
        log("nav: direct 2FA URL did not show the chooser, trying settings routes")
    except Exception:
        log("nav: direct 2FA URL goto failed, trying settings routes")
    try:
        page.goto("https://www.facebook.com/settings",
                  wait_until="domcontentloaded", timeout=30000)
        human_pause(0.3, 1.0)
    except Exception:
        log("nav: route A settings goto failed")
        return False
    log("nav: route A settings loaded url=%s" % (page.url or "")[:120])
    if _click_text_row(page, "Password and security", 5000):
        log("nav: route A clicked Password and security, url=%s" % (
            (page.url or "")[:120]))
        if _from_ac_home():
            return True
    else:
        log("nav: route A Password and security click FAILED")
    try:
        page.goto("https://www.facebook.com/settings",
                  wait_until="domcontentloaded", timeout=30000)
        human_pause(0.3, 1.0)
    except Exception:
        log("nav: route B settings goto failed")
        return False
    if _click_text_row(page, "Meta Account", 5000):
        log("nav: route B clicked Meta Account, url=%s" % (page.url or "")[:120])
        if _from_ac_home():
            return True
    else:
        log("nav: route B Meta Account click FAILED")
    try:
        page.goto(
            "https://accountscenter.facebook.com/password_and_security/"
            "two_factor",
            wait_until="domcontentloaded", timeout=30000)
        human_pause(0.3, 1.0)
    except Exception:
        log("nav: route C direct URL goto failed")
        return False
    log("nav: route C direct URL loaded, chooser=%s error_page=%s" % (
        _is_2fa_chooser(page), _is_error_page(page)))
    return _is_2fa_chooser(page)



def totp_login(page, vault, uid, max_attempts=1):
    if vault is None or not uid:
        return "no-secret"
    if not _looks_like_2fa_screen(page):
        return "no-2fa"
    secret = None
    try:
        secret = vault.get_secret(uid)
    except Exception:
        secret = None
    if not secret:
        return "no-secret"

    attempts = max(1, min(int(max_attempts), 2))
    for _ in range(attempts):
        code = None
        try:
            if fresh_code_for_uid is not None:
                code = fresh_code_for_uid(vault, uid)
            elif totp_now is not None:
                code = totp_now(secret)
        except Exception:
            code = None
        if not code or len(str(code)) != 6:
            return "failed"
        inp = _find_2fa_input(page)
        if inp is None:
            return "failed"
        try:
            inp.fill(str(code), timeout=8000)
        except Exception:
            return "failed"
        submitted = False
        for label in ("Continue", "Submit", "Verify", "Confirm"):
            if _click_by_role_or_text(page, "button", label, 3000):
                submitted = True
                break
        if not submitted:
            try:
                inp.press("Enter", timeout=5000)
                submitted = True
            except Exception:
                return "failed"
        try:
            page.wait_for_timeout(4000)
        except Exception:
            pass
        if not _looks_like_2fa_screen(page):
            for label in ("Save browser", "Remember browser", "Save",
                          "Trust this browser"):
                try:
                    _click_by_role_or_text(page, "button", label, 2000)
                    break
                except Exception:
                    continue
            return "submitted"
    return "failed"



def enable_2fa(page, uid, password, vault, log=None):
    log = log or _noop_log
    if vault is None or not uid:
        log("2fa: no vault or no uid")
        return "unknown"

    if not _navigate_to_2fa(page, log=log):
        log("2fa: navigation to 2FA screen FAILED (all routes)")
        return "unknown"
    log("2fa: reached 2FA screen, url=%s" % (page.url or "")[:120])

    try:
        pw = page.locator('input[type="password"]').first
        if not _wait_password_gate(page, pw, ("get started",
                "authentication app", "authenticator app")
                + _TWOFA_ON_TEXT):
            raise Exception("no gate")
        log("2fa: password re-auth gate appeared")
        if password:
            pw.fill(str(password), timeout=5000)
            _click_by_role_or_text(page, "button", "Continue", 3000)
            human_pause(0.3, 1.0)
            log("2fa: re-auth password filled + Continue clicked")
        else:
            log("2fa: re-auth gate but no stored password")
            return "password-gate"
    except Exception:
        log("2fa: no re-auth gate")

    text = _page_text(page)
    if any(t in text for t in _TWOFA_ON_TEXT):
        log("2fa: 2FA already on for this account")
        return "already-on"
    if not _click_text_row(page, "Get started", 5000):
        log("2fa: 'Get started' NOT found — trying auth-app option directly")
    else:
        human_pause(0.3, 1.0)
        log("2fa: clicked Get started, url=%s" % (page.url or "")[:120])
        if _is_error_page(page):
            log("2fa: error page after Get started")
            return "unknown"
        try:
            pw2 = page.locator('input[type="password"]').first
            if not _wait_password_gate(page, pw2, ("authentication app",
                    "authenticator app") + _TWOFA_ON_TEXT):
                raise Exception("no gate")
            log("2fa: password gate after Get started — filling stored password")
            if password:
                pw2.fill(str(password), timeout=5000)
                if _click_by_role_or_text(page, "button", "Continue", 3000):
                    log("2fa: gate password filled + Continue clicked")
                    human_pause(0.3, 1.0)
                else:
                    log("2fa: gate Continue button NOT found")
                    return "password-gate"
            else:
                log("2fa: gate appeared but no stored password")
                return "password-gate"
        except Exception:
            log("2fa: no password gate after Get started")
        if _is_error_page(page):
            log("2fa: error page after password gate")
            return "unknown"
        text = _page_text(page)
        if any(t in text for t in _TWOFA_ON_TEXT):
            log("2fa: 2FA already on for this account")
            return "already-on"
    picked = (
        _click_text_row(page, "Authentication app", 5000)
        or _click_text_row(page, "Authenticator app", 5000)
    )
    if not picked:
        log("2fa: 'Authentication app' option NOT found/clickable")
        return "unknown"
    human_pause(0.3, 1.0)
    if _is_error_page(page):
        log("2fa: error page after auth-app click")
        return "unknown"
    log("2fa: auth-app picked, url=%s" % (page.url or "")[:120])
    if not _click_by_role_or_text(page, "button", "Continue", 3000):
        log("2fa: 'Continue' after method pick NOT found/clickable")
        return "unknown"
    human_pause(0.3, 1.0)
    if _is_error_page(page):
        log("2fa: error page after Continue")
        return "unknown"
    log("2fa: Continue clicked, url=%s" % (page.url or "")[:120])

    secret = None
    try:
        html = page.content()
        m = re.search(r"otpauth://totp/[^\"'\\s]+", html or "")
        if m and parse_otpauth_uri is not None:
            secret = parse_otpauth_uri(m.group(0))
    except Exception:
        secret = None
    if not secret:
        for sel in ('text=/[A-Z2-7]{16,}/',):
            try:
                loc = page.locator(sel).first
                loc.wait_for(state="visible", timeout=3000)
                raw = (loc.inner_text() or "").strip()
                candidate = re.sub(r"\s+", "", raw)
                if is_valid_secret is not None and \
                        is_valid_secret(candidate):
                    secret = candidate
                    break
            except Exception:
                continue
    if not secret:
        try:
            body = page.inner_text("body") or ""
            mg = re.search(r"[A-Z2-7]{4}(?:[ -][A-Z2-7]{4}){3,}", body)
            if mg:
                candidate = re.sub(r"[\s-]+", "", mg.group(0))
                if is_valid_secret is not None and \
                        is_valid_secret(candidate):
                    secret = candidate
        except Exception:
            pass
    if not secret:
        secret = _secret_from_qr(page)
    if not secret:
        log("2fa: setup secret NOT found (no otpauth URI, no key text, no QR)")
        return "no-secret"
    log("2fa: setup secret found (method logged, value never logged)")

    try:
        saved = vault.set_secret(uid, secret)
    except Exception:
        saved = False
    if not saved:
        log("2fa: vault save FAILED")
        return "unknown"
    log("2fa: secret saved to vault")

    if not _click_by_role_or_text(page, "button", "Enter code", 3000):
        log("2fa: 'Enter code' button NOT found/clickable")
        return "confirm-failed"
    human_pause(0.3, 1.0)
    if _is_error_page(page):
        log("2fa: error page after Enter code")
        return "confirm-failed"
    log("2fa: Enter code clicked, url=%s" % (page.url or "")[:120])

    inp = _find_2fa_input(page, timeout_ms=8000)
    if inp is None:
        log("2fa: no 2FA code input found on the confirm screen")
        return "confirm-failed"
    code = None
    try:
        if fresh_code_for_uid is not None:
            code = fresh_code_for_uid(vault, uid)
        elif totp_now is not None:
            code = totp_now(secret)
    except Exception:
        code = None
    if not code:
        log("2fa: could not generate a fresh TOTP code")
        return "confirm-failed"
    try:
        inp.fill(str(code), timeout=8000)
    except Exception:
        log("2fa: could not fill the code input")
        return "confirm-failed"
    submitted = False
    for label in ("Next", "Continue", "Confirm", "Verify", "Turn on", "Enable"):
        if _click_by_role_or_text(page, "button", label, 3000):
            submitted = True
            log("2fa: confirm code submitted via '%s'" % label)
            break
    if not submitted:
        try:
            inp.press("Enter", timeout=5000)
            submitted = True
            log("2fa: confirm code submitted via Enter")
        except Exception:
            log("2fa: could not submit the code")
            return "confirm-failed"
    _deadline = time.time() + 6
    text = ""
    while time.time() < _deadline:
        text = _page_text(page)
        if any(t in text for t in _TWOFA_ON_TEXT):
            break
        time.sleep(0.25)
    human_pause(0.3, 1.0)

    if not any(t in text for t in _TWOFA_ON_TEXT):
        log("2fa: success text NOT seen after confirm")
        log("2fa: post-confirm markers: len=%d incorrect=%s wrong=%s try_again=%s recovery=%s is_on=%s turned_on=%s all_set=%s" % (
            len(text),
            "incorrect" in text, "wrong" in text, "try again" in text,
            "recovery" in text, "is on" in text, "turned on" in text,
            "all set" in text))
        return "confirm-failed"
    codes = fetch_recovery_codes(page)
    if codes:
        try:
            vault.set_recovery_codes(uid, codes)
        except Exception:
            pass
        log("2fa: recovery codes saved (count=%d)" % len(codes))
    else:
        log("2fa: enabled, but no recovery codes fetched")
    log("2fa: ENABLED OK")
    return "enabled"


def _secret_from_qr(page):
    try:
        import io
        shot = None
        for sel in ('img[alt*="QR" i]', 'img[src*="qr" i]',
                    'canvas'):
            try:
                el = page.locator(sel).first
                el.wait_for(state="visible", timeout=3000)
                shot = el.screenshot()
                break
            except Exception:
                continue
        if not shot:
            return None
        try:
            import cv2
            import numpy as np
            arr = np.frombuffer(shot, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                detector = cv2.QRCodeDetector()
                data, _, _ = detector.detectAndDecode(img)
                if data and parse_otpauth_uri is not None:
                    secret = parse_otpauth_uri(data)
                    if secret:
                        return secret
        except Exception:
            pass
        try:
            from pyzbar.pyzbar import decode as zbar_decode
            from PIL import Image
            img = Image.open(io.BytesIO(shot))
            for result in zbar_decode(img):
                data = result.data.decode("utf-8", "ignore")
                if parse_otpauth_uri is not None:
                    secret = parse_otpauth_uri(data)
                    if secret:
                        return secret
        except Exception:
            pass
    except Exception:
        pass
    return None


def fetch_recovery_codes(page):
    codes = []
    try:
        _clicked = set()
        _stable = 0
        _last_text = None
        text = ""
        while True:
            text = _page_text(page)
            if re.search(r"\b\d{8}\b", text or ""):
                break
            _acted = False
            for _name in ("Recovery codes", "Get new codes", "Get codes"):
                if _name in _clicked:
                    continue
                try:
                    _btn = page.get_by_role(
                        "button", name=_name, exact=False).first
                    if _btn.is_visible():
                        _btn.click(timeout=5000)
                        _clicked.add(_name)
                        _acted = True
                        human_pause(0.3, 1.0)
                        break
                except Exception:
                    continue
            if _acted:
                _stable = 0
                _last_text = None
                continue
            if text == _last_text:
                _stable += 1
                if _stable >= 3:
                    break
            else:
                _stable = 0
                _last_text = text
            time.sleep(0.25)
        found = re.findall(r"\b\d{8}\b", text or "")
        seen = set()
        for c in found:
            if c not in seen:
                seen.add(c)
                codes.append(c)
            if len(codes) >= 10:
                break
    except Exception:
        pass
    return codes



_TWOFA_VAULT = None
_TWOFA_VAULT_TRIED = False


def _twofa_vault():
    global _TWOFA_VAULT, _TWOFA_VAULT_TRIED
    if _TWOFA_VAULT_TRIED:
        return _TWOFA_VAULT
    _TWOFA_VAULT_TRIED = True
    try:
        _TWOFA_VAULT = TwoFactorVault(BASE_DIR / ".2fa_vault.json")
    except Exception as e:
        log(f"  2FA vault: cannot open ({e})")
        return None
    if getattr(_TWOFA_VAULT, "warning", ""):
        log(f"  2FA vault: {_TWOFA_VAULT.warning}")
    _write_2fa_keys_txt(_TWOFA_VAULT)
    return _TWOFA_VAULT


def _write_2fa_keys_txt(vault):
    try:
        lines = []
        for _uid in vault.list_uids():
            _sec = vault.get_secret(_uid)
            if _sec:
                lines.append(f"{_uid}|{_sec}")
        (BASE_DIR / "ec2_2fa_keys.txt").write_text(
            "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    except Exception:
        pass


def _twofa_after_create(page, uid, password):
    if TWO_FA_MODE != "enable":
        return
    try:
        human_pause(0.5, 1.0)
        vault = _twofa_vault()
        if vault is None:
            log(f"  2FA {uid}: vault unavailable \u2014 skipped (ID stays created)")
            return
        result = enable_2fa(page, uid, password, vault, log=log)
        _write_2fa_keys_txt(vault)
        if result == "enabled":
            log(f"  2FA {uid}: enabled")
        elif result == "already-on":
            log(f"  2FA {uid}: already on")
        else:
            log(f"  2FA {uid}: not enabled ({result}) \u2014 ID stays created")
    except Exception as e:
        log(f"  2FA {uid}: error ({e}) \u2014 ID stays created"[:160])


_PAGE_CATEGORIES = [
    "Musician/band", "Artist", "Photographer", "Restaurant", "Cafe",
    "Bakery", "Clothing Store", "Gym", "Beauty Salon", "Barber Shop",
    "Bookstore", "Pet Store", "Florist", "Writer", "Actor", "Comedian",
    "Dance Studio", "Yoga Studio", "Art Gallery", "Travel Agency",
    "Real Estate Agent", "Fitness Trainer", "Jewelry Store",
    "Furniture Store", "Car Dealership",
]


def _page_gen_name():
    try:
        from faker import Faker
        return Faker("en_US").company()
    except Exception:
        return "Bright Star Media"


def _page_create_after_create(page, uid):
    if PAGE_CREATE_MODE != "id+page":
        return
    try:
        human_pause(0.8, 1.5)
        page.goto("https://www.facebook.com/pages/create",
                  wait_until="domcontentloaded", timeout=30000)
        name = _page_gen_name()
        name_box = page.get_by_role("textbox", name="Page name (required)")
        try:
            name_box.wait_for(state="visible", timeout=10000)
        except Exception:
            pass
        human_type(page, name_box, name)
        page.wait_for_timeout(800)
        category = os.environ.get("FB_PAGE_CATEGORY", "").strip() or random.choice(_PAGE_CATEGORIES)
        log(f"  Page {uid}: category '{category}'")
        cat_box = page.get_by_role("combobox", name="Category (required)")
        human_click(page, cat_box)
        human_type(page, cat_box, category)
        page.wait_for_timeout(800)
        try:
            human_click(page, page.get_by_role("option", name=category).first)
        except Exception:
            try:
                _matched = None
                for _o in page.get_by_role("option").all():
                    try:
                        _t = (_o.inner_text(timeout=2000) or "").strip()
                    except Exception:
                        continue
                    if _t and category.lower() in _t.lower():
                        _matched = _o
                        break
                if _matched is None:
                    raise RuntimeError("no matching category option")
                human_click(page, _matched)
            except Exception:
                log(f"  Page {uid}: category option not found - skipped (ID stays created)")
                return
        page.wait_for_timeout(600)
        bio = os.environ.get("FB_PAGE_BIO", "").strip()
        if bio:
            try:
                human_type(page, page.get_by_role("textbox", name="Bio (optional)"), bio)
            except Exception:
                pass
        create_btn = page.get_by_role("button", name="Create Page")
        try:
            create_btn.wait_for(state="visible", timeout=10000)
            for _ in range(20):
                try:
                    if create_btn.is_enabled():
                        break
                except Exception:
                    pass
                page.wait_for_timeout(500)
        except Exception:
            pass
        try:
            if not create_btn.is_enabled():
                log(f"  Page {uid}: 'Create Page' stayed disabled - skipped (ID stays created)")
                return
        except Exception:
            pass
        try:
            human_click(page, create_btn)
        except Exception as e:
            log(f"  Page {uid}: 'Create Page' click failed ({str(e)[:80]}) - skipped (ID stays created)")
            return
        success = False
        for _ in range(30):
            try:
                if page.get_by_text(f"Success! You've created {name}").first.is_visible():
                    success = True
                    break
            except Exception:
                pass
            try:
                for _bname in ("Next", "Skip", "Done"):
                    if page.get_by_role("button", name=_bname).first.is_visible():
                        success = True
                        break
                if success:
                    break
            except Exception:
                pass
            page.wait_for_timeout(500)
        if not success:
            try:
                if page.get_by_text("Finish setting up your Page").first.is_visible():
                    success = True
            except Exception:
                pass
        if not success:
            log(f"  Page {uid}: no success message after Create Page - skipped (ID stays created)")
            return
        try:
            human_click(page, page.get_by_role("button", name="Close").first)
        except Exception:
            pass
        for _step in range(6):
            page.wait_for_timeout(700)
            _clicked = False
            for _bname in ("Done", "Skip", "Next"):
                try:
                    _b = page.get_by_role("button", name=_bname).first
                    if _b.is_visible():
                        human_click(page, _b)
                        _clicked = True
                        break
                except Exception:
                    continue
            if not _clicked:
                break
        page_url = ""
        try:
            page.goto("https://www.facebook.com/pages/?category=your_pages",
                      wait_until="domcontentloaded", timeout=30000)
            _page_link = page.get_by_role("link", name=name).first
            try:
                _page_link.wait_for(state="visible", timeout=10000)
            except Exception:
                pass
            human_click(page, _page_link)
            page.wait_for_timeout(1000)
            page_url = page.url
        except Exception:
            log(f"  Page {uid}: created '{name}' but Page URL not found - saved without URL")
        _profile_ok = False
        try:
            if page_url:
                page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
                try:
                    page.get_by_text(name).first.wait_for(state="visible", timeout=8000)
                    _profile_ok = True
                except Exception:
                    _profile_ok = page.get_by_text(name).first.is_visible()
        except Exception:
            _profile_ok = False
        if not _profile_ok:
            log(f"  Page {uid}: '{name}' created but profile did NOT open - not counted as created")
            return
        try:
            with open(BASE_DIR / "ec2_pages.txt", "a", encoding="utf-8") as f:
                f.write(f"{name}|{uid}|{page_url}\n")
        except Exception:
            pass
        log(f"  Page {uid}: created '{name}' ({page_url}) - profile open verified")
    except Exception as e:
        log(f"  Page {uid}: error ({e}) - ID stays created"[:160])


def run_candidate(browser_or_p, idx, ident, api_key, number=None, sms_url=None, email=None, email_password=None, fb_password=None):
    first, last, gender, day, month, year = ident
    candidate_password = fb_password if fb_password else _password_for_candidate(idx)
    if first.strip().lower() in BLOCKED_NAMES:
        log(f"  RESULT {idx}: uid=None note=blocked-name ({first})")
        return None, "blocked-name"
    gender = resolve_gender(first, gender)
    ident = (first, last, gender, day, month, year)
    name = f"{first} {last}"
    log(f"[candidate {idx}] {name} ({gender})")
    if (LOCAL_MODE and os.environ.get("FB_WORKER") != "1"
            and _resolved_browser_for_idx(idx) == "fingerprint"):
        _w = _run_candidate_fingerprint_worker(
            idx, ident, api_key, number, sms_url, email,
            email_password, candidate_password)
        if _w is not None:
            return _w
    device = make_device_profile(idx)
    set_pace_for_id(idx)
    _RUN["id_started_at"] = time.time()
    set_phase("opening form")
    log(f"  device: viewport={device['viewport']['width']}x{device['viewport']['height']} mobile={device['is_mobile']} locale={device['locale']} tz={device['timezone_id']} country={device.get('country', LOCATION_COUNTRY)} geo={device.get('geo_city', '')} chrome={device.get('chrome_major')}")
    log(f"  plain mode: {'ON — stealth/trace/spoof skipped' if PLAIN_MODE else 'OFF — init scripts applied'}")
    log(f"  names country: {SELECTED_COUNTRY} ({_COUNTRIES[SELECTED_COUNTRY]}) — names from {SELECTED_COUNTRY}")
    log(f"  location country: {LOCATION_COUNTRY} ({_COUNTRIES[LOCATION_COUNTRY]}) — locale/timezone + geolocation from {LOCATION_COUNTRY}")

    _client = None
    _cm = nullcontext()
    contact = None
    otp = None
    if CONTACT_METHOD == "numbers":
        contact = number
        otp = ("sms", sms_url)
        svc = "number"
        domain = ""
        log(f"  number: {number}")
    elif CONTACT_METHOD == "tmailor":
        try:
            import tmailor
            _client = tmailor.Client(api_key=api_key)
        except Exception as e:
            log(f"  RESULT {idx}: uid=None note=tmailor-client-failed: {e}"[:140])
            return None, "tmailor-client-failed"
        _cm = _client
    elif CONTACT_METHOD == "emails":
        contact = email
        otp = ("manual", (email, email_password))
        svc = "emails"
        domain = email.split("@", 1)[1] if email and "@" in email else ""
        log(f"  email: {email}")
    ctx = None
    browser = None
    _is_spoofed = False
    _owns_browser = False
    try:
        with _cm:
            if CONTACT_METHOD == "tmailor":
                try:
                    box = _client.mailboxes.create()
                except Exception as e:
                    if _is_tmailor_cap_error(e):
                        log("  CAP-HIT: Tmailor daily cap reached (DailyCapReached/429) at mailbox creation — stopping the whole run")
                        raise TmailorCapHit(str(e))
                    raise
                email = box.email
                domain = email.split("@", 1)[1] if "@" in email else "?"
                contact = email
                otp = ("tmailor", box)
                svc = "tmailor"
                log(f"  tmailor address: {email}")
            elif CONTACT_METHOD == "mailgun":
                if not email:
                    email = mailgun_new_address()
                domain = email.split("@")[-1]
                contact = email
                otp = ("mailgun", (MAILGUN_API_KEY, email))
                svc = "mailgun"
                log(f"  mailgun address: {email}")

            if HEADED:
                global _visible_browser, _visible_ctx
                try:
                    if _visible_ctx is not None:
                        _visible_ctx.close()
                except Exception:
                    pass
                try:
                    if _visible_browser is not None:
                        _visible_browser.close()
                        log("  closed previous candidate's window")
                except Exception:
                    pass
                _visible_browser = None
                _visible_ctx = None
                if LOCAL_MODE:
                    browser, _is_spoofed = launch_local_browser(
                        browser_or_p, idx=idx)
                    log("  local browser window open on this screen")
                else:
                    _n, _freed, _failed = clean_old_win_profiles()
                    if _n:
                        log(f"  cleaned {_n} old Chrome working profiles, "
                            f"freed {_fmt_mb(_freed)}")
                    if _failed:
                        log(f"  WARNING: {_failed} old working profile(s) "
                            f"could not be deleted — launching on a fresh "
                            f"unique dir instead (never on a stale one)")
                    win_profile = PROFILES_DIR / f"win_{idx}_{os.getpid()}"
                    _suffix = 0
                    while win_profile.exists():
                        _suffix += 1
                        win_profile = PROFILES_DIR / f"win_{idx}_{os.getpid()}_{_suffix}"
                    log(f"  fresh working profile {win_profile.name} "
                        f"(incognito-style: no history/cache/cookies "
                        f"carried over)")
                    ctx = _launch_headed_no_cdp(
                        browser_or_p, win_profile, device)
                    browser = ctx.browser
                    log("  Playwright headed launch — window on :99")
            else:
                if LOCAL_MODE:
                    if os.environ.get("FB_WORKER") == "1":
                        browser, _is_spoofed = launch_local_browser(
                            browser_or_p, headless=True, idx=idx)
                        _owns_browser = True
                    else:
                        browser = browser_or_p
                else:
                    browser = _launch_headless_candidate_browser(
                        browser_or_p, device)
                    _owns_browser = True
                    log(f"  headless browser launched on "
                        f"{device.get('chrome_binary')} "
                        f"(Chrome {device.get('chrome_major')})")

            if ctx is None:
                if _is_spoofed:
                    ctx = browser.new_context()
                else:
                    ctx = browser.new_context(
                        **_kwargs_for_browser(browser, device))
            page = ctx.new_page()
            try:
                page.set_default_timeout(15000)
            except Exception:
                pass
            if not PLAIN_MODE and not _is_spoofed:
                apply_stealth(page, _languages_for_locale(device["locale"]))
                _apply_trace_removal(page)
                _apply_fingerprint_spoof(page, device)

            uid, note = fb_signup(ctx, page, first, last, gender,
                                  (day, month, year), contact, otp,
                                  browser=browser, device=device,
                                  is_spoofed=_is_spoofed,
                                  fb_password=candidate_password)

            if note == "profile_verification_pending" and uid:
                log(f"  RESULT {idx}: uid={uid} note=profile_verification_pending (not saved) svc={svc} domain={domain}")
                return uid, "profile_verification_pending"

            if uid:
                set_phase("verifying profile")
                if not _verify_profile_open(page, uid):
                    log(f"  feed check failed for uid={uid} — saving anyway (state machine confirmed it)")
                storage_state = ctx.storage_state()
                _save_created_id(name, contact, uid, device, storage_state, svc, domain,
                                 password=candidate_password, gender=gender, sms_url=sms_url)
                if TWO_FA_MODE == "enable":
                    set_phase("2FA")
                    _twofa_after_create(page, uid, candidate_password)
                if PAGE_CREATE_MODE == "id+page":
                    set_phase("creating Page")
                    _page_create_after_create(page, uid)
                log(f"  RESULT {idx}: uid={uid} note=created svc={svc} domain={domain}")
                return uid, "created"

            log(f"  RESULT {idx}: uid=None note={note} svc={svc} domain={domain}")
            return None, note
    except TmailorCapHit:
        raise
    except Exception as e:
        log(f"  RESULT {idx}: exception {e}"[:160])
        return None, f"exception {e}"[:120]
    finally:
        if HEADED:
            _visible_browser = browser
            _visible_ctx = ctx
            if browser is not None:
                log("  real Chrome window left OPEN — profile visible")
        else:
            try:
                if ctx is not None:
                    ctx.close()
            except Exception:
                pass
            if _owns_browser:
                try:
                    if browser is not None:
                        browser.close()
                except Exception:
                    pass
            else:
                try:
                    if browser is not None and _clear_browser_cache(browser):
                        log("  headless browser cache cleared (fresh working state)")
                except Exception:
                    pass


_PHONE_NUMBERS_HEADER = """# One phone number per line.
#   number                phone number only (OTP entered manually, 10s window)
#   number,url  /  number|url   number + SMS OTP URL (code auto-fetched for 20s)
# Blank lines and lines starting with '#' are ignored.
"""

_INPUT_NUMBERS_HEADER = """# OTP lookup numbers — one per line.
#   number|url  /  number,url   number + SMS OTP URL (used at login when
#   Facebook asks for a code; the driver finds the URL by the number or
#   its last digits)
# This file is SEPARATE from phone_numbers.txt (that one is the daily
# create-flow file with the latest URLs). Blank lines and lines starting
# with '#' are ignored.
"""

_EMAILS_HEADER = """# One email per line.
#   email                 email only (Facebook code typed manually, 180s window)
#   email|password  /  email,password   with password the code is auto-read from the Outlook inbox
# Blank lines and lines starting with '#' are ignored.
"""

_REVIEWS_HEADER = """# One review per line.
# Blank lines and lines starting with '#' are ignored.
"""

_GRAPH_TOKEN_HEADER = """# Your Facebook Page access token — ONE line, the token only.
# Get it from your Meta App (developers.facebook.com): your Page's
# Settings, or the Graph API Explorer. NEVER share this token — it
# is a credential, like a password. It is gitignored.
# Blank lines and lines starting with '#' are ignored.
"""

_GRAPH_PAGE_HEADER = """# Your Facebook Page ID — ONE line, digits only.
# Find it on your Page: Settings -> Page setup -> Page ID, or the
# number in the Page URL (facebook.com/profile.php?id=...).
# Blank lines and lines starting with '#' are ignored.
"""

GRAPH_TOKEN_FILE = BASE_DIR / "graph_token.txt"
GRAPH_PAGE_FILE = BASE_DIR / "graph_page_id.txt"


def _ensure_input_file(path, header):
    if path.exists():
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(header, encoding="utf-8")
    except Exception as exc:
        log(f"  could not create {path.name}: {exc}")
        return False
    log(f"  created empty {path.name} — add your entries and run again")
    return True


def ensure_all_input_files():
    _ensure_input_file(PHONE_NUMBERS_FILE, _PHONE_NUMBERS_HEADER)
    _ensure_input_file(EMAILS_FILE, _EMAILS_HEADER)
    _ensure_input_file(REVIEWS_FILE, _REVIEWS_HEADER)
    _ensure_input_file(GRAPH_TOKEN_FILE, _GRAPH_TOKEN_HEADER)
    _ensure_input_file(GRAPH_PAGE_FILE, _GRAPH_PAGE_HEADER)


PHONE_NUMBERS_FILE = BASE_DIR / "phone_numbers.txt"
OTP_URLS_BACKUP_FILE = BASE_DIR / "otp_urls_backup.txt"
INPUT_NUMBERS_FILE = BASE_DIR / "input_Numbers.txt"


def _parse_phone_entry(entry):
    entry = entry.strip()
    if entry.startswith("#") or not entry:
        return None, None
    m = re.search(r"https?://", entry)
    if m:
        number = entry[:m.start()].strip(" \t|,;-")
        if number:
            return number, entry[m.start():].strip()
        return None, None
    for sep in [",", "|"]:
        if sep in entry:
            parts = entry.split(sep, 1)
            number = parts[0].strip()
            if not number:
                return None, None
            return number, parts[1].strip()
    return entry, None


def _otp_number_key(number):
    """Last 10 digits - so +1..., 1... and plain 10-digit all match."""
    d = re.sub(r"\D", "", str(number or ""))
    return d[-10:] if len(d) >= 10 else d


def _otp_backup_save(number, sms_url):
    """Save one number's OTP URL to otp_urls_backup.txt, once per number.

    Called when an ID is created successfully, so the next run can find
    the URL without it being typed again. Returns True when saved.
    """
    if not number or not sms_url:
        return False
    number = str(number).strip()
    sms_url = str(sms_url).strip()
    if not number or not sms_url:
        return False
    try:
        existing = OTP_URLS_BACKUP_FILE.read_text().splitlines() \
            if OTP_URLS_BACKUP_FILE.exists() else []
    except Exception:
        existing = []
    want = _otp_number_key(number)
    for line in existing:
        parts = line.split("|", 1)
        if parts and _otp_number_key(parts[0]) == want and want:
            return False
    try:
        with open(OTP_URLS_BACKUP_FILE, "a") as f:
            f.write(f"{number}|{sms_url}\n")
        return True
    except Exception:
        return False


def _otp_backup_lookup(number=None, last_digits=None):
    """OTP URL for a number: backup file first, then input_Numbers.txt.

    Exact number match first, else match by last digits. The backup file
    wins when both files have the number (it holds the URL from the last
    successful creation); input_Numbers.txt (where numbers are pasted as
    number|url for OTP lookup) is the fallback. phone_numbers.txt is the
    daily create-flow file and is NOT used here.
    """
    want = _otp_number_key(number) if number else ""
    digits = re.sub(r"\D", "", str(last_digits or "")) if last_digits else ""

    def _match(pairs):
        for _num, _url in pairs:
            if _url and want and _otp_number_key(_num) == want:
                return _url.strip()
        if digits:
            for _num, _url in pairs:
                if _url and re.sub(r"\D", "", str(_num)).endswith(digits):
                    return _url.strip()
        return None

    try:
        _blines = OTP_URLS_BACKUP_FILE.read_text().splitlines() \
            if OTP_URLS_BACKUP_FILE.exists() else []
    except Exception:
        _blines = []
    _bpairs = []
    for _line in _blines:
        _p = _line.split("|", 1)
        if len(_p) == 2 and _p[1].strip():
            _bpairs.append((_p[0].strip(), _p[1].strip()))
    _found = _match(_bpairs)
    if _found:
        return _found
    try:
        _ilines = INPUT_NUMBERS_FILE.read_text().splitlines() \
            if INPUT_NUMBERS_FILE.exists() else []
    except Exception:
        return None
    _ipairs = []
    for _line in _ilines:
        _num, _url = _parse_phone_entry(_line)
        if _num and _url:
            _ipairs.append((_num, _url))
    return _match(_ipairs)

def _two_step_last_digits(page):
    """Last 4 digits of the number shown on a two-step page, or None.

    The page masks the number (e.g. 'ending in 1481', 'sent to +1 ... 1481').
    Conservative: only a line that mentions the number/code delivery and
    carries a 4-digit group counts; anything unclear returns None.
    """
    try:
        _body = page.locator("body").inner_text(timeout=4000)
    except Exception:
        return None
    if not _body:
        return None
    for _line in _body.splitlines():
        _l = _line.lower()
        if not any(_w in _l for _w in ("ending in", "sent to", "texted",
                                       "phone", "mobile", "number")):
            continue
        _m = re.findall(r"(\d{4})(?!\d)", _line)
        if _m:
            return _m[-1]
    return None


def _two_step_auto_otp(page, contact=None):
    """Fetch and enter the two-step code automatically. Returns True on success.

    Resolves the OTP URL from the account's contact number, or from the
    last digits shown on the page (backup file first, then input_Numbers.txt).
    Fetches the code (25s), resends once if nothing arrived, enters it into
    the code field and submits. Returns False on any miss — the caller keeps
    its existing manual-wait path.
    """
    _url = None
    if contact:
        _url = _otp_backup_lookup(number=contact)
    if not _url:
        _digits = _two_step_last_digits(page)
        if _digits:
            _url = _otp_backup_lookup(last_digits=_digits)
    if not _url:
        log("  otp: no OTP URL for this number (backup + input_Numbers.txt) — manual")
        return False
    _code = _fetch_otp_from_url(_url, timeout=25)
    if not _code:
        try:
            _click_resend_twice(page)
        except Exception:
            pass
        _code = _fetch_otp_from_url(_url, timeout=25)
    if not _code or not re.fullmatch(r"\d{5}", str(_code)):
        log("  otp: no code arrived from the OTP URL — manual")
        return False
    _field = None
    try:
        _f = page.get_by_label("Confirmation code", exact=True)
        if _f.count() > 0:
            _field = _f.first
    except Exception:
        _field = None
    if _field is None:
        try:
            _field = _find_2fa_input(page)
        except Exception:
            _field = None
    if _field is None:
        log("  otp: code fetched but no code field on the page — manual")
        return False
    try:
        _field.fill(str(_code), timeout=10000)
    except Exception:
        log("  otp: could not fill the code field — manual")
        return False
    human_pause(1.0, 1.0)
    _submitted = False
    try:
        _btn = _find_continue_button(page)
        if _btn is not None:
            _btn.wait_for(state="visible", timeout=5000)
            human_click(page, _btn)
            _submitted = True
    except Exception:
        _submitted = False
    if not _submitted:
        for _label in ("Continue", "Submit", "Verify", "Confirm"):
            try:
                if _click_by_role_or_text(page, "button", _label, 3000):
                    _submitted = True
                    break
            except Exception:
                continue
    if not _submitted:
        log("  otp: code filled but no submit button — manual")
        return False
    human_pause(1.5, 2.5)
    for _ in range(5):
        try:
            _u = (page.url or "").lower()
            if "two_step" not in _u and "checkpoint" not in _u:
                if _dp_is_logged_in(page) and not page_has_gate(page):
                    log("  otp: code entered — session is logged in")
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def load_phone_numbers():
    if not PHONE_NUMBERS_FILE.exists():
        _ensure_input_file(PHONE_NUMBERS_FILE, _PHONE_NUMBERS_HEADER)
        ui(f" \'{PHONE_NUMBERS_FILE.name}' file was not found — created an empty one, add your numbers and run again.")
        return []
    try:
        lines = PHONE_NUMBERS_FILE.read_text().splitlines()
    except Exception:
        ui(f" \'{PHONE_NUMBERS_FILE.name}' file was not found.")
        return []
    entries = []
    for line in lines:
        number, sms_url = _parse_phone_entry(line)
        if number is None:
            if line.strip() and not line.strip().startswith("#"):
                log(f"  phone_numbers.txt: skipping invalid line: {line.strip()[:60]!r}")
            continue
        entries.append((number, sms_url))
    if not entries:
        ui(f" \'{PHONE_NUMBERS_FILE.name}' file is empty.")
        return []
    log(f"  file=phone_numbers.txt entries={len(entries)}")
    return entries




def _parse_email_entry(entry):
    entry = entry.strip()
    if entry.startswith("#") or not entry:
        return None, None
    email, password = entry, None
    for sep in ["|", ","]:
        if sep in entry:
            parts = entry.split(sep, 1)
            email = parts[0].strip()
            password = parts[1].strip() or None
            break
    if not email or " " in email or "@" not in email:
        return None, None
    _local, _, _dom = email.partition("@")
    if not _local or "." not in _dom:
        return None, None
    return email, password


def load_emails():
    if not EMAILS_FILE.exists():
        _ensure_input_file(EMAILS_FILE, _EMAILS_HEADER)
        ui(f" \'{EMAILS_FILE.name}' file was not found — created an empty one, add your emails and run again.")
        return []
    try:
        lines = EMAILS_FILE.read_text().splitlines()
    except Exception:
        ui(f" \'{EMAILS_FILE.name}' file was not found.")
        return []
    entries = []
    for line in lines:
        email, password = _parse_email_entry(line)
        if email is None:
            if line.strip() and not line.strip().startswith("#"):
                log(f"  emails.txt: skipping invalid line: {line.strip()[:60]!r}")
            continue
        entries.append((email, password))
    if not entries:
        ui(f" \'{EMAILS_FILE.name}' file is empty.")
        return []
    log(f"  file=emails.txt entries={len(entries)}")
    return entries


OUTLOOK_BLOCK_PHRASES = (
    "temporarily unavailable",
    "unusual activity",
    "account creation has been blocked",
    "we couldn't create your account",
)

OUTLOOK_COUNTRY_NAMES = {
    "US": "United States",
    "UK": "United Kingdom",
    "IN": "India",
    "AU": "Australia",
    "SG": "Singapore",
}


def _outlook_blocked(page):
    try:
        body = page.locator("body").inner_text(timeout=5000).lower()
    except Exception:
        return None
    if "account creation has been blocked" in body:
        return "account creation blocked"
    for phrase in OUTLOOK_BLOCK_PHRASES:
        if phrase in body:
            return phrase
    return None


def _outlook_username_candidates(first, last):
    f = "".join(c for c in (first or "").lower() if c.isalpha())
    l = "".join(c for c in (last or "").lower() if c.isalpha())
    if not f:
        f = "user"
    if not l:
        l = "mail"
    patterns = [
        f"{f}{l}{random.randint(10, 9999)}",
        f"{f}.{l}{random.randint(10, 9999)}",
        f"{f}{random.randint(10, 9999)}",
        f"{f}_{l}{random.randint(10, 9999)}",
        f"{l}{f}{random.randint(10, 9999)}",
    ]
    random.shuffle(patterns)
    seen = []
    for p in patterns:
        if p not in seen:
            seen.append(p)
        if len(seen) == 3:
            break
    return seen


def _outlook_select_combo(page, combo_name, option_name, combo_index):
    combo = None
    try:
        named = page.get_by_role("combobox", name=combo_name, exact=True).first
        named.wait_for(state="attached", timeout=3000)
        combo = named
    except Exception:
        combo = None
    if combo is None:
        combo = page.get_by_role("combobox").nth(combo_index)
    for _try in range(2):
        try:
            combo.click(force=True, timeout=8000)
        except Exception:
            return False
        human_pause(0.8, 1.5)
        try:
            opt = page.get_by_role("option", name=option_name, exact=True).first
            opt.wait_for(state="visible", timeout=10000)
            opt.scroll_into_view_if_needed(timeout=5000)
            human_pause(0.3, 0.6)
            opt.click(timeout=8000)
        except Exception:
            continue
        human_pause(0.8, 1.2)
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        if _combobox_shows(page, combo, option_name):
            return True
        human_pause(0.5, 1.0)
    return False


def _outlook_next(page):
    try:
        btn = page.get_by_role("button", name="Next").first
        btn.wait_for(state="visible", timeout=5000)
        try:
            if not btn.is_enabled():
                return False
        except Exception:
            pass
        _before = page.url or ""
        human_click(page, btn)
        human_pause(2.0, 3.0)
        try:
            if (page.url or "") != _before:
                return True
        except Exception:
            pass
        try:
            if btn.count() == 0 or not btn.is_visible():
                return True
        except Exception:
            return True
        return False
    except Exception:
        return False


def _outlook_save(email, password=None):
    try:
        OUTLOOK_ACCOUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(OUTLOOK_ACCOUNTS_FILE, "a", encoding="utf-8") as f:
            f.write(f"{email}|{password or generate_strong_password()}\n")
        return True
    except Exception as e:
        log(f"  outlook: created {email} but failed to save it: {e}")
        return False


def _outlook_captcha_present(page):
    try:
        return bool(page.evaluate(
            "() => !!document.querySelector('#enforcementFrame') || "
            "Array.from(document.querySelectorAll('iframe')).some("
            "f => (f.src || '').toLowerCase().includes('arkose') || "
            "(f.src || '').toLowerCase().includes('funcaptcha'))"))
    except Exception:
        return True


def _outlook_captcha_type(page):
    try:
        frames = page.locator(
            'iframe[title="Verification challenge"], '
            'iframe[src*="arkoselabs"], '
            'iframe[src*="recaptcha"], '
            'iframe[src*="hcaptcha"]').count()
    except Exception:
        return "other"
    if frames == 0:
        return "none"
    for _fl in (
        page.frame_locator('iframe[title="Verification challenge"]')
            .frame_locator('iframe[title="Human verification challenge"]'),
        page.frame_locator('iframe[title="Verification challenge"]'),
        page.frame_locator('iframe[src*="arkoselabs"]'),
    ):
        try:
            _b = _fl.get_by_role("button", name="Press and hold")
            if _b.count() > 0:
                return "press-and-hold"
        except Exception:
            continue
    return "other"


def _outlook_solve_press_hold(page):
    try:
        btn = None
        for _fl in (
            page.frame_locator('iframe[title="Verification challenge"]')
                .frame_locator('iframe[title="Human verification challenge"]'),
            page.frame_locator('iframe[title="Verification challenge"]'),
            page.frame_locator('iframe[src*="arkoselabs"]'),
        ):
            try:
                _b = _fl.get_by_role("button", name="Press and hold")
                if _b.count() > 0:
                    btn = _b.first
                    break
            except Exception:
                continue
        if btn is None:
            return False
        box = btn.bounding_box(timeout=10000)
        if not box:
            return False
        cx = box["x"] + box["width"] / 2
        cy = box["y"] + box["height"] / 2
        human_mouse_move(page, cx, cy)
        human_pause(1.0, 2.0)
        page.mouse.down()
        try:
            hold = random.uniform(9.0, 11.0)
            _end = time.time() + hold
            while time.time() < _end:
                try:
                    page.mouse.move(
                        cx + random.uniform(-3, 3),
                        cy + random.uniform(-3, 3))
                except Exception:
                    pass
                time.sleep(random.uniform(0.4, 0.7))
        finally:
            try:
                page.mouse.up()
            except Exception:
                pass
        human_pause(1.0, 2.0)
        for _ in range(15):
            try:
                _u = (page.url or "").lower()
            except Exception:
                _u = ""
            if "account.live.com" in _u or "outlook.live.com" in _u:
                return True
            if not _outlook_captcha_present(page):
                return True
            try:
                _body = page.locator("body").inner_text(timeout=3000).lower()
            except Exception:
                _body = ""
            if "please try again" in _body:
                return False
            time.sleep(2)
        return False
    except Exception:
        return False


def _outlook_manual_captcha_wait(page, timeout_s=300):
    _captcha_seen = _outlook_captcha_present(page)
    _tries = max(1, int(timeout_s // 2))
    for _ in range(_tries):
        try:
            _u = (page.url or "").lower()
        except Exception:
            _u = ""
        if "account.live.com" in _u or "outlook.live.com" in _u:
            return True, None
        _blocked_now = _outlook_blocked(page)
        if _blocked_now:
            log(f"  outlook: Microsoft error page during CAPTCHA wait: {_blocked_now}")
            return False, f"outlook-blocked:{_blocked_now}"
        if _captcha_seen and not _outlook_captcha_present(page):
            return True, None
        time.sleep(2)
    log("  outlook: CAPTCHA not solved in 300s")
    return False, "captcha-timeout"


def _outlook_attempt(page, first, last, day, month, year, username, password=None):
    email = f"{username}@outlook.com"
    password = password or generate_strong_password()
    month_name = MONTH_NAMES[month - 1] if 1 <= month <= 12 else "January"
    try:
        page.goto("https://signup.live.com/signup?lic=1",
                  wait_until="domcontentloaded", timeout=30000)
        human_pause(2.0, 3.0)
        time.sleep(random.uniform(1.0, 3.0))

        try:
            _new_btn = page.get_by_role("button", name="Get a new email address").first
            _new_btn.wait_for(state="visible", timeout=10000)
            human_click(page, _new_btn)
            human_pause(1.5, 2.5)
        except Exception:
            log("  outlook: 'Get a new email address' button not found — looking for the email field anyway")
        try:
            field = page.get_by_role("textbox", name="New email").first
            field.wait_for(state="visible", timeout=15000)
            human_type(page, field, username)
        except Exception:
            try:
                field = page.get_by_role("textbox", name="Email").first
                field.wait_for(state="visible", timeout=15000)
                human_type(page, field, email)
            except Exception:
                return None, "email-field-not-found"
        try:
            _dom = page.get_by_role("combobox", name="Select domain").first
            _cur_dom = ""
            try:
                _cur_dom = (_dom.input_value(timeout=3000) or "").strip()
            except Exception:
                try:
                    _cur_dom = (_dom.inner_text(timeout=3000) or "").strip()
                except Exception:
                    _cur_dom = ""
            if _cur_dom and _cur_dom.strip().lstrip("@").lower() != "outlook.com":
                if not _outlook_select_combo(page, "Select domain", "@outlook.com", 0):
                    log(f"  outlook: could not set domain to @outlook.com (shows {_cur_dom}) — aborting, account would be on the wrong domain")
                    return None, "outlook-domain-not-set"
        except Exception:
            pass
        human_pause(1.0, 2.0)
        if not _outlook_next(page):
            return None, "email-next-not-found"
        try:
            body = page.locator("body").inner_text(timeout=5000).lower()
            if "temporary problem with the service" in body:
                log("  outlook: temporary service error, retrying the email submit once")
                if _outlook_next(page):
                    human_pause(2.0, 3.0)
                    body = page.locator("body").inner_text(timeout=5000).lower()
                    if "temporary problem with the service" in body:
                        return None, "service-temporary-error"
        except Exception:
            pass
        try:
            body = page.locator("body").inner_text(timeout=5000).lower()
            if ("already taken" in body or "is already an account" in body
                    or "looks like you have an account" in body
                    or "already have an account" in body):
                log(f"  outlook: email already taken: {email}")
                return None, "email_taken"
        except Exception:
            pass
        blocked = _outlook_blocked(page)
        if blocked:
            log(f"  outlook: Microsoft error page: {blocked}")
            return None, f"outlook-blocked:{blocked}"
        log(f"  outlook: email entered: {email}")

        try:
            field = page.get_by_role("textbox", name="Password").first
            field.wait_for(state="visible", timeout=15000)
            human_type(page, field, password)
        except Exception:
            return None, "password-field-not-found"
        human_pause(1.0, 2.0)
        if not _outlook_next(page):
            return None, "password-next-not-found"
        human_pause(2.5, 4.0)
        try:
            if page.get_by_role("textbox", name="Password").count() > 0:
                log("  outlook: password Next didn't advance, retrying once")
                _outlook_next(page)
                human_pause(3.0, 5.0)
        except Exception:
            pass
        try:
            if page.get_by_role("textbox", name="Password").count() > 0:
                body = page.locator("body").inner_text(timeout=5000).lower()
                if "passwords must have at least" in body or "enter a longer password" in body:
                    log("  outlook: Microsoft rejected the password (requirements not met)")
                    return None, "password_rejected"
        except Exception:
            pass
        log("  outlook: password entered")

        _target_country = OUTLOOK_COUNTRY_NAMES.get(LOCATION_COUNTRY)
        if _target_country:
            try:
                _cc = page.get_by_role("combobox", name="Country/Region").first
                _cur_c = ""
                try:
                    _cur_c = (_cc.input_value(timeout=3000) or "").strip()
                except Exception:
                    try:
                        _cur_c = (_cc.inner_text(timeout=3000) or "").strip()
                    except Exception:
                        _cur_c = ""
                if _cur_c.lower() != _target_country.lower():
                    if not _outlook_select_combo(page, "Country/Region", _target_country, 0):
                        log(f"  outlook: could not set Country/Region to {_target_country} (leaving {_cur_c or 'default'})")
            except Exception:
                pass
        if not _outlook_select_combo(page, "Birth month", month_name, 1):
            return None, "birth-month-not-set"
        if not _outlook_select_combo(page, "Birth day", str(day), 2):
            return None, "birth-day-not-set"
        try:
            year_field = page.get_by_role("spinbutton", name="Birth year").first
            year_field.wait_for(state="visible", timeout=15000)
            year_field.click(timeout=8000)
            human_pause(0.3, 0.6)
            page.keyboard.press("ControlOrMeta+a")
            page.keyboard.press("Backspace")
            human_pause(0.3, 0.6)
            human_type(page, year_field, str(year))
        except Exception:
            return None, "birth-year-not-set"
        human_pause(1.0, 2.0)
        if not _outlook_next(page):
            return None, "birthdate-next-not-found"
        human_pause(2.5, 4.0)
        try:
            if page.get_by_role("combobox", name="Birth month").count() > 0:
                log("  outlook: still on birthdate page after Next, retrying once")
                _outlook_next(page)
                human_pause(3.0, 5.0)
        except Exception:
            pass
        log(f"  outlook: birthdate: {month_name} {day}, {year}")

        try:
            fn_field = page.get_by_role("textbox", name="First name").first
            fn_field.wait_for(state="visible", timeout=15000)
            human_type(page, fn_field, first)
            ln_field = page.get_by_role("textbox", name="Last name").first
            human_type(page, ln_field, last)
        except Exception:
            return None, "name-field-not-found"
        try:
            for _fld, _val in ((fn_field, first), (ln_field, last)):
                try:
                    _cur = _fld.input_value(timeout=3000)
                except Exception:
                    _cur = ""
                if _cur.strip() != _val.strip():
                    _fld.fill(_val)
                    log(f"  outlook: name field auto-fixed with fill(): {_val}")
        except Exception:
            pass
        try:
            checkbox = page.get_by_role(
                "checkbox",
                name="We would like to send you information, tips, and offers about Microsoft products and services").first
            if checkbox.count() > 0 and checkbox.is_checked(timeout=3000):
                checkbox.uncheck()
                human_pause(0.5, 1.0)
                _still = True
                try:
                    _still = checkbox.is_checked(timeout=3000)
                except Exception:
                    _still = False
                if _still:
                    try:
                        checkbox.uncheck()
                        human_pause(0.5, 1.0)
                        _still = checkbox.is_checked(timeout=3000)
                    except Exception:
                        _still = False
                if _still:
                    log("  outlook: WARNING: marketing checkbox still checked after uncheck")
                else:
                    log("  outlook: marketing checkbox unchecked")
        except Exception:
            pass
        human_pause(1.0, 2.0)
        if not _outlook_next(page):
            return None, "name-next-not-found"
        human_pause(3.0, 5.0)
        try:
            if page.get_by_role("textbox", name="First name").count() > 0:
                log("  outlook: still on name page, retrying with fill() + Next")
                fn_field.fill(first)
                ln_field.fill(last)
                _outlook_next(page)
                human_pause(3.0, 5.0)
        except Exception:
            pass
        log(f"  outlook: name: {first} {last}")

        blocked = _outlook_blocked(page)
        if blocked:
            log(f"  outlook: Microsoft error page: {blocked}")
            return None, f"outlook-blocked:{blocked}"

        try:
            _u = (page.url or "").lower()
        except Exception:
            _u = ""
        if "account.live.com" in _u or "outlook.live.com" in _u:
            _outlook_save(email, password)
            log(f"  outlook: SUCCESS (no CAPTCHA shown): {email}")
            return email, "created"

        _ctype = _outlook_captcha_type(page)
        log(f"  outlook: CAPTCHA type: {_ctype}")
        _solved = False
        if _ctype == "press-and-hold":
            log("  outlook: press-and-hold detected — attempting one human-style solve")
            if _outlook_solve_press_hold(page):
                log("  outlook: press-and-hold solved by the human-style attempt")
                _solved = True
            else:
                log("  outlook: human-style solve did not complete it — waiting for a manual solve in the browser (code moves on automatically when done, 300s):")
        elif _ctype == "other":
            log("  outlook: CAPTCHA is not press-and-hold — waiting for a manual solve in the browser (code moves on automatically when done, 300s):")
        else:
            log("  outlook: no challenge frame found — waiting for the page to advance (code moves on automatically when done, 300s):")
        if not _solved:
            _ok, _reason = _outlook_manual_captcha_wait(page)
            if not _ok:
                return None, _reason
        human_pause(2.0, 3.0)

        url = ""
        for _ in range(15):
            try:
                url = (page.url or "").lower()
            except Exception:
                url = ""
            if "account.live.com" in url or "outlook.live.com" in url:
                break
            time.sleep(1)
        if "account.live.com" in url or "outlook.live.com" in url:
            _outlook_save(email, password)
            log(f"  outlook: SUCCESS: {email}")
            return email, "created"
        log(f"  outlook: unclear state after CAPTCHA, URL: {page.url}")
        return None, "unclear-state"
    except Exception as e:
        log(f"  outlook: ERROR for {email}: {e}"[:160])
        return None, f"exception {e}"[:80]


def create_outlook_account(browser_or_p, idx, ident, password=None, recovery_email=None):
    _pre_ok, _pre_reason = _outlook_preflight()
    if not _pre_ok:
        log(f"  outlook: refused by preflight — {_pre_reason}")
        return None, None, _pre_reason
    first, last, _gender, day, month, year = ident
    password = password or generate_strong_password()
    if (LOCAL_MODE and HEADED and os.environ.get("FB_WORKER") != "1"
            and _resolved_browser_for_idx(idx) == "fingerprint"):
        return _run_outlook_worker(idx, ident, password, recovery_email)
    set_pace_for_id(idx)
    device = make_device_profile(idx)
    log(f"=== outlook {idx}: creating an Outlook email for {first} {last} ===")
    log(f"  outlook device: viewport={device['viewport']['width']}x{device['viewport']['height']} locale={device['locale']} tz={device['timezone_id']}")
    existing = {e.lower() for e, _ in done_outlook_accounts()}
    browser = None
    _is_spoofed = False
    _proc = None
    _owns_browser = False
    _tmp_dir = None
    try:
        if HEADED:
            _owns_browser = True
            if LOCAL_MODE:
                browser, _is_spoofed = launch_local_browser(
                    browser_or_p, headless=False, idx=idx)
            else:
                _binary = device.get("chrome_binary")
                _launch_kwargs = {
                    "headless": False,
                    "args": ["--no-sandbox", "--disable-dev-shm-usage",
                             "--display=:99"] + STEALTH_ARGS,
                }
                if _binary:
                    _launch_kwargs["executable_path"] = _binary
                else:
                    _launch_kwargs["channel"] = "chrome"
                browser = browser_or_p.chromium.launch(**_launch_kwargs)
        else:
            browser = browser_or_p
        if _is_spoofed:
            ctx = browser.new_context()
        else:
            ctx = browser.new_context(
                **_kwargs_for_browser(browser, device))
        try:
            page = ctx.new_page()
            try:
                page.set_default_timeout(15000)
            except Exception:
                pass
            if not _is_spoofed:
                apply_stealth(page, _languages_for_locale(device["locale"]))
                _apply_trace_removal(page)
                _apply_fingerprint_spoof(page, device)
            for username in _outlook_username_candidates(first, last):
                email = f"{username}@outlook.com"
                if email.lower() in existing:
                    log(f"  outlook: {email} already created before — "
                        "trying the next username")
                    continue
                email, reason = _outlook_attempt(
                    page, first, last, day, month, year, username,
                    password=password)
                if email:
                    _save_outlook_session(email, ctx, device)
                    if recovery_email:
                        _outlook_add_recovery(page, recovery_email)
                    return email, password, "created"
                if reason == "email_taken":
                    log("  outlook: trying the next username")
                    continue
                log(f"  outlook: failed ({reason}) — moving on")
                return None, None, reason
            log("  outlook: all 3 usernames taken — moving on")
            return None, None, "all-usernames-taken"
        finally:
            try:
                ctx.close()
            except Exception:
                pass
    except Exception as e:
        log(f"  outlook: ERROR: {e}"[:160])
        return None, None, f"exception {e}"[:80]
    finally:
        if _owns_browser:
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
        if _proc is not None:
            try:
                _proc.terminate()
                try:
                    _proc.wait(timeout=5)
                except Exception:
                    _proc.kill()
            except Exception:
                pass
        if _tmp_dir:
            try:
                shutil.rmtree(_tmp_dir, ignore_errors=True)
            except Exception:
                pass


def _outlook_ip_hash():
    _detect_ip_country()
    return _IP_GEO_CACHE.get("ip_hash")


def _outlook_ip_is_safe():
    _detect_ip_country()
    if "hosting" not in _IP_GEO_CACHE and "proxy" not in _IP_GEO_CACHE:
        log("  outlook shield: IP type unknown (lookup failed) — "
            "proceeding (fail-open)")
        return True, ""
    if _IP_GEO_CACHE.get("hosting"):
        return False, ("datacenter IP — Microsoft blocks Outlook "
                       "creation from datacenter/cloud IPs; use a "
                       "residential IP")
    if _IP_GEO_CACHE.get("proxy"):
        return False, ("proxy IP — Microsoft blocks Outlook creation "
                       "from proxies/VPNs; disconnect the proxy/VPN")
    return True, ""


def _outlook_preflight():
    allowed, blocked_until = _outlook_daily_allowance()
    if allowed <= 0:
        if blocked_until is not None:
            left = blocked_until - datetime.datetime.now()
            hours = max(0.0, left.total_seconds() / 3600)
            return False, (f"outlook paused — friction block, "
                           f"try again in ~{hours:.1f}h")
        return False, "outlook paused — no allowance"
    safe, why = _outlook_ip_is_safe()
    if not safe:
        return False, why
    return True, ""


def _outlook_daily_load():
    fresh = {"date": None, "ip_hash": None, "count": 0,
             "blocked_until": None}
    try:
        if not OUTLOOK_DAILY_FILE.exists():
            return fresh
        state = json.loads(OUTLOOK_DAILY_FILE.read_text())
        if not isinstance(state, dict):
            return fresh
        return {"date": state.get("date"),
                "ip_hash": state.get("ip_hash"),
                "count": int(state.get("count") or 0),
                "blocked_until": state.get("blocked_until")}
    except Exception:
        return fresh


def _outlook_daily_save(state):
    try:
        OUTLOOK_DAILY_FILE.parent.mkdir(parents=True, exist_ok=True)
        OUTLOOK_DAILY_FILE.write_text(json.dumps(state, indent=2))
    except Exception as e:
        log(f"  outlook job: could not save the daily state: {e}")


def _outlook_daily_allowance():
    state = _outlook_daily_load()
    now = datetime.datetime.now()
    blocked_until = None
    raw_blocked = state.get("blocked_until")
    if raw_blocked:
        try:
            until = datetime.datetime.fromisoformat(str(raw_blocked))
            if until > now:
                blocked_until = until
        except Exception:
            blocked_until = None
    if blocked_until is not None:
        return 0, blocked_until
    return OUTLOOK_UNLIMITED, None


def _outlook_daily_note_created():
    state = _outlook_daily_load()
    now = datetime.datetime.now()
    today = now.strftime("%Y-%m-%d")
    ip_hash = _outlook_ip_hash()
    if state.get("date") != today:
        state = {"date": today, "ip_hash": ip_hash, "count": 0,
                 "blocked_until": None}
    elif ip_hash and state.get("ip_hash") not in (None, ip_hash):
        state["count"] = 0
        state["ip_hash"] = ip_hash
    state["date"] = today
    state["ip_hash"] = ip_hash
    state["count"] = int(state.get("count") or 0) + 1
    _outlook_daily_save(state)


def _outlook_daily_note_blocked():
    state = _outlook_daily_load()
    until = (datetime.datetime.now()
             + datetime.timedelta(hours=OUTLOOK_BLOCK_HOURS))
    state["blocked_until"] = until.isoformat(timespec="seconds")
    _outlook_daily_save(state)
    log(f"  outlook job: blocked until {state['blocked_until']}")


def _outlook_recovery_ok(email):
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return False, "not an email address"
    local, _, domain = email.partition("@")
    if not local or "." not in domain or not domain.split(".")[-1]:
        return False, "not an email address"
    if domain in OUTLOOK_RECOVERY_DOMAINS:
        return False, ("a Microsoft address (outlook/hotmail/live) — "
                       "it chains the accounts together; use a "
                       "different inbox you control")
    return True, ""


def get_recovery_email():
    env = os.environ.get("FB_RECOVERY_EMAIL", "").strip()
    if env:
        ok, why = _outlook_recovery_ok(env)
        if ok:
            log("  recovery email: from FB_RECOVERY_EMAIL")
            return env
        log(f"  FB_RECOVERY_EMAIL rejected: {why}")
    try:
        if sys.stdin.isatty():
            ui()
            ui(_c("2;36", _UI_RULE))
            ui("  " + _c("1;36", "RECOVERY EMAIL"))
            ui(_c("90", "  Every Outlook account needs a recovery email you control."))
            ui(_c("90", "  It must NOT be an Outlook / Hotmail / Live address."))
            ui(_c("2;36", _UI_RULE))
            while True:
                ans = input(f"  {_c('32', '›')} recovery email: ").strip()
                if not ans:
                    return None
                ok, why = _outlook_recovery_ok(ans)
                if ok:
                    return ans
                ui(_c("33", f"  {why}"))
    except Exception:
        pass
    return None


def _outlook_count(allowed):
    env = os.environ.get("FB_OUTLOOK_COUNT", "").strip()
    if env:
        try:
            n = int(env)
        except Exception:
            n = 1
        return max(1, min(n, allowed))
    try:
        if sys.stdin.isatty():
            ui(_c("90", "  Outlook emails to create:"))
            ans = _ui_prompt("count", "1")
            if not ans:
                return 1
            try:
                n = int(ans)
            except Exception:
                return 1
            return max(1, min(n, allowed))
    except Exception:
        pass
    return 1


def _outlook_is_friction(reason):
    reason = (reason or "").lower()
    return reason.startswith(("outlook-blocked", "captcha-timeout",
                              "unclear-state"))


def done_outlook_accounts():
    if not OUTLOOK_ACCOUNTS_FILE.exists():
        return []
    accounts = []
    try:
        for line in OUTLOOK_ACCOUNTS_FILE.read_text().splitlines():
            parts = line.split("|")
            if len(parts) >= 1 and parts[0].strip():
                accounts.append((parts[0].strip(),
                                 parts[1].strip() if len(parts) >= 2 else ""))
    except Exception:
        pass
    return accounts


def _outlook_add_recovery(page, recovery_email):
    try:
        url = (page.url or "").lower()
    except Exception:
        url = ""
    if "account.live.com" not in url:
        log("  outlook: no protect-account prompt — recovery email not "
            "attached (add it from account settings before first use)")
        return False
    try:
        btn = page.get_by_role("button", name="Add email").first
        btn.wait_for(state="visible", timeout=10000)
        human_click(page, btn)
        human_pause(2.0, 3.0)
    except Exception:
        log("  outlook: no 'Add email' button — recovery email not attached")
        return False
    try:
        field = page.get_by_role("textbox", name="Email").first
        field.wait_for(state="visible", timeout=15000)
        human_type(page, field, recovery_email)
    except Exception:
        log("  outlook: recovery-email field not found — recovery not attached")
        return False
    human_pause(1.0, 2.0)
    if not _outlook_next(page):
        log("  outlook: recovery-email Next not found — recovery not attached")
        return False
    human_pause(2.0, 3.0)
    code = _input_with_timeout(
        f"Recovery code (6 digits, sent to {recovery_email}): ", 180)
    if code is None or not re.fullmatch(r"\d{6}", (code or "").strip()):
        log("  outlook: no valid 6-digit recovery code — recovery not attached")
        return False
    code = code.strip()
    try:
        for i, digit in enumerate(code, start=1):
            box = page.get_by_role(
                "textbox", name=f"Enter code digit {i}").first
            box.wait_for(state="visible", timeout=10000)
            human_type(page, box, digit)
            human_pause(0.2, 0.4)
    except Exception:
        log("  outlook: could not enter the recovery code — recovery not attached")
        return False
    human_pause(3.0, 5.0)
    try:
        body = page.locator("body").inner_text(timeout=5000).lower()
        if "enter code digit" in body or "enter your code" in body:
            log("  outlook: recovery code was not accepted — recovery not attached")
            return False
    except Exception:
        pass
    log(f"  outlook: recovery email added and verified: {recovery_email}")
    return True


def run_outlook_mode():
    global HEADED, LAPTOP_BROWSER, _USED_IDENTITY_KEYS, _USED_PASSWORDS
    log(f"[DRIVER START v{DRIVER_VERSION}] OUTLOOK JOB — standalone Outlook creation "
        f"(no daily cap, hours apart, recovery email mandatory)")
    resolve_country()
    resolve_location_country()
    allowed, blocked_until = _outlook_daily_allowance()
    if allowed <= 0:
        if blocked_until is not None:
            left = blocked_until - datetime.datetime.now()
            hours = max(0.0, left.total_seconds() / 3600)
            ui(_c("33", f"  Outlook creation is paused — Microsoft friction earlier. Try again in ~{hours:.1f}h."))
            log(f"  outlook job: blocked until {blocked_until} (~{hours:.1f}h left)")
        return
    _ip_safe, _ip_why = _outlook_ip_is_safe()
    if not _ip_safe:
        ui(_c("31", f"  Outlook creation refused — {_ip_why}."))
        log(f"  outlook job: refused by IP gate — {_ip_why}")
        return
    recovery = get_recovery_email()
    if not recovery:
        ui(_c("31", "  A recovery email is required for Outlook creation — stopping (none is ever invented)."))
        log("  outlook job: no recovery email — stopping")
        return
    count = _outlook_count(allowed)
    existing = done_outlook_accounts()
    log(f"  outlook job: creating {count} account(s) (no daily cap), "
        f"recovery: {recovery}, {len(existing)} Outlook account(s) already saved")
    HEADED = True
    if LOCAL_MODE:
        LAPTOP_BROWSER = get_browser_choice()
        log(f"  browser: {LAPTOP_BROWSER}")
    _USED_IDENTITY_KEYS = set()
    _USED_PASSWORDS = (set(done_passwords())
                       | {p for _, p in existing if p})
    used_names = set(done_names())
    idx_base = 900000 + random.randint(0, 99999)

    from playwright.sync_api import sync_playwright
    created = 0
    failed = 0
    consecutive_failures = 0
    try:
        with sync_playwright() as p:
            for i in range(1, count + 1):
                idx = idx_base + i
                ident = generate_identity(idx, used_names)
                if ident is None:
                    log(f"  outlook job: generated-name space exhausted for "
                        f"{SELECTED_COUNTRY} — stopping (no identity reused)")
                    break
                first, last, _gender, day, month, year = ident
                name = f"{first} {last}"
                password = generate_strong_password()
                log(f"=== outlook {i}: creating {first} {last} ===")
                email, _password, note = create_outlook_account(p, idx, ident,
                                                                password, recovery)
                if email:
                    created += 1
                    consecutive_failures = 0
                    used_names.add((first, last))
                    _outlook_daily_note_created()
                    _ui_outcome(i, name, email, "created", job="outlook")
                    ui(_c("90", "  Age it first: use this inbox normally for days "
                          "(same IP/profile) before any Facebook signup."))
                else:
                    failed += 1
                    consecutive_failures += 1
                    _ui_outcome(i, name, email or "", note or "failed",
                                job="outlook")
                    if _outlook_is_friction(note):
                        _outlook_daily_note_blocked()
                        ui(_c("31", "  STOPPED: Microsoft friction — Outlook creation is blocked for 24h. Do not retry today."))
                        log(f"  outlook job: friction ({note}) — blocked for {OUTLOOK_BLOCK_HOURS}h")
                        break
                    if consecutive_failures >= 2:
                        log("  outlook job: two consecutive failures — stopping "
                            "(likely a page change, not a retryable error)")
                        ui(_c("33", "  Stopped after two consecutive failures — check the page before running again."))
                        break
                if i < count:
                    gap = random.uniform(OUTLOOK_GAP_MIN_MINUTES,
                                         OUTLOOK_GAP_MAX_MINUTES) * 60
                    log(f"  outlook job: hours-apart gap — sleeping {gap / 60:.0f} min before the next account")
                    ui(_c("90", f"  Waiting ~{gap / 60:.0f}m before the next Outlook account (hours-apart rule)."))
                    time.sleep(gap)
    except KeyboardInterrupt:
        log("STOPPED by hand (Ctrl+C) — Outlook job halted")
        ui(_c("31", "  STOPPED by hand (Ctrl+C) — Outlook job halted"))
    _close_visible_chrome()
    log(f"OUTLOOK DONE: {created} created, {failed} failed — saved to {OUTLOOK_ACCOUNTS_FILE.name}")
    ui(_c("36", f"  OUTLOOK DONE: {created} created, {failed} failed — saved to {OUTLOOK_ACCOUNTS_FILE.name}"))


def _parse_ids_line(parts):
    if len(parts) >= 4 and parts[0].strip().isdigit():
        return (parts[0].strip(), "|".join(parts[1:-2]).strip(),
                parts[-2].strip(), "")
    if len(parts) == 3 and parts[0].strip().isdigit():
        return (parts[0].strip(), parts[1].strip(), "", "")
    return ("", "", "", "")


def _line_cookie(parts):
    """Cookie carried inside an ec2_ids.txt line itself, or ''.

    Driver lines (uid|password|contact|cookie) carry it as the last
    field; FB-AUTO-CR lines (uid|password|cookie) as the third field.
    Only a field that actually looks like a Facebook cookie counts.
    """
    if len(parts) >= 4 and parts[0].strip().isdigit():
        c = parts[-1].strip()
    elif len(parts) == 3 and parts[0].strip().isdigit():
        c = parts[2].strip()
    else:
        return ""
    return c if "c_user=" in c else ""


def done_uids():
    if not OUT_FILE.exists():
        return set()
    uids = set()
    try:
        for line in OUT_FILE.read_text().splitlines():
            uid, _pw, _ct, _nm = _parse_ids_line(line.split("|"))
            if uid:
                uids.add(uid)
    except Exception:
        pass
    return uids


def done_names():
    if not OUT_FILE.exists():
        return set()
    names = set()
    try:
        for line in OUT_FILE.read_text().splitlines():
            _uid, _pw, _ct, name = _parse_ids_line(line.split("|"))
            if name:
                words = name.split()
                if len(words) >= 2:
                    names.add((words[0], " ".join(words[1:])))
    except Exception:
        pass
    return names


def done_contacts():
    if not OUT_FILE.exists():
        return set()
    contacts = set()
    try:
        for line in OUT_FILE.read_text().splitlines():
            _uid, _pw, contact, _nm = _parse_ids_line(line.split("|"))
            if contact:
                contacts.add(contact)
    except Exception:
        pass
    return contacts


def done_passwords():
    if not OUT_FILE.exists():
        return set()
    pwds = set()
    try:
        for line in OUT_FILE.read_text().splitlines():
            _uid, password, _ct, _nm = _parse_ids_line(line.split("|"))
            if password:
                pwds.add(password)
    except Exception:
        pass
    return pwds


_USED_IDENTITY_KEYS = set()


def _faker_locale_for_country():
    if SELECTED_COUNTRY == "US":
        return "en_US"
    if SELECTED_COUNTRY in ("UK", "EU", "AU"):
        return "en_GB"
    return "en_IN"


_FAKER_BY_LOCALE = {}


def _faker_for_country():
    if not _FAKER_AVAILABLE:
        raise RuntimeError(
            "faker is not installed — install it with: "
            "pip install -r requirements.txt (faker==40.43.0)")
    locale = _faker_locale_for_country()
    fake = _FAKER_BY_LOCALE.get(locale)
    if fake is None:
        fake = _Faker(locale)
        _FAKER_BY_LOCALE[locale] = fake
    return fake


def generate_identity(idx, used_names=None, max_attempts=200):
    fake = _faker_for_country()
    for _attempt in range(max_attempts):
        if GENDER_MODE == "male":
            gender = "M"
        elif GENDER_MODE == "female":
            gender = "F"
        else:
            gender = random.choice(["M", "F"])
        first = (fake.first_name_male() if gender == "M"
                 else fake.first_name_female())
        if first.strip().lower() in BLOCKED_NAMES:
            continue
        if gender_from_first_name(first) not in (None, gender):
            continue
        last = fake.last_name()
        if last.strip().lower() in BLOCKED_NAMES:
            continue
        if used_names is not None and (first, last) in used_names:
            continue
        birth = fake.date_of_birth(minimum_age=18, maximum_age=40)
        key = (first, last, birth.day, birth.month, birth.year)
        if key in _USED_IDENTITY_KEYS:
            continue
        _USED_IDENTITY_KEYS.add(key)
        return (first, last, gender, birth.day, birth.month, birth.year)
    return None


def _run_summary(successful, failed, error):
    return f"{successful} successful, {failed} failed, {error} error this run"


REVIEWS_FILE = BASE_DIR / "reviews.txt"


def load_reviews():
    if not REVIEWS_FILE.exists():
        _ensure_input_file(REVIEWS_FILE, _REVIEWS_HEADER)
        ui(f" \'{REVIEWS_FILE.name}' file was not found — created an empty one, add your reviews and run again.")
        return []
    try:
        lines = REVIEWS_FILE.read_text().splitlines()
    except Exception:
        ui(f" \'{REVIEWS_FILE.name}' file was not found.")
        return []
    reviews = [ln.strip() for ln in lines
               if ln.strip() and not ln.strip().startswith("#")]
    if not reviews:
        ui(f" \'{REVIEWS_FILE.name}' file is empty.")
        return []
    log(f"  file=reviews.txt entries={len(reviews)}")
    return reviews


def load_review_accounts():
    if not OUT_FILE.exists():
        ui(f" \'{OUT_FILE.name}' file was not found.")
        return []
    accounts = []
    try:
        for line in OUT_FILE.read_text().splitlines():
            parts = line.split("|")
            uid, password, _contact, name = _parse_ids_line(parts)
            if not uid:
                continue
            cstr = _line_cookie(parts)
            if not cstr and not password:
                log(f"  reviews: no saved cookie and no password for {name or uid} ({uid}) — skipping")
                continue
            accounts.append((name or uid, uid, cstr, password))
    except Exception:
        pass
    if not accounts:
        ui(f" \'{OUT_FILE.name}' has no accounts with saved cookies.")
    return accounts


def _arkose_frames(page):
    """Frame locators where an Arkose challenge can live (same as Outlook)."""
    return (
        page.frame_locator('iframe[title="Verification challenge"]')
            .frame_locator('iframe[title="Human verification challenge"]'),
        page.frame_locator('iframe[title="Verification challenge"]'),
        page.frame_locator('iframe[src*="arkoselabs"]'),
    )


def _arkose_press_hold_button(page):
    """First 'Press and hold' button in any Arkose frame, else None."""
    for _fl in _arkose_frames(page):
        try:
            _b = _fl.get_by_role("button", name="Press and hold")
            if _b.count() > 0:
                return _b.first
        except Exception:
            continue
    return None


def _arkose_cleared(page):
    """True when no press-and-hold button remains and no Arkose text is on the page."""
    try:
        if _arkose_press_hold_button(page) is not None:
            return False
    except Exception:
        pass
    try:
        _body = page.locator("body").inner_text(timeout=3000).lower()
    except Exception:
        return True
    return "arkose" not in _body and "matchkey" not in _body


def _arkose_solve_press_hold(page, wait_s=60):
    """Solve an Arkose press-and-hold challenge on the page, if one appears.

    Behaves like a human: approaches the button in two moves with a hover
    pause, holds it 9-11s drifting slowly inside the button, then moves
    off it after releasing. Polls up to wait_s for the 'Press and hold'
    button (the widget loads late), then checks the challenge cleared.
    Returns True when cleared, else False (no button appeared, or the hold
    did not clear it). A page that shows only the Arkose notice with no
    widget at all returns False.
    """
    _deadline = time.time() + wait_s
    _btn = None
    _polls = 0
    while time.time() < _deadline:
        _btn = _arkose_press_hold_button(page)
        if _btn is not None:
            break
        _polls += 1
        if _polls % 5 == 0:
            try:
                _vp = page.viewport_size or {"width": 1280, "height": 800}
                page.mouse.move(random.uniform(0, _vp["width"]),
                                random.uniform(0, _vp["height"]))
            except Exception:
                pass
        time.sleep(2)
    if _btn is None:
        return False
    try:
        _box = _btn.bounding_box(timeout=10000)
    except Exception:
        return False
    if not _box:
        return False
    _cx = _box["x"] + _box["width"] / 2
    _cy = _box["y"] + _box["height"] / 2
    _jx = max(2, min(5, _box["width"] / 2 - 2))
    _jy = max(2, min(5, _box["height"] / 2 - 2))
    try:
        _vp = page.viewport_size or {"width": 1280, "height": 800}
        _vx = max(1, _vp["width"] - 1)
        _vy = max(1, _vp["height"] - 1)

        def _near(x, y, dx, dy):
            return (min(max(0, x + random.uniform(-dx, dx)), _vx),
                    min(max(0, y + random.uniform(-dy, dy)), _vy))

        _ax, _ay = _near(_cx, _cy, 120, 80)
        human_mouse_move(page, _ax, _ay)
        human_pause(0.3, 0.8)
        human_mouse_move(page, _cx, _cy)
        human_pause(0.6, 1.4)
        page.mouse.down()
        try:
            _hold = random.uniform(9.0, 11.0)
            _end = time.time() + _hold
            while time.time() < _end:
                try:
                    page.mouse.move(
                        _cx + random.uniform(-_jx, _jx),
                        _cy + random.uniform(-_jy, _jy))
                except Exception:
                    pass
                time.sleep(random.uniform(0.25, 0.9))
        finally:
            try:
                page.mouse.up()
            except Exception:
                pass
        try:
            _rx, _ry = _near(_cx, _cy, 150, 100)
            human_mouse_move(page, _rx, _ry)
        except Exception:
            pass
        human_pause(1.0, 2.0)
    except Exception:
        return False
    for _ in range(10):
        if _arkose_cleared(page):
            return True
        time.sleep(2)
    return _arkose_cleared(page)


def _fb_captcha_type(page):
    """Identify what kind of Facebook challenge is on the page, so the
    driver knows what it is dealing with before trying to solve it.
    CONTENT is checked first: a two-step/checkpoint URL can itself show
    an image CAPTCHA, so the URL alone misleads. Returns one of: none,
    two-step, checkpoint, recaptcha, hcaptcha, arkose, image-select,
    text, checkbox, other."""
    try:
        for _ in range(16):
            for _fr in page.frames:
                _fu = (_fr.url or "").lower()
                if "recaptcha" in _fu and ("anchor" in _fu
                        or "bframe" in _fu):
                    return "recaptcha"
            page.wait_for_timeout(500)
        try:
            _fus = [(_f.url or "")[:90] for _f in page.frames]
            log(f"  captcha-type: no recaptcha frame; frames={_fus}")
        except Exception:
            pass
    except Exception:
        pass
    try:
        frames = page.evaluate(
            "() => Array.from(document.querySelectorAll('iframe')).map("
            "f => (f.src || '').toLowerCase())")
    except Exception:
        frames = []
    _src = " ".join(frames)
    if "recaptcha" in _src:
        return "recaptcha"
    if "hcaptcha" in _src:
        return "hcaptcha"
    if "arkose" in _src or "funcaptcha" in _src:
        return "arkose"
    try:
        body = page.locator("body").inner_text(timeout=4000).lower()
    except Exception:
        body = ""
    if ("select all images" in body or "select all the images" in body
            or "select the images" in body):
        return "image-select"
    if "type the characters" in body or "enter the characters" in body:
        return "text"
    if "arkose" in body or "matchkey" in body:
        return "arkose"
    if "i'm not a robot" in body or "im not a robot" in body:
        return "checkbox"
    try:
        if page.locator('iframe[title*="challenge" i], '
                'iframe[title*="captcha" i]').count() > 0:
            return "other"
    except Exception:
        pass
    try:
        url = (page.url or "").lower()
    except Exception:
        url = ""
    if "two_step" in url:
        return "two-step"
    if "checkpoint" in url:
        return "checkpoint"
    if page_has_gate(page):
        return "other"
    return "none"


def _shot_challenge(page, uid):
    """Save a screenshot of the current challenge page so the challenge
    can be seen and identified later. Returns the path or None."""
    try:
        _uid = re.sub(r"[^A-Za-z0-9_-]", "_", str(uid))
        _p = BASE_DIR / f"challenge_{_uid}.png"
        page.screenshot(path=str(_p))
        log(f"  challenge screenshot saved: {_p.name}")
        return str(_p)
    except Exception:
        return None


_RECAPTCHA_LABEL_MAP = {
    "bicycles": "bicycle", "bridges": "bridge", "buses": "bus",
    "cars": "car", "chimneys": "chimney", "crosswalks": "crosswalk",
    "fire_hydrants": "fire_hydrant", "motorcycles": "motorcycle",
    "mountains": "mountain_or_hill", "palm_trees": "palm_tree",
    "taxis": "taxi", "stairs": "stair", "traffic_lights": "traffic_light",
    "tractors": "tractor", "vehicles": "car",
}
_RECAPTCHA_SESSIONS = {}


def _recaptcha_frames(page):
    """Return (anchor_frame, bframe) for Google reCAPTCHA, else (None, None)."""
    _anchor = None
    _bframe = None
    try:
        for _fr in page.frames:
            _u = (_fr.url or "").lower()
            if "recaptcha" in _u and "anchor" in _u:
                _anchor = _fr
            if "recaptcha" in _u and "bframe" in _u:
                _bframe = _fr
    except Exception:
        pass
    return _anchor, _bframe


def _recaptcha_is_checked(page):
    """True when the reCAPTCHA checkbox is ticked (challenge passed)."""
    try:
        _anchor, _ = _recaptcha_frames(page)
        if _anchor is None:
            return False
        _v = _anchor.locator(".recaptcha-checkbox").get_attribute(
            "aria-checked", timeout=3000)
        return _v == "true"
    except Exception:
        return False


def _recaptcha_normalize_label(task):
    """'Select all squares with traffic lights' -> 'traffic_light'.
    Mirrors the JS: the instruction has several lines
    ("Select all images with" / "a fire hydrant" / "Click verify ...") —
    only the first two lines form the task. Strips every whitespace kind
    (a stray CR made the label 'fire_hydrant\r' and the model lookup
    failed)."""
    try:
        _lines = (task or "").replace("\r", "\n").split("\n")
        _lines = [ln.strip() for ln in _lines if ln.strip()]
        _t = " ".join(_lines[:2]) if len(_lines) > 1 else " ".join(_lines)
        _t = _t.replace("Select all squares with", "") \
            .replace("Select all images with", "").strip().lower()
        _t = re.sub(r"^(a|an)\s+", "", _t).strip()
        _t = _t.replace("-", " ")
        _t = re.sub(r"[^a-z0-9 ]+", "", _t).strip().replace(" ", "_")
        return _RECAPTCHA_LABEL_MAP.get(_t, _t)
    except Exception:
        return ""

_VISIONAI_CLASSES = {
    "bicycle": 0, "bridge": 1, "bus": 2, "car": 3, "chimney": 4,
    "crosswalk": 5, "fire_hydrant": 6, "motorcycle": 7, "mountain": 8,
    "mountain_or_hill": 9, "palm_tree": 10, "stair": 11,
    "tractor": 12, "traffic_light": 13,
}
_VISIONAI_SESSION = [None]


def _visionai_classify(img_bytes, label):
    """P(target class) from the VisionAI 57k ONNX classifier.
    Returns None if the model file is absent or the label is unmapped."""
    try:
        _idx = _VISIONAI_CLASSES.get(label)
        if _idx is None:
            return None
        _path = _TOOL_ROOT / "models" / "recaptcha_classification_57k.onnx"
        if not _path.exists():
            return None
        if _VISIONAI_SESSION[0] is None:
            import onnxruntime as _ort
            _VISIONAI_SESSION[0] = _ort.InferenceSession(
                str(_path), providers=["CPUExecutionProvider"])
        from PIL import Image as _Image
        import io as _io
        _im = _Image.open(_io.BytesIO(img_bytes)).convert("RGB")
        _im = _im.resize((224, 224), _Image.BILINEAR)
        import numpy as _np
        _arr = _np.asarray(_im, dtype=_np.float32).transpose(2, 0, 1)[None, :, :, :] / 255.0
        _out = _VISIONAI_SESSION[0].run(None, {"images": _arr})[0][0]
        _e = _np.exp(_out - _np.max(_out))
        _p = _e / _e.sum()
        return float(_p[_idx])
    except Exception as _e:
        log(f"  recaptcha: VisionAI classify failed ({str(_e)[:60]})")
        return None


_FINETUNED_CLASSES = {
    "bicycle": 0, "bus": 1, "car": 2, "crosswalk": 3, "fire_hydrant": 4,
    "other": 5,
}
_FINETUNED_SESSION = [None]


def _finetuned_classify(img_bytes, label):
    """P(target class) from the fine-tuned ONNX classifier.
    Returns None if the model file is absent or the label is unmapped."""
    try:
        _idx = _FINETUNED_CLASSES.get(label)
        if _idx is None:
            return None
        _path = _TOOL_ROOT / "models" / "recaptcha_finetuned.onnx"
        if not _path.exists():
            return None
        if _FINETUNED_SESSION[0] is None:
            import onnxruntime as _ort
            _FINETUNED_SESSION[0] = _ort.InferenceSession(
                str(_path), providers=["CPUExecutionProvider"])
        from PIL import Image as _Image
        import io as _io
        _im = _Image.open(_io.BytesIO(img_bytes)).convert("RGB")
        _im = _im.resize((224, 224), _Image.BILINEAR)
        import numpy as _np
        _arr = _np.asarray(_im, dtype=_np.float32).transpose(2, 0, 1)[None, :, :, :] / 255.0
        _out = _FINETUNED_SESSION[0].run(None, {"images": _arr})[0][0]
        return float(_out[_idx])
    except Exception as _e:
        log(f"  recaptcha: fine-tuned classify failed ({str(_e)[:60]})")
        return None


def _recaptcha_classify(img_bytes, label):
    """Run the <label>.ort classifier on one tile image.
    Returns P(this tile shows the label), or None if it cannot run."""
    _f = _finetuned_classify(img_bytes, label)
    if _f is not None:
        return _f
    _v = _visionai_classify(img_bytes, label)
    if _v is not None:
        return _v
    try:
        import onnxruntime as _ort
        from PIL import Image as _Image
        import numpy as _np
        import io as _io
    except Exception as _e:
        log(f"  recaptcha: solver deps missing ({str(_e)[:60]}) — "
            f"install onnxruntime + pillow + numpy in the driver venv")
        return None
    try:
        if label not in _RECAPTCHA_SESSIONS:
            _mp = _TOOL_ROOT / "models" / f"{label}.ort"
            if not _mp.exists():
                log(f"  recaptcha: no model for '{label}' "
                    f"(missing {_mp.name})")
                return None
            _RECAPTCHA_SESSIONS[label] = _ort.InferenceSession(
                str(_mp), providers=["CPUExecutionProvider"])
        _img = _Image.open(_io.BytesIO(img_bytes)).convert("RGB")
        _img = _img.resize((224, 224), _Image.BILINEAR)
        _arr = _np.asarray(_img, dtype=_np.float32) / 255.0
        _arr = _arr.transpose(2, 0, 1)[None, :, :, :]
        _mean = _np.array([0.485, 0.456, 0.406], dtype=_np.float32).reshape(
            1, 3, 1, 1)
        _std = _np.array([0.229, 0.224, 0.225], dtype=_np.float32).reshape(
            1, 3, 1, 1)
        _arr = (_arr - _mean) / _std
        _out = _RECAPTCHA_SESSIONS[label].run(None, {"input": _arr})[0]
        _e = _np.exp(_out - _out.max())
        _p = _e / _e.sum()
        return float(_p[0][1])
    except Exception as _e:
        log(f"  recaptcha: classify failed ({str(_e)[:80]})")
        return None


_RECAPTCHA_DOWNLOAD_MAX_BYTES = 5 * 1024 * 1024
_RECAPTCHA_DOWNLOAD_UA = [None]


def _recaptcha_download_ua():
    """UA for tile downloads: the REAL browser UA (never a hard-coded
    Chrome version), falling back to the newest known Chrome version."""
    if _RECAPTCHA_DOWNLOAD_UA[0]:
        return _RECAPTCHA_DOWNLOAD_UA[0]
    _ua = None
    try:
        _ua = _real_chrome_ua()
    except Exception:
        _ua = None
    if not _ua:
        _ver = _CHROME_VERSIONS[-1][1] if _CHROME_VERSIONS else "156.0.8078.80"
        _ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) "
               f"Chrome/{_ver} Safari/537.36")
    _RECAPTCHA_DOWNLOAD_UA[0] = _ua
    return _ua


def _recaptcha_download(url):
    """Fetch one reCAPTCHA tile image. Returns bytes or None."""
    try:
        import requests as _rq
        _r = _rq.get(url, timeout=15, stream=True,
                     headers={"User-Agent": _recaptcha_download_ua()})
        if _r.status_code != 200:
            return None
        _buf = bytearray()
        for _chunk in _r.iter_content(chunk_size=65536):
            if _chunk:
                _buf += _chunk
                if len(_buf) > _RECAPTCHA_DOWNLOAD_MAX_BYTES:
                    return None
        return bytes(_buf) if _buf else None
    except Exception:
        pass
    return None

def _recaptcha_solve_4x4(bg_url, label):
    """4x4 grid via YOLO11m-seg bounding-box overlap.

    Runs yolo11m-seg.onnx on the whole background image, takes every
    detection of the target COCO class, and selects every grid cell the
    detection's bounding box overlaps. Bbox overlap (not mask coverage)
    gives the complete correct cell set — mask coverage under-picks.
    Returns a list of cell indexes, or None if it cannot run.
    Non-COCO labels (crosswalk, stair, ...) return None so the caller
    falls back to the VisionAI per-tile classifier."""
    _COCO = {"bicycle": 1, "bus": 5, "car": 2, "motorcycle": 3,
             "traffic_light": 9, "fire_hydrant": 10}
    _cid = _COCO.get(label)
    if _cid is None:
        return None
    try:
        import onnxruntime as _ort
        from PIL import Image as _Image
        import io as _io
        import numpy as _np
    except Exception as _e:
        log(f"  recaptcha: solver deps missing ({str(_e)[:60]})")
        return None
    _bg_bytes = _recaptcha_download(bg_url) if isinstance(bg_url, str) else None
    if not _bg_bytes:
        return None
    try:
        (BASE_DIR / "recaptcha_bg_4x4.png").write_bytes(_bg_bytes)
    except Exception:
        pass
    try:
        if not hasattr(_recaptcha_solve_4x4, "_sess"):
            _p = _TOOL_ROOT / "models" / "yolo11m-seg.onnx"
            if not _p.exists():
                log("  recaptcha: yolo11m-seg.onnx missing")
                return None
            _recaptcha_solve_4x4._sess = _ort.InferenceSession(
                str(_p), providers=["CPUExecutionProvider"])
        _sess = _recaptcha_solve_4x4._sess
        _im = _Image.open(_io.BytesIO(_bg_bytes)).convert("RGB")
        _r = _im.resize((640, 640), _Image.BILINEAR)
        _arr = _np.asarray(_r, dtype=_np.float32).transpose(2, 0, 1)[None, :, :, :] / 255.0
        _det, _protos = _sess.run(None, {"images": _arr})
        _d = _det[0].T
        _boxes = _d[:, :4]
        _scores = _d[:, 4:84]
        _cls = _np.argmax(_scores, axis=1)
        _confs = _np.max(_scores, axis=1)
        _idxs = _np.where((_cls == _cid) & (_confs >= 0.25))[0]
        _idxs = _idxs[_np.argsort(-_confs[_idxs])]
        _kept = []
        for _ix in _idxs:
            _x, _y, _w, _h = _boxes[_ix]
            _ok = True
            for (_, _px, _py, _pw, _ph) in _kept:
                _ix1 = max(_x - _w / 2, _px - _pw / 2)
                _iy1 = max(_y - _h / 2, _py - _ph / 2)
                _ix2 = min(_x + _w / 2, _px + _pw / 2)
                _iy2 = min(_y + _h / 2, _py + _ph / 2)
                _inter = max(0, _ix2 - _ix1) * max(0, _iy2 - _iy1)
                _union = _w * _h + _pw * _ph - _inter
                if _union > 0 and _inter / _union > 0.5:
                    _ok = False
                    break
            if _ok:
                _kept.append((_ix, _x, _y, _w, _h))
        log(f"  recaptcha: YOLO11 {label} kept {len(_kept)} box(es)")
        _cells = set()
        _cs = 640 // 4
        for (_, _x, _y, _w, _h) in _kept:
            _x1, _y1 = max(0, _x - _w / 2), max(0, _y - _h / 2)
            _x2, _y2 = min(640, _x + _w / 2), min(640, _y + _h / 2)
            _c1, _c2 = int(_x1 // _cs), int(min(_x2, 639) // _cs)
            _r1, _r2 = int(_y1 // _cs), int(min(_y2, 639) // _cs)
            for _rr in range(_r1, _r2 + 1):
                for _cc in range(_c1, _c2 + 1):
                    _cells.add(_rr * 4 + _cc)
        _picked = sorted(_cells)
        log(f"  recaptcha: YOLO11 bbox picked {len(_picked)} cell(s): {_picked}")
        try:
            _P = _protos[0]
            _filtered = []
            _im0 = _Image.open(_io.BytesIO(_bg_bytes)).convert("RGB")
            _cw0, _ch0 = _im0.width // 4, _im0.height // 4
            for _cell in _picked:
                _rr, _cc = divmod(_cell, 4)
                _cov = 0.0
                for (_ix2, _x2, _y2, _w2, _h2) in _kept:
                    _c = _d[_ix2][84:116]
                    _mm = 1 / (1 + _np.exp(-_np.tensordot(_c, _P, axes=(0, 0))))
                    _mi = _Image.fromarray((_mm * 255).astype(_np.uint8)).resize(
                        (640, 640), _Image.BILINEAR)
                    _ma = _np.asarray(_mi).astype(_np.float32) / 255.0
                    _bx1, _by1 = max(0, int(_x2 - _w2 / 2)), max(0, int(_y2 - _h2 / 2))
                    _bx2, _by2 = min(640, int(_x2 + _w2 / 2)), min(640, int(_y2 + _h2 / 2))
                    _cm = _np.zeros((640, 640), dtype=_np.float32)
                    _cm[_by1:_by2, _bx1:_bx2] = _ma[_by1:_by2, _bx1:_bx2]
                    _cm = _cm > 0.5
                    _sub = _cm[_rr * 160:(_rr + 1) * 160, _cc * 160:(_cc + 1) * 160]
                    if _sub.size:
                        _cov = max(_cov, float(_sub.mean()))
                _tile = _im0.crop((_cc * _cw0, _rr * _ch0,
                                   (_cc + 1) * _cw0, (_rr + 1) * _ch0))
                _buf = _io.BytesIO()
                _tile.save(_buf, format="PNG")
                _vp = _finetuned_classify(_buf.getvalue(), label)
                if _vp is None:
                    _vp = _visionai_classify(_buf.getvalue(), label)
                _vp = _vp if _vp is not None else 0.0
                if _cov > 0.01 or _vp > 0.5:
                    _filtered.append(_cell)
                else:
                    log(f"  recaptcha: YOLO11 dropped cell {_cell} "
                        f"(mask {_cov:.3f}, VisionAI {_vp:.3f})")
            _picked = _filtered
            log(f"  recaptcha: YOLO11 hybrid kept {len(_picked)} cell(s): {_picked}")
        except Exception as _e:
            log(f"  recaptcha: hybrid filter failed ({str(_e)[:60]}), keeping bbox picks")
        return _picked
    except Exception as _e:
        log(f"  recaptcha: YOLO11 4x4 failed ({str(_e)[:80]})")
        return None


def _recaptcha_classify_grid(bg_url, label, grid):
    """Crop the background image into grid*grid tiles and classify each
    with the label model. Returns a list of cell indexes to click."""
    try:
        from PIL import Image as _Image
        import io as _io
    except Exception as _e:
        log(f"  recaptcha: solver deps missing ({str(_e)[:60]})")
        return None
    _bg_bytes = _recaptcha_download(bg_url) if isinstance(bg_url, str) else None
    if not _bg_bytes:
        return None
    try:
        _im = _Image.open(_io.BytesIO(_bg_bytes)).convert("RGB")
        _cw = _im.width // grid
        _ch = _im.height // grid
        _scores = {}
        for _i in range(grid * grid):
            _r, _cc = divmod(_i, grid)
            _tile = _im.crop((_cc * _cw, _r * _ch,
                              (_cc + 1) * _cw, (_r + 1) * _ch))
            _buf = _io.BytesIO()
            _tile.save(_buf, format="PNG")
            _p = _recaptcha_classify(_buf.getvalue(), label)
            if _p is not None:
                _scores[_i] = _p
        if not _scores:
            return None
        _ranked = sorted(_scores, key=lambda k: _scores[k], reverse=True)
        _pick = [k for k in _ranked if _scores[k] > 0.7]
        if not _pick:
            if _scores[_ranked[0]] >= 0.3:
                _pick = _ranked[:2]
            else:
                _pick = []
        return _pick
    except Exception as _e:
        log(f"  recaptcha: grid classify failed ({str(_e)[:80]})")
        return None


def _recaptcha_solve(page, max_rounds=3):
    """Solve a Google reCAPTCHA on the page with the local ONNX models.
    Clicks the checkbox, then solves the image grid round by round.
    Returns True when the checkbox ends up checked, else False."""
    try:
        for _stale in list(BASE_DIR.glob("recaptcha_tile_*.png")) + \
                list(BASE_DIR.glob("recaptcha_picked_*.png")) + \
                list(BASE_DIR.glob("recaptcha_bg_4x4.png")):
            _stale.unlink(missing_ok=True)
    except Exception:
        pass
    _anchor, _bframe = _recaptcha_frames(page)
    if _anchor is None and _bframe is None:
        for _ in range(20):
            page.wait_for_timeout(1000)
            _anchor, _bframe = _recaptcha_frames(page)
            if _anchor is not None or _bframe is not None:
                break
        if _anchor is None and _bframe is None:
            return False
    if not _recaptcha_is_checked(page):
        try:
            human_click(page, _anchor.locator("#recaptcha-anchor"))
            log("  recaptcha: checkbox clicked")
        except Exception:
            pass
        for _ in range(30):
            page.wait_for_timeout(1000)
            if _recaptcha_is_checked(page):
                log("  recaptcha: checkbox checked — no image challenge")
                return True
            _anchor, _bframe = _recaptcha_frames(page)
            if _bframe is not None:
                try:
                    if _bframe.locator("#rc-imageselect").count() > 0:
                        log("  recaptcha: image challenge is showing")
                        break
                except Exception:
                    pass
        else:
            log("  recaptcha: image challenge never appeared after "
                "checkbox click")
            return _recaptcha_is_checked(page)
    if _bframe is None:
        return _recaptcha_is_checked(page)
    for _round in range(max_rounds):
        try:
            _bframe.locator("#rc-imageselect").wait_for(timeout=15000)
        except Exception:
            return _recaptcha_is_checked(page)
        try:
            _instr = _bframe.locator(
                ".rc-imageselect-instructions").inner_text(timeout=5000)
        except Exception:
            _instr = ""
        _label = _recaptcha_normalize_label(_instr)
        if not _label:
            log("  recaptcha: could not read the task prompt")
            return False
        log(f"  recaptcha: round {_round + 1} task='{_label}'")
        try:
            _cells = _bframe.locator("table tr td")
            _n = _cells.count()
        except Exception:
            return False
        if _n not in (9, 16):
            log(f"  recaptcha: unexpected grid size {_n}")
            return False
        _grid = 3 if _n == 9 else 4
        _tiles = []
        _bg = None
        for _i in range(_n):
            try:
                _img = _cells.nth(_i).locator("img").first
                _url = _img.get_attribute("src", timeout=3000) or ""
                _w = _img.evaluate("(e) => e.naturalWidth")
            except Exception:
                continue
            if not _url:
                continue
            if _w and _w >= 300:
                _bg = _url
            else:
                _tiles.append((_i, _url))
        if _bg and not _tiles:
            _bg_bytes = _recaptcha_download(_bg)
            if _bg_bytes:
                try:
                    from PIL import Image as _Image
                    import io as _io
                    _im = _Image.open(_io.BytesIO(_bg_bytes)).convert("RGB")
                    _cw = _im.width // _grid
                    _ch = _im.height // _grid
                    for _i in range(_n):
                        _r, _c = divmod(_i, _grid)
                        _tile = _im.crop((_c * _cw, _r * _ch,
                                          (_c + 1) * _cw, (_r + 1) * _ch))
                        _buf = _io.BytesIO()
                        _tile.save(_buf, format="PNG")
                        _tiles.append((_i, _buf.getvalue()))
                except Exception:
                    pass
        if _grid == 4:
            _picked = _recaptcha_solve_4x4(_bg, _label)
            if _picked is None:
                log("  recaptcha: YOLO unavailable for this label — trying "
                    "per-tile classifier fallback")
                _picked = _recaptcha_classify_grid(_bg, _label, 4)
                if _picked is None:
                    return False
                log(f"  recaptcha: classifier fallback picked "
                    f"{len(_picked)} cell(s)")
            if not _picked:
                log("  recaptcha: YOLO picked nothing — trying "
                    "per-tile classifier fallback")
                _picked = _recaptcha_classify_grid(_bg, _label, 4)
                if _picked is None:
                    return False
                log(f"  recaptcha: classifier fallback picked "
                    f"{len(_picked)} cell(s)")
            for _i in _picked:
                try:
                    human_click(page, _cells.nth(_i))
                    time.sleep(random.uniform(0.4, 0.9))
                except Exception:
                    pass
            try:
                page.screenshot(
                    path=str(BASE_DIR / f"recaptcha_picked_r{_round + 1}.png"))
            except Exception:
                pass
            try:
                human_click(page,
                    _bframe.locator("#recaptcha-verify-button"))
            except Exception:
                pass
            for _ in range(15):
                page.wait_for_timeout(1000)
                if _recaptcha_is_checked(page):
                    log("  recaptcha: SOLVED — checkbox checked")
                    return True
                try:
                    if _bframe.locator("#rc-imageselect").count() == 0:
                        return _recaptcha_is_checked(page)
                except Exception:
                    pass
            continue
        _scores = {}
        for _i, _data in _tiles:
            if isinstance(_data, str):
                _data = _recaptcha_download(_data)
            if not _data:
                continue
            _p = _recaptcha_classify(_data, _label)
            if _p is not None:
                _scores[_i] = _p
            try:
                _tp = (BASE_DIR / f"recaptcha_tile_r{_round + 1}"
                    f"_{_i}.png")
                _tp.write_bytes(_data)
            except Exception:
                pass
        if not _scores:
            log("  recaptcha: no tile could be classified")
            return False
        _ranked = sorted(_scores, key=lambda k: _scores[k], reverse=True)
        _pick = [k for k in _ranked if _scores[k] > 0.7]
        _top = max(_scores.values())
        if _top < 0.3:
            _pick = []
        elif len(_pick) == 0:
            _pick = _ranked[:1]
        elif _n == 9 and len(_pick) > 4:
            _pick = _ranked[:4]
        log(f"  recaptcha: picking {len(_pick)} tile(s) "
            f"(top conf {max(_scores.values()):.2f})")
        for _i in _pick:
            try:
                human_click(page, _cells.nth(_i))
                time.sleep(random.uniform(0.4, 0.9))
            except Exception:
                pass
        try:
            page.screenshot(
                path=str(BASE_DIR / f"recaptcha_picked_r{_round + 1}.png"))
            log(f"  recaptcha: post-pick screenshot saved "
                f"(round {_round + 1})")
        except Exception:
            pass
        try:
            human_click(page, _bframe.locator("#recaptcha-verify-button"))
        except Exception:
            pass
        for _ in range(15):
            page.wait_for_timeout(1000)
            if _recaptcha_is_checked(page):
                log("  recaptcha: SOLVED — checkbox checked")
                return True
            try:
                if _bframe.locator("#rc-imageselect").count() == 0:
                    return _recaptcha_is_checked(page)
            except Exception:
                pass
    return _recaptcha_is_checked(page)

def _parse_cookies(cookie_input):
    """Parse cookies from EVERY format the driver may meet, into the
    list of {"name","value","domain","path"} dicts that
    context.add_cookies() takes. Accepted inputs:
      - semicolon string:  datr=..; c_user=..; xs=..  (the saved format)
      - JSON array:        [{"name":"c_user","value":"..","domain":".facebook.com",...}]
                          (Playwright storage_state cookies / Cookie Editor export)
      - JSON object:       {"c_user":"..","xs":".."} or {"cookies":[...]}
      - Netscape file:     tab-separated lines (domain, flag, path,
                          secure, expires, name, value)
      - a list / dict already parsed from JSON.
    Returns [] on anything unparsable — never raises. Duplicates are
    merged by name (last wins). Domain defaults to .facebook.com.
    A cookie parsed wrong used to come out "dead"; this parser is the
    fix for that."""
    out = []
    by_name = {}

    def _add(name, value, domain=None, path=None):
        name = (name or "").strip()
        value = (value or "").strip() if isinstance(value, str) else value
        if not name or value is None or value == "":
            return
        value = str(value)
        dom = (domain or "").strip() if isinstance(domain, str) else ""
        if not dom or "facebook.com" not in dom.lower():
            dom = ".facebook.com"
        pth = (path or "/").strip() if isinstance(path, str) else "/"
        if not pth:
            pth = "/"
        entry = {"name": name, "value": value, "domain": dom, "path": pth}
        if name in by_name:
            by_name[name].update(entry)
        else:
            by_name[name] = entry
            out.append(entry)

    def _from_list(items):
        for item in items or []:
            if isinstance(item, dict):
                _add(item.get("name"), item.get("value"),
                     item.get("domain"), item.get("path"))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                _add(item[0], item[1])

    def _from_dict(mapping):
        if isinstance(mapping.get("cookies"), list):
            _from_list(mapping["cookies"])
            return
        for k, v in mapping.items():
            if isinstance(v, dict):
                _add(k, v.get("value"), v.get("domain"), v.get("path"))
            else:
                _add(k, v)

    def _from_semicolon(text):
        current = None
        for part in text.split(";"):
            part = part.strip()
            if not part:
                continue
            name, sep, value = part.partition("=")
            name = name.strip()
            if not name:
                continue
            low = name.lower()
            if low in ("domain", "path") and current is not None and sep:
                current[low] = value.strip()
                continue
            if low in ("secure", "httponly") and current is not None:
                current["httpOnly" if low == "httponly" else low] = True
                continue
            if low in ("expires", "max-age", "samesite"):
                continue
            if not sep:
                continue
            current = {"name": name, "value": value.strip(),
                       "domain": ".facebook.com", "path": "/"}
            if name in by_name:
                by_name[name].update(current)
            else:
                by_name[name] = current
                out.append(current)

    def _from_netscape(text):
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) < 7:
                fields = line.split()
            if len(fields) < 7:
                continue
            _add(fields[5], fields[6], fields[0], fields[2])

    try:
        if cookie_input is None:
            return []
        if isinstance(cookie_input, list):
            _from_list(cookie_input)
        elif isinstance(cookie_input, dict):
            _from_dict(cookie_input)
        elif isinstance(cookie_input, str):
            text = cookie_input.strip()
            if not text:
                return []
            if text[0] in ("[", "{"):
                try:
                    parsed = json.loads(text)
                except Exception:
                    parsed = None
                if isinstance(parsed, list):
                    _from_list(parsed)
                    return out
                if isinstance(parsed, dict):
                    _from_dict(parsed)
                    return out
            if "\t" in text:
                _from_netscape(text)
                if out:
                    return out
            _from_semicolon(text)
        else:
            return []
    except Exception:
        return out
    return out


def _cookie_is_complete(cookies):
    """True only when the session essentials are present and non-empty:
    c_user (the UID) + xs (the session token). A cookie missing either
    is dead by definition — no live session can come from it."""
    by_name = {}
    for c in cookies or []:
        if isinstance(c, dict) and c.get("name"):
            by_name[c["name"]] = (c.get("value") or "").strip()
    return bool(by_name.get("c_user")) and bool(by_name.get("xs"))


# Manual-solve window for the cookie challenge wait: after the
# auto-solver / auto-OTP fails, the tool watches the page for a human
# to solve it. If nobody solves it within this many seconds, the ID is
# skipped and the next one opens instead of waiting forever.
# (Ported from FB-AUTO-CR; Afnan's range is 1-2 min, not 5.)
COOKIE_MANUAL_WAIT_S = 120


def load_cookie_accounts():
    """Load Mode 5 accounts from OUT_FILE (ec2_ids.txt).

    Returns a list of (name, uid, password, contact). Unlike
    load_review_accounts, a saved cookie is NOT required — extracting one
    is the job. Lines without a UID or without a password are skipped;
    a missing contact is NOT a load-time skip: the login step reports it
    per ID as "no-contact" so the batch count stays honest.
    """
    if not OUT_FILE.exists():
        ui(f" '{OUT_FILE.name}' file was not found.")
        return []
    accounts = []
    seen_uids = set()
    skipped_no_password = 0
    try:
        lines = OUT_FILE.read_text().splitlines()
    except FileNotFoundError:
        ui(f" '{OUT_FILE.name}' file was not found.")
        return []
    except Exception as e:
        log(f"  cookie: could not read {OUT_FILE.name} "
            f"({str(e)[:80]}) — not a missing file, check permissions/disk")
        ui(f" '{OUT_FILE.name}' could not be read ({str(e)[:60]}).")
        return []
    for line in lines:
        try:
            uid, password, contact, name = _parse_ids_line(line.split("|"))
        except Exception as e:
            log(f"  cookie: unparsable line in {OUT_FILE.name} "
                f"({str(e)[:60]}) — skipping")
            continue
        if not uid:
            continue
        if uid in seen_uids:
            log(f"  cookie: duplicate account {name or uid} ({uid}) — "
                f"keeping first occurrence, skipping")
            continue
        seen_uids.add(uid)
        if not password:
            skipped_no_password += 1
            log(f"  cookie: no saved password for {name or uid} ({uid}) — skipping")
            continue
        accounts.append((name or uid, uid, password, contact))
    if skipped_no_password:
        log(f"  cookie: {skipped_no_password} account(s) skipped — no saved password")
    if not accounts:
        ui(f" '{OUT_FILE.name}' has no accounts with saved passwords.")
    return accounts


def _cookie_save_result(uid, password, contact, cstr):
    """Persist one extracted cookie to OUT_FILE.

    Replaces the UID's existing line in place (or appends when the UID is
    new) instead of blindly appending: load_review_accounts keeps the
    FIRST occurrence of a UID and skips cookie-less lines only after the
    UID is seen, so an appended cookie line behind an existing cookie-less
    line would never be picked up by Mode 2. The line format is the same
    as _save_created_id's: uid|password|contact|cookie-string.
    Returns True on success, False on write error. Never logs the cookie.
    """
    try:
        for _field, _val in (("password", password), ("contact", contact),
                             ("cookie", cstr)):
            if _val and ("|" in str(_val) or "\n" in str(_val) or "\r" in str(_val)):
                log(f"  cookie: {_field} contains a pipe/newline — refusing to write a corrupt ec2_ids.txt line")
                return False
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        lines = []
        if OUT_FILE.exists():
            lines = OUT_FILE.read_text().splitlines()
        new_line = f"{uid}|{password or ''}|{contact or ''}|{cstr}"
        replaced = False
        for _i, _line in enumerate(lines):
            try:
                _uid, _pw, _ct, _nm = _parse_ids_line(_line.split("|"))
            except Exception:
                continue
            if _uid == uid:
                lines[_i] = new_line
                replaced = True
                break
        if not replaced:
            lines.append(new_line)
        _tmp = OUT_FILE.with_suffix(".tmp")
        _tmp.write_text("\n".join(lines) + "\n")
        os.replace(_tmp, OUT_FILE)
        log(f"  cookie: saved cookie for {uid} (len={len(cstr)})")
        return True
    except Exception as e:
        log(f"  cookie: failed to save cookie for {uid} ({str(e)[:60]})")
        return False


def _cookie_login_form_visible(page):
    """True when the Facebook login form is on the page (email + password
    inputs) and the page is NOT a checkpoint/two-step page. Used after a
    login submit: if the form is back and no challenge is showing, the
    login failed and the ID should be skipped at once."""
    try:
        _wu = (page.url or "").lower()
    except Exception:
        _wu = ""
    if "checkpoint" in _wu or "two_step" in _wu:
        return False
    try:
        return (page.locator('input[name="email"]').count() > 0
                and page.locator('input[name="pass"]').count() > 0)
    except Exception:
        return False


def _cookie_fb_challenge(page):
    """True when Facebook's own puzzle challenge is on the page:
    'Complete a challenge to verify you're a human' with a Start button
    and 'Try audio challenge instead'. This is NOT reCAPTCHA or Arkose —
    no auto-solver exists for it, so it is a manual-solve state only.
    (Ported from FB-AUTO-CR.)"""
    try:
        _body = page.locator("body").inner_text(timeout=4000).lower()
    except Exception:
        return False
    return ("solve a puzzle to continue" in _body
            or "try audio challenge instead" in _body)


def _cookie_manual_wait_expired(manual_state, manual_since, cur, now):
    """Manual-wait deadline state machine. Returns (state, since, expired).
    cur is the manual-wait state this poll ("captcha" / "otp" /
    "fb-challenge") or None when the page needs no manual action.
    - cur None -> no manual wait, reset.
    - cur changed -> new state, clock starts now.
    - cur same and over COOKIE_MANUAL_WAIT_S -> expired, skip this ID."""
    if cur is None:
        return None, None, False
    if manual_state != cur:
        return cur, now, False
    return cur, manual_since, now - manual_since > COOKIE_MANUAL_WAIT_S


def _cookie_wait_for_clear(page, sleep_fn=None, now_fn=None):
    """Wait for a checkpoint/two-step/CAPTCHA to clear — state-based.

    Polls every 2 s and exits on the PAGE STATE, not a clock:
    logged in (gate-free) -> True; back on the login form -> False at
    once; bare checkpoint/gate with nothing to solve -> False at once.
    A solvable challenge (reCAPTCHA/Arkose still showing, code form,
    Facebook's own puzzle challenge) is a manual-solve state: the user
    solves it in the browser, and if nobody solves it within
    COOKIE_MANUAL_WAIT_S the ID is skipped and the next one opens
    instead of waiting forever. The login is NEVER retried and no code
    is ever read or submitted. Returns True when the session is logged
    in, False otherwise. sleep_fn/now_fn exist only so tests can
    simulate the wait instantly.
    """
    _sleep = sleep_fn or time.sleep
    _now = now_fn or time.monotonic
    log("  cookie: challenge on screen — watching page state "
        "(solve it in the browser; the login is not retried)")
    manual_state = None
    manual_since = None
    while True:
        try:
            _wu = (page.url or "").lower()
            if (_dp_is_logged_in(page) and not page_has_gate(page)
                    and "two_step" not in _wu and "checkpoint" not in _wu):
                log("  cookie: challenge cleared — session is logged in")
                return True
        except Exception:
            pass
        # What manual action, if any, can move this account forward?
        # A challenge showing takes precedence over "back on login":
        # a reCAPTCHA can sit on the login page itself.
        cur = None
        if _cookie_fb_challenge(page):
            cur = "fb-challenge"
        elif _fb_captcha_type(page) in ("recaptcha", "arkose"):
            cur = "captcha"
        elif _fb_confirm_state(page) == "needs-code":
            cur = "otp"
        if cur is not None:
            manual_state, manual_since, _expired = \
                _cookie_manual_wait_expired(manual_state, manual_since,
                                            cur, _now())
            if _expired:
                log(f"  cookie: manual solve nahi hua "
                    f"({COOKIE_MANUAL_WAIT_S // 60} min) — skipping")
                return False
        else:
            manual_state = None
            manual_since = None
            if _cookie_login_form_visible(page):
                log("  cookie: back on the login form — moving to next ID")
                return False
            try:
                _wu2 = (page.url or "").lower()
            except Exception:
                _wu2 = ""
            if ("two_step" in _wu2 or "checkpoint" in _wu2
                    or page_has_gate(page)):
                log("  cookie: checkpoint/gate with nothing to solve — "
                    "skipping")
                return False
        _sleep(2)


def _cookie_extract_session(ctx):
    """Read the session cookies from a logged-in context.

    Returns (cookie_string, True) when the session carries both c_user
    and xs (a real logged-in session), else ("", False). The cookie value
    is never logged.
    """
    try:
        state = ctx.storage_state()
    except Exception:
        try:
            state = ctx.storage_state()
        except Exception as _ss_e:
            log(f"  cookie: storage_state failed twice ({str(_ss_e)[:60]})")
            return "", False
    try:
        by_name = {c.get("name"): c.get("value", "")
                   for c in state.get("cookies", [])
                   if c.get("name") and c.get("value")}
    except Exception:
        return "", False
    if not by_name.get("c_user") or not by_name.get("xs"):
        log("  cookie: session has no c_user/xs — not a logged-in session")
        return "", False
    return cookie_string(state), True


def _cookie_login_and_extract(page, ctx, uid, password, contact):
    """Log one ID in with its saved contact + password and extract cookies.

    Returns one of: "extracted", "login-failed", "checkpoint-timeout",
    "gated", "no-contact". The login is attempted exactly once — a
    challenge is watched state-based (2-min manual window) for the user
    to solve it; it is never retried and no code is read or submitted.
    """
    def _diag(detail):
        try:
            _url = (page.url or "")[:120]
        except Exception:
            _url = "?"
        try:
            _gate = page_has_gate(page)
        except Exception:
            _gate = "?"
        try:
            _logged = _dp_is_logged_in(page)
        except Exception:
            _logged = "?"
        ui(f"  cookie: {detail} (url={_url} gate={_gate} "
           f"logged_in={_logged})")
    def _challenge():
        _ctype = _fb_captcha_type(page)
        log(f"  cookie: challenge type={_ctype}")
        _shot_challenge(page, uid)
        if _ctype == "recaptcha":
            log("  cookie: reCAPTCHA detected — solving with local models")
            if _recaptcha_solve(page):
                log("  cookie: reCAPTCHA solved by driver")
            else:
                log("  cookie: driver could not solve it — waiting for user")
        if _ctype == "arkose":
            log("  cookie: Arkose detected — waiting for the widget, then press-and-hold")
            if _arkose_solve_press_hold(page):
                log("  cookie: Arkose press-and-hold cleared by driver")
            else:
                log("  cookie: Arkose widget showed no press-and-hold button — waiting for user")
        if _fb_confirm_state(page) == "needs-code":
            log("  cookie: code form on screen — trying auto OTP")
            if _two_step_auto_otp(page, contact):
                return True
            log("  cookie: auto OTP did not clear it — waiting for user")
        set_phase("cookie wait")
        if not _cookie_wait_for_clear(page):
            _diag("checkpoint-timeout: challenge did not clear")
            return False
        return True
    set_phase("cookie login")
    if not contact:
        _diag("no-contact: account has no contact to save the cookie against")
        return "no-contact"
    status = _dp_password_login(page, uid, password)
    if status == "failed":
        if page_has_gate(page):
            _diag("gated: password login failed, gate on page")
            return "gated"
        _diag("login-failed: password login raised/failed")
        return "login-failed"
    if status in ("checkpoint", "captcha-unavailable", "two-step"):
        if not _challenge():
            return "checkpoint-timeout"
    else:
        _curl = ""
        for _ in range(10):
            try:
                _curl = (page.url or "").lower()
            except Exception:
                _curl = ""
            if "login" not in _curl:
                break
            page.wait_for_timeout(1000)
        if "two_step" in _curl or "checkpoint" in _curl or page_has_gate(page):
            if not _challenge():
                return "checkpoint-timeout"
        elif not _dp_is_logged_in(page):
            _diag("login-failed: submitted but not logged in")
            return "login-failed"
    if not _dp_is_logged_in(page):
        _diag("login-failed: not logged in after challenge cleared")
        return "login-failed"
    set_phase("cookie extract")
    cstr, ok = _cookie_extract_session(ctx)
    if not ok:
        _diag("login-failed: session has no c_user/xs")
        return "login-failed"
    if not _cookie_save_result(uid, password, contact, cstr):
        _diag("login-failed: could not save cookie to ec2_ids.txt")
        return "login-failed"
    return "extracted"

def run_cookie_mode():
    """Mode 5: Cookie Extract — log each ID in and save its session cookies."""
    accounts = load_cookie_accounts()
    if not accounts:
        return
    ui(f"  {_c('36', 'Cookie Extract')}")
    ui(f"  Found {len(accounts)} account(s)")
    log(f"=== COOKIE EXTRACT START ({len(accounts)} accounts) ===")
    counts = {"extracted": 0, "login-failed": 0, "checkpoint-timeout": 0,
              "gated": 0, "no-contact": 0, "failed": 0, "skipped": 0}
    if _delegate_mode_to_worker("cookie"):
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            browser, _is_spoofed = _launch_reviews_browser(p)
        except RuntimeError as e:
            log(f"  cookie: browser launch failed ({str(e)[:80]}) — "
                f"falling back to headless")
            try:
                browser = _launch_reviews_headless(p)
                _is_spoofed = False
            except Exception as e2:
                log(f"  cookie: headless fallback failed too "
                    f"({str(e2)[:80]}) — aborting cookie extract")
                return
        try:
            for i, (name, uid, password, contact) in enumerate(accounts):
                if i > 0:
                    _pause = random.uniform(4, 8)
                    log(f"  cookie: pausing {_pause:.1f}s before next account")
                    time.sleep(_pause)
                set_pace_for_id(i + 1)
                log(f"=== cookie {i + 1}: {name} ({uid}) ===")
                ctx = None
                try:
                    ctx = browser.new_context()
                    page = ctx.new_page()
                    try:
                        page.set_default_timeout(15000)
                    except Exception:
                        pass
                    note = _cookie_login_and_extract(page, ctx, uid, password,
                                                     contact)
                    counts[note if note in counts else "failed"] += 1
                    log(f"  cookie {i + 1}: {note} ({name})")
                    _ui_outcome(i + 1, name, uid, note, job="cookie")
                except Exception as e:
                    counts["failed"] += 1
                    log(f"  cookie {i + 1}: exception {str(e)[:100]} ({name})")
                    _ui_outcome(i + 1, name, uid, f"error: {str(e)[:60]}",
                                job="cookie")
                finally:
                    try:
                        if ctx is not None:
                            ctx.close()
                    except Exception:
                        pass
        finally:
            try:
                _close_browser(browser)
            except Exception:
                pass
    log(f"COOKIE DONE: {counts['extracted']} extracted, "
        f"{counts['login-failed']} login-failed, "
        f"{counts['checkpoint-timeout']} checkpoint-timeout, "
        f"{counts['gated']} gated, {counts['no-contact']} no-contact, "
        f"{counts['failed']} failed, {counts['skipped']} skipped")
    ui(_c("36", f"  COOKIE DONE: {counts['extracted']} extracted, "
        f"{counts['failed']} failed, {counts['skipped']} skipped, "
        f"{counts['gated']} gated"))

_LOCATION_CITIES = {
    "US": ("New York", "Los Angeles", "Chicago", "Houston", "Phoenix",
           "Philadelphia", "San Antonio", "San Diego", "Dallas",
           "San Jose", "Austin", "Miami", "Seattle", "Denver", "Boston"),
    "UK": ("London", "Manchester", "Birmingham", "Leeds", "Glasgow",
           "Liverpool", "Bristol", "Sheffield", "Edinburgh", "Newcastle"),
    "IN": ("Mumbai", "Delhi", "Bangalore", "Hyderabad", "Chennai",
           "Kolkata", "Pune", "Jaipur", "Ahmedabad", "Lucknow"),
    "EU": ("Paris", "Berlin", "Madrid", "Rome", "Amsterdam", "Vienna",
           "Stockholm", "Dublin", "Lisbon", "Brussels"),
    "AU": ("Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide",
           "Canberra", "Hobart", "Darwin"),
    "SG": ("Singapore",),
}
_LOCATION_ORDER = ["US", "UK", "IN", "EU", "AU", "SG"]
LOCATION_MODE = "no"


def resolve_location_choice():
    global LOCATION_MODE, LOCATION_COUNTRY
    env = os.environ.get("FB_ADD_LOCATION", "").strip().lower()
    if env in ("yes", "y", "no", "n"):
        LOCATION_MODE = "yes" if env in ("yes", "y") else "no"
        log(f"  reviews: location {LOCATION_MODE} (from FB_ADD_LOCATION)")
    else:
        if env:
            log(f"  FB_ADD_LOCATION={env!r} not recognised (want yes|no); "
                f"asking on the terminal")
        try:
            if sys.stdin.isatty():
                _ui_menu("LOCATION", [
                    ("1", "No location", ""),
                    ("2", "Add location", ""),
                ])
                _c = _ui_prompt("1/2", "1") or "1"
                LOCATION_MODE = "yes" if _c == "2" else "no"
        except Exception:
            LOCATION_MODE = "no"
    if LOCATION_MODE == "yes":
        _env_c = os.environ.get("FB_LOCATION", "").strip().upper()
        if _env_c in _COUNTRIES:
            LOCATION_COUNTRY = _env_c
            log(f"  reviews: location country {LOCATION_COUNTRY} "
                f"(from FB_LOCATION)")
        else:
            if _env_c:
                log(f"  FB_LOCATION={_env_c!r} not recognised "
                    f"(want {'|'.join(_LOCATION_ORDER)}); "
                    f"asking on the terminal")
            try:
                if sys.stdin.isatty():
                    _ui_menu("LOCATION COUNTRY", [
                        (str(i + 1), _COUNTRIES[code], "")
                        for i, code in enumerate(_LOCATION_ORDER)])
                    while True:
                        _c = _ui_prompt("1/2/3/4/5/6", "1") or "1"
                        if _c in ("1", "2", "3", "4", "5", "6"):
                            LOCATION_COUNTRY = _LOCATION_ORDER[int(_c) - 1]
                            break
                        log(f"  reviews: invalid location country {_c!r} — pick 1-6")
            except Exception:
                LOCATION_COUNTRY = "US"
    if LOCATION_MODE == "yes":
        log(f"  reviews: location yes ({_COUNTRIES[LOCATION_COUNTRY]})")
        _ui_crumb_add("Location", _COUNTRIES[LOCATION_COUNTRY])
    else:
        log("  reviews: location no")
        _ui_crumb_add("Location", "No location")
    return LOCATION_MODE


def _location_city_for_idx(country, idx):
    cities = _LOCATION_CITIES.get(country) or _LOCATION_CITIES["US"]
    return cities[(idx - 1) % len(cities)]


def _location_hometown_for_idx(country, idx):
    cities = _LOCATION_CITIES.get(country) or _LOCATION_CITIES["US"]
    _city_idx = (idx - 1) % len(cities)
    return cities[(_city_idx + len(cities) // 2) % len(cities)]


def _loc_set_field(page, label, city):
    _button = "Current city or town" if label == "Current city" else "Home town"
    _box = "Current town/city" if label == "Current city" else "Home town"
    _button_new = "Edit Current City" if label == "Current city" else "Edit Home Town"
    try:
        btn = None
        for _name in (_button_new, _button):
            _cand = page.get_by_role("button", name=_name, exact=True).first
            if _cand.count() > 0:
                btn = _cand
                break
        if btn is None:
            for _name in (_button_new, _button):
                _cand = page.get_by_text(_name, exact=False).first
                if _cand.count() > 0:
                    btn = _cand
                    break
        if btn is None:
            log(f"  location: [{label}] button {_button_new!r}/{_button!r} not found")
            return False
        human_click(page, btn)
    except Exception as e:
        log(f"  location: [{label}] button click failed ({str(e)[:60]})")
        return False
    try:
        box = page.get_by_role("combobox", name=_box, exact=True).first
        human_click(page, box)
        human_type(page, box, city)
    except Exception as e:
        log(f"  location: [{label}] combobox fill failed ({str(e)[:60]})")
        return False
    try:
        page.wait_for_timeout(2000)
        opt = page.get_by_role(
            "option", name=re.compile(re.escape(city), re.IGNORECASE)).first
        human_click(page, opt)
    except Exception as e:
        log(f"  location: [{label}] suggestion {city!r} not found/click failed ({str(e)[:60]})")
        return False
    try:
        if not _dp_js_click_save(page):
            log(f"  location: [{label}] Save click failed")
            return False
    except Exception as e:
        log(f"  location: [{label}] Save click raised ({str(e)[:60]})")
        return False
    try:
        page.wait_for_timeout(2000)
    except Exception:
        pass
    try:
        _share = page.get_by_text("Share on Feed now?").first
        if _share.count() > 0:
            for _dismiss in ("Not now", "Skip", "Close"):
                try:
                    _btn = page.get_by_role("button", name=_dismiss).first
                    if _btn.count() > 0:
                        human_click(page, _btn)
                        break
                except Exception:
                    continue
            else:
                try:
                    page.keyboard.press("Escape")
                except Exception:
                    pass
            try:
                page.wait_for_timeout(1000)
            except Exception:
                pass
    except Exception:
        pass
    return True

def _loc_section_text(page):
    try:
        return page.evaluate("""() => {
            const out = [];
            for (const label of ['current city', 'home town', 'hometown']) {
                const els = [...document.querySelectorAll('*')].filter(e => (e.innerText || '').toLowerCase().includes(label));
                if (!els.length) continue;
                els.sort((a, b) => (a.innerText || '').length - (b.innerText || '').length);
                let row = els[0];
                for (let i = 0; i < 4 && row.parentElement; i++) {
                    const p = row.parentElement;
                    if ((p.innerText || '').length > (row.innerText || '').length) { row = p; break; }
                    row = p;
                }
                out.push(row.innerText || '');
            }
            return out.join('\n');
        }""") or ""
    except Exception:
        return ""


def _add_location_to_id(page, uid, city, hometown):
    try:
        if page_has_gate(page):
            return "gated"
    except Exception:
        pass
    _places_url = ""
    for _sk in ("about_places", "directory_personal_details", "about"):
        try:
            page.goto(
                "https://www.facebook.com/profile.php?id={}&sk={}".format(uid, _sk),
                wait_until="domcontentloaded", timeout=30000)
        except Exception:
            continue
        try:
            _gated = page_has_gate(page)
        except Exception:
            continue
        if _gated:
            return "gated"
        try:
            _logged_in = _dp_is_logged_in(page)
        except Exception:
            continue
        if not _logged_in:
            return "not-logged-in"
        try:
            if _sk != "about" and f"sk={_sk}" not in page.url:
                continue
        except Exception:
            continue
        try:
            _found = False
            for _try in range(8):
                for _bname in ("Current city or town", "Edit Current City",
                            "Home town", "Edit Home Town"):
                    try:
                        if page.get_by_role("button", name=_bname, exact=True).first.count() > 0:
                            _found = True
                            break
                    except Exception:
                        pass
                    try:
                        if page.get_by_text(_bname, exact=False).first.count() > 0:
                            _found = True
                            break
                    except Exception:
                        pass
                if _found:
                    break
                try:
                    page.wait_for_timeout(2000)
                except Exception:
                    break
                if _found:
                    _places_url = ("https://www.facebook.com/profile.php?id={}&sk={}".format(uid, _sk))
                    break
        except Exception:
            continue
    if not _places_url:
        log(f"  location: Places page has no 'Current city or town'/'Edit Current City' button (tried about_places + directory_personal_details + about)")
        return "failed"
    text = _loc_section_text(page)
    if (city.lower() in (text or "").lower()
        and hometown.lower() in (text or "").lower()):
        return "already"
    if not _loc_set_field(page, "Current city", city):
        log(f"  location: Current city {city!r} set failed")
        return "failed"
    if not _loc_set_field(page, "Hometown", hometown):
        log(f"  location: current city saved ({city}) but hometown "
            f"failed ({hometown}) — retrying hometown once")
        if not _loc_set_field(page, "Hometown", hometown):
            log(f"  location: partial save — current city {city!r} saved, "
                f"hometown {hometown!r} failed")
            return "partial"
    for _try in range(8):
        try:
            text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            text = ""
        if (city.lower() in (text or "").lower()
            and hometown.lower() in (text or "").lower()):
            return "added"
        try:
            page.wait_for_timeout(2000)
        except Exception:
            break
    log(f"  location: read-back did not show {city!r} + {hometown!r} after save (page may not have rendered yet)")
    return "failed"


_DP_COUNTRY_STYLE = {
    "US": {"people": "American", "hair": "brown",
           "skins": ("fair skin", "light skin", "fair skin",
                     "light-medium skin"),
           "street": "busy American city street",
           "market": "American farmers market",
           "landmark": "New York Brooklyn Bridge promenade with the Manhattan skyline",
           "clothes_f": "casual smart clothes",
           "market_clothes": "colorful casual shirt"},
    "UK": {"people": "British", "hair": "dark brown",
           "skins": ("fair skin", "fair skin", "light skin", "fair skin"),
           "street": "busy London street",
           "market": "London street market",
           "landmark": "London South Bank Thames riverside with Tower Bridge",
           "clothes_f": "casual smart clothes",
           "market_clothes": "colorful casual shirt"},
    "IN": {"people": "Indian", "hair": "black",
           "skins": ("fair skin", "wheatish skin", "medium-brown skin",
                     "dusky skin"),
           "street": "busy Indian street",
           "market": "vibrant Indian market",
           "landmark": "Kolkata Hooghly riverfront promenade with the Howrah Bridge",
           "clothes_f": "kurta or casual Indian street clothes",
           "market_clothes": "colorful kurta"},
    "EU": {"people": "European", "hair": "brown",
           "skins": ("fair skin", "light skin", "fair skin", "light skin"),
           "street": "busy European city street",
           "market": "European street market",
           "landmark": "Paris Seine riverside with the Eiffel Tower",
           "clothes_f": "casual smart clothes",
            "market_clothes": "colorful casual shirt"},
    "AU": {"people": "Australian", "hair": "light brown",
           "skins": ("fair skin", "sun-kissed skin", "fair skin",
                     "light skin"),
           "street": "busy Australian city street",
           "market": "Australian weekend market",
           "landmark": "Sydney Circular Quay harbour with the Opera House and Harbour Bridge",
           "clothes_f": "casual smart clothes",
           "market_clothes": "colorful casual shirt"},
    "SG": {"people": "Singaporean", "hair": "black",
           "skins": ("fair skin", "light-medium skin", "fair skin",
                     "light skin"),
           "street": "busy Singapore street",
           "market": "Singapore street market",
           "landmark": "Singapore Marina Bay promenade with Marina Bay Sands",
           "clothes_f": "casual smart clothes",
           "market_clothes": "colorful casual shirt"},
}


_DP_FACE_STRICT = (
    "natural realistic face, two open eyes both fully formed, one straight correctly proportioned nose, two complete ears both fully formed and fully visible, slight natural asymmetry like a real person's face, real skin texture with visible pores, natural skin imperfections, slight blemishes, all facial features complete, nothing missing, nothing deformed, nothing distorted, not plastic skin, not a mask-like face, not airbrushed, no beauty filter, no skin smoothing, not doll-like")


_FACE_VAR_M = (
    "oval face, deep-set eyes, thick eyebrows, straight nose",
    "square face, strong cheekbones, sharp eyes, defined jawline",
    "round face, warm eyes, full lips, gentle smile",
    "angular face, prominent nose, arched eyebrows, slight smile",
    "long face, almond-shaped eyes, high cheekbones, neutral expression",
    "heart-shaped face, large eyes, straight eyebrows, dimples when smiling",
    "wide jaw, deep-set eyes, thick eyebrows, a small mole on the cheek",
    "narrow face, sharp eyes, straight nose, cleft chin",
    "oval face, hooded eyes, strong cheekbones, full lips",
    "square face, warm eyes, arched eyebrows, freckles across the nose",
    "round face, large eyes, thick eyebrows, high cheekbones",
    "angular face, deep-set eyes, prominent nose, slight smile",
)


_FACE_VAR_F = (
    "oval face, large almond-shaped eyes, arched eyebrows, full lips",
    "round face, warm eyes, gentle smile, dimples",
    "heart-shaped face, deep-set eyes, high cheekbones, straight nose",
    "square face, sharp eyes, defined cheekbones, gentle smile",
    "long face, almond-shaped eyes, arched eyebrows, a small mole on the cheek",
    "oval face, large eyes, thick eyebrows, full lips",
    "round face, warm eyes, freckles across the nose, gentle smile",
    "heart-shaped face, deep-set eyes, high cheekbones, neutral expression",
    "square face, almond-shaped eyes, straight eyebrows, dimples",
    "long face, large eyes, arched eyebrows, full lips",
    "oval face, warm eyes, high cheekbones, a small mole on the chin",
    "round face, deep-set eyes, thick eyebrows, gentle smile",
)


_DP_PERSONA_M = (
    "32-year-old man with a short black beard and mustache, round face, thick eyebrows, warm friendly smile",
    "29-year-old man with thin round glasses, long narrow face, clean-shaven, side-parted hair, calm neutral expression",
    "34-year-old man with thick curly hair, square jaw face, light stubble beard, freckles across the nose, slight smile",
    "30-year-old man with a short boxed beard, oval face, deep-set eyes, straight nose, relaxed smile",
    "36-year-old man, clean-shaven, broad face, short grey-flecked hair, gentle smile",
    "28-year-old man with a light stubble beard, long face, prominent cheekbones, wavy dark hair, neutral expression",
)


_DP_PERSONA_F = (
    "30-year-old woman with long straight black hair, oval face, soft smile",
    "28-year-old woman with shoulder-length curly brown hair, round face, freckles, warm smile",
    "33-year-old woman with a short bob haircut, heart-shaped face, gentle smile",
    "31-year-old woman with long wavy blonde hair, long face, calm expression",
    "29-year-old woman with black hair in a low ponytail, square face, thick eyebrows, friendly smile",
    "35-year-old woman with short pixie hair, oval face, subtle smile",
)


_CLOTHES_M = (
    "wearing a charcoal button-up shirt and blue jeans",
    "wearing a white t-shirt and black jeans",
    "wearing a blue checked shirt and dark jeans",
    "wearing a black polo shirt and charcoal trousers",
    "wearing a navy blue shirt and beige chinos",
    "wearing a green casual shirt and blue jeans",
    "wearing a maroon button-up shirt and black jeans",
    "wearing a light blue shirt and dark trousers",
)


_CLOTHES_F = (
    "wearing a white kurta and white pajama",
    "wearing a floral summer dress",
    "wearing a red blouse and blue jeans",
    "wearing a black top and white trousers",
    "wearing a pink kurta and leggings",
    "wearing a green dress",
    "wearing a blue shirt and jeans",
    "wearing a yellow top and black pants",
)


_DP_SCENES = (
    "sitting at a cafe table holding a coffee cup, cafe interior with other customers at tables and big windows close behind",
    "sitting on a park bench, trees and a walking path with people close behind",
    "sitting on house porch steps with one hand resting on the knee, brick wall, front door and potted plants close behind",
    "standing by a big window indoors, city buildings visible through the window behind",
    "standing on a city sidewalk, shop fronts and people walking close behind",
    "sitting at an outdoor restaurant table with a drink, other diners and umbrellas close behind",
    "standing in a green park, trees and people on paths close behind",
    "sitting on a bench by a lake, water and trees close behind",
    "standing in a hotel lobby, people and seating close behind",
    "walking on a beach promenade, sea and people close behind",
    "sitting on a low wall in a garden, flowers and trees close behind",
    "standing at a street market, market stalls and shoppers close behind",
    "sitting at a desk with a laptop, office desks and glass walls close behind",
    "standing in a shopping mall, shops and people close behind",
)


_DP_NEGATIVE_PROMPT = (
    "deformed, distorted, disfigured, bad anatomy, missing eye, missing eyes, extra eye, extra eyes, missing ear, missing ears, extra ear, deformed ear, broken ear, long nose, missing nose, deformed nose, extra nose, asymmetric face, asymmetric eyes, crossed eyes, closed eyes, duplicate face, mutated, blurry, out of focus, low quality, watermark, text, logo, cartoon, painting, illustration, ugly, split image, diptych, collage, side profile, back view")


_HORDE_ANON_KEY = "0000000000"


_POLLINATIONS_API_TOKEN_XOR = "KTEFLRAKDzQOaW9pA2xtGwtjLxMyMQsWHRYzAyA5DisUNTU="


_DP_LAST_PIC = [None]


_DP_LAST_GEN_ERROR = [""]

def _dp_horde_apikey():
    """AI Horde key: a registered key from env AIHORDE_API_KEY
    (free registration, no card — slightly better queue priority),
    else the anonymous key. Both are watermark-free."""
    _k = os.environ.get("AIHORDE_API_KEY", "").strip()
    return _k or _HORDE_ANON_KEY

_CLOUDFLARE_XOR_KEY = 0x5A
_CLOUDFLARE_ACCOUNT_ID_XOR = "P2M5bWk8O21tbm4+OW9uOWI7aTtiP21jbGlqOWJrbm8="
_CLOUDFLARE_API_TOKEN_XOR = "OTwvLgUxPSMRHBwIEDsRGygubTYeMDMDKA5rFSwxHwouEmssFRMYHAIxFywIOWNia205bGo="


_POLLINATIONS_XOR_KEY = 0x5A


def _pollinations_baked_token():
    """Decode the baked-in Pollinations API token. Returns the
    token or None when undecodable."""
    try:
        import base64
        return bytes(
            b ^ _POLLINATIONS_XOR_KEY
            for b in base64.b64decode(_POLLINATIONS_API_TOKEN_XOR)
        ).decode("ascii") or None
    except Exception:
        return None


def _cloudflare_baked_creds():
    """Decode the baked-in Cloudflare credentials (Account ID + API
    token). Returns (account_id, token) or (None, None) when
    undecodable. Mirrors _pollinations_baked_token (same base64 +
    single-byte XOR 0x5A pattern)."""
    try:
        import base64
        _aid = bytes(
            b ^ _CLOUDFLARE_XOR_KEY
            for b in base64.b64decode(_CLOUDFLARE_ACCOUNT_ID_XOR)
        ).decode("ascii")
        _tok = bytes(
            b ^ _CLOUDFLARE_XOR_KEY
            for b in base64.b64decode(_CLOUDFLARE_API_TOKEN_XOR)
        ).decode("ascii")
        return (_aid or None, _tok or None)
    except Exception:
        return (None, None)


def _dp_cloudflare_creds():
    """Cloudflare Workers AI credentials: Account ID + API token.
    Order: env CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN, else
    ~/.cloudflare_account_id / ~/.cloudflare_api_token, else the
    BAKED-IN credentials (Afnan 2026-11-13 — permanent, no per-user
    setup). Returns (account_id, token) or (None, None) when no
    source yields both."""
    _aid = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    _tok = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not _aid:
        try:
            _aid = (Path.home() / ".cloudflare_account_id").read_text().strip()
        except Exception:
            _aid = ""
    if not _tok:
        try:
            _tok = (Path.home() / ".cloudflare_api_token").read_text().strip()
        except Exception:
            _tok = ""
    if not _aid or not _tok:
        _baked_aid, _baked_tok = _cloudflare_baked_creds()
        _aid = _aid or _baked_aid
        _tok = _tok or _baked_tok
    return (_aid or None, _tok or None)

def _dp_gen_cloudflare(prompt):
    """Generate a DP via Cloudflare Workers AI (FLUX.1-schnell).
    Watermark-free, free tier (~230 images/day at 512px, recurring,
    resets 00:00 UTC), answers in seconds when healthy. Returns
    image bytes or None. Needs Account ID + API token (see
    _dp_cloudflare_creds); returns None at once when not set."""
    account_id, token = _dp_cloudflare_creds()
    if not account_id or not token:
        return None
    try:
        payload = json.dumps({
            "prompt": prompt,
        }).encode()
        req = urllib.request.Request(
            "https://api.cloudflare.com/client/v4/accounts/"
            f"{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell",
            data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {token}"},
            method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read())
    except Exception as e:
        _DP_LAST_GEN_ERROR[0] = "Cloudflare failed"
        log(f"  dp: Cloudflare request failed — {str(e)[:80]}")
        return None
    result = body.get("result") if isinstance(body, dict) else None
    if not isinstance(result, dict):
        result = body if isinstance(body, dict) else {}
    img_b64 = result.get("image")
    if not img_b64 or not isinstance(img_b64, str):
        _DP_LAST_GEN_ERROR[0] = "Cloudflare returned no image"
        log("  dp: Cloudflare returned no image")
        return None
    try:
        data = base64.b64decode(img_b64, validate=True)
    except Exception:
        _DP_LAST_GEN_ERROR[0] = "Cloudflare returned no usable image"
        log("  dp: Cloudflare image was not valid Base64")
        return None
    if data and _dp_valid_image(data):
        return data
    _DP_LAST_GEN_ERROR[0] = "Cloudflare returned no usable image"
    log("  dp: Cloudflare returned no usable image")
    return None


def _dp_pollinations_token():
    """Pollinations API token: env POLLINATIONS_API_KEY, else
    ~/.pollinations_api_key, else the BAKED-IN token (Afnan
    2026-11-13 — permanent, no per-user setup). Returns the token
    or None when no source yields one. A token is REQUIRED for a
    watermark-free image; without one Pollinations watermarks."""
    _tok = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    if not _tok:
        try:
            _tok = (Path.home() / ".pollinations_api_key").read_text().strip()
        except Exception:
            _tok = ""
    if not _tok:
        _tok = _pollinations_baked_token() or ""
    return _tok or None


def _dp_gen_providers():
    """DP generation providers in fallback order (watermark-free
    only). AI Horde first (registered key when AIHORDE_API_KEY is
    set, else anonymous), then anonymous Horde if a registered key
    was tried, then Pollinations klein (Bearer token, baked-in).
    Pollinations is live-proven 2026-11-13: klein, 1024x1024 square,
    private=true, no watermark with a token. Cloudflare
    FLUX.1-schnell is FIRST since 2026-11-25 (Afnan approved the
    new close-up casual style samples generated with it; fast,
    free tier, watermark-free). Each entry is (name, fn,
    prompt_kind): "cloudflare" uses the short prompt from
    _dp_gen_prompt_cloudflare, "main" uses _dp_gen_prompt."""
    providers = [("Cloudflare", lambda p: _dp_gen_cloudflare(p),
                  "cloudflare"),
                 ("AI Horde", lambda p: _dp_gen_horde(p), "main")]
    if _dp_horde_apikey() != _HORDE_ANON_KEY:
        providers.append(
            ("AI Horde (anonymous)",
             lambda p: _dp_gen_horde(p, _HORDE_ANON_KEY), "main"))
    providers.append(
        ("Pollinations", lambda p: _dp_gen_pollinations(p), "main"))
    return providers

def _strip_image_metadata(photo_path):
    """Strip EXIF/metadata from a photo for DP upload.

    Returns a temp file path with the image re-saved (RGB, no EXIF),
    or None on any failure (caller then uploads the original).
    """
    try:
        from PIL import Image as _Image
        with _Image.open(photo_path) as _img:
            _rgb = _img.convert("RGB")
            _fd, _tmp = tempfile.mkstemp(suffix=".jpg")
            os.close(_fd)
            _rgb.save(_tmp, format="JPEG")
            return _tmp
    except Exception:
        return None

def _parse_cookie_string(cookie_str):
    cookies = []
    for part in (cookie_str or "").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        name = name.strip()
        if not name:
            continue
        cookies.append({"name": name, "value": value,
                        "domain": ".facebook.com", "path": "/"})
    return cookies


def _load_account_device(uid, idx):
    return make_device_profile(idx)


def _dialog_closed(page):
    try:
        _d = page.get_by_role("dialog")
        if _d.count() == 0:
            return True
        try:
            return not _d.first.is_visible()
        except Exception:
            return True
    except Exception:
        return True


def _post_one_review(page, url, review_text):
    m = re.search(r"id=(\d+)", url)
    if m:
        url = f"https://www.facebook.com/profile.php?id={m.group(1)}&sk=reviews"
    else:
        url = url.rstrip("/") + "/reviews"
    human_pause(0.8, 2.0)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
    except Exception:
        pass
    time.sleep(2)
    if page_has_gate(page):
        return False, "gated"
    if "/login" in page.url:
        return False, "not-logged-in"
    try:
        yes = page.get_by_role("button", name="Yes", exact=True)
        yes.wait_for(state="visible", timeout=8000)
    except Exception:
        try:
            body = page.locator("body").inner_text(timeout=4000).lower()
        except Exception:
            body = ""
        if "recommends" in body:
            return True, "already-reviewed"
        return False, "no-yes-button"
    human_scroll(page)
    human_click(page, yes)
    try:
        box = page.get_by_role("dialog").first.get_by_role("textbox").first
        box.wait_for(state="visible", timeout=20000)
    except Exception:
        return False, "no-dialog"
    human_type(page, box, review_text)
    try:
        priv = page.locator("[aria-label*='Edit privacy']").first
        priv.wait_for(state="visible", timeout=10000)
        human_click(page, priv)
        time.sleep(3)
        pub = page.get_by_text("Public", exact=True).first
        pub.wait_for(state="visible", timeout=10000)
        human_click(page, pub)
        time.sleep(2)
        done = page.get_by_text("Done", exact=True).first
        done.wait_for(state="visible", timeout=10000)
        human_click(page, done)
        time.sleep(3)
    except Exception:
        pass
    try:
        post = page.get_by_role("dialog").first.get_by_role(
            "button", name="Post", exact=True)
        post.wait_for(state="visible", timeout=10000)
        human_click(page, post)
    except Exception:
        return False, "no-post-button"
    submitted = False
    for _ in range(20):
        time.sleep(1)
        try:
            if _dialog_closed(page):
                submitted = True
                break
        except Exception:
            submitted = True
            break
    if not submitted:
        try:
            human_click(page, page.get_by_role("button", name="Post", exact=True))
        except Exception:
            pass
        time.sleep(5)
        try:
            if _dialog_closed(page):
                submitted = True
        except Exception:
            submitted = True
    if not submitted:
        return False, "dialog-not-closed"
    time.sleep(random.uniform(2.0, 4.0))
    try:
        body = page.locator("body").inner_text(timeout=4000)
    except Exception:
        body = ""
    text_found = review_text[:20].lower() in body.lower()
    if not text_found:
        log("  reviews: dialog closed (submitted) but review text not "
            "found on page — counting as posted-unverified")
    try:
        _review_el = page.get_by_text(review_text[:30]).first
        if _review_el.count() > 0:
            _review_el.scroll_into_view_if_needed(timeout=5000)
            page.evaluate("""el => {
                const r = el.getBoundingClientRect();
                window.scrollBy(0, r.top - window.innerHeight/2 + r.height/2);
            }""", _review_el.element_handle(timeout=5000))
            time.sleep(8)
        else:
            page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.3)")
            time.sleep(8)
    except Exception:
        try:
            page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.3)")
        except Exception:
            pass
        time.sleep(8)
    return True, ("posted" if text_found else "posted-unverified")


def _launch_reviews_browser(p):
    if LOCAL_MODE:
        global LAPTOP_BROWSER
        if not _BROWSER_CHOICE_DONE[0]:
            LAPTOP_BROWSER = get_browser_choice()
            _BROWSER_CHOICE_DONE[0] = True
        log(f"  reviews: browser {LAPTOP_BROWSER} (opens on this screen)")
        return launch_local_browser(p, headless=not HEADED)
    if HEADED:
        global _visible_browser
        browser = p.chromium.launch(
            channel="chrome",
            headless=False,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--display=:99"] + STEALTH_ARGS,
        )
        _visible_browser = browser
        log("  reviews: real Chrome window open on :99")
        return browser, False
    browser = p.chromium.launch(
        channel="chrome",
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"] + STEALTH_ARGS,
    )
    log("launched system Chrome via channel='chrome' (headless)")
    return browser, False


def _launch_reviews_headless(p):
    """Plain headless Chrome launch (cookie-mode fallback)."""
    browser = p.chromium.launch(
        channel="chrome",
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"] + STEALTH_ARGS,
    )
    log("launched system Chrome via channel='chrome' (headless fallback)")
    return browser


def _reviews_browser_for_device(p, browser, device, current_binary):
    global _visible_browser
    if LOCAL_MODE:
        return browser, current_binary
    want = device.get("chrome_binary")
    if not want or want == current_binary:
        return browser, current_binary
    if not _binary_usable(want):
        log(f"  reviews: stored Chrome binary {want} missing — keeping "
            f"current browser (review still posts with the stored UA)")
        return browser, current_binary
    try:
        browser.close()
    except Exception:
        pass
    if HEADED:
        browser = p.chromium.launch(
            executable_path=want, headless=False,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--display=:99"] + STEALTH_ARGS)
        _visible_browser = browser
        log(f"  reviews: real Chrome window relaunched on {want}")
    else:
        browser = p.chromium.launch(
            executable_path=want, headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"] + STEALTH_ARGS)
        log(f"  reviews: headless browser relaunched on {want}")
    return browser, want


_REVIEW_DP_DISPLAY = {"both": "DP + Feedback", "dp": "DP only",
                      "reviews": "Feedback only"}


def get_review_dp_choice():
    _ui_menu("DP", [
        ("1", "DP + Feedback", ""),
        ("2", "DP only", ""),
        ("3", "Feedback only", ""),
    ])
    choice = _ui_prompt("1/2/3", "1")
    if choice == "2":
        return "dp"
    if choice == "3":
        return "reviews"
    return "both"


def resolve_review_dp():
    env = os.environ.get("FB_REVIEW_DP", "").strip().lower()
    if env in ("both", "dp", "reviews"):
        log(f"  reviews: DP {env} (from FB_REVIEW_DP)")
        _ui_crumb_add("DP", _REVIEW_DP_DISPLAY[env])
        return env
    if env:
        log(f"  FB_REVIEW_DP={env!r} not recognised (want both|dp|reviews); using default")
    try:
        if sys.stdin.isatty():
            _choice = get_review_dp_choice()
            _ui_crumb_add("DP", _REVIEW_DP_DISPLAY[_choice])
            return _choice
    except Exception:
        pass
    _ui_crumb_add("DP", _REVIEW_DP_DISPLAY["both"])
    return "both"


def run_reviews_mode():
    dp_choice = resolve_review_dp()
    if dp_choice == "dp":
        run_dp_only()
        return
    resolve_location_choice()
    accounts = load_review_accounts()
    if not accounts:
        return
    reviews = load_reviews()
    if not reviews:
        return
    url = os.environ.get("FB_REVIEW_URL", "").strip()
    if not url:
        try:
            url = input("Facebook page reviews URL: ").strip()
        except Exception:
            url = ""
    if not url:
        log("  reviews: no page URL given — nothing to do")
        return
    if len(reviews) < len(accounts):
        log(f"  reviews: {len(reviews)} reviews for {len(accounts)} accounts — "
            f"extra accounts will be skipped (no Gemini variations; "
            f"add more lines to reviews.txt)")
    log(f"=== REVIEWS START ({len(accounts)} accounts, {len(reviews)} reviews) ===")
    queue = list(reviews)
    if _delegate_mode_to_worker("reviews", {
            "FB_REVIEW_URL": url,
            "FB_REVIEW_DP": dp_choice,
            "FB_ADD_LOCATION": LOCATION_MODE,
            "FB_LOCATION": LOCATION_COUNTRY}):
        return
    from playwright.sync_api import sync_playwright
    posted = 0
    posted_unverified = 0
    already = 0
    gated = 0
    failed = 0
    loc_added = 0
    loc_already = 0
    loc_failed = 0
    loc_gated = 0
    with sync_playwright() as p:
        browser, _is_spoofed = _launch_reviews_browser(p)
        current_binary = None if LOCAL_MODE else _default_chrome_binary()
        try:
            for i, (name, uid, cookie_str, password) in enumerate(accounts):
                if not queue:
                    break
                review = queue[0]
                device = _load_account_device(uid, i + 1)
                browser, current_binary = _reviews_browser_for_device(
                    p, browser, device, current_binary)
                set_pace_for_id(i + 1)
                log(f"=== review {i + 1}: {name} ({uid}) ===")
                ctx = None
                try:
                    if _is_spoofed:
                        ctx = browser.new_context()
                    else:
                        ctx = browser.new_context(
                            **_kwargs_for_browser(browser, device))
                    ctx.add_cookies(_parse_cookie_string(cookie_str))
                    page = ctx.new_page()
                    try:
                        page.set_default_timeout(15000)
                    except Exception:
                        pass
                    if not _is_spoofed:
                        apply_stealth(page, _languages_for_locale(device["locale"]))
                        _apply_trace_removal(page)
                        _apply_fingerprint_spoof(page, device)
                    _pw_note = None
                    if not _dp_is_logged_in(page):
                        if not password:
                            log(f"  reviews: {name} ({uid}) not logged in, no password — skipping")
                            _pw_note = "not-logged-in"
                        else:
                            _login_status = _dp_password_login(page, uid, password)
                            if _login_status == "checkpoint":
                                _pw_note = "gated"
                            elif _login_status in ("captcha-unavailable", "two-step"):
                                if _fb_confirm_state(page) == "needs-code" and _two_step_auto_otp(page):
                                    if _dp_is_logged_in(page):
                                        log(f"  reviews: {name} ({uid}) logged in via auto OTP")
                                    else:
                                        _pw_note = "gated"
                                else:
                                    log(f"  reviews: {name} ({uid}) two-step on password login — needs Afnan")
                                    _pw_note = "gated"
                            elif not _dp_is_logged_in(page):
                                _pw_note = "not-logged-in"
                            else:
                                log(f"  reviews: {name} ({uid}) logged in via password")
                    if _pw_note is not None:
                        note = _pw_note
                        if note == "gated":
                            gated += 1
                        else:
                            failed += 1
                        log(f"  REVIEW {i + 1}: {note} ({name}) — review stays in queue")
                        _ui_outcome(i + 1, name, uid, note, job="reviews")
                        continue
                    dp_gated = False
                    if dp_choice == "both":
                        dp_note = _dp_before_review(page, name, uid)
                        dp_gated = (dp_note == "gated")
                    if dp_gated:
                        gated += 1
                        log(f"  REVIEW {i + 1}: gated ({name}) — review stays in queue")
                        _ui_outcome(i + 1, name, uid, "gated", job="reviews")
                    else:
                        ok, note = _post_one_review(page, url, review)
                        if ok and note == "posted":
                            queue.pop(0)
                            posted += 1
                        elif ok and note == "posted-unverified":
                            queue.pop(0)
                            posted_unverified += 1
                        elif ok and note == "already-reviewed":
                            already += 1
                        elif note == "gated":
                            gated += 1
                        else:
                            failed += 1
                        if LOCATION_MODE == "yes" and note not in ("not-logged-in", "gated"):
                            try:
                                _loc_city = _location_city_for_idx(LOCATION_COUNTRY, i + 1)
                                _loc_home = _location_hometown_for_idx(LOCATION_COUNTRY, i + 1)
                                _loc_note = _add_location_to_id(page, uid, _loc_city, _loc_home)
                                if _loc_note == "added":
                                    loc_added += 1
                                elif _loc_note == "already":
                                    loc_already += 1
                                elif _loc_note == "gated":
                                    loc_gated += 1
                                else:
                                    loc_failed += 1
                                log(f"  REVIEW {i + 1}: location {_loc_note} ({_loc_city} / {_loc_home}) ({name})")
                            except Exception as e:
                                loc_failed += 1
                                log(f"  REVIEW {i + 1}: location failed ({str(e)[:60]}) ({name})")
                        log(f"  REVIEW {i + 1}: {note} ({name})")
                        _ui_outcome(i + 1, name, uid, note, job="reviews")
                except Exception as e:
                    failed += 1
                    log(f"  REVIEW {i + 1}: exception {str(e)[:100]} ({name})")
                    _ui_outcome(i + 1, name, uid, f"error: {str(e)[:60]}",
                                job="reviews")
                finally:
                    try:
                        if ctx is not None:
                            ctx.close()
                    except Exception:
                        pass
                if i + 1 < len(accounts) and queue:
                    _pause = random.uniform(3, 5)
                    log(f"  reviews: pausing {_pause:.1f}s before next account")
                    time.sleep(_pause)
        finally:
            try:
                browser.close()
            except Exception:
                pass
            _close_visible_chrome()
    log(f"REVIEWS DONE: {posted} posted, {posted_unverified} posted-unverified, "
        f"{already} already-reviewed, {gated} gated, {failed} failed")
    if LOCATION_MODE == "yes":
        log(f"  reviews: location {loc_added} added, {loc_already} already-set, {loc_failed} failed, {loc_gated} gated")
    if queue:
        log(f"  reviews: {len(queue)} review(s) left unposted — no more working accounts")
    ui(_c("36", f"  REVIEWS DONE: {posted} posted, {posted_unverified} posted-unverified, "
        f"{already} already-reviewed, {gated} gated, {failed} failed"))


def run_dp_only():
    accounts = load_review_accounts()
    if not accounts:
        return
    status = _dp_folder_status()
    ui(f"  {_c('36', 'DP Apply')}")
    ui(f"  Male: {status['male']}")
    ui(f"  Female: {status['female']}")
    ui(f"  Found {len(accounts)} account(s)")
    log(f"=== DP ONLY START ({len(accounts)} accounts) ===")
    if _delegate_mode_to_worker("dp"):
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, _is_spoofed = _launch_reviews_browser(p)
        current_binary = None if LOCAL_MODE else _default_chrome_binary()
        try:
            for i, (name, uid, cookie_str, password) in enumerate(accounts):
                if i > 0:
                    time.sleep(5)
                device = _load_account_device(uid, i + 1)
                browser, current_binary = _reviews_browser_for_device(
                    p, browser, device, current_binary)
                set_pace_for_id(i + 1)
                log(f"=== dp {i + 1}: {name} ({uid}) ===")
                ctx = None
                try:
                    ctx, via = _dp_open_account_context(
                        browser, device, uid, cookie_str,
                        is_spoofed=_is_spoofed)
                    log(f"  dp: {name} ({uid}) opened via {via}")
                    page = ctx.new_page()
                    try:
                        page.set_default_timeout(15000)
                    except Exception:
                        pass
                    if not _is_spoofed:
                        apply_stealth(page, _languages_for_locale(device["locale"]))
                        _apply_trace_removal(page)
                        _apply_fingerprint_spoof(page, device)
                    if not _dp_goto_profile(page, uid):
                        log(f"  dp: profile page did not load for {name} ({uid}) — skipping")
                        continue
                    human_pause(1.0, 2.0)
                    if page_has_gate(page):
                        log(f"  dp: gate on {name} ({uid}) — skipping")
                        continue
                    if not _dp_is_logged_in(page):
                        if not password:
                            log(f"  dp: {name} ({uid}) not logged in, no password — skipping")
                            continue
                        login_status = _dp_password_login(page, uid, password)
                        if login_status == "checkpoint":
                            log(f"  dp: checkpoint on password login for {name} ({uid}) — skipping")
                            continue
                        if login_status == "captcha-unavailable":
                            log(f"  dp: check appeared on password login for {name} ({uid}) — skipping")
                            continue
                        if not _dp_goto_profile(page, uid):
                            log(f"  dp: profile page did not load after login for {name} ({uid}) — skipping")
                            continue
                        human_pause(1.0, 2.0)
                        if page_has_gate(page) or not _dp_is_logged_in(page):
                            log(f"  dp: {name} ({uid}) still not logged in after password login — skipping")
                            continue
                        log(f"  dp: {name} ({uid}) logged in via password")
                    detected = _dp_detect_profile_name(page)
                    use_name = detected or name
                    if detected and detected != name:
                        log(f"  dp: detected name {detected!r} for {uid} (file name was {name!r})")
                    gender = _load_id_gender(uid)
                    if gender in ("male", "female"):
                        log(f"  dp: gender from saved record: {gender} for {uid}")
                    else:
                        gender = _dp_detect_gender_about(page, uid)
                        if gender not in ("male", "female"):
                            first = (use_name or "").split(" ")[0]
                            g = gender_from_first_name(first)
                            gender = "male" if g == "M" else ("female" if g == "F" else "")
                        else:
                            log(f"  dp: gender from About page: {gender} for {uid}")
                    if not _dp_goto_profile(page, uid):
                        log(f"  dp: profile page did not reload after About read for {uid} — skipping")
                        continue
                    human_pause(0.5, 1.0)
                    _dp_try_apply(page, use_name, uid, gender)
                except Exception as e:
                    log(f"  dp {i + 1}: exception {str(e)[:100]} ({name})")
                finally:
                    try:
                        if ctx is not None:
                            ctx.close()
                    except Exception:
                        pass
        finally:
            try:
                browser.close()
            except Exception:
                pass
            _close_visible_chrome()
    log("DP ONLY DONE")


DP_PICS_DIR = BASE_DIR / "dp_pics"
DP_DONE_FILE = BASE_DIR / "dp_done.txt"
DP_USED_FILE = BASE_DIR / "dp_used.txt"
DP_PROFILE_URL = "https://www.facebook.com/profile.php?id={uid}"
DP_FB_LOGIN_URL = "https://www.facebook.com/login"
DP_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
DP_GENERATED_DIR = DP_PICS_DIR / "generated"
DP_GEN_TIMEOUT_S = 30
DP_GEN_MIN_BYTES = 10000
DP_HORDE_TIMEOUT_S = 150
DP_KAVEL_TIMEOUT_S = 150
DP_DEFAULT_MARKERS = ("silhouette", "static.xx", "empty-profile", "default")


def _dp_list_pics(folder):
    pics = []
    try:
        names = sorted(os.listdir(folder))
    except Exception:
        return pics
    for name in names:
        path = os.path.join(folder, name)
        try:
            if (os.path.isfile(path)
                    and name.lower().endswith(DP_IMAGE_EXTS)
                    and os.path.getsize(path) > 0):
                pics.append(path)
        except Exception:
            continue
    return pics


def _dp_folder_status():
    return {
        "male": len(_dp_list_pics(DP_PICS_DIR / "male")),
        "female": len(_dp_list_pics(DP_PICS_DIR / "female")),
    }


def _dp_load_used():
    used = set()
    try:
        for line in DP_USED_FILE.read_text().splitlines():
            line = line.strip()
            if line:
                used.add(line)
    except Exception:
        pass
    return used


def _dp_record_used(pic_path):
    try:
        DP_USED_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(DP_USED_FILE, "a", encoding="utf-8") as f:
            f.write(pic_path + "\n")
    except Exception:
        pass


def _dp_load_done_uids():
    uids = set()
    try:
        for line in DP_DONE_FILE.read_text().splitlines():
            parts = line.split("|")
            if len(parts) >= 2 and parts[1].isdigit():
                uids.add(parts[1])
    except Exception:
        pass
    return uids


def _dp_record_done(name, uid, photo):
    try:
        DP_DONE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(DP_DONE_FILE, "a", encoding="utf-8") as f:
            f.write(f"{name}|{uid}|{photo}\n")
    except Exception:
        pass


def _dp_norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _dp_pick(name, gender, used):
    full = _dp_norm(name)
    first = full.split(" ")[0] if full else ""
    folders = []
    if gender in ("male", "female"):
        folders = [gender]
    else:
        folders = ["female", "male"]
    best = None
    for folder in folders:
        for path in _dp_list_pics(DP_PICS_DIR / folder):
            if path in used:
                continue
            stem = _dp_norm(os.path.splitext(os.path.basename(path))[0])
            if full and stem == full:
                score, reason = 3, "name match"
            elif first and (stem == first or stem.startswith(first + " ")
                            or (" " + first + " ") in (" " + stem + " ")):
                score, reason = 2, "first-name match"
            elif gender:
                score, reason = 1, "unused pic"
            else:
                continue
            if best is None or score > best[0]:
                best = (score, path, reason)
    if best is None:
        return None
    return {"path": best[1], "reason": best[2]}


def _dp_pic_candidates(page):
    return [
        page.locator('img[alt="Profile picture"]').first,
        page.get_by_role("img", name="Profile picture").first,
        page.locator('a[aria-label="Profile picture"] img').first,
        page.locator('div[aria-label="Profile picture"] img').first,
    ]


def _dp_svg_pic_href(page):
    try:
        return page.evaluate("""() => {
            const imgs = [...document.querySelectorAll('svg image')]
                .map(e => ({href: e.getAttribute('href')
                            || e.getAttribute('xlink:href') || '',
                            w: e.getBoundingClientRect().width}))
                .filter(x => x.href && x.w > 0);
            if (!imgs.length) return null;
            imgs.sort((a, b) => b.w - a.w);
            return imgs[0].href;
        }""")
    except Exception:
        return None


def _dp_pic_src(page):
    for loc in _dp_pic_candidates(page):
        try:
            if loc.count() > 0:
                src = loc.get_attribute("src", timeout=5000)
                if src:
                    return src
        except Exception:
            continue
    return _dp_svg_pic_href(page)


def _dp_has_custom_dp(page):
    src = _dp_pic_src(page)
    if not src:
        log("  dp: pic src EMPTY — no DP")
        return False
    low = src.lower()
    if any(m in low for m in DP_DEFAULT_MARKERS):
        log(f"  dp: pic src is DEFAULT ({src[:120]}) — no DP")
        return False
    if "scontent" in low:
        log(f"  dp: pic src is scontent CUSTOM ({src[:120]}) — has DP")
        return True
    log(f"  dp: pic src UNRECOGNISED ({src[:120]}) — treating as custom")
    return True


def _dp_js_click_by_text(page, exact_text):
    try:
        return page.evaluate("""(text) => {
            const els = [...document.querySelectorAll('*')]
                .filter(e => (e.innerText || '').trim() === text);
            if (!els.length) return false;
            const role = els.find(e => ['menuitem', 'button']
                .includes(e.getAttribute('role')));
            (role || els[els.length - 1]).click(); return true;
        }""", exact_text)
    except Exception:
        return False


def _dp_js_click_save(page):
    try:
        return page.evaluate("""() => {
            const els = [...document.querySelectorAll('div[role="button"]')]
                .filter(e => (e.innerText || '').trim() === 'Save');
            if (els.length) { els[els.length - 1].click(); return true; }
            const any = [...document.querySelectorAll('*')]
                .filter(e => (e.innerText || '').trim() === 'Save');
            if (any.length) { any[any.length - 1].click(); return true; }
            return false;
        }""")
    except Exception:
        return False


def _dp_js_click_profile_actions(page):
    try:
        return page.evaluate("""() => {
            const el = [...document.querySelectorAll('[aria-label]')]
                .find(e => e.getAttribute('aria-label')
                           === 'Profile picture actions');
            if (el) { el.click(); return true; }
            return false;
        }""")
    except Exception:
        return False


def _dp_wait_for_text(page, exact_text, timeout_s=10):
    for _ in range(timeout_s * 2):
        try:
            n = page.evaluate("""(text) => [...document.querySelectorAll('*')]
                .filter(e => (e.innerText || '').trim() === text).length""",
                exact_text)
            if n:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def _dp_apply_on_page(page, photo_path):
    clean = _strip_image_metadata(photo_path)
    upload_path = clean if clean is not None else photo_path
    if clean is None:
        log("dp: metadata strip failed — uploading original")
    before = _dp_pic_src(page)
    if not _dp_js_click_profile_actions(page):
        return {"ok": False, "detail": "profile picture actions not found"}
    if not _dp_wait_for_text(page, "Choose profile picture", timeout_s=10):
        return {"ok": False, "detail": "choose profile picture not found"}
    if not _dp_js_click_by_text(page, "Choose profile picture"):
        return {"ok": False, "detail": "choose profile picture not found"}
    human_pause(1.0, 2.0)
    try:
        inputs = page.locator('input[type="file"]')
        _target = None
        for _ in range(120):
            try:
                _n = inputs.count()
            except Exception:
                _n = 0
            if _n:
                try:
                    if _n > 3:
                        _target = inputs.nth(3)
                    else:
                        _target = inputs.nth(_n - 1)
                except Exception:
                    _target = None
                if _target is not None:
                    break
            time.sleep(0.5)
        if _target is None:
            return {"ok": False, "detail": "no profile file input"}
        _target.set_input_files(upload_path, timeout=15000)
    except Exception as e:
        return {"ok": False, "detail": f"file attach failed: {e}"}
    finally:
        if clean is not None:
            try:
                os.remove(clean)
            except Exception:
                pass
    if not _dp_wait_for_text(page, "Save", timeout_s=20):
        return {"ok": False, "detail": "save button not found"}
    if not _dp_js_click_save(page):
        return {"ok": False, "detail": "save button not found"}
    for _ in range(60):
        time.sleep(1)
        try:
            body = page.evaluate(
                "() => document.body.innerText.slice(0, 4000)")
        except Exception:
            body = ""
        if "Your profile picture has been updated" in body:
            return {"ok": True, "detail": "profile picture changed"}
        after = _dp_pic_src(page)
        if after and after != before and _dp_has_custom_dp(page):
            return {"ok": True, "detail": "profile picture changed"}
    return {"ok": False, "detail": "picture did not change after save"}


def _dp_is_logged_in(page):
    try:
        if "/login" in (page.url or "").lower():
            return False
    except Exception:
        pass
    for role in ("link", "button"):
        try:
            if page.get_by_role(role, name="Log in").first.is_visible():
                return False
        except Exception:
            pass
    return True


def _dp_goto_profile(page, uid, timeout=30000):
    url = DP_PROFILE_URL.format(uid=uid)
    for _ in range(2):
        try:
            page.goto(url, timeout=timeout, wait_until="domcontentloaded")
            return True
        except Exception:
            continue
    return False


def _dp_detect_profile_name(page):
    _UI_LABELS = {
        "facebook", "log in", "login", "sign up", "notifications",
        "manage profile", "manage", "chats", "chat", "home", "menu",
        "search", "friends", "watch", "marketplace", "groups",
        "gaming", "see more", "profile", "settings", "log out",
        "create", "inbox", "messenger",
    }

    def _is_name(text):
        t = (text or "").strip()
        if not t:
            return False
        if t.lower() in _UI_LABELS:
            return False
        words = t.split()
        if not words:
            return False
        for w in words:
            clean = w.strip("'’-.").replace("'", "").replace("’", "")
            if not clean or not clean.replace("-", "").isalpha():
                return False
        return True

    try:
        title = (page.title() or "").strip()
        if title:
            title = re.sub(r"^\(\d+\)\s*", "", title).strip()
            name = title.split("|")[0].strip()
            if _is_name(name):
                return name
    except Exception:
        pass
    try:
        h1s = page.locator("h1")
        for i in range(min(h1s.count(), 8)):
            try:
                name = (h1s.nth(i).inner_text() or "").strip()
            except Exception:
                continue
            if _is_name(name):
                return name
    except Exception:
        pass
    try:
        og = page.locator('meta[property="og:title"]').first
        if og.count() > 0:
            name = (og.get_attribute("content") or "").strip()
            if _is_name(name):
                return name
    except Exception:
        pass
    return ""


def _dp_detect_gender_about(page, uid):
    try:
        page.goto(
            "https://www.facebook.com/profile.php?id={}&"
            "sk=about_contact_and_basic_info".format(uid),
            wait_until="domcontentloaded", timeout=30000)
        try:
            page.wait_for_timeout(3000)
        except Exception:
            pass
        try:
            text = page.evaluate("() => document.body.innerText || ''")
        except Exception:
            text = ""
        flat = " ".join((text or "").lower().split())
        m = re.search(r"gender\s*[:\-]?\s*(female|male)\b", flat)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def _dp_password_login(page, uid, password):
    try:
        page.goto(DP_FB_LOGIN_URL, timeout=30000)
        try:
            human_type(page, page.locator('input[name="email"]'), uid)
            human_pause(0.5, 1.5)
            human_type(page, page.locator('input[name="pass"]'), password)
        except Exception:
            try:
                human_type(page, page.locator("#email"), uid)
                human_pause(0.5, 1.5)
                human_type(page, page.locator("#pass"), password)
            except Exception:
                return "submitted"
        for loc in (page.get_by_role("button", name="Log in").first,
                    page.locator('button[type="submit"]').first):
            try:
                loc.click(timeout=10000)
                break
            except Exception:
                continue
        page.wait_for_timeout(3000)
        try:
            url = (page.url or "").lower()
        except Exception:
            url = ""
        if "checkpoint" in url:
            return "checkpoint"
        if "two_step" in url:
            return "captcha-unavailable"
        return "submitted"
    except Exception:
        return "submitted"


def _dp_open_account_context(browser, device, uid, cookie_str,
                             is_spoofed=False):
    kwargs = {} if is_spoofed else _kwargs_for_browser(browser, device)
    state_path = PROFILES_DIR / uid / "storage_state.json"
    if state_path.exists():
        try:
            ctx = browser.new_context(storage_state=str(state_path), **kwargs)
            return ctx, "profile"
        except Exception as e:
            log(f"  dp: saved profile for {uid} unreadable "
                f"({str(e)[:60]}) — using cookie")
    ctx = browser.new_context(**kwargs)
    try:
        ctx.add_cookies(_parse_cookie_string(cookie_str))
    except Exception:
        pass
    return ctx, "cookie"


def _dp_gen_prompt(gender):
    if gender not in ("male", "female"):
        raise ValueError(f"_dp_gen_prompt: unknown gender {gender!r}")
    if SELECTED_COUNTRY not in _DP_COUNTRY_STYLE:
        raise ValueError(f"_dp_gen_prompt: unknown country {SELECTED_COUNTRY!r}")
    style = _DP_COUNTRY_STYLE[SELECTED_COUNTRY]
    people = style["people"]
    hc = style["hair"]
    skins = style["skins"]
    person = "man" if gender == "male" else "woman"
    _is_male = (gender == "male")
    _hm = ("short neat {hc} hair",
           "textured medium-length {hc} hair",
           "thick curly {hc} hair",
           "side-parted {hc} hair",
           "short textured {hc} hair",
           "spiky textured {hc} hair",
           "medium-length swept-back {hc} hair",
           "short cropped {hc} hair")
    _hf = ("shoulder-length straight {hc} hair",
           "long wavy {hc} hair over one shoulder",
           "thick curly {hc} hair tied back loosely",
           "{hc} hair in a neat bun",
           "shoulder-length wavy {hc} hair",
           "curly shoulder-length {hc} hair",
           "long straight {hc} hair with a center part",
           "short bob-cut {hc} hair")
    _hair = [(_hm[i] if _is_male else _hf[i]).format(hc=hc)
             for i in range(8)]
    _face = (f"{_DP_FACE_STRICT}, clearly {people} facial features, "
             f"{random.choice(_FACE_VAR_M if _is_male else _FACE_VAR_F)}, "
             "facing the camera directly, looking straight at the camera, "
             "front-facing portrait, full face visible, both eyes looking at the camera, "
             "one single person only in the frame, no split image, no diptych, "
             "no collage, no side profile, no back view")
    _geo = ("square frame, waist-up photo, person close to the "
            "camera filling most of the frame, camera about 1.5 "
            "meters away at eye level, head near top of frame, "
            "background close behind the person on both sides")
    _cam = ("shot on iPhone, real smartphone photo, natural phone "
            "camera look, deep depth of field, background and subject "
            "both in focus, background people, shops, trees and objects "
            "as sharp, clear and detailed as the person, same realism "
            "throughout, no bokeh, no background blur, no shallow depth "
            "of field, everything in focus from foreground to background, "
            "soft overcast daylight, natural sensor noise, realistic "
            "textures everywhere, no AI smoothness, no painterly "
            "background")
    _skin = ("natural unretouched skin, subtle pores, slight tonal "
             "variation, flyaway hairs, small believable imperfections, "
             "no makeup, natural bare lips, both eyes the same size")
    _real = ("authentic real photograph, looks like a genuine candid "
             "photo from a real person's phone gallery, not AI-generated, "
             "not a digital render, not retouched, clear depth in three "
             "layers — foreground, midground and background all in focus, "
             "people at different distances, everything as detailed as "
             "the person")
    _who = random.choice(_DP_PERSONA_M if _is_male else _DP_PERSONA_F)
    _clothes = random.choice(_CLOTHES_M if _is_male else _CLOTHES_F)
    _scene = random.choice(_DP_SCENES)
    _skin_i = random.randrange(len(skins))
    _hair_i = random.randrange(len(_hair))
    return (f"Waist-up photo, Photorealistic candid photo of a handsome {people} {person} in their early 30s, {_who}, {_face}, {_clothes}, {skins[_skin_i]}, {_hair[_hair_i]}, {_scene}, {_geo}, {_cam}, {_skin}, {_real}, sharp and clear, in focus, not blurry, not soft-focus, background close behind in sharp focus with people and objects clearly visible, not blurred, not hidden, no bokeh, no beauty filter, no skin smoothing, unedited raw photo, no text, no watermark, not a studio portrait")


def _dp_gen_prompt_cloudflare(gender):
    """Short prompt for Cloudflare FLUX.1-schnell (the long main
    prompt is rejected as too long). Same close-up casual style:
    waist-up, varied everyday scene close behind, sharp focus."""
    if gender not in ("male", "female"):
        raise ValueError(
            f"_dp_gen_prompt_cloudflare: unknown gender {gender!r}")
    _is_male = (gender == "male")
    _who = random.choice(_DP_PERSONA_M if _is_male else _DP_PERSONA_F)
    _clothes = random.choice(_CLOTHES_M if _is_male else _CLOTHES_F)
    _scene = random.choice(_DP_SCENES)
    _people = _DP_COUNTRY_STYLE.get(SELECTED_COUNTRY, {}).get("people", "")
    _who_full = f"{_people} {_who}" if _people else _who
    return (f"waist-up photo of a {_who_full}, {_clothes}, {_scene}, "
            "looking at the camera, casual real phone photo, "
            "natural daylight, everything in sharp focus, "
            "background close behind and clearly visible, "
            "natural skin texture, photorealistic, no text, "
            "no watermark")


def _dp_download_bytes(url, headers, timeout_s):
    last_err = None
    for _ in range(2):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                if getattr(resp, "status", 200) != 200:
                    return None
                return resp.read()
        except Exception as e:
            last_err = e
            time.sleep(2)
    log(f"  dp: download failed — {str(last_err)[:80]}")
    return None


def _dp_valid_image(data):
    if not data or len(data) < DP_GEN_MIN_BYTES:
        return False
    return (data[:3] == b"\xff\xd8\xff"
            or data[:8] == b"\x89PNG\r\n\x1a\n"
            or data[:4] == b"RIFF")


def _dp_gen_pollinations(prompt):
    """Generate a DP via Pollinations (klein model, gen endpoint).
    Watermark-free ONLY with a Bearer token (see
    _dp_pollinations_token); anonymous calls are watermarked and
    are never used here. Live-proven 2026-11-13: klein, 1024x1024
    square (Facebook DP size, 1:1), private=true, random seed per
    call (same prompt+seed returns the cached image). Returns
    image bytes or None."""
    token = _dp_pollinations_token()
    if not token:
        return None
    try:
        import urllib.parse
        seed = random.randint(1, 999999)
        url = ("https://gen.pollinations.ai/image/"
               f"{urllib.parse.quote(prompt)}"
               f"?model=klein&width=1024&height=1024&seed={seed}"
               f"&private=true")
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {token}"},
            method="GET")
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read(20 * 1024 * 1024)
    except Exception as e:
        _DP_LAST_GEN_ERROR[0] = "Pollinations failed"
        log(f"  dp: Pollinations request failed — {str(e)[:80]}")
        return None
    if data and _dp_valid_image(data):
        return data
    _DP_LAST_GEN_ERROR[0] = "Pollinations returned no usable image"
    log("  dp: Pollinations returned no usable image")
    return None


def _dp_gen_horde(prompt, apikey=None):

    if apikey is None:
        apikey = _dp_horde_apikey()
    try:
        payload = json.dumps({
            "prompt": prompt + " ### " + _DP_NEGATIVE_PROMPT,
            "params": {"width": 1024, "height": 1024, "steps": 25, "n": 1,
                       "sampler_name": "k_euler", "cfg_scale": 7.0},
            "nsfw": False, "censor_nsfw": False, "trusted_workers": False,
            "models": ["Juggernaut XL"],
        }).encode()
        sub = None
        last_err = None
        for _submit_attempt in range(2):
            try:
                req = urllib.request.Request(
                    "https://stablehorde.net/api/v2/generate/async",
                    data=payload,
                    headers={"Content-Type": "application/json",
                             "apikey": apikey},
                    method="POST")
                with urllib.request.urlopen(req, timeout=30) as resp:
                    sub = json.loads(resp.read())
                break
            except Exception as e:
                last_err = e
                try:
                    body = e.read().decode("utf-8", "ignore")[:200]
                except Exception:
                    body = ""
                log(f"  dp: AI Horde submit failed "
                    f"({str(e)[:60]}; body={body!r}) — "
                    f"{'retrying once' if _submit_attempt == 0 else 'giving up'}")
                time.sleep(2)
        if sub is None:
            _DP_LAST_GEN_ERROR[0] = "AI Horde submit failed"
            log(f"  dp: AI Horde submit failed twice — {str(last_err)[:80]}")
            return None
        gid = (sub or {}).get("id")
        if not gid:
            _DP_LAST_GEN_ERROR[0] = "AI Horde gave no generation id"
            log(f"  dp: AI Horde gave no generation id (response={str(sub)[:120]})")
            return None
        done = False
        deadline = time.time() + DP_HORDE_TIMEOUT_S
        while time.time() < deadline:
            time.sleep(10)
            req = urllib.request.Request(
                f"https://stablehorde.net/api/v2/generate/check/{gid}",
                headers={"apikey": apikey})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    st = json.loads(resp.read())
            except Exception:
                continue
            if (st or {}).get("done"):
                done = True
                break
        if not done:
            _DP_LAST_GEN_ERROR[0] = "AI Horde timed out"
            log("  dp: AI Horde timed out waiting for the image")
            return None
        req = urllib.request.Request(
            f"https://stablehorde.net/api/v2/generate/status/{gid}",
            headers={"apikey": apikey})
        with urllib.request.urlopen(req, timeout=30) as resp:
            fin = json.loads(resp.read())
        gens = (fin or {}).get("generations") or []
        if not gens:
            _DP_LAST_GEN_ERROR[0] = "AI Horde finished with no image"
            log("  dp: AI Horde finished with no image")
            return None
        img_url = gens[0].get("img")
        if not img_url:
            return None
        data = _dp_download_bytes(
            img_url, {"User-Agent": "Mozilla/5.0"}, 60)
        if data and _dp_valid_image(data):
            return data
        _DP_LAST_GEN_ERROR[0] = "AI Horde returned no usable image"
        log("  dp: AI Horde returned no usable image")
        return None
    except Exception as e:
        try:
            body = e.read().decode("utf-8", "ignore")[:200]
        except Exception:
            body = ""
        _DP_LAST_GEN_ERROR[0] = "AI Horde failed"
        log(f"  dp: AI Horde failed — {str(e)[:80]}; body={body!r}")
        return None


def _dp_gen_kavel(prompt):
    try:
        anon = "fb-ec2-" + uuid.uuid4().hex[:12]
        headers = {
            "content-type": "application/json",
            "x-anon-id": anon,
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/157.0.0.0 Safari/537.36"),
            "Origin": "https://www.kavel.ai",
            "Referer": "https://www.kavel.ai/",
        }
        body = json.dumps({
            "provider": "kie", "mediaType": "image",
            "model": "kavel-image-v1", "scene": "text-to-image",
            "prompt": prompt, "options": {"aspect_ratio": "1:1"},
        }).encode()
        req = urllib.request.Request(
            "https://www.kavel.ai/api/ai/generate", data=body,
            headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            sub = json.loads(resp.read())
        data = (sub or {}).get("data") or {}
        if data.get("wall"):
            log(f"  dp: Kavel out of credit ({data.get('reason')})")
            return None
        tid = data.get("id")
        if not tid:
            log("  dp: Kavel gave no task id")
            return None
        status = ""
        st = {}
        deadline = time.time() + DP_KAVEL_TIMEOUT_S
        while time.time() < deadline:
            time.sleep(12)
            req = urllib.request.Request(
                "https://www.kavel.ai/api/ai/anon-query"
                f"?taskId={tid}&provider=kie&mediaType=image",
                headers={"x-anon-id": anon,
                         "User-Agent": headers["User-Agent"]})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    st = json.loads(resp.read())
            except Exception:
                continue
            status = ((st or {}).get("data") or {}).get("status", "")
            if status in ("success", "failed"):
                break
        if status != "success":
            log(f"  dp: Kavel did not finish (status={status or 'timeout'})")
            return None
        imgs = ((st or {}).get("data") or {}).get("images") or []
        if not imgs:
            log("  dp: Kavel finished with no image")
            return None
        data = _dp_download_bytes(
            imgs[0], {"User-Agent": "Mozilla/5.0"}, 60)
        if data and _dp_valid_image(data):
            return data
        log("  dp: Kavel returned no usable image")
        return None
    except Exception as e:
        log(f"  dp: Kavel failed — {str(e)[:80]}")
        return None


def _dp_generate_pic(gender, uid=None):
    if gender not in ("male", "female"):
        return None
    _prompts = {"main": _dp_gen_prompt(gender),
                "cloudflare": _dp_gen_prompt_cloudflare(gender)}
    data = None
    for _pname, _pfn, _pkind in _dp_gen_providers():
        try:
            data = _pfn(_prompts[_pkind])
        except Exception as e:
            log(f"  dp: {_pname} raised — {str(e)[:80]}")
            data = None
        if data:
            log(f"  dp: generated via {_pname} ({len(data)} bytes)")
            break
        log(f"  dp: {_pname} gave nothing — trying next provider")
    if not data:
        log("  dp: all DP providers failed — skipping DP")
        return None
    if data[:3] == b"\xff\xd8\xff":
        ext = ".jpg"
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    else:
        ext = ".jpg"
    try:
        DP_GENERATED_DIR.mkdir(parents=True, exist_ok=True)
        stem = f"gen_{SELECTED_COUNTRY}_{gender}_{uid}" if uid else f"gen_{SELECTED_COUNTRY}_{gender}"
        path = DP_GENERATED_DIR / f"{stem}_{secrets.token_hex(6)}{ext}"
        path.write_bytes(data)
        return str(path)
    except Exception as e:
        log(f"  dp: could not save generated DP — {str(e)[:80]}")
        try:
            if "path" in locals() and path.exists():
                path.unlink()
        except Exception:
            pass
        return None


def _dp_try_apply(page, name, uid, gender):
    try:
        if uid in _dp_load_done_uids():
            return "already-done"
        if gender not in ("male", "female"):
            log(f"  dp: gender unknown for {name} ({uid}) — skipping DP (no wrong-gender DP)")
            return "gender-unknown"
        used = _dp_load_used()
        picked = _dp_pick(name, gender, used)
        if not picked:
            gen_path = _dp_generate_pic(gender, uid)
            if gen_path:
                picked = {"path": gen_path, "reason": "generated"}
                log(f"  dp: generated a DP for {name} ({uid})")
            else:
                status = _dp_folder_status()
                if status["male"] + status["female"] == 0:
                    log("  dp: no DP pics in dp_pics/ and generation "
                        "failed — skipping DP")
                    return "no-pics"
                log(f"  dp: no unused DP pic for {gender or 'unknown gender'} "
                    f"and generation failed — skipping DP for {name}")
                return "no-pic"
        res = {"ok": False, "detail": "not attempted"}
        for _attempt in range(2):
            res = _dp_apply_on_page(page, picked["path"])
            if res["ok"]:
                break
            if _attempt == 0:
                log(f"  dp: apply attempt 1 failed for {name} ({uid}) — {res['detail']}; retrying once")
        if res["ok"]:
            used.add(picked["path"])
            _dp_record_used(picked["path"])
            _dp_record_done(name, uid, os.path.basename(picked["path"]))
            ui(f"  [DP] {name}: {_c('32', 'applied')}")
            log(f"  dp: applied {os.path.basename(picked['path'])} to {name} ({uid})")
            return "applied"
        log(f"  dp: apply failed for {name} ({uid}) — {res['detail']}")
        return "failed"
    except Exception as e:
        log(f"  dp: exception for {name} ({uid}) — {str(e)[:100]}")
        return "failed"


def _dp_before_review(page, name, uid):
    try:
        if not _dp_goto_profile(page, uid):
            log(f"  dp: profile page did not load for {name} ({uid}) — skipping DP")
            return "failed"
        human_pause(1.0, 2.0)
        if page_has_gate(page):
            log(f"  dp: gate on {name} ({uid}) profile — skipping DP and review")
            return "gated"
        if not _dp_is_logged_in(page):
            log(f"  dp: {name} ({uid}) not logged in — skipping DP (review will say so)")
            return "failed"
        detected = _dp_detect_profile_name(page)
        use_name = detected or name
        if detected and detected != name:
            log(f"  dp: detected name {detected!r} for {uid} (file name was {name!r})")
        gender = _load_id_gender(uid)
        if gender in ("male", "female"):
            log(f"  dp: gender from saved record: {gender} for {uid}")
        else:
            gender = _dp_detect_gender_about(page, uid)
            if gender not in ("male", "female"):
                first = (use_name or "").split(" ")[0]
                g = gender_from_first_name(first)
                gender = "male" if g == "M" else ("female" if g == "F" else "")
            else:
                log(f"  dp: gender from About page: {gender} for {uid}")
        if not _dp_goto_profile(page, uid):
            log(f"  dp: profile page did not reload after About read for {uid} — skipping DP")
            return "failed"
        human_pause(0.5, 1.0)
        note = _dp_try_apply(page, use_name, uid, gender)
        if note == "failed" and page_has_gate(page):
            log(f"  dp: gate after DP apply for {name} ({uid}) — skipping review")
            return "gated"
        return note
    except Exception as e:
        log(f"  dp: exception for {name} ({uid}) — {str(e)[:100]}")
        return "failed"


def get_job_choice():
    _ui_menu("MODE", [
        ("Mode 1", "Create IDs", ""),
        ("Mode 2", "FB Feedback", ""),
        ("Mode 3", "Create Outlook emails", ""),
        ("Mode 4", "Graph API (Pages)", ""),
        ("Mode 5", "Cookie Extract", ""),
        
    ])
    choice = _ui_prompt("1/2/3/4/5", "1")
    if choice == "2":
        return "reviews"
    if choice == "3":
        return "outlook"
    if choice == "4":
        return "graph"
    if choice == "5":
        return "cookie"
    return "create"


def resolve_job():
    env = os.environ.get("FB_JOB", "").strip().lower()
    if env in ("create", "reviews", "outlook", "graph", "cookie"):
        log(f"  job: {env} (from FB_JOB)")
        _ui_crumb_add("Mode", _JOB_DISPLAY[env])
        return env
    if env:
        log(f"  FB_JOB={env!r} not recognised (want create|reviews|outlook|graph|cookie); using default")
    try:
        if sys.stdin.isatty():
            _job = get_job_choice()
            _ui_crumb_add("Mode", _JOB_DISPLAY[_job])
            return _job
    except Exception:
        pass
    _ui_crumb_add("Mode", _JOB_DISPLAY["create"])
    return "create"


HTTP_SERVERS = [
    "m.facebook.com",
    "mbasic.facebook.com",
    "touch.facebook.com",
    "free.facebook.com",
    "m.alpha.facebook.com",
    "m.beta.facebook.com",
    "x.facebook.com",
    "limited.facebook.com",
    "iphone.facebook.com",
    "d.facebook.com",
]

_HTTP_DYN_FALLBACK = "1Z3pawlEnwm8_Bg9ppoW5UdE4a2i5U4e0C86u7E39x60zU3ex608ewk9E4W0pKq0FE6S0x81vohw73wGwcq1GwqU2YwbK0oi0zE1jU1soG0hi0Lo6-0Co1kU1UU3jwGwbu"


def _http_token(pattern, html):
    m = re.search(pattern, html)
    return m.group(1) if m else None


def _http_impersonate_for_ua(ua):
    m = re.search(r"Chrome/(\d+)\.", ua or "")
    if not m:
        return "chrome150"
    major = int(m.group(1))
    _targets = [(150, "chrome150"), (146, "chrome146"),
                (145, "chrome145"), (142, "chrome142"),
                (136, "chrome136"), (133, "chrome133a"),
                (131, "chrome131"), (124, "chrome124"),
                (123, "chrome123"), (120, "chrome120"),
                (119, "chrome119"), (116, "chrome116"),
                (110, "chrome110"), (107, "chrome107"),
                (104, "chrome104"), (101, "chrome101"),
                (100, "chrome100"), (99, "chrome99")]
    for _major, _target in _targets:
        if major >= _major:
            return _target
    return "chrome99"


def _storage_state_from_cookies(cookies):
    now = int(time.time())
    return {"cookies": [
        {"name": k, "value": v, "domain": ".facebook.com", "path": "/",
         "expires": now + 365 * 24 * 3600, "httpOnly": False,
         "secure": True, "sameSite": "Lax"}
        for k, v in cookies.items()], "origins": []}


def http_run_candidate(idx, ident, number, fb_password=None):
    first, last, gender, day, month, year = ident
    candidate_password = fb_password if fb_password else _password_for_candidate(idx)
    if first.strip().lower() in BLOCKED_NAMES:
        log(f"  RESULT {idx}: uid=None note=blocked-name ({first})")
        return None, "blocked-name"
    gender = resolve_gender(first, gender)
    ident = (first, last, gender, day, month, year)
    name = f"{first} {last}"
    log(f"=== candidate {idx}: {name} ({gender}) [HTTP] ===")
    device = make_device_profile(idx)
    set_pace_for_id(idx)
    log(f"  device: viewport={device['viewport']['width']}x{device['viewport']['height']} mobile={device['is_mobile']} locale={device['locale']} tz={device['timezone_id']}")
    server = HTTP_SERVERS[idx % len(HTTP_SERVERS)]
    log(f"  http: server {server} (rotation {idx % len(HTTP_SERVERS) + 1}/{len(HTTP_SERVERS)})")
    try:
        from curl_cffi import requests as _crequests
    except Exception as e:
        log(f"  RESULT {idx}: uid=None note=http-no-curl-cffi ({str(e)[:80]})")
        return None, "http-no-curl-cffi"
    ua = device["user_agent"]
    try:
        session = _crequests.Session(impersonate=_http_impersonate_for_ua(ua))
    except Exception:
        session = _crequests.Session()
    vp = device["viewport"]
    session.cookies.update({"m_pixel_ratio": "1",
                            "wd": f"{vp['width']}x{vp['height']}"})
    locale = device["locale"].replace("-", "_")
    base_headers = {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "accept-language": f"{locale},en-US,en;q=0.9",
        "upgrade-insecure-requests": "1",
        "user-agent": ua,
    }
    human_pause(2, 5)
    try:
        html = session.get(f"https://{server}/reg",
                           headers=base_headers, timeout=30).text
    except Exception as e:
        log(f"  RESULT {idx}: uid=None note=http-get-failed ({str(e)[:80]})")
        return None, "http-get-failed"
    tokens = {
        "ccp": _http_token(r'name="ccp" value="([^"]+)"', html),
        "lsd": _http_token(r'name="lsd" value="([^"]+)"', html),
        "jazoest": _http_token(r'name="jazoest" value="([^"]+)"', html),
        "reg_instance": _http_token(r'name="reg_instance" value="([^"]+)"', html),
        "reg_impression_id": _http_token(r'name="reg_impression_id" value="([^"]+)"', html),
        "ns": _http_token(r'name="ns" value="([^"]+)"', html),
        "logger_id": _http_token(r'name="logger_id" value="([^"]+)"', html),
        "encrypted_token": _http_token(r'"encrypted"\s*:\s*"([^"]+)"', html),
        "fb_dtsg": _http_token(r'"dtsg"\s*:\s*\{\s*"token"\s*:\s*"([^"]+)"', html),
        "privacy_token": _http_token(r'privacy_mutation_token=([^&]+)', html),
    }
    missing = [k for k, v in tokens.items() if not v]
    if missing:
        log(f"  RESULT {idx}: uid=None note=http-tokens-missing ({','.join(missing)})")
        return None, "http-tokens-missing"
    tokens["privacy_token"] = tokens["privacy_token"].replace("%3D", "=")
    dyn = (_http_token(r'"__dyn"\s*:\s*"([^"]+)"', html)
           or _http_token(r'__dyn=([^&"]+)', html)
           or _HTTP_DYN_FALLBACK)
    human_pause(3, 8)
    human_pause(5, 15)
    post_headers = dict(base_headers)
    post_headers.update({
        "accept": "*/*",
        "content-type": "application/x-www-form-urlencoded",
        "origin": f"https://{server}",
        "referer": f"https://{server}/reg?soft=hjk",
        "x-fb-lsd": tokens["lsd"],
        "x-requested-with": "XMLHttpRequest",
        "x-response-format": "JSONStream",
    })
    post_headers.pop("upgrade-insecure-requests", None)
    params = {
        "privacy_mutation_token": tokens["privacy_token"],
        "multi_step_form": "1",
        "skip_suma": "0",
        "shouldForceMTouch": "1",
    }
    sex = "1" if gender == "F" else "2"
    data = {
        "ccp": tokens["ccp"],
        "reg_instance": tokens["reg_instance"],
        "submission_request": "true",
        "helper": "",
        "reg_impression_id": tokens["reg_impression_id"],
        "ns": tokens["ns"],
        "zero_header_af_client": "",
        "app_id": "",
        "logger_id": tokens["logger_id"],
        "field_names[0]": "firstname",
        "firstname": first,
        "lastname": last,
        "field_names[1]": "birthday_wrapper",
        "birthday_day": str(day),
        "birthday_month": str(month),
        "birthday_year": str(year),
        "age_step_input": "",
        "did_use_age": "false",
        "field_names[2]": "reg_email__",
        "reg_email__": number,
        "field_names[3]": "sex",
        "sex": sex,
        "preferred_pronoun": "",
        "custom_gender": "",
        "field_names[4]": "reg_passwd__",
        "name_suggest_elig": "false",
        "was_shown_name_suggestions": "false",
        "did_use_suggested_name": "false",
        "use_custom_gender": "false",
        "guid": "",
        "pre_form_step": "",
        "encpass": f"#PWD_BROWSER:0:{int(time.time())}:{candidate_password}",
        "fb_dtsg": tokens["fb_dtsg"],
        "jazoest": tokens["jazoest"],
        "lsd": tokens["lsd"],
        "__dyn": dyn,
        "__csr": "",
        "__hsdp": "",
        "__hblp": "",
        "__sjsp": "",
        "__req": "r",
        "__fmt": "1",
        "__a": tokens["encrypted_token"],
        "__user": "0",
    }
    try:
        r2 = session.post(f"https://{server}/reg/submit/", params=params,
                          headers=post_headers, data=data, timeout=30)
        response_text = r2.text
    except Exception as e:
        log(f"  RESULT {idx}: uid=None note=http-post-failed ({str(e)[:80]})")
        return None, "http-post-failed"
    try:
        cookies = session.cookies.get_dict()
    except Exception:
        cookies = {}
    if cookies and any(k in cookies for k in ("c_user", "xs")):
        uid = cookies.get("c_user", "")
        storage_state = _storage_state_from_cookies(cookies)
        _save_created_id(name, number, uid, device, storage_state, "http", server,
                         password=candidate_password, gender=gender)
        log(f"  RESULT {idx}: uid={uid} note=created-nv svc=http domain={server}")
        log("  HTTP result is NOT verified: c_user/xs cookies only — "
            "no profile-open check, no OTP; treat as needs-code, not success")
        return uid, "created-nv"
    debug = "Unknown Error"
    try:
        if "for (;;);" in response_text:
            err_data = json.loads(response_text.split("for (;;);", 1)[1])
        else:
            err_data = json.loads(response_text)
        debug = str(err_data)[:150]
    except Exception:
        debug = response_text.replace("\n", " ")[:300]
    log(f"  RESULT {idx}: uid=None note=http-failed ({debug[:80]})")
    return None, "http-failed"


def get_engine_choice():
    _ui_menu("ENGINE", [
        ("1", "Browser", ""),
        ("2", "HTTP", ""),
    ])
    choice = _ui_prompt("1/2", "1")
    return "http" if choice == "2" else "browser"


def resolve_engine():
    env = os.environ.get("FB_ENGINE", "").strip().lower()
    if env in ("browser", "http"):
        log(f"  engine: {env} (from FB_ENGINE)")
        _ui_crumb_add("Engine", _ENGINE_DISPLAY[env])
        return env
    if env:
        log(f"  FB_ENGINE={env!r} not recognised (want browser|http); using default")
    try:
        if sys.stdin.isatty():
            _engine = get_engine_choice()
            _ui_crumb_add("Engine", _ENGINE_DISPLAY[_engine])
            return _engine
    except Exception:
        pass
    _ui_crumb_add("Engine", _ENGINE_DISPLAY["browser"])
    return "browser"


def get_password_choice():
    _ui_menu("PASSWORD", [
        ("1", "Generated", ""),
        ("2", "Custom", ""),
    ])
    choice = _ui_prompt("1/2", "1")
    if choice == "2":
        return "custom"
    return "generated"


def _ask_custom_password_now():
    if os.environ.get("FB_ID_PASSWORD", "").strip():
        return True
    return _prompt_custom_password() is not None


def resolve_password_mode():
    env = os.environ.get("FB_PASSWORD_MODE", "").strip().lower()
    if env in ("generated", "custom"):
        if env == "custom" and not _ask_custom_password_now():
            log("  custom password: no terminal to ask on — falling back to Generated")
            _ui_crumb_add("Password", _PASSWORD_DISPLAY["generated"])
            return "generated"
        log(f"  password mode: {env} (from FB_PASSWORD_MODE)")
        _ui_crumb_add("Password", _PASSWORD_DISPLAY[env])
        return env
    if env:
        log(f"  FB_PASSWORD_MODE={env!r} not recognised (want generated|custom); using default")
    try:
        if sys.stdin.isatty():
            _mode = get_password_choice()
            if _mode == "custom" and not _ask_custom_password_now():
                log("  custom password: no terminal to ask on — falling back to Generated")
                _ui_crumb_add("Password", _PASSWORD_DISPLAY["generated"])
                return "generated"
            _ui_crumb_add("Password", _PASSWORD_DISPLAY[_mode])
            return _mode
    except Exception:
        pass
    _ui_crumb_add("Password", _PASSWORD_DISPLAY["generated"])
    return "generated"


def get_2fa_choice():
    _ui_menu("2FA", [
        ("1", "Enable", ""),
        ("2", "Disable", ""),
    ])
    choice = _ui_prompt("1/2", "2")
    if choice == "1":
        return "enable"
    return "disable"


def resolve_2fa_mode():
    env = os.environ.get("FB_2FA", "").strip().lower()
    if env in ("enable", "disable"):
        log(f"  2FA mode: {env} (from FB_2FA)")
        _ui_crumb_add("2FA", _2FA_DISPLAY[env])
        return env
    if env:
        log(f"  FB_2FA={env!r} not recognised (want enable|disable); using default")
    try:
        if sys.stdin.isatty():
            _mode = get_2fa_choice()
            _ui_crumb_add("2FA", _2FA_DISPLAY[_mode])
            return _mode
    except Exception:
        pass
    _ui_crumb_add("2FA", _2FA_DISPLAY["disable"])
    return "disable"


def get_gender_choice():
    _ui_menu("GENDER", [
        ("1", "Male", ""),
        ("2", "Female", ""),
        ("3", "Random", ""),
    ])
    choice = _ui_prompt("1/2/3", "3")
    if choice == "1":
        return "male"
    if choice == "2":
        return "female"
    return "random"


def resolve_gender_mode():
    env = os.environ.get("FB_GENDER", "").strip().lower()
    if env in ("male", "female", "random"):
        log(f"  Gender mode: {env} (from FB_GENDER)")
        _ui_crumb_add("Gender", _GENDER_DISPLAY[env])
        return env
    if env:
        log(f"  FB_GENDER={env!r} not recognised (want male|female|random); using default")
    try:
        if sys.stdin.isatty():
            _mode = get_gender_choice()
            _ui_crumb_add("Gender", _GENDER_DISPLAY[_mode])
            return _mode
    except Exception:
        pass
    _ui_crumb_add("Gender", _GENDER_DISPLAY["random"])
    return "random"


def get_page_create_choice():
    _ui_menu("PAGE", [
        ("1", "ID only", ""),
        ("2", "ID + Page", ""),
    ])
    choice = _ui_prompt("1/2", "1")
    if choice == "2":
        return "id+page"
    return "id_only"


def resolve_page_create_mode():
    env = os.environ.get("FB_PAGE_CREATE", "").strip().lower()
    if env in ("id+page", "page"):
        log("  Page creation: id+page (from FB_PAGE_CREATE)")
        _ui_crumb_add("Page", _PAGE_DISPLAY["id+page"])
        return "id+page"
    if env in ("id", "id_only", "id-only"):
        log("  Page creation: id only (from FB_PAGE_CREATE)")
        _ui_crumb_add("Page", _PAGE_DISPLAY["id_only"])
        return "id_only"
    if env:
        log(f"  FB_PAGE_CREATE={env!r} not recognised (want id+page|id_only); using default")
    try:
        if sys.stdin.isatty():
            _mode = get_page_create_choice()
            _ui_crumb_add("Page", _PAGE_DISPLAY[_mode])
            return _mode
    except Exception:
        pass
    _ui_crumb_add("Page", _PAGE_DISPLAY["id_only"])
    return "id_only"


def _ask_apply_dp_after_create():
    env = os.environ.get("FB_DP_AFTER_CREATE", "").strip().lower()
    if env in ("y", "n"):
        return env == "y"
    if env:
        log(f"  FB_DP_AFTER_CREATE={env!r} not recognised (want y|n); using default")
    try:
        if sys.stdin.isatty():
            ui()
            ui(f"  {_c('32', '●')} Apply DPs to these IDs now? (y/n) [n]")
            ans = _ui_prompt("y/n", "n")
            if ans:
                return ans.strip().lower().startswith("y")
    except Exception:
        pass
    return False


GRAPH_API_VERSION = "21.0"
GRAPH_API_BASE = "https://graph.facebook.com/v" + GRAPH_API_VERSION + "/"
_GRAPH_ACTION_DISPLAY = {"post": "Post to Page", "comment": "Comment on a post",
                         "message": "Reply to Messenger"}


def _graph_token():
    env = os.environ.get("FB_GRAPH_TOKEN", "").strip()
    if env:
        return env
    _ensure_input_file(GRAPH_TOKEN_FILE, _GRAPH_TOKEN_HEADER)
    try:
        for line in GRAPH_TOKEN_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    except Exception:
        pass
    return ""


def _graph_page_id():
    env = os.environ.get("FB_GRAPH_PAGE_ID", "").strip()
    if env:
        return env
    _ensure_input_file(GRAPH_PAGE_FILE, _GRAPH_PAGE_HEADER)
    try:
        for line in GRAPH_PAGE_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    except Exception:
        pass
    return ""


def _graph_call(token, method, path, params=None, json_body=None):
    q = {"access_token": token}
    body = None
    headers = {}
    if method == "GET":
        q.update(params or {})
    elif json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    else:
        body = urllib.parse.urlencode(params or {}).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    url = GRAPH_API_BASE + path.lstrip("/") + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return False, "HTTP {}".format(e.code)
        err = data.get("error", {}) if isinstance(data, dict) else {}
        msg = err.get("message") if isinstance(err, dict) else None
        return False, str(msg or ("HTTP {}".format(e.code)))
    except Exception as e:
        return False, "{}: {}".format(type(e).__name__, e)
    if isinstance(data, dict) and "error" in data:
        err = data.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else None
        return False, str(msg or "Graph API error")
    if not isinstance(data, dict):
        return False, "Graph API returned a non-object response"
    return True, data


def _graph_verify_page(page_id, token):
    ok, data = _graph_call(token, "GET", page_id, params={"fields": "id,name"})
    if not ok:
        return False, data
    return True, data.get("name") or page_id


def _graph_post_to_page(page_id, token, message):
    ok, data = _graph_call(token, "POST", "{}/feed".format(page_id),
                           params={"message": message})
    if not ok:
        return False, data
    return True, data.get("id") or ""


def _graph_comment_on_post(post_id, token, message):
    ok, data = _graph_call(token, "POST", "{}/comments".format(post_id),
                           params={"message": message})
    if not ok:
        return False, data
    return True, data.get("id") or ""


def _graph_list_posts(page_id, token, limit=5):
    ok, data = _graph_call(token, "GET", "{}/posts".format(page_id),
                           params={"fields": "id,message,created_time",
                                   "limit": str(limit)})
    if not ok:
        return False, data
    return True, data.get("data") or []


def _graph_send_message(page_id, token, recipient_id, text):
    ok, data = _graph_call(token, "POST", "{}/messages".format(page_id),
                           json_body={"recipient": {"id": recipient_id},
                                      "message": {"text": text}})
    if not ok:
        return False, data
    return True, data.get("message_id") or ""


def get_graph_action_choice():
    _ui_menu("GRAPH API", [
        ("1", "Post to Page", ""),
        ("2", "Comment on a post", ""),
        ("3", "Reply to Messenger", ""),
    ])
    choice = _ui_prompt("1/2/3", "1")
    if choice == "2":
        return "comment"
    if choice == "3":
        return "message"
    return "post"


def resolve_graph_action():
    env = os.environ.get("FB_GRAPH_ACTION", "").strip().lower()
    if env in ("post", "comment", "message"):
        log(f"  graph action: {env} (from FB_GRAPH_ACTION)")
        _ui_crumb_add("Graph", _GRAPH_ACTION_DISPLAY[env])
        return env
    if env:
        log(f"  FB_GRAPH_ACTION={env!r} not recognised (want post|comment|message); using default")
    try:
        if sys.stdin.isatty():
            _act = get_graph_action_choice()
            _ui_crumb_add("Graph", _GRAPH_ACTION_DISPLAY[_act])
            return _act
    except Exception:
        pass
    _ui_crumb_add("Graph", _GRAPH_ACTION_DISPLAY["post"])
    return "post"


def run_graph_mode():
    token = _graph_token()
    if not token:
        ui("  Graph API: no Page access token — put it in graph_token.txt (one line) and run again")
        return
    page_id = _graph_page_id()
    if not page_id:
        ui("  Graph API: no Page ID — put it in graph_page_id.txt (one line) and run again")
        return
    ok, name_or_err = _graph_verify_page(page_id, token)
    if not ok:
        ui("  Graph API: token/Page check failed — {}".format(name_or_err))
        return
    ui("  Graph API: connected as {} (Page {})".format(name_or_err, page_id))
    action = resolve_graph_action()
    if action == "post":
        text = os.environ.get("FB_GRAPH_TEXT", "").strip()
        if not text:
            try:
                text = input("  › post text: ").strip()
            except Exception:
                text = ""
        if not text:
            ui("  Graph API: no post text given — nothing posted")
            return
        ok, pid = _graph_post_to_page(page_id, token, text)
        if ok:
            ui("  Graph API: posted (id {})".format(pid))
        else:
            ui("  Graph API: post failed — {}".format(pid))
        return
    if action == "comment":
        post_id = os.environ.get("FB_GRAPH_POST_ID", "").strip()
        if not post_id:
            ok, posts = _graph_list_posts(page_id, token, limit=5)
            if not ok:
                ui("  Graph API: could not list posts — {}".format(posts))
                return
            if not posts:
                ui("  Graph API: no posts on this Page yet — nothing to comment on")
                return
            for i, p in enumerate(posts, 1):
                msg = (p.get("message") or "")[:60].replace("\n", " ")
                ui("  [{}] {} — {}".format(i, p.get("id", ""), msg))
            try:
                pick = input("  › comment on which post (1-{}): ".format(len(posts))).strip()
                idx = int(pick) - 1
                if idx < 0 or idx >= len(posts):
                    raise ValueError("out of range")
                post_id = posts[idx].get("id", "")
            except Exception:
                ui("  Graph API: no post picked — nothing commented")
                return
        text = os.environ.get("FB_GRAPH_TEXT", "").strip()
        if not text:
            try:
                text = input("  › comment text: ").strip()
            except Exception:
                text = ""
        if not text:
            ui("  Graph API: no comment text given — nothing commented")
            return
        ok, cid = _graph_comment_on_post(post_id, token, text)
        if ok:
            ui("  Graph API: commented (id {})".format(cid))
        else:
            ui("  Graph API: comment failed — {}".format(cid))
        return
    recipient = os.environ.get("FB_GRAPH_RECIPIENT_ID", "").strip()
    if not recipient:
        try:
            recipient = input("  › recipient PSID: ").strip()
        except Exception:
            recipient = ""
    if not recipient:
        ui("  Graph API: no recipient given — nothing sent")
        return
    text = os.environ.get("FB_GRAPH_TEXT", "").strip()
    if not text:
        try:
            text = input("  › message text: ").strip()
        except Exception:
            text = ""
    if not text:
        ui("  Graph API: no message text given — nothing sent")
        return
    ok, mid = _graph_send_message(page_id, token, recipient, text)
    if ok:
        ui("  Graph API: message sent (id {})".format(mid))
    else:
        ui("  Graph API: message failed — {}".format(mid))


def main():
    global LAPTOP_BROWSER, HEADED, CONTACT_METHOD, _USED_IDENTITY_KEYS, PASSWORD_MODE, _USED_PASSWORDS, TWO_FA_MODE, GENDER_MODE, PAGE_CREATE_MODE, MAILGUN_API_KEY
    _anti_tamper_check()
    _enable_vt()
    _clear_log()
    _act = handle_activate_cli(sys.argv[1:])
    if _act is not None:
        sys.exit(_act)
    _licence_expiry = check_license_or_exit()
    ensure_all_input_files()
    print_animated_banner()
    _start_banner_blink()
    _job = resolve_job()
    if _job == "reviews":
        run_reviews_mode()
        return
    if _job == "outlook":
        run_outlook_mode()
        return
    if _job == "graph":
        run_graph_mode()
        return
    if _job == "cookie":
        run_cookie_mode()
        return
    TWO_FA_MODE = resolve_2fa_mode()
    PAGE_CREATE_MODE = resolve_page_create_mode()
    CONTACT_METHOD = resolve_contact_method()
    resolve_country()
    GENDER_MODE = resolve_gender_mode()
    resolve_location_country()
    ENGINE = "browser"
    if CONTACT_METHOD == "numbers":
        ENGINE = resolve_engine()
        log(f"  engine: {ENGINE}")
    _USED_IDENTITY_KEYS = set()
    _USED_PASSWORDS = set(done_passwords())
    start_idx = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    use_file = (CONTACT_METHOD in ("numbers", "emails")) or LOCAL_MODE
    entries = None
    emails_inline = False
    file_name = EMAILS_FILE.name if CONTACT_METHOD == "emails" else PHONE_NUMBERS_FILE.name
    if CONTACT_METHOD == "emails":
        entries = load_emails()
        if not entries:
            emails_inline = True
            use_file = False
            HEADED = True
    if use_file:
        log(f"[DRIVER START v{DRIVER_VERSION}] FILE MODE — {file_name}, "
            f"contact={CONTACT_METHOD} "
            "(versioned Chrome + Stealth cloak, "
            "per-ID profile + per-ID device)")
        if CONTACT_METHOD != "emails":
            entries = load_phone_numbers()
        if not entries:
            try:
                input("Press Enter to close...")
            except Exception:
                pass
            return
        if LOCAL_MODE:
            LAPTOP_BROWSER = get_browser_choice()
            log(f"  {file_name}: {len(entries)} entries; "
                f"browser: {LAPTOP_BROWSER}")
        else:
            log(f"  {file_name}: {len(entries)} entries")
        if CONTACT_METHOD not in ("numbers", "emails"):
            log(f"  note: {file_name} is only the count here — "
                f"the numbers are NOT used as contacts in "
                f"{CONTACT_METHOD} mode")
    else:
        if emails_inline:
            log(f"[DRIVER START v{DRIVER_VERSION}] EMAILS INLINE — Outlook created per ID, continuous until Ctrl+C "
                "(versioned Chrome + Stealth cloak, "
                "per-ID profile + per-ID device)")
            log("  emails.txt is empty/missing — creating Outlook emails inline, one per ID (saved to outlook_accounts.txt)")
            if LOCAL_MODE:
                LAPTOP_BROWSER = get_browser_choice()
                log(f"  browser: {LAPTOP_BROWSER}")
        else:
            log(f"[DRIVER START v{DRIVER_VERSION}] CONTINUOUS, no ID limit — stop with Ctrl+C "
                f"(contact={CONTACT_METHOD}, versioned Chrome + Stealth cloak, "
                "per-ID profile + per-ID device)")
    PASSWORD_MODE = resolve_password_mode()
    already = done_uids()
    already_names = done_names()
    already_contacts = done_contacts()
    used_names = set(already_names)
    log("  --- run config ---")
    log(f"  job=create-ids contact={CONTACT_METHOD} engine={ENGINE} "
        f"headed={HEADED} laptop={LOCAL_MODE}")
    log(f"  UA=real-chrome({_real_chrome_version() or 'unreadable'}) "
        f"seed=per-ID gap=60-180s profiles=per-ID (never shared)")
    if PLAIN_MODE:
        log("  plain mode: init scripts OFF — stealth/trace/spoof skipped (FB_PLAIN_MODE=1)")
    else:
        log("  plain mode: OFF — init scripts applied (stealth/trace/spoof)")
    log(f"  names country: {SELECTED_COUNTRY} ({_COUNTRIES[SELECTED_COUNTRY]}) — "
        f"names: generative ({_name_space_size()} combinations; "
        f"{len(used_names)} already used)")
    log(f"  location country: {LOCATION_COUNTRY} ({_COUNTRIES[LOCATION_COUNTRY]}) — "
        f"locale/timezone + geolocation from {LOCATION_COUNTRY}")
    if use_file:
        log(f"  file={file_name} entries={len(entries)}")
    if emails_inline:
        log("  emails source: inline Outlook (emails.txt empty/missing)")
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    _n, _freed, _failed = clean_old_win_profiles()
    if _n:
        log(f"  cleaned {_n} old Chrome working profiles, "
            f"freed {_fmt_mb(_freed)}")
    if _failed:
        log(f"  WARNING: {_failed} old working profile(s) could not be "
            f"deleted at startup — candidates will still launch on "
            f"fresh unique dirs (never on a stale one)")
    _sc, _st = saved_profiles_report()
    log(f"  saved profiles: {_sc}, total size: {_fmt_mb(_st)} "
        f"(each profile is only a few KB — the login, not the cache)")

    api_key = load_api_key() if CONTACT_METHOD == "tmailor" else None
    if CONTACT_METHOD == "mailgun":
        try:
            MAILGUN_API_KEY = load_mailgun_api_key()
        except RuntimeError as e:
            ui(_c("31", f"  {e}"))
            ui("  Save the key to ~/.mailgun_api_key (or set MAILGUN_API_KEY), then run again.")
            return
    log(f"  already created: {len(already)} IDs in {OUT_FILE.name} "
        f"({len(already_names)} names, {len(already_contacts)} contacts)")

    _ui_screen()

    from playwright.sync_api import sync_playwright
    successful = 0
    failed = 0
    error = 0
    tried = 0
    try:
        with sync_playwright() as p:
            browser = None
            if not HEADED and ENGINE == "browser" and LOCAL_MODE:
                browser = p.chromium.launch(
                    channel="chrome",
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"] + STEALTH_ARGS,
                )
                log("launched system Chrome via channel='chrome' (headless)")
            elif not HEADED and ENGINE == "browser":
                log("headless mode — one browser per candidate "
                    "(own Chrome version each)")
            elif LOCAL_MODE:
                log("LOCAL MODE — the browser opens directly on this screen "
                    "(laptop); a fresh window opens per candidate")
            else:
                log("HEADED (visible) mode — a fresh Chrome window opens "
                    "per candidate on DISPLAY=:99")
            def _ensure_headless_browser():
                nonlocal browser
                _ensure_headless_browser.calls = getattr(_ensure_headless_browser, "calls", 0) + 1
                _rotate = (_ensure_headless_browser.calls % 10 == 0)
                if _rotate and browser is not None:
                    try:
                        if browser.is_connected():
                            browser.close()
                    except Exception:
                        pass
                    browser = None
                    log("  headless browser rotated after 10 candidates (fresh fingerprint)")
                if browser is not None:
                    try:
                        if browser.is_connected():
                            return browser
                    except Exception:
                        pass
                if browser is None and not _rotate:
                    return None
                log("  headless browser died — relaunching once" if not _rotate else "  headless browser relaunching after rotation")
                try:
                    browser = p.chromium.launch(
                        channel="chrome",
                        headless=True,
                        args=["--no-sandbox", "--disable-dev-shm-usage"] + STEALTH_ARGS,
                    )
                    log("  headless browser relaunched")
                    return browser
                except Exception as e:
                    log(f"  headless browser relaunch failed: {e}")
                    return None

            def _tally(uid, note, name, idx, contact=None):
                nonlocal successful, failed, error
                cls = _classify_create_outcome(uid, note)
                if cls == "successful":
                    successful += 1
                elif cls == "failed":
                    failed += 1
                else:
                    error += 1
                _STATUS["checked"] += 1
                _STATUS["successful"] = successful
                _STATUS["failed"] = failed
                _STATUS["error"] = error
                _ui_outcome(idx, name, uid, note, contact=contact)
                _show_status()

            if use_file:
                for pos, (entry_a, entry_b) in enumerate(entries, start=1):
                    if pos < start_idx:
                        continue
                    idx = pos
                    if CONTACT_METHOD in ("numbers", "emails") and entry_a in already_contacts:
                        log(f"  (list entry #{pos}: {entry_a} already has an ID — skipping)")
                        _STATUS["skipped"] += 1
                        _clear_status_line()
                        ui(f"  [{pos}] {entry_a} — {_c('36', 'SKIPPED (already has an ID)')}")
                        _show_status()
                        continue
                    ident = generate_identity(idx, used_names)
                    if ident is None:
                        log(f"  generated-name space exhausted for "
                            f"{SELECTED_COUNTRY} "
                            f"({_name_space_size()} combinations tried) — "
                            f"stopping the run (no identity reused)")
                        break
                    name = f"{ident[0]} {ident[1]}"
                    if CONTACT_METHOD == "numbers":
                        log(f"  (list entry #{pos}: number {entry_a}, "
                            f"identity {name})")
                    elif CONTACT_METHOD == "emails":
                        log(f"  (list entry #{pos}: email {entry_a}, "
                            f"identity {name})")
                    else:
                        log(f"  (list entry #{pos} (count only), "
                            f"identity {name})")
                    tried += 1
                    _STATUS["idx"] = pos
                    _STATUS["total"] = len(entries)
                    candidate_password = _password_for_candidate(idx)
                    mg_email = mailgun_new_address() if CONTACT_METHOD == "mailgun" else None
                    contact = mg_email or (entry_a if CONTACT_METHOD in ("numbers", "emails") else None)
                    if ENGINE == "http" and CONTACT_METHOD == "numbers":
                        uid, note = http_run_candidate(idx, ident, number=entry_a,
                                                       fb_password=candidate_password)
                    else:
                        if not HEADED and LOCAL_MODE:
                            browser = _ensure_headless_browser()
                            if browser is None:
                                _tally(None, "headless-browser-dead", name, pos, contact=contact)
                                continue
                        if CONTACT_METHOD == "numbers":
                            uid, note = run_candidate(p if (HEADED or not LOCAL_MODE) else browser,
                                                      idx, ident, api_key,
                                                      number=entry_a, sms_url=entry_b,
                                                      fb_password=candidate_password)
                        elif CONTACT_METHOD == "emails":
                            uid, note = run_candidate(p if (HEADED or not LOCAL_MODE) else browser,
                                                      idx, ident, api_key,
                                                      email=entry_a,
                                                      email_password=entry_b,
                                                      fb_password=candidate_password)
                        else:
                            uid, note = run_candidate(p if (HEADED or not LOCAL_MODE) else browser,
                                                      idx, ident, api_key,
                                                      email=mg_email,
                                                      fb_password=candidate_password)
                    _tally(uid, note, name, pos, contact=contact)
                    if uid:
                        used_names.add((ident[0], ident[1]))
                log(f"DONE: {_run_summary(successful, failed, error)} from {file_name}; {_diversity_summary()}")
            else:
                idx = 0
                while True:
                    idx += 1
                    if idx < start_idx:
                        continue
                    ident = generate_identity(idx, used_names)
                    if ident is None:
                        log(f"  generated-name space exhausted for "
                            f"{SELECTED_COUNTRY} "
                            f"({_name_space_size()} combinations tried) — "
                            f"stopping the run (no identity reused)")
                        break
                    name = f"{ident[0]} {ident[1]}"
                    tried += 1
                    _STATUS["idx"] = idx
                    candidate_password = _password_for_candidate(idx)
                    mg_email = mailgun_new_address() if CONTACT_METHOD == "mailgun" else None
                    contact = mg_email
                    if emails_inline:
                        if not HEADED and LOCAL_MODE:
                            browser = _ensure_headless_browser()
                            if browser is None:
                                _tally(None, "headless-browser-dead", name, idx)
                                continue
                        email, email_password, _note = create_outlook_account(p if (HEADED or not LOCAL_MODE) else browser, idx, ident,
                                                                              password=candidate_password)
                        if not email:
                            _tally(None, "outlook-failed", name, idx)
                            continue
                        uid, note = run_candidate(p if (HEADED or not LOCAL_MODE) else browser,
                                                  idx, ident, api_key,
                                                  email=email,
                                                  email_password=email_password,
                                                  fb_password=candidate_password)
                        contact = email
                    else:
                        if not HEADED and LOCAL_MODE:
                            browser = _ensure_headless_browser()
                            if browser is None:
                                _tally(None, "headless-browser-dead", name, idx, contact=contact)
                                continue
                        uid, note = run_candidate(p if (HEADED or not LOCAL_MODE) else browser,
                                                  idx, ident, api_key,
                                                  email=mg_email,
                                                  fb_password=candidate_password)
                    _tally(uid, note, name, idx, contact=contact)
                    if uid:
                        used_names.add((ident[0], ident[1]))
            if browser is not None:
                browser.close()
    except TmailorCapHit:
        log("STOPPED: Tmailor daily cap hit (DailyCapReached / HTTP 429) — run stopped cleanly; "
            "wait for the daily reset before running Tmailor mode again")
        ui(_c("33", "  STOPPED: Tmailor daily cap hit (DailyCapReached / HTTP 429) — run stopped cleanly"))
        _close_visible_chrome()
    except KeyboardInterrupt:
        log("STOPPED by hand (Ctrl+C) — driver halted, no auto-restart")
        ui(_c("31", "  STOPPED by hand (Ctrl+C) — driver halted, no auto-restart"))
        _close_visible_chrome()
    log(f"LOOP DONE: {_run_summary(successful, failed, error)}, {len(done_uids())} total in {OUT_FILE.name}; {_diversity_summary()}")
    print_final_results(successful, failed, error)
    if successful > 0 and _ask_apply_dp_after_create():
        run_dp_only()


if __name__ == "__main__":
    if os.environ.get("FB_WORKER") == "1":
        _worker_main()
    else:
        try:
            main()
        finally:
            _clear_log()

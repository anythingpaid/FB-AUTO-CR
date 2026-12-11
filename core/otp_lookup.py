"""
OTP URL backup + lookup + two-step auto-OTP for FB-AUTO-CR (ported
from the FB-EC2-Creator driver).

Files (under the tool's base storage dir - same place the driver
keeps them):
  otp_urls_backup.txt  - auto-saved on every successful ID creation:
                         one "number|url" per line, deduped by the
                         number's last 10 digits.
  input_Numbers.txt    - the separate lookup file: paste "number|url"
                         lines here by hand. NEVER the daily create
                         file (Number_List.txt) - that file belongs to
                         the create flow and is not touched here.

LAZY ONLY: these files are read ONLY when a two-step code form
actually appears. Nothing checks them at startup, nothing creates
them at startup, and an empty or missing file is never an error -
the tool simply moves on to the manual path.
"""

import json
import os
import random
import re
import time

from core.human_behavior import human_click, human_pause, human_type
from core.path_manager import get_base_storage_dir
from ui.colors import CYAN, GREEN, RED, WHITE, YELLOW

OTP_URLS_BACKUP_FILE = os.path.join(get_base_storage_dir(),
                                    "otp_urls_backup.txt")
INPUT_NUMBERS_FILE = os.path.join(get_base_storage_dir(),
                                  "input_Numbers.txt")

_INPUT_NUMBERS_HEADER = (
    "# OTP lookup file - paste one 'number|url' per line.\n"
    "# Used ONLY when a two-step code form appears (backup file first,\n"
    "# then this file, matched by the number or its last digits).\n"
    "# This is NOT the daily create file (Number_List.txt).\n"
)


def _say(msg, color=CYAN):
    print(f"{color}[OTP] {msg}{WHITE}")


# ----------------------------------------------------------------------
# Number key + backup file + lookup
# ----------------------------------------------------------------------

def _otp_number_key(number):
    """Last-10-digits key, so +1..., 1... and plain 10-digit forms of
    the same number all match."""
    if not number:
        return ""
    digits = re.sub(r"\D", "", str(number))
    return digits[-10:] if len(digits) >= 10 else digits


def _otp_backup_save(number, sms_url):
    """Append 'number|url' to the backup file (deduped by number key).
    Called on successful ID creation only."""
    if not number or not sms_url:
        return
    try:
        _key = _otp_number_key(number)
        _lines = []
        if os.path.exists(OTP_URLS_BACKUP_FILE):
            with open(OTP_URLS_BACKUP_FILE, "r", encoding="utf-8",
                      errors="ignore") as f:
                _lines = [ln.rstrip("\n") for ln in f if ln.strip()]
        for _ln in _lines:
            _parts = _ln.split("|", 1)
            if _parts and _otp_number_key(_parts[0]) == _key:
                return
        with open(OTP_URLS_BACKUP_FILE, "a", encoding="utf-8") as f:
            f.write(f"{number}|{sms_url}\n")
    except Exception:
        pass


def _otp_read_file(path):
    """Read 'number|url' lines from a file. Missing file -> []."""
    if not path or not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            out = []
            for ln in f:
                ln = ln.strip()
                if not ln or ln.startswith("#"):
                    continue
                parts = re.split(r"[|,]", ln, maxsplit=1)
                if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                    out.append((parts[0].strip(), parts[1].strip()))
            return out
    except Exception:
        return []


def _otp_backup_lookup(number=None, last_digits=None):
    """Find the OTP URL for a number (or its last digits). Backup file
    first, then input_Numbers.txt. Returns the URL or None. An empty
    or missing file simply returns None - never an error."""
    _entries = _otp_read_file(OTP_URLS_BACKUP_FILE)
    _entries += _otp_read_file(INPUT_NUMBERS_FILE)
    _key = _otp_number_key(number) if number else ""
    _digits = re.sub(r"\D", "", str(last_digits)) if last_digits else ""
    for _num, _url in _entries:
        if _key and _otp_number_key(_num) == _key:
            return _url
    if _digits:
        for _num, _url in _entries:
            if _otp_number_key(_num).endswith(_digits):
                return _url
    return None


# ----------------------------------------------------------------------
# OTP fetch (requests-based, no page needed)
# ----------------------------------------------------------------------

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


def _sms_url_fresh(sms_url):
    """Cache-buster: the OTP URL must be fetched fresh every time."""
    try:
        from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse
        u = urlparse(sms_url)
        q = dict(parse_qsl(u.query, keep_blank_values=True))
        q["_t"] = str(int(time.time() * 1000))
        return urlunparse(u._replace(query=urlencode(q)))
    except Exception:
        sep = "&" if "?" in sms_url else "?"
        return "%s%s_t=%d" % (sms_url, sep, int(time.time() * 1000))


def _fetch_otp_from_url(sms_url, timeout=25, interval=1):
    """Poll the OTP URL for the 5-digit code. Returns the code or None."""
    import requests
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(_sms_url_fresh(sms_url), timeout=5,
                             headers={"Cache-Control": "no-cache",
                                      "Pragma": "no-cache"})
            text = r.text.strip()
            if text and not text.lower().startswith("no"):
                code = _extract_sms_code(text)
                if code:
                    return code
                m = re.search(r"\b\d{5}\b", text)
                if m:
                    return m.group(0)
        except Exception:
            pass
        time.sleep(interval)
    return None


# ----------------------------------------------------------------------
# Page helpers (two-step code form)
# ----------------------------------------------------------------------

_TWOFA_INPUT_SELECTORS = (
    'input[name="approvals_code"]',
    'input[name="2fa_code"]',
    'input[name="code"]',
    'input[inputmode="numeric"]',
    'input[aria-label*="code" i]',
    'input[aria-label*="Code" i]',
    'input[type="text"][maxlength="6"]',
)


def _confirm_state(page):
    """'needs-code' when a Confirmation-code field is on the page."""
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
        if page.locator('input[name="code"]').first.count() > 0:
            return "needs-code"
    except Exception:
        pass
    try:
        body = page.locator("body").inner_text(timeout=3000).lower()
        if "enter the confirmation code" in body:
            return "needs-code"
    except Exception:
        pass
    return "unknown"


def _two_step_last_digits(page):
    """The last digits of the number the code was sent to, as shown on
    the two-step page (e.g. 'ending in 1481'). Only a line that
    mentions ending in / sent to / texted / phone / mobile / number
    with a 4-digit group counts, else None."""
    try:
        body = page.locator("body").inner_text(timeout=4000)
    except Exception:
        return None
    for ln in (body or "").splitlines():
        low = ln.lower()
        if any(w in low for w in ("ending in", "sent to", "texted",
                                  "phone", "mobile", "number")):
            m = re.search(r"(?<!\d)(\d{4})(?!\d)", ln)
            if m:
                return m.group(1)
    return None


def _find_2fa_input(page):
    for sel in _TWOFA_INPUT_SELECTORS:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible(timeout=500):
                return loc
        except Exception:
            continue
    return None


def _find_continue_button(page):
    for name in ("Continue", "Submit", "Verify", "Confirm"):
        try:
            btn = page.get_by_role("button", name=name).first
            if btn.count() > 0 and btn.is_visible(timeout=500):
                return btn
        except Exception:
            continue
    for sel in ('button:has-text("Continue")',
                'button:has-text("Submit")',
                'button:has-text("Verify")',
                'button:has-text("Confirm")',
                'input[type="submit"]'):
        try:
            btn = page.locator(sel).first
            if btn.count() > 0 and btn.is_visible(timeout=500):
                return btn
        except Exception:
            continue
    return None


def _page_logged_in(page):
    """True when the page looks logged in: not on a login / two-step /
    checkpoint URL and no visible 'Log in' button."""
    try:
        url = (page.url or "").lower()
        if "/login" in url or "two_step" in url or "checkpoint" in url:
            return False
    except Exception:
        return False
    try:
        if page.get_by_role("button", name="Log in").first.count() > 0:
            return False
    except Exception:
        pass
    return True


def _page_has_gate(page):
    try:
        body = page.locator("body").inner_text(timeout=3000).lower()
    except Exception:
        return False
    return ("checkpoint" in body or "confirm that you're human" in body
            or "we need to verify" in body)


def _click_resend_twice(page):
    """Click the resend code button ONCE (triggers OTP delivery)."""
    human_pause(0.4, 1.0)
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
    for _ in range(10):
        for sel in resend_selectors:
            try:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible(timeout=100):
                    human_click(page, btn)
                    return 1
            except Exception:
                continue
        time.sleep(0.2)
    return 0


# ----------------------------------------------------------------------
# Two-step auto-OTP
# ----------------------------------------------------------------------

def two_step_auto_otp(page, contact=None):
    """Fetch the two-step code from the number's OTP URL and enter it.

    The URL comes from the backup file first (by the contact number),
    then from input_Numbers.txt (by the number or the last digits the
    page shows). No URL anywhere -> False, and the caller keeps the
    manual path. Returns True only when the code was entered, submitted
    AND the page left the two-step/checkpoint flow logged in."""
    sms_url = None
    if contact:
        sms_url = _otp_backup_lookup(number=contact)
    if not sms_url:
        digits = _two_step_last_digits(page)
        if digits:
            sms_url = _otp_backup_lookup(last_digits=digits)
    if not sms_url:
        return False
    code = _fetch_otp_from_url(sms_url, timeout=25)
    if not code:
        _click_resend_twice(page)
        code = _fetch_otp_from_url(sms_url, timeout=25)
    if not code:
        return False
    entered = False
    try:
        field = page.get_by_label("Confirmation code", exact=True).first
        if field.count() > 0 and field.is_visible(timeout=2000):
            human_type(field, code, make_typos=False)
            entered = True
    except Exception:
        pass
    if not entered:
        field = _find_2fa_input(page)
        if field is None:
            return False
        try:
            human_type(field, code, make_typos=False)
            entered = True
        except Exception:
            return False
    btn = _find_continue_button(page)
    if btn is not None:
        try:
            human_click(page, btn)
        except Exception:
            pass
    else:
        for name in ("Continue", "Submit", "Verify", "Confirm"):
            try:
                b = page.get_by_role("button", name=name).first
                if b.count() > 0:
                    human_click(page, b)
                    break
            except Exception:
                continue
    for _ in range(5):
        time.sleep(2)
        try:
            url = (page.url or "").lower()
        except Exception:
            url = ""
        if ("two_step" not in url and "checkpoint" not in url
                and _page_logged_in(page) and not _page_has_gate(page)):
            _say("two-step code entered - ID opened", GREEN)
            return True
    return False

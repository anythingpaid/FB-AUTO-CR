"""
Browser-based Facebook account registration using Playwright.

This module is STANDALONE - it does not modify or depend on the HTTP-based
create_task.py. It automates the Facebook signup form in a real browser
with human-like behavior (slow typing, random pauses).

Usage (standalone test):
    python -m automation.browser_register

Integration:
    Called from main.py when user selects "Browser" mode.
"""

import random
import time
import sys
import os
import threading

def _input_with_timeout(prompt, timeout=10):
    """Get input with timeout. Returns None on timeout."""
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

# Add project root to path for standalone execution
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from faker import Faker

try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

from ui.colors import GREEN, RED, WHITE, YELLOW, CYAN, LINE
from ui.display import print_lock
from ui.logo import logo
from core.counter import Counter
from core.human_behavior import (
    human_pause as _hb_pause,
    human_click as _hb_click,
    human_type as _hb_type,
    human_mouse_move as _hb_mouse_move,
    human_scroll as _hb_scroll,
)


PAGE_CREATE_MODE = "id_only"

AGE_RANGE = (18, 35)


def get_age_range_choice():
    """Ask the user which age range the IDs' birthdays must fall in."""
    print(f" {GREEN}[{RED}01{GREEN}] Age 18-35{WHITE}")
    print(f" {GREEN}[{RED}02{GREEN}] Age 35-50{WHITE}")
    print(f" {GREEN}[{RED}03{GREEN}] Random{WHITE}")
    choice = input(f" {GREEN}[{RED}●{GREEN}] Select Age (1/2/3) [1] ").strip()
    logo()
    if choice == "2":
        return (35, 50)
    if choice == "3":
        return (18, 40)
    return (18, 35)


def resolve_age_range():
    """Env FB_AGE_RANGE (18-35|35-50|random) wins, else ask on a tty."""
    env = os.environ.get("FB_AGE_RANGE", "").strip()
    if env == "35-50":
        return (35, 50)
    if env == "18-35":
        return (18, 35)
    if env == "random":
        return (18, 40)
    if sys.stdin.isatty():
        return get_age_range_choice()
    return (18, 35)


def _human_pause(min_s=1.0, max_s=3.0):
    """Random pause between actions (shared human behavior)."""
    _hb_pause(min_s, max_s)


def _human_click(page, locator):
    """Click using Bezier mouse movement (shared human behavior)."""
    _hb_click(page, locator)


def _human_mouse_move(page, x, y, steps=20):
    """Move mouse along Bezier curve (shared human behavior)."""
    _hb_mouse_move(page, x, y)


def _human_scroll(page, min_scrolls=1, max_scrolls=3):
    """Human-like scroll with reading pauses (shared human behavior)."""
    _hb_scroll(page, min_scrolls, max_scrolls)


def _human_type(page, selector, text, min_delay=80, max_delay=250):
    """
    Type text naturally with typos and variable speed (shared human behavior).
    Accepts CSS selector string or Locator.
    """
    element = selector if hasattr(selector, "click") else page.locator(selector)
    # Move the mouse to the field (Bezier) before clicking, like a human
    try:
        _box = element.bounding_box(timeout=3000)
        if _box:
            _hb_mouse_move(page, _box["x"] + _box["width"] / 2,
                           _box["y"] + _box["height"] / 2)
            _hb_pause(0.05, 0.15)
    except Exception:
        pass
    try:
        element.click()
    except Exception:
        pass
    _hb_pause(0.3, 0.8)
    _hb_type(element, text, make_typos=True)
    _hb_pause(0.5, 1.5)


def _select_birthday(page, day, month, year):
    """Select birthday via custom comboboxes (click combobox, then option).
    Clicking a combobox mounts a role=listbox in a portal at the end
    of <body>: click combobox -> wait listbox visible -> real click
    on the option -> wait listbox hidden. Names matched
    case-insensitively. No Escape (it dismisses without committing)."""
    ok = True
    for combo_name, opt_name, use_exact in [
        ("Select month", month, False),
        ("Select day", str(day), True),
        ("Select year", str(year), True),
    ]:
        try:
            combo = page.get_by_role("combobox", name=combo_name)
            _human_click(page, combo)
            listbox = page.get_by_role("listbox").first
            listbox.wait_for(state="visible", timeout=5000)
            _human_click(page, page.get_by_role("option", name=opt_name, exact=use_exact))
            try:
                listbox.wait_for(state="hidden", timeout=3000)
            except Exception:
                pass
            with print_lock:
                print(f"{GREEN}[Browser] Birthday {combo_name} -> {opt_name}{WHITE}")
        except Exception as e:
            ok = False
            with print_lock:
                print(f"{RED}[Browser] Birthday {combo_name} FAILED: {e}{WHITE}")
        _human_pause(0.5, 1.0)
    return ok


def _select_gender(page, gender):
    """Select gender via combobox (options: Female/Male/Custom)."""
    opt = "Female" if gender.lower() == "female" else "Male"
    ok = False
    try:
        # The gender combobox has NO accessible name on the current
        # form - "Select your gender" is only its placeholder text -
        # so locate it by that visible text; 4th combobox as fallback.
        combo = page.locator('[role="combobox"]:has-text("Select your gender")').first
        try:
            combo.wait_for(timeout=3000)
        except Exception:
            with print_lock:
                print(f"{YELLOW}[Browser] Gender by text not found, trying 4th combobox{WHITE}")
            combo = page.get_by_role("combobox").nth(3)
            combo.wait_for(timeout=5000)
        _human_click(page, combo)
        listbox = page.get_by_role("listbox").first
        listbox.wait_for(state="visible", timeout=5000)
        _human_click(page, page.get_by_role("option", name=opt, exact=True))
        try:
            listbox.wait_for(state="hidden", timeout=3000)
        except Exception:
            pass
        with print_lock:
            print(f"{GREEN}[Browser] Gender -> {opt}{WHITE}")
        ok = True
    except Exception as e:
        with print_lock:
            print(f"{RED}[Browser] Gender FAILED: {e}{WHITE}")
    _human_pause(0.5, 1.0)
    return ok


def _parse_number_entry(entry):
    """Parse 'number,url' or 'number|url' format. Returns (number, otp_url or None)."""
    entry = entry.strip()
    if entry.startswith("#") or not entry:
        return None, None
    for sep in [",", "|"]:
        if sep in entry:
            parts = entry.split(sep, 1)
            return parts[0].strip(), parts[1].strip()
    return entry, None


def _click_resend_twice(page):
    """Click the resend code button ONCE (triggers OTP delivery)."""
    # Brief human pause - a person reads the confirm page first
    _human_pause(0.4, 1.0)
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
                _human_click(page, btn)
                with print_lock:
                    print(f"{CYAN}[Browser] Expander clicked to reveal resend{WHITE}")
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
                    _human_click(page, btn)
                    with print_lock:
                        print(f"{CYAN}[Browser] Resend clicked{WHITE}")
                    return 1
            except Exception:
                continue
        time.sleep(0.2)
    return 0


def _find_continue_button(page, timeout_s=12):
    """Find the confirmation page's primary button after OTP entry.

    The button's NAME is the fragile part, not its role: live
    check (2026-10-23) of the current signup flow showed the
    primary action labeled 'Submit' with no 'Continue' element
    anywhere, and the old exact-name 'Continue' lookup timed out
    on the code page. So try every known label across button /
    link / role-button forms. Mirrors the selector-chain style
    used for the resend button above; polls for late renders.
    """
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
                if btn.count() > 0 and btn.is_visible(timeout=500):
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
    with print_lock:
        print(f"{GREEN}[Browser] Profile feed shown ({_hold:.1f}s){WHITE}")


def _fetch_otp_from_url(page, sms_url, timeout=25, interval=1):
    """
    Fetch OTP via HTTP requests (simple API endpoint).
    Response is plain text; 'no' prefix means no OTP yet.
    Returns the code or None.
    """
    import re
    import requests

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(sms_url, timeout=5)
            text = r.text.strip()
            if text and not text.lower().startswith("no"):
                # Facebook codes are 5 digits. Try the pipe
                # format first: |CODE is your Facebook
                # confirmation code| - the exact 5-digit match
                # can never grab a year or date from the text.
                m = re.search(r'\|(\d{5})\s+is your Facebook confirmation code', text)
                if m:
                    return m.group(1)
                # Fallback: any standalone 5-digit code
                m = re.search(r"\b\d{5}\b", text)
                if m:
                    return m.group(0)
        except Exception:
            pass
        time.sleep(interval)
    return None


_PAGE_CATEGORIES = [
    "Artist", "Photographer", "Restaurant", "Bakery", "Florist",
    "Actor", "Comedian", "Writer", "Author", "Musician/band",
    "Dance studio", "Yoga studio", "Art gallery", "Fitness trainer",
    "Estate agent", "Barber's", "Car dealership", "Travel company",
    "Pet shop", "Business", "Clothing shop", "Furniture shop",
    "Café", "Gym/Physical fitness",
]


def _page_gen_name():
    try:
        return Faker("en_US").company()
    except Exception:
        return "Bright Star Media"


def _page_create_after_create(page, uid):
    if PAGE_CREATE_MODE != "id+page":
        return
    try:
        _human_pause(0.8, 1.5)
        page.goto("https://www.facebook.com/pages/create",
                  wait_until="domcontentloaded", timeout=30000)
        name = _page_gen_name()
        name_box = page.get_by_role("textbox", name="Page name (required)")
        try:
            name_box.wait_for(state="visible", timeout=10000)
        except Exception:
            pass
        _human_type(page, name_box, name)
        page.wait_for_timeout(800)
        _env_category = os.environ.get("FB_PAGE_CATEGORY", "").strip()
        _cat_candidates = ([_env_category] if _env_category
                           else random.sample(_PAGE_CATEGORIES, len(_PAGE_CATEGORIES)))
        category = None
        for _cat_try in _cat_candidates[:3]:
            with print_lock:
                print(f"{CYAN}[Browser] Page {uid}: category '{_cat_try}'{WHITE}")
            cat_box = page.get_by_role("combobox", name="Category (required)")
            try:
                _human_click(page, cat_box)
            except Exception:
                pass
            _human_type(page, cat_box, _cat_try)
            # Options load asynchronously - wait for the option
            # with this exact name to appear, then click it
            # (live-proven selection method).
            _opt = page.get_by_role("option", name=_cat_try).first
            try:
                _opt.wait_for(state="visible", timeout=6000)
                _human_click(page, _opt)
                category = _cat_try
                break
            except Exception:
                try:
                    cat_box.fill("")
                except Exception:
                    pass
                continue
        if category is None:
            with print_lock:
                print(f"{YELLOW}[Browser] Page {uid}: category option not found - skipped (ID stays created){WHITE}")
            return
        page.wait_for_timeout(600)
        bio = os.environ.get("FB_PAGE_BIO", "").strip()
        if bio:
            try:
                _human_type(page, page.get_by_role("textbox", name="Bio (optional)"), bio)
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
                with print_lock:
                    print(f"{YELLOW}[Browser] Page {uid}: 'Create Page' stayed disabled - skipped (ID stays created){WHITE}")
                return
        except Exception:
            pass
        try:
            create_btn.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        try:
            _human_click(page, create_btn)
        except Exception as e:
            with print_lock:
                print(f"{YELLOW}[Browser] Page {uid}: 'Create Page' click failed ({str(e)[:80]}) - skipped (ID stays created){WHITE}")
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
            with print_lock:
                print(f"{YELLOW}[Browser] Page {uid}: no success message after Create Page - skipped (ID stays created){WHITE}")
            return
        try:
            _human_click(page, page.get_by_role("button", name="Close").first)
        except Exception:
            pass
        for _step in range(6):
            page.wait_for_timeout(700)
            _clicked = False
            for _bname in ("Done", "Skip", "Next"):
                try:
                    _b = page.get_by_role("button", name=_bname).first
                    if _b.is_visible():
                        _human_click(page, _b)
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
            _human_click(page, _page_link)
            page.wait_for_timeout(1000)
            page_url = page.url
        except Exception:
            with print_lock:
                print(f"{YELLOW}[Browser] Page {uid}: created '{name}' but Page URL not found - saved without URL{WHITE}")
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
            with print_lock:
                print(f"{YELLOW}[Browser] Page {uid}: '{name}' created but profile did NOT open - not counted as created{WHITE}")
            return
        try:
            from core.path_manager import get_output_dir
            _out = get_output_dir()
            os.makedirs(_out, exist_ok=True)
            with open(os.path.join(_out, "pages.txt"), "a", encoding="utf-8") as f:
                f.write(f"{name}|{uid}|{page_url}\n")
        except Exception:
            pass
        with print_lock:
            print(f"{GREEN}[Browser] Page {uid}: created '{name}' ({page_url}) - profile open verified{WHITE}")
        return True
    except Exception as e:
        with print_lock:
            print(f"{YELLOW}[Browser] Page {uid}: error ({e}) - ID stays created{WHITE}"[:160])


def browser_create_account(page, phone_number, password, counter=None, sms_url=None):
    """
    Create a single Facebook account in the browser.

    Args:
        page: Playwright page object (fresh context)
        phone_number: Phone number for registration
        password: Password to use
        counter: Optional Counter for stats

    Returns:
        dict with 'status' ('success'/'failed'/'error') and details
    """
    fake = Faker()

    # Blocked popular/generic names (never use these)
    BLOCKED_NAMES = {"king", "queen", "love", "kingdom", "prince", "princess",
                     "angel", "devil", "baby", "sweet", "cute", "hot", "sexy",
                     "star", "moon", "sun", "dark", "light", "dragon", "tiger",
                     "lion", "wolf", "boss", "admin", "test", "demo", "user",
                     "facebook", "fb", "meta", "official", "real", "fake"}

    # Name-based gender lists (per user reference)
    MALE_NAMES = {
        "james", "john", "robert", "michael", "william", "david",
        "joseph", "daniel", "matthew", "andrew", "ryan", "alexander",
        "chris", "kevin", "jason", "brian", "steve", "mark", "paul",
        "george", "henry", "jack", "oliver", "leo", "sam", "ben",
        "thomas", "liam", "noah", "ethan", "jacob", "lucas", "mason"
    }
    FEMALE_NAMES = {
        "mary", "emma", "sophia", "olivia", "isabella", "mia",
        "ava", "lily", "emily", "sarah", "jessica", "anna",
        "lisa", "kate", "jennifer", "rachel", "laura", "julia",
        "hannah", "amelia", "chloe", "grace", "ella", "ruby",
        "zoe", "lucy", "eva", "nora", "ivy", "aria", "sofia"
    }

    def gender_from_name(first_name: str) -> str:
        name = first_name.strip().lower()
        if name in MALE_NAMES:
            return "Male"
        if name in FEMALE_NAMES:
            return "Female"
        return "Male"  # default

    # Generate identity (skip blocked names)
    for _ in range(20):
        first_name = fake.first_name()
        last_name = fake.last_name()
        if first_name.lower() not in BLOCKED_NAMES and last_name.lower() not in BLOCKED_NAMES:
            break
    gender = gender_from_name(first_name)

    # Birthday: age range picked by the user at mode start
    birth_date = fake.date_of_birth(minimum_age=AGE_RANGE[0], maximum_age=AGE_RANGE[1])
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    birth_month = months[birth_date.month - 1]

    try:
        with print_lock:
            print(f"\n{CYAN}[Browser] Creating account for {phone_number}...{WHITE}")

        # Navigate to Facebook registration
        page.goto("https://www.facebook.com/r.php", wait_until="domcontentloaded")
        _human_pause(1.5, 3.0)

        # Facebook sometimes serves a "Sorry, something went
        # wrong" error page instead of the form - there is no
        # form on it at all, so waiting for form selectors just
        # hangs. Detect it and reload (a fresh load usually
        # brings the real form); fail fast if it persists.
        _fb_error = False
        for _load_try in range(3):
            try:
                _body = page.locator("body").inner_text(timeout=1500).lower()
            except Exception:
                _body = ""
            _fb_error = "something went wrong" in _body
            if not _fb_error:
                break
            if _load_try < 2:
                with print_lock:
                    print(f"{YELLOW}[Browser] Facebook error page - reloading ({_load_try + 1}/2){WHITE}")
                try:
                    page.reload(wait_until="domcontentloaded")
                except Exception:
                    pass
                _human_pause(2.0, 3.5)
        if _fb_error:
            page.screenshot(path="fb_reg_debug.png")
            with print_lock:
                print(f"{RED}[Browser] Facebook error page persists - signup form unavailable{WHITE}")
            counter.update("failed")
            return {"status": "failed", "number": phone_number, "reason": "facebook error page"}

        # Debug: check what page actually loaded
        with print_lock:
            print(f"{CYAN}[Browser] Page URL: {page.url}{WHITE}")
            print(f"{CYAN}[Browser] Page title: {page.title()}{WHITE}")
            # Human-like: scroll and look around before filling form (not a bot that types instantly)
            try:
                page.mouse.move(random.randint(200, 800), random.randint(200, 500))
                time.sleep(random.uniform(0.5, 1.2))
                page.evaluate("window.scrollBy(0, 200)")
                time.sleep(random.uniform(0.8, 1.8))
                page.evaluate("window.scrollBy(0, -200)")
                time.sleep(random.uniform(0.5, 1.0))
            except Exception:
                pass

        # Wait for form to load (positional check)
        try:
            page.wait_for_selector('input[type="text"]', timeout=15000)
            n_text = page.locator('input[type="text"]').count()
            n_pwd = page.locator('input[type="password"]').count()
            with print_lock:
                print(f"{GREEN}[Browser] Form loaded: {n_text} text, {n_pwd} password{WHITE}")
            if n_text < 3 or n_pwd < 1:
                raise Exception("not enough fields")
        except Exception:
            page.screenshot(path="fb_reg_debug.png")
            with print_lock:
                print(f"{RED}[Browser] Signup form not loaded{WHITE}")
            counter.update("failed")
            return {"status": "failed", "number": phone_number, "reason": "form not loaded"}

        # Fill by position: 3 text inputs + 1 password
        # Variable order: humans don't always fill top-to-bottom (30% shuffled)
        text_inputs = page.locator('input[type="text"]')
        pwd_inputs = page.locator('input[type="password"]')
        _fill_plan = [(0, first_name), (1, last_name), (2, phone_number)]
        if random.random() < 0.3:
            random.shuffle(_fill_plan)
        for _idx, _val in _fill_plan:
            _human_type(page, text_inputs.nth(_idx), _val)
            # Random thinking pause between fields (human-like hesitation)
            if random.random() < 0.4:
                time.sleep(random.uniform(1.0, 2.5))
        # Gentle scroll down to the lower part of the form,
        # like a human moving through the fields
        try:
            page.mouse.wheel(0, random.randint(150, 300))
            _human_pause(0.5, 1.0)
        except Exception:
            pass
        _human_type(page, pwd_inputs.nth(0), password)

        # Thinking pause before birthday (humans pause to recall it)
        _human_pause(0.8, 1.8)

        # Select birthday
        dob_ok = _select_birthday(page, birth_date.day, birth_month, birth_date.year)

        # Select gender
        gender_ok = _select_gender(page, gender)

        _human_pause(1.0, 2.0)

        if not dob_ok or not gender_ok:
            with print_lock:
                print(f"{RED}[Browser] DOB or gender failed, not submitting{WHITE}")
            page.screenshot(path="fb_form_debug.png")
            counter.update("failed")
            return {"status": "failed", "number": phone_number, "reason": "dob/gender failed"}

        # Review the form before submitting, like a human:
        # scroll up to glance over the fields, pause, scroll back down
        try:
            page.evaluate("window.scrollTo(0, 0)")
            _human_pause(0.8, 1.5)
            page.mouse.wheel(0, random.randint(200, 350))
            _human_pause(0.6, 1.2)
        except Exception:
            pass

        # Diagnostic: check field values before submit
        try:
            vals = page.evaluate("""() => {
                const texts = Array.from(document.querySelectorAll('input[type="text"]')).map(i => i.value);
                const pwd = document.querySelector('input[type="password"]');
                return {texts: texts, pwdLen: pwd ? pwd.value.length : 0};
            }""")
            with print_lock:
                print(f"{CYAN}[Browser] Field values: {vals['texts']} pwd_len={vals['pwdLen']}{WHITE}")
        except Exception:
            pass

        # Submit - try multiple selectors
        with print_lock:
            print(f"{YELLOW}[Browser] Submitting form...{WHITE}")
        submitted = False
        # Log registration POST responses so a failure shows
        # whether the request fired (server hold) or not
        # (client-side state problem).
        _reg_responses = []
        def _on_response(resp):
            try:
                u = resp.url
                if "facebook.com" in u and ("/reg" in u or "r.php" in u or "registration" in u):
                    _reg_responses.append(f"{resp.status} {u[:80]}")
            except Exception:
                pass
        try:
            page.on("response", _on_response)
        except Exception:
            pass
        try:
            btn = page.get_by_role("button", name="Submit", exact=True)
            btn.wait_for(state="visible", timeout=10000)
            # Ensure no combobox listbox is still open - a Submit
            # click while one is open just dismisses it.
            try:
                page.get_by_role("listbox").wait_for(state="hidden", timeout=2000)
            except Exception:
                pass
            # Scroll the button into view (page scroll + element
            # scroll) so the real click lands on it.
            try:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            except Exception:
                pass
            _human_pause(0.3, 0.6)
            btn.scroll_into_view_if_needed(timeout=5000)
            _human_pause(0.5, 1.0)
            # Move the mouse to Submit (Bezier) before clicking, like a human
            try:
                _sbox = btn.bounding_box(timeout=3000)
                if _sbox:
                    _hb_mouse_move(page, _sbox["x"] + _sbox["width"] / 2,
                                   _sbox["y"] + _sbox["height"] / 2)
                    _hb_pause(0.05, 0.15)
            except Exception:
                pass
            try:
                btn.click(timeout=10000)
            except Exception:
                with print_lock:
                    print(f"{YELLOW}[Browser] Normal click failed, trying JS click{WHITE}")
                btn.evaluate("el => el.click()")
            # Fast success check: poll briefly for real submit
            # signals (URL left reg, confirm/checkpoint URL, code
            # field appeared, or the reg form is gone). The moment
            # one shows, the submit worked - no retry, no long wait.
            def _submit_done():
                try:
                    _u = page.url.lower()
                    if "/reg" not in _u and "/r.php" not in _u:
                        return True
                    if "confirm" in _u or "checkpoint" in _u:
                        return True
                    if page.get_by_label("Confirmation code", exact=True).count() > 0:
                        return True
                    if page.get_by_role("button", name="Submit", exact=True).count() == 0:
                        return True
                except Exception:
                    pass
                return False
            def _submit_in_flight():
                # True while the first submit is still being
                # processed: Submit disabled, a spinner showing,
                # or the reg POST already answered (the request
                # reached Facebook - a second click cannot help).
                try:
                    if _reg_responses:
                        return True
                    _sb = page.get_by_role("button", name="Submit", exact=True)
                    if _sb.count() > 0 and not _sb.first.is_enabled():
                        return True
                    if page.locator('[role="progressbar"], .spinner').count() > 0:
                        return True
                except Exception:
                    pass
                return False

            # One instant watcher: poll every 0.25s and exit the
            # moment the confirm page is in view. A retry happens
            # only when nothing is in flight (no reg POST answer,
            # Submit enabled, no spinner) and 8s passed with no
            # signal - on slow net the first submit is still
            # processing, so no double-submit. Total wait 23.5s.
            # Enter key is the last fallback.
            navigated = False
            _retried = False
            _entered = False
            _watch_start = time.time()
            while time.time() - _watch_start < 23.5:
                if _submit_done():
                    navigated = True
                    break
                _elapsed = time.time() - _watch_start
                if not _retried and _elapsed >= 8 and not _submit_in_flight():
                    _retried = True
                    with print_lock:
                        print(f"{YELLOW}[Browser] Submit didn't go through, retrying Submit click{WHITE}")
                    try:
                        _rbtn = page.get_by_role("button", name="Submit", exact=True)
                        if _rbtn.count() > 0 and _rbtn.first.is_visible() and _rbtn.first.is_enabled():
                            _rbtn.first.scroll_into_view_if_needed(timeout=5000)
                            _human_pause(0.5, 1.0)
                            _human_click(page, _rbtn.first)
                            with print_lock:
                                print(f"{GREEN}[Browser] Submit retry clicked{WHITE}")
                        else:
                            with print_lock:
                                print(f"{YELLOW}[Browser] Submit retry skipped - button not clickable{WHITE}")
                    except Exception as _re:
                        with print_lock:
                            print(f"{YELLOW}[Browser] Submit retry failed: {_re}{WHITE}")
                elif _retried and not _entered and _elapsed >= 14 and not _submit_in_flight():
                    _entered = True
                    with print_lock:
                        print(f"{YELLOW}[Browser] Still no submit, trying Enter key{WHITE}")
                    try:
                        pwd_inputs.nth(0).click()
                        _human_pause(0.3, 0.6)
                        page.keyboard.press("Enter")
                    except Exception:
                        pass
                time.sleep(0.25)
            submitted = True
            with print_lock:
                print(f"{GREEN}[Browser] Submit done (navigated: {navigated}){WHITE}")
        except Exception as e:
            with print_lock:
                print(f"{RED}[Browser] Submit FAILED: {e}{WHITE}")
        if not submitted:
            # Dump all buttons/links for debugging
            buttons = page.evaluate("""() => {
                const els = Array.from(document.querySelectorAll('button, input[type="submit"], [role="button"], a'));
                return els.map(e => ({
                    tag: e.tagName,
                    type: e.type || '',
                    name: e.name || '',
                    text: (e.innerText || e.value || '').slice(0, 40),
                    role: e.getAttribute('role') || ''
                })).filter(e => e.text.length > 0 || e.type === 'submit');
            }""")
            with print_lock:
                print(f"{RED}[Browser] Submit button not found. All clickable:{WHITE}")
                for b in buttons[:20]:
                    print(f"  tag={b['tag']} type={b['type']} name={b['name']} text={b['text']} role={b['role']}")
            counter.update("failed")
            return {"status": "failed", "number": phone_number, "reason": "submit not found"}

        # The watcher above already established the post-submit
        # state (confirm page in view or still on reg), so no
        # second wait loop here - the resend fires right away
        # below once the confirm page is confirmed.

        # Verify we actually left the reg page (navigation = good sign)
        try:
            current_url = page.url
            with print_lock:
                print(f"{CYAN}[Browser] After submit URL: {current_url}{WHITE}")
        except Exception:
            # Page is navigating - brief poll for it to settle
            # instead of a fixed sleep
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
            with print_lock:
                print(f"{CYAN}[Browser] After navigation URL: {current_url}{WHITE}")

        # Settle poll: the watcher can exit on the weak
        # "Submit button gone" signal while Facebook is still
        # navigating to the confirm page. Wait until the
        # confirm/success state is actually in view before
        # judging the ID - a single instant check used to fail
        # IDs whose confirm page was already on its way (the
        # page was still loading when the check ran).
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
            if ("/reg" in current_url or "/r.php" in current_url) and "checkpoint" not in current_url and not _has_code_field:
                try:
                    page.screenshot(path="fb_submit_debug.png")
                    errors = page.evaluate("""() => {
                        return Array.from(document.querySelectorAll('[role="alert"]'))
                            .map(e => e.innerText).filter(t => t.length > 0).slice(0, 5);
                    }""")
                except Exception:
                    errors = ["page navigating"]
                with print_lock:
                    print(f"{RED}[Browser] Still on reg page. Errors: {errors}{WHITE}")
                    print(f"{RED}[Browser] Reg responses: {_reg_responses}{WHITE}")
                    if _reg_responses:
                        print(f"{RED}[Browser] Reg POST answered but page stayed on reg - server hold, not a missed click{WHITE}")
                # Facebook's errors for this form do not reliably
                # emit [role=alert]/aria-invalid, so also dump the
                # combobox texts, field values and any visible
                # error text - this separates a client-side state
                # problem (values missing) from a server hold
                # (values present, generic error / spinner).
                try:
                    diag = page.evaluate("""() => {
                        const combos = Array.from(document.querySelectorAll('[role="combobox"]')).map(c => (c.innerText || '').trim());
                        const texts = Array.from(document.querySelectorAll('input[type="text"]')).map(i => i.value);
                        const body = (document.body.innerText || '').slice(0, 4000);
                        const errLines = body.split('\\n').map(s => s.trim()).filter(s => /error|try again|can't be used|cannot be used|invalid|already/i.test(s)).slice(0, 5);
                        return {combos: combos, texts: texts, errLines: errLines};
                    }""")
                    with print_lock:
                        print(f"{RED}[Browser] Comboboxes: {diag['combos']}{WHITE}")
                        print(f"{RED}[Browser] Text values: {diag['texts']}{WHITE}")
                        print(f"{RED}[Browser] Page error text: {diag['errLines']}{WHITE}")
                except Exception:
                    pass
                # Check aria-invalid on all inputs
                try:
                    invalids = page.evaluate("""() => {
                        return Array.from(document.querySelectorAll('input')).map(i => ({
                            label: i.getAttribute('aria-label') || i.type,
                            invalid: i.getAttribute('aria-invalid'),
                            value: i.value.slice(0, 20)
                        })).filter(x => x.invalid === 'true');
                    }""")
                    with print_lock:
                        print(f"{RED}[Browser] Invalid fields: {invalids}{WHITE}")
                except Exception:
                    pass
                counter.update("failed")
                return {"status": "failed", "number": phone_number, "reason": f"submit failed: {errors}"}
        except Exception as e:
            with print_lock:
                print(f"{YELLOW}[Browser] URL check skipped (navigating): {e}{WHITE}")

        # Check if we're on confirmation page FIRST (even with cookie, OTP needed)
        try:
            current_url = page.url.lower()
        except Exception:
            current_url = ""
        on_confirm_page = "confirmemail" in current_url or "checkpoint" in current_url or "confirm" in current_url or _has_code_field

        # Check if we're logged in (c_user cookie) AND not on confirm page
        cookies = page.context.cookies()
        c_user = next((c["value"] for c in cookies if c["name"] == "c_user"), None)

        if c_user and not on_confirm_page:
            # Success - save account
            cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
            result = f"{c_user}|{password}|{cookie_str}"

            with print_lock:
                print(f"{GREEN}[Browser] SUCCESS: {c_user}{WHITE}")

            # Open the profile and keep it in view - the tool
            # must not move to the next account before the
            # profile feed has actually been seen on screen.
            _show_profile_in_view(page, c_user)

            if counter:
                counter.update("success")

            _page_ok = False
            if PAGE_CREATE_MODE == "id+page":
                _page_ok = _page_create_after_create(page, c_user)

            return {
                "status": "success",
                "uid": c_user,
                "password": password,
                "cookies": cookie_str,
                "result_line": result,
                "page_created": bool(_page_ok),
            }

        # Check if OTP/code page appeared (or we're on confirm page)
        page_content = page.content().lower()
        if on_confirm_page or "code" in page_content or "confirm" in page_content or "otp" in page_content:
            code = None

            # OTP page is loaded - click resend once right away to trigger OTP
            resend_count = _click_resend_twice(page)
            if resend_count == 0:
                with print_lock:
                    print(f"{YELLOW}[Browser] Resend button not found, trying OTP fetch anyway{WHITE}")

            # Auto-fetch OTP from SMS URL if provided
            if sms_url:
                with print_lock:
                    print(f"{CYAN}[Browser] Auto-fetching OTP from SMS link...{WHITE}")
                code = _fetch_otp_from_url(page, sms_url)
                if not code:
                    # Fallback: one more resend, then fetch again
                    with print_lock:
                        print(f"{YELLOW}[Browser] No OTP yet - resending once more{WHITE}")
                    _click_resend_twice(page)
                    code = _fetch_otp_from_url(page, sms_url)
                if code:
                    with print_lock:
                        print(f"{GREEN}[Browser] OTP received: {code}{WHITE}")
                else:
                    with print_lock:
                        print(f"{YELLOW}[Browser] Auto-fetch failed, manual input needed.{WHITE}")

            # Auto-fetch failed -> 10s manual entry window, then skip
            if not code:
                with print_lock:
                    print(f"{YELLOW}[Browser] OTP not received. Enter manually within 10s (or wait to skip):{WHITE}")
                manual = _input_with_timeout(f"{CYAN}Code (10s): {WHITE}", timeout=10)
                if manual and manual.strip() and manual.strip().lower() != "skip":
                    code = manual.strip()
                    with print_lock:
                        print(f"{GREEN}[Browser] Manual OTP: {code}{WHITE}")
                else:
                    with print_lock:
                        print(f"{YELLOW}[Browser] No OTP, skipping to next account.{WHITE}")
                    if counter:
                        counter.update("failed")
                    return {"status": "failed", "number": phone_number, "reason": "otp_not_received"}

            if code.lower() != "skip" and code:
                # Fill OTP and confirm (per reference)
                try:
                    code_field = page.get_by_label("Confirmation code", exact=True)
                    code_field.wait_for(state="visible", timeout=15000)
                    code_field.fill(code)  # No click - overlay intercepts pointer events
                    _human_pause(1.0, 1.0)
                    # Click Confirm, handle navigation as success
                    # After OTP fill, click Continue -> profile opens automatically
                    try:
                        continue_btn = _find_continue_button(page)
                        if continue_btn is None:
                            raise Exception("Continue/Confirm/Next/"
                                            "Submit button not found")
                        continue_btn.wait_for(state="visible", timeout=5000)
                        with print_lock:
                            print(f"{CYAN}[Browser] Clicking Continue{WHITE}")
                        _human_click(page, continue_btn)
                        # Human pause, then wait for the REAL
                        # navigation: a facebook.com URL that is no
                        # longer a confirm/checkpoint page (the
                        # cookie alone is not proof - it exists
                        # before the click already). Max ~10s; the
                        # checks below handle the stuck case.
                        _human_pause(1.5, 2.5)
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
                        navigated = True
                    except Exception as e:
                        with print_lock:
                            print(f"{RED}[Browser] Continue click failed: {e}{WHITE}")
                        navigated = False
                    _human_pause(2.0, 3.0)

                    # Check where Facebook navigated automatically after Continue
                    try:
                        _auto_url = page.url.lower()
                    except Exception:
                        _auto_url = ""
                    with print_lock:
                        print(f"{CYAN}[Browser] After Continue URL: {page.url}{WHITE}")
                    cookies = page.context.cookies()
                    c_user = next((c["value"] for c in cookies if c["name"] == "c_user"), None)
                    if c_user:
                        # Let Facebook navigate automatically; only goto if stuck
                        _profile_ok = False
                        try:
                            _final_url = page.url.lower()
                            if "confirmemail" in _final_url or "checkpoint" in _final_url:
                                # Still on verification - try one manual profile open
                                with print_lock:
                                    print(f"{CYAN}[Browser] Trying profile open...{WHITE}")
                                page.goto(f"https://www.facebook.com/{c_user}", wait_until="domcontentloaded", timeout=30000)
                                # Smart settle: proceed as soon as
                                # the URL leaves the verification
                                # pages or stops changing (max ~4s)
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
                            with print_lock:
                                print(f"{CYAN}[Browser] Profile URL: {page.url}{WHITE}")
                            if "confirmemail" in _final_url or "checkpoint" in _final_url:
                                with print_lock:
                                    print(f"{YELLOW}[Browser] Profile blocked - still on verification page{WHITE}")
                            else:
                                _profile_ok = True
                                with print_lock:
                                    print(f"{GREEN}[Browser] Profile opened OK{WHITE}")
                            # Profile is open: bring the profile
                            # feed into view and hold it there -
                            # never move to the next account
                            # before it has been seen on screen.
                            if _profile_ok:
                                _show_profile_in_view(page, c_user)
                        except Exception as e:
                            with print_lock:
                                print(f"{YELLOW}[Browser] Profile open skipped: {e}{WHITE}")
                        cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
                        if _profile_ok:
                            if counter:
                                counter.update("success")
                        else:
                            if counter:
                                counter.update("failed")
                            with print_lock:
                                print(f"{YELLOW}[Browser] Account {c_user} needs manual verification{WHITE}")
                            return {
                                "status": "failed",
                                "uid": c_user,
                                "password": password,
                                "cookies": cookie_str,
                                "result_line": f"{c_user}|{password}|{cookie_str}",
                                "reason": "profile_verification_pending",
                            }
                        _page_ok = False
                        if PAGE_CREATE_MODE == "id+page":
                            _page_ok = _page_create_after_create(page, c_user)

                        return {
                            "status": "success",
                            "uid": c_user,
                            "password": password,
                            "cookies": cookie_str,
                            "result_line": f"{c_user}|{password}|{cookie_str}",
                            "page_created": bool(_page_ok),
                        }
                except Exception as e:
                    with print_lock:
                        print(f"{RED}[Browser] Code submission error: {e}{WHITE}")

            if counter:
                counter.update("failed")
            return {"status": "failed", "reason": "verification_required"}

        # Unknown state
        with print_lock:
            print(f"{RED}[Browser] FAILED: Unknown state for {phone_number}{WHITE}")

        if counter:
            counter.update("failed")
        return {"status": "failed", "reason": "unknown_state"}

    except Exception as e:
        with print_lock:
            print(f"{RED}[Browser] ERROR for {phone_number}: {e}{WHITE}")

        if counter:
            counter.update("error")
        return {"status": "error", "reason": str(e)}


def _random_context_kwargs(browser):
    """Per-account device identity: UA from the real browser version,
    random common viewport, US timezone. Fresh fingerprint per ID."""
    try:
        _major = str(browser.version).split(".")[0]
    except Exception:
        _major = "131"
    _ua = (f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
           f"AppleWebKit/537.36 (KHTML, like Gecko) "
           f"Chrome/{_major}.0.0.0 Safari/537.36")
    _viewports = [
        {"width": 1366, "height": 768},
        {"width": 1536, "height": 864},
        {"width": 1920, "height": 1080},
        {"width": 1440, "height": 900},
        {"width": 1280, "height": 720},
        {"width": 1600, "height": 900},
    ]
    _timezones = [
        "America/New_York", "America/Chicago", "America/Denver",
        "America/Los_Angeles", "America/Phoenix", "America/Detroit",
    ]
    return {
        "user_agent": _ua,
        "viewport": random.choice(_viewports),
        "locale": "en-US",
        "timezone_id": random.choice(_timezones),
        "color_scheme": "light",
    }


def _block_heavy_requests(context):
    """Slow-net speed: abort video/audio (media) and third-party
    tracking requests. Images, fonts and CSS keep loading, so the
    page looks and behaves exactly like a normal browser."""
    _TRACK_HOSTS = ("google-analytics.com", "googletagmanager.com",
                    "doubleclick.net", "facebook.com/tr/")
    def _handler(route):
        try:
            _req = route.request
            if _req.resource_type == "media":
                route.abort()
                return
            if any(_h in _req.url for _h in _TRACK_HOSTS):
                route.abort()
                return
        except Exception:
            pass
        try:
            route.continue_()
        except Exception:
            pass
    try:
        context.route("**/*", _handler)
    except Exception:
        pass


def _run_browser_mode_session(numbers, password_config, counter, page_mode, _browser_type, _start_idx, _progress):
    """
    Run browser automation for a list of numbers (sequential, one by one).

    Args:
        numbers: List of phone numbers
        password_config: Dict with password settings
        counter: Optional Counter instance
    """
    if not PLAYWRIGHT_AVAILABLE:
        print(f"{RED}Playwright not installed. Run: pip install playwright{WHITE}")
        print(f"{RED}Then run: playwright install chromium{WHITE}")
        return

    from core.password_manager import generate_random_password

    if counter is None:
        counter = Counter()

    global PAGE_CREATE_MODE
    PAGE_CREATE_MODE = page_mode

    def _get_password(cfg):
        if cfg and cfg.get("type") == "fixed" and cfg.get("value"):
            return cfg["value"]
        return generate_random_password()

    with sync_playwright() as p:
        # Browser choice comes from the wrapper (asked once)
        from core.browser_launcher import launch_browser, ROTATION_BROWSERS
        _rotation = _browser_type == "rotation"
        _resume_from = None
        browser = None
        _is_cloak = False
        try:
            for idx, entry in enumerate(numbers, 1):
                if idx <= _start_idx:
                    continue  # Already done in a previous session
                number, sms_url = _parse_number_entry(entry)
                if not number:
                    _progress[0] = idx
                    continue  # Skip empty/comment lines
                with print_lock:
                    print(f"\n{LINE}")
                    print(f"{CYAN}[{idx}/{len(numbers)}] Processing {number}{WHITE}")
                    if sms_url:
                        print(f"{CYAN}SMS URL: {sms_url[:50]}...{WHITE}")

                # Fresh browser per ID: rotation cycles the browsers,
                # single mode relaunches the same browser - either way
                # every ID gets a fresh launch (and a fresh seed).
                if _rotation:
                    _bt = ROTATION_BROWSERS[(idx - 1) % len(ROTATION_BROWSERS)]
                else:
                    _bt = _browser_type
                try:
                    browser, _is_cloak = launch_browser(p, _bt, headless=False)
                except Exception as _launch_err:
                    with print_lock:
                        print(f"{RED}[Browser] Launch failed for {number}: {_launch_err}{WHITE}")
                    _err_text = str(_launch_err).lower()
                    if "connection closed" in _err_text or "driver" in _err_text:
                        # The Playwright driver itself is dead -
                        # this session cannot recover. Stop here;
                        # the wrapper restarts and resumes at this
                        # same account (launch never happened, so
                        # the number is not burned).
                        _resume_from = idx - 1
                        break
                    if counter:
                        counter.update("failed")
                    _progress[0] = idx
                    time.sleep(random.uniform(3, 5))
                    continue

                # Fresh context per account (incognito-like).
                # Each ID gets its own device identity (UA, viewport,
                # timezone) - spoofing browsers manage their own, skip there.
                if _is_cloak:
                    context = browser.new_context()
                else:
                    _ctx_kwargs = _random_context_kwargs(browser)
                    context = browser.new_context(**_ctx_kwargs)
                    with print_lock:
                        print(f"{CYAN}[Browser] Device: {_ctx_kwargs['viewport']['width']}x{_ctx_kwargs['viewport']['height']} | {_ctx_kwargs['timezone_id']}{WHITE}")
                _block_heavy_requests(context)
                page = context.new_page()

                try:
                    # Generate password for this account
                    password = _get_password(password_config)

                    result = browser_create_account(page, number, password, counter, sms_url)

                    if result["status"] == "success":
                        # Save to output (same format as HTTP version).
                        # ONLY fully confirmed accounts whose profile
                        # opened are saved - never pending ones.
                        # Accounts whose Page was actually created
                        # go to the ID+Page file; the rest go to
                        # the ID-only file.
                        from core.path_manager import get_output_dir
                        output_dir = get_output_dir()
                        os.makedirs(output_dir, exist_ok=True)
                        _save_file = ("id_page_accounts.txt"
                                      if result.get("page_created")
                                      else "browser_accounts.txt")
                        with open(os.path.join(output_dir, _save_file), "a") as f:
                            f.write(result["result_line"] + "\n")
                        # Backup copy: if the main save file is ever
                        # overwritten from an editor while the tool
                        # runs, the appended lines would be lost -
                        # the backup keeps every saved ID safe.
                        try:
                            _backup_file = _save_file.replace(".txt", "_backup.txt")
                            with open(os.path.join(output_dir, _backup_file), "a") as f:
                                f.write(result["result_line"] + "\n")
                        except Exception:
                            pass

                        # OTP URL backup: this number's OTP URL is saved
                        # so the next two-step can fetch the code itself.
                        try:
                            from core.otp_lookup import _otp_backup_save
                            _otp_backup_save(number, sms_url)
                        except Exception:
                            pass

                except Exception as e:
                    with print_lock:
                        print(f"{RED}[Browser] Account {number} error: {e}{WHITE}")
                    _err_text = str(e).lower()
                    if "connection closed" in _err_text or "driver" in _err_text:
                        # Driver died mid-account - restart the
                        # session and move to the NEXT account
                        # (this one may already exist on Facebook,
                        # so never retry the same number).
                        if counter:
                            counter.update("error")
                        _progress[0] = idx
                        _resume_from = idx
                        break
                    with print_lock:
                        print(f"{YELLOW}[Browser] Fix manually, then Enter=retry, 'skip'=next account{WHITE}")
                    if counter:
                        counter.update("error")
                    # Ask user: retry or skip (blocking, user wants manual control)
                    try:
                        choice = input(f"{CYAN}Choice: {WHITE}").strip().lower()
                    except Exception:
                        choice = "skip"
                    if choice == "skip":
                        with print_lock:
                            print(f"{YELLOW}[Browser] Skipping to next account{WHITE}")
                    else:
                        with print_lock:
                            print(f"{CYAN}[Browser] Retrying {number}...{WHITE}")
                        # Retry same account by decrementing loop handled via continue flag
                        # Simple: re-run browser_create_account once more
                        try:
                            result = browser_create_account(page, number, password, counter, sms_url)
                            if result["status"] == "success":
                                from core.path_manager import get_output_dir
                                output_dir = get_output_dir()
                                os.makedirs(output_dir, exist_ok=True)
                                _save_file = ("id_page_accounts.txt"
                                              if result.get("page_created")
                                              else "browser_accounts.txt")
                                with open(os.path.join(output_dir, _save_file), "a") as f:
                                    f.write(result["result_line"] + "\n")
                                try:
                                    _backup_file = _save_file.replace(".txt", "_backup.txt")
                                    with open(os.path.join(output_dir, _backup_file), "a") as f:
                                        f.write(result["result_line"] + "\n")
                                except Exception:
                                    pass

                                # OTP URL backup: this number's OTP URL is
                                # saved so the next two-step can fetch the
                                # code itself.
                                try:
                                    from core.otp_lookup import _otp_backup_save
                                    _otp_backup_save(number, sms_url)
                                except Exception:
                                    pass
                        except Exception as e2:
                            with print_lock:
                                print(f"{RED}[Browser] Retry failed: {e2}{WHITE}")
                finally:
                    # Close context (clear all data for this account)
                    try:
                        context.close()
                    except Exception:
                        pass
                    # Close this ID's browser (fresh launch per ID)
                    if browser is not None:
                        try:
                            browser.close()
                        except Exception:
                            pass
                        browser = None

                _progress[0] = idx

        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass

        # Print summary (only when the run truly finished -
        # not when a dead driver forced a session restart)
        if _resume_from is None:
            s = counter.summary()
            with print_lock:
                print(f"\n{LINE}")
                print(f" {GREEN}[{RED}●{GREEN}] {WHITE}Browser Mode Completed: {s['checked']} Numbers")
                print(f" {GREEN}[{RED}●{GREEN}] {GREEN}Success: {s['success']}")
                print(f" {GREEN}[{RED}●{GREEN}] {RED}Failed: {s['failed']}")
                print(f"{LINE}")
        return _resume_from


def run_browser_mode(numbers, password_config, counter=None, page_mode="id_only"):
    """Run browser sessions, restarting automatically if the
    Playwright driver dies mid-run. Resumes at the same account -
    its launch never happened, so no number is burned."""
    global AGE_RANGE
    if not PLAYWRIGHT_AVAILABLE:
        print(f"{RED}Playwright not installed. Run: pip install playwright{WHITE}")
        print(f"{RED}Then run: playwright install chromium{WHITE}")
        return
    if counter is None:
        counter = Counter()
    from core.browser_launcher import get_browser_choice
    _browser_type = get_browser_choice()
    AGE_RANGE = resolve_age_range()
    _progress = [0]
    _start_idx = 0
    for _attempt in range(10):
        try:
            _resume_from = _run_browser_mode_session(
                numbers, password_config, counter, page_mode,
                _browser_type, _start_idx, _progress)
        except Exception:
            # Any crash escaping the session (driver death,
            # Playwright shutdown tripping over the dead event
            # loop, ...) - restart the session from the last
            # attempted account instead of killing the run.
            _resume_from = _progress[0]
        if _resume_from is None:
            return
        _start_idx = _resume_from
        with print_lock:
            print(f"{YELLOW}[Browser] Driver died - restarting session, resuming at account {_start_idx + 1}{WHITE}")
        time.sleep(2)


if __name__ == "__main__":
    # Standalone test mode
    print(f"{CYAN}Browser automation module - standalone test{WHITE}")
    print(f"{YELLOW}This module is imported by main.py in Browser mode.{WHITE}")

    if not PLAYWRIGHT_AVAILABLE:
        print(f"{RED}Playwright not installed.{WHITE}")
        sys.exit(1)

    print(f"{GREEN}Playwright available. Module loaded successfully.{WHITE}")

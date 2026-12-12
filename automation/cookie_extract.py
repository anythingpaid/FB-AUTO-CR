"""Cookie extraction, STANDALONE. This mode has no relation to any
other mode: it reads ONLY a file of uids and passwords given for this
job, logs each already-created ID in with its password, extracts its
cookies, and saves uid|password|cookies into a separate output file.
It never reads any other mode's accounts file and imports no other
mode's code - only the project's shared infra (paths, colors,
captcha solver, OTP lookup).

Input: uid|password per line, optional 3rd field = contact number
(the number the two-step code goes to, for the auto-OTP lookup).
Default input file: output/cookie_input.txt - any path may be typed
at the prompt instead. If the input file does not exist, Mode 5
creates an empty one and asks you to fill it, instead of failing.
Output (fixed): output/cookies_output.txt.
Only successes are saved; the file is truncated at start and each
success is appended immediately, so partial progress survives an
interruption.

LOGIN STATE MACHINE - the tool watches the PAGE STATE, never a clock:
- After the password login, there is NO time limit. The code polls
  the browser's cookies every 2s and the moment BOTH c_user and xs
  appear, it knows by itself that the ID is logged in and moves on
  to the next work (save cookies, next account) - no timer, no
  terminal input, no fixed wait.
- A captcha on the page is solved by the auto-solver first
  (reCAPTCHA image grid, Arkose press-and-hold). If the solver does
  not clear it, the code keeps watching for the user to solve it
  himself in the visible browser - still no time limit.
- OTP is auto-fetched first: when the code form appears, the code is
  fetched from the number's OTP URL (backup file, then
  input_Numbers.txt) and entered by the tool. The OTP files are
  read ONLY at that moment - never at startup, never an error when
  empty or missing. If no URL is found, the user enters the code
  himself in the visible browser and the poll detects login by
  itself.
- A bare checkpoint page is a stop: skip that account, no retry,
  batch moves on.
- Back on the login page (login form showing again, no challenge
  pending) is a stop too: the login failed, skip that account and
  open the next one - never sit stuck on it.
- A cookie set is only a success when BOTH c_user and xs are
  present.
- No gap between accounts: the next ID opens as soon as the
  previous one is done.
"""

import os
import random
import time

from playwright.sync_api import sync_playwright

from core.browser_launcher import launch_browser
from core.captcha_solver import captcha_type, solve_captcha
from core.otp_lookup import _confirm_state, two_step_auto_otp
from core.path_manager import get_base_storage_dir, get_output_dir
from ui.colors import CYAN, GREEN, RED, WHITE, YELLOW

DEFAULT_INPUT = "output/cookie_input.txt"

# Manual-solve window: after the auto-solver / auto-OTP fails, the tool
# watches the page for a human to solve it. If nobody solves it within
# this many seconds, the account is skipped and the next ID opens
# instead of the tool waiting on it forever.
MANUAL_WAIT_SECONDS = 120


def _pause(min_s, max_s):
    time.sleep(random.uniform(min_s, max_s))


def _manual_wait_expired(manual_state, manual_since, cur, now):
    """Manual-wait deadline state machine. Returns (state, since, expired).
    cur is the manual-wait state this poll ("captcha" / "otp" / "check" /
    "fb-challenge") or None when the page needs no manual action.
    - cur None -> no manual wait, reset.
    - cur changed -> new state, clock starts now.
    - cur same and over MANUAL_WAIT_SECONDS -> expired, skip this ID."""
    if cur is None:
        return None, None, False
    if manual_state != cur:
        return cur, now, False
    return cur, manual_since, now - manual_since > MANUAL_WAIT_SECONDS


def _type(page, selectors, text):
    """Type into the first selector that attaches. The login form's
    ids vary (and a page can load without the form at all, e.g. an
    error page), so a single hard selector must never raise and kill
    the batch. Returns True if typed, else False. Falls back to fill
    when click-typing is blocked by an overlay."""
    for sel in selectors:
        try:
            el = page.locator(sel).first
            el.wait_for(state="attached", timeout=5000)
            try:
                el.click(timeout=5000)
                el.press_sequentially(text, delay=70)
            except Exception:
                el.fill(text, timeout=5000)
            return True
        except Exception:
            continue
    return False


def _click(page, locators):
    for loc in locators:
        try:
            loc.click(timeout=5000)
            return True
        except Exception:
            continue
    return False


def parse_input_file(path):
    """uid|password per line, optional 3rd field = contact number
    (for the auto-OTP lookup). Extra fields after that are ignored."""
    accounts = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split("|")
            if len(parts) < 2 or not parts[0].strip():
                continue
            accounts.append({"uid": parts[0].strip(),
                             "password": parts[1].strip(),
                             "contact": parts[2].strip()
                             if len(parts) > 2 else ""})
    return accounts


def serialize_cookies(cookies):
    """Header-style string: name=value pairs joined by '; '."""
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies)


def _has_c_user(cookies):
    return any(c["name"] == "c_user" and c["value"] for c in cookies)


def _has_xs(cookies):
    """xs is the httpOnly session key. c_user alone is not a session:
    document.cookie returns c_user but never xs, so a cookie set
    without xs must never be saved as a success."""
    return any(c["name"] == "xs" and c["value"] for c in cookies)


def _body_text(page):
    try:
        return page.locator("body").inner_text().lower()
    except Exception:
        return ""


def _checkpoint(page):
    if "checkpoint" in page.url.lower():
        return True
    text = _body_text(page)
    return "checkpoint" in text


def _fb_challenge(page):
    """True when Facebook's own puzzle challenge is on the page:
    'Complete a challenge to verify you're a human' with a Start
    button and 'Try audio challenge instead'. This is NOT reCAPTCHA
    or Arkose - no auto-solver exists for it, so it is a manual-solve
    state only. Checked BEFORE _checkpoint so a challenge page is
    never skipped as a bare checkpoint, even if its URL has
    'checkpoint' in it."""
    text = _body_text(page)
    return ("solve a puzzle to continue" in text
            or "try audio challenge instead" in text)


def _feed_live(page):
    """Open the Facebook feed and confirm the ID is actually live.

    A suspended/disabled ID still carries c_user/xs cookies, so cookies
    alone never prove the ID is live. Navigate to the feed: a live ID
    shows the feed; a suspended/checkpoint ID lands on a suspension,
    appeal or checkpoint page instead. Returns True only when the feed
    itself opens - the cookie is extracted only for a live ID."""
    try:
        page.goto("https://www.facebook.com/",
                  wait_until="domcontentloaded", timeout=30000)
    except Exception:
        return False
    # Give the feed a chance to render (event-based: return as soon as
    # a feed marker appears). A suspended/checkpoint page never shows
    # one, so it falls through to the checks below after the timeout.
    try:
        page.wait_for_selector('[role="article"], [role="textbox"]',
                               timeout=8000)
    except Exception:
        pass
    try:
        _wu = (page.url or "").lower()
    except Exception:
        _wu = ""
    if "checkpoint" in _wu or "/login" in _wu or "two_step" in _wu:
        return False
    _body = _body_text(page)
    _dead = ("suspended", "your account has been disabled",
             "we disabled your account", "account has been disabled",
             "we've suspended", "appeal this decision")
    if any(w in _body for w in _dead):
        return False
    # Feed structure: feed posts, or the post composer. A live feed
    # always has one; a suspension/appeal page has neither (its appeal
    # box is caught by the dead-text check above).
    try:
        if page.locator('[role="article"]').count() > 0:
            return True
    except Exception:
        pass
    _live_text = ("what's on your mind", "whats on your mind",
                  "create a post", "create post")
    return any(w in _body for w in _live_text)


def _otp_present(page):
    """True when a two-step code form is on the page: the Confirmation
    code label, input[name="code"], or the approvals_code field."""
    try:
        if page.get_by_label("Confirmation code", exact=True).count() > 0:
            return True
    except Exception:
        pass
    try:
        if page.locator('input[name="code"]').count() > 0:
            return True
    except Exception:
        pass
    try:
        return page.locator('input[name="approvals_code"]').count() > 0
    except Exception:
        return False


def _login_form_visible(page):
    """True when the login form (email + password fields) is showing."""
    try:
        if page.locator('input[name="email"]').first.count() == 0:
            return False
    except Exception:
        return False
    try:
        if page.locator('input[name="pass"]').first.count() == 0:
            return False
    except Exception:
        return False
    return True


def _back_on_login(page):
    """True when the page is back on the login form with no challenge
    pending: the login failed and the account must be skipped. The
    caller requires this on 3 polls in a row, so a slow submit is
    never mistaken for a failed login."""
    if _otp_present(page):
        return False
    try:
        if "two_step" in page.url.lower():
            return False
    except Exception:
        pass
    if _checkpoint(page):
        return False
    if captcha_type(page) in ("recaptcha", "arkose", "hcaptcha",
                              "image-select", "text", "checkbox"):
        return False
    return _login_form_visible(page)


EMAIL_SELECTORS = ["input[name='email']", "#email"]
PASS_SELECTORS = ["input[name='pass']", "#pass", "input[type='password']"]


def _login(page, uid, password):
    """Password login for one already-created ID. Raises RuntimeError
    if the login form never appears, so the caller can record that
    account as failed and continue with the next one."""
    page.goto("https://www.facebook.com/login", timeout=60000)
    _pause(1.0, 2.0)
    if not _type(page, EMAIL_SELECTORS, uid):
        raise RuntimeError("login form not found")
    _pause(0.5, 1.5)
    if not _type(page, PASS_SELECTORS, password):
        raise RuntimeError("login form not found")
    _pause(0.5, 1.0)
    _click(page, [
        page.get_by_role("button", name="Log in").first,
        page.locator('input[type="submit"]').first,
        page.locator('button[type="submit"]').first,
    ])
    _pause(2.0, 3.0)


def _ensure_input_file(path):
    """True if the input file already exists. If missing, create an
    empty one (plus parent dirs) and return False, so the caller can
    tell the user to fill it and rerun."""
    if os.path.exists(path):
        return True
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8"):
        pass
    return False


def run_cookie_mode():
    """Standalone cookie extraction. Returns result list."""
    raw = input(f"Input file (uid|password per line) "
                f"[{DEFAULT_INPUT}]: ").strip()
    in_path = raw or DEFAULT_INPUT
    if not os.path.isabs(in_path):
        in_path = os.path.join(get_base_storage_dir(), in_path)
    out_path = os.path.join(get_output_dir(), "cookies_output.txt")
    in_name = os.path.basename(in_path)
    out_name = os.path.basename(out_path)
    if not _ensure_input_file(in_path):
        print(f"{YELLOW}Input file not found - created empty {in_name}. "
              f"Fill it with one uid|password per line, then run Mode 5 "
              f"again.{WHITE}")
        return []
    try:
        accounts = parse_input_file(in_path)
    except FileNotFoundError:
        print(f"{RED}Input file not found: {in_name}{WHITE}")
        return []
    if not accounts:
        print(f"{RED}{in_name} is empty - no accounts{WHITE}")
        return []
    print(f"{CYAN}Cookie extraction: {len(accounts)} IDs from {in_name}{WHITE}")
    with open(out_path, "w", encoding="utf-8"):
        pass
    results = []
    with sync_playwright() as pw:
        browser, _ = launch_browser(pw, browser_type="apostate", headless=False)
        try:
            for i, account in enumerate(accounts):
                uid = account["uid"]
                contact = account.get("contact", "")
                ctx = browser.new_context()
                page = ctx.new_page()
                try:
                    _login(page, uid, account["password"])
                    res = None
                    otp_noted = False
                    gate_noted = False
                    solver_noted = False
                    challenge_noted = False
                    solver_tried = False
                    otp_tried = False
                    back_on_login_polls = 0
                    manual_state = None
                    manual_since = None
                    # No time limit after login: watch the PAGE STATE.
                    # Logged in -> save + next. Checkpoint -> skip.
                    # Back on the login form -> skip, open the next ID.
                    # Captcha -> auto-solver once, then manual watch.
                    # Code form -> auto-OTP once, then manual watch.
                    while True:
                        cur = None
                        cookies = ctx.cookies()
                        if _has_c_user(cookies) and _has_xs(cookies):
                            # Cookies alone never prove the ID is live -
                            # a suspended ID still carries c_user/xs.
                            # Open the feed and confirm it loads before
                            # extracting; a suspended/checkpoint ID
                            # never shows the feed.
                            if _feed_live(page):
                                res = {"uid": uid, "ok": True,
                                       "cookies": serialize_cookies(cookies),
                                       "detail": "cookies extracted"}
                            else:
                                print(f"{RED}[Cookie] suspended for {uid} "
                                      f"- feed did not open, cookie not "
                                      f"extracted{WHITE}")
                                res = {"uid": uid, "ok": False,
                                       "cookies": "",
                                       "detail": "suspended - feed did not "
                                                 "open, cookie not "
                                                 "extracted"}
                            break
                        if _fb_challenge(page):
                            # Facebook's own puzzle challenge: no
                            # auto-solver for it. Manual solve only -
                            # the 2-min deadline below bounds the wait,
                            # then the ID is skipped.
                            cur = "fb-challenge"
                            if not challenge_noted:
                                print(f"{YELLOW}[Cookie] Facebook challenge "
                                      f"for {uid} - Start dabao aur puzzle "
                                      f"solve karo, waiting...{WHITE}")
                                challenge_noted = True
                        elif _checkpoint(page):
                            res = {"uid": uid, "ok": False, "cookies": "",
                                   "detail": "checkpoint - skipped, no retry"}
                            break
                        if _back_on_login(page):
                            back_on_login_polls += 1
                            if back_on_login_polls >= 3:
                                res = {"uid": uid, "ok": False, "cookies": "",
                                       "detail": "back on login page - "
                                                 "skipped, next ID"}
                                break
                        else:
                            back_on_login_polls = 0
                        _t = captcha_type(page)
                        if _t in ("recaptcha", "arkose"):
                            if not solver_tried:
                                solver_tried = True
                                if solve_captcha(page):
                                    print(f"{GREEN}[Cookie] captcha solved for "
                                          f"{uid}{WHITE}")
                                else:
                                    if not solver_noted:
                                        print(f"{YELLOW}[Cookie] captcha for {uid} "
                                              f"- solve it in the browser yourself, "
                                              f"waiting...{WHITE}")
                                        solver_noted = True
                                    cur = "captcha"
                            else:
                                cur = "captcha"
                        if (_confirm_state(page) == "needs-code"
                                or _otp_present(page)):
                            if not otp_tried:
                                otp_tried = True
                                if two_step_auto_otp(page, contact or None):
                                    print(f"{GREEN}[Cookie] OTP auto-entered "
                                          f"for {uid}{WHITE}")
                                else:
                                    if not otp_noted:
                                        print(f"{YELLOW}[Cookie] OTP asked for "
                                              f"{uid} - enter it in the browser "
                                              f"yourself, waiting...{WHITE}")
                                        otp_noted = True
                                    cur = "otp"
                            else:
                                cur = "otp"
                        elif "two_step" in page.url:
                            if not gate_noted:
                                print(f"{YELLOW}[Cookie] check for {uid} "
                                      f"- solve it in the browser yourself, "
                                      f"waiting...{WHITE}")
                                gate_noted = True
                            cur = "check"
                        # Manual-wait deadline: the page-state exits above
                        # (logged in / checkpoint / back on login) still fire
                        # immediately. This only bounds the states where a
                        # human must act: if nobody solves it within
                        # MANUAL_WAIT_SECONDS, skip this ID and open the
                        # next one instead of waiting on it forever.
                        manual_state, manual_since, _expired = \
                            _manual_wait_expired(manual_state, manual_since,
                                                 cur, time.monotonic())
                        if _expired:
                            res = {"uid": uid, "ok": False, "cookies": "",
                                   "detail": "manual solve nahi hua "
                                             f"({MANUAL_WAIT_SECONDS // 60} min) - "
                                             "skipped, next ID"}
                            break
                        time.sleep(2)
                except Exception as e:
                    # One account's unexpected failure must never kill
                    # the batch: record it and move to the next account.
                    res = {"uid": uid, "ok": False, "cookies": "",
                           "detail": f"login error: {e}"}
                finally:
                    ctx.close()
                res["password"] = account["password"]
                results.append(res)
                if res["ok"]:
                    with open(out_path, "a", encoding="utf-8") as f:
                        f.write(f"{res['uid']}|{res['password']}|"
                                f"{res['cookies']}\n")
                    print(f"{GREEN}[{uid}] cookies extracted{WHITE}")
                else:
                    print(f"{RED}[{uid}] {res['detail']}{WHITE}")
        finally:
            browser.close()
    done = sum(1 for r in results if r["ok"])
    print(f"{CYAN}Done: {done}/{len(results)} cookies saved to "
          f"{out_name}{WHITE}")
    return results

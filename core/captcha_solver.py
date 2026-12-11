"""
Captcha auto-solver for FB-AUTO-CR (ported from the FB-EC2-Creator driver).

Solves, on the page, in order:
  1. Google reCAPTCHA - checkbox click, then the image grid round by
     round, classified by the local ONNX models (fine-tuned v2 primary,
     VisionAI 57k, then one per-label .ort classifier each). A model
     file that is absent simply disables that step - the solver falls
     through to the next classifier instead of failing.
  2. Arkose MatchKey press-and-hold - human approach (two moves, hover
     pause), 9-11s hold drifting inside the button, then release.

Nothing here is a timer on the challenge: solve_captcha() tries once
and returns True/False. The caller watches the page state (logged in,
back on login, checkpoint) and decides what to do next - the solver
never waits out a challenge on a clock.

Model files live under <repo>/models/:
  recaptcha_finetuned.onnx          (primary, 6 classes)
  recaptcha_classification_57k.onnx (fallback, NOT shipped - 113 MB)
  <label>.ort                       (per-label fallback, 7 shipped)
  yolo11m-seg.onnx                  (4x4 grid, NOT shipped - unvalidated)
"""

import random
import re
import time
from pathlib import Path

from core.human_behavior import human_click, human_mouse_move, human_pause
from core.path_manager import get_output_dir
from ui.colors import CYAN, GREEN, RED, WHITE, YELLOW

_TOOL_ROOT = Path(__file__).resolve().parent.parent
_MODELS_DIR = _TOOL_ROOT / "models"
_DEBUG_DIR = Path(get_output_dir())


def _say(msg, color=CYAN):
    print(f"{color}[Captcha] {msg}{WHITE}")


# ----------------------------------------------------------------------
# Challenge type
# ----------------------------------------------------------------------

def _has_gate(page):
    """True when the page still shows a Facebook gate (checkpoint / human
    check), judged by body text - the solver's own gate check."""
    try:
        body = page.locator("body").inner_text(timeout=4000).lower()
    except Exception:
        return False
    return ("checkpoint" in body or "confirm that you're human" in body
            or "we need to verify" in body
            or "confirm your identity" in body)


def captcha_type(page):
    """Identify what challenge is on the page. Returns one of: none,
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
    if _has_gate(page):
        return "other"
    return "none"


# ----------------------------------------------------------------------
# Google reCAPTCHA
# ----------------------------------------------------------------------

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
    """'Select all squares with traffic lights' -> 'traffic_light'."""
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
        _path = _MODELS_DIR / "recaptcha_finetuned.onnx"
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
        _say(f"fine-tuned classify failed ({str(_e)[:60]})", YELLOW)
        return None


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
        _path = _MODELS_DIR / "recaptcha_classification_57k.onnx"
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
        _say(f"VisionAI classify failed ({str(_e)[:60]})", YELLOW)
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
        _say(f"solver deps missing ({str(_e)[:60]}) - "
             f"install onnxruntime + pillow + numpy", YELLOW)
        return None
    try:
        if label not in _RECAPTCHA_SESSIONS:
            _mp = _MODELS_DIR / f"{label}.ort"
            if not _mp.exists():
                _say(f"no model for '{label}' (missing {_mp.name})", YELLOW)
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
        _say(f"classify failed ({str(_e)[:80]})", YELLOW)
        return None


_RECAPTCHA_DOWNLOAD_MAX_BYTES = 5 * 1024 * 1024
_FALLBACK_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/156.0.8078.80 Safari/537.36")


def _recaptcha_download(url):
    """Fetch one reCAPTCHA tile image. Returns bytes or None."""
    try:
        import requests as _rq
        _r = _rq.get(url, timeout=15, stream=True,
                     headers={"User-Agent": _FALLBACK_UA})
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
    """4x4 grid via YOLO11m-seg bounding-box overlap. Returns a list of
    cell indexes, or None if it cannot run. Non-COCO labels return None
    so the caller falls back to the per-tile classifier."""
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
        _say(f"solver deps missing ({str(_e)[:60]})", YELLOW)
        return None
    _bg_bytes = _recaptcha_download(bg_url) if isinstance(bg_url, str) else None
    if not _bg_bytes:
        return None
    try:
        (_DEBUG_DIR / "recaptcha_bg_4x4.png").write_bytes(_bg_bytes)
    except Exception:
        pass
    try:
        if not hasattr(_recaptcha_solve_4x4, "_sess"):
            _p = _MODELS_DIR / "yolo11m-seg.onnx"
            if not _p.exists():
                _say("yolo11m-seg.onnx missing", YELLOW)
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
        _say(f"YOLO11 {label} kept {len(_kept)} box(es)")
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
        _say(f"YOLO11 bbox picked {len(_picked)} cell(s): {_picked}")
        return _picked
    except Exception as _e:
        _say(f"YOLO11 solve failed ({str(_e)[:80]})", YELLOW)
        return None


def _recaptcha_classify_grid(bg_url, label, grid):
    """Crop the background image into grid*grid tiles and classify each
    with the label model. Returns a list of cell indexes to click."""
    try:
        from PIL import Image as _Image
        import io as _io
    except Exception as _e:
        _say(f"solver deps missing ({str(_e)[:60]})", YELLOW)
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
        _say(f"grid classify failed ({str(_e)[:80]})", YELLOW)
        return None


def _recaptcha_solve(page, max_rounds=3):
    """Solve a Google reCAPTCHA on the page with the local ONNX models.
    Clicks the checkbox, then solves the image grid round by round.
    Returns True when the checkbox ends up checked, else False."""
    try:
        for _stale in list(_DEBUG_DIR.glob("recaptcha_tile_*.png")) + \
                list(_DEBUG_DIR.glob("recaptcha_picked_*.png")) + \
                list(_DEBUG_DIR.glob("recaptcha_bg_4x4.png")):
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
            _say("checkbox clicked")
        except Exception:
            pass
        for _ in range(30):
            page.wait_for_timeout(1000)
            if _recaptcha_is_checked(page):
                _say("checkbox checked - no image challenge", GREEN)
                return True
            _anchor, _bframe = _recaptcha_frames(page)
            if _bframe is not None:
                try:
                    if _bframe.locator("#rc-imageselect").count() > 0:
                        _say("image challenge is showing")
                        break
                except Exception:
                    pass
        else:
            _say("image challenge never appeared after checkbox click", YELLOW)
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
            _say("could not read the task prompt", YELLOW)
            return False
        _say(f"round {_round + 1} task='{_label}'")
        try:
            _cells = _bframe.locator("table tr td")
            _n = _cells.count()
        except Exception:
            return False
        if _n not in (9, 16):
            _say(f"unexpected grid size {_n}", YELLOW)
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
                _say("YOLO unavailable for this label - trying "
                     "per-tile classifier fallback", YELLOW)
                _picked = _recaptcha_classify_grid(_bg, _label, 4)
                if _picked is None:
                    return False
                _say(f"classifier fallback picked {len(_picked)} cell(s)")
            if not _picked:
                _say("YOLO picked nothing - trying "
                     "per-tile classifier fallback", YELLOW)
                _picked = _recaptcha_classify_grid(_bg, _label, 4)
                if _picked is None:
                    return False
                _say(f"classifier fallback picked {len(_picked)} cell(s)")
            for _i in _picked:
                try:
                    human_click(page, _cells.nth(_i))
                    time.sleep(random.uniform(0.4, 0.9))
                except Exception:
                    pass
            try:
                page.screenshot(
                    path=str(_DEBUG_DIR / f"recaptcha_picked_r{_round + 1}.png"))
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
                    _say("SOLVED - checkbox checked", GREEN)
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
                _tp = (_DEBUG_DIR / f"recaptcha_tile_r{_round + 1}"
                       f"_{_i}.png")
                _tp.write_bytes(_data)
            except Exception:
                pass
        if not _scores:
            _say("no tile could be classified", YELLOW)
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
        _say(f"picking {len(_pick)} tile(s) "
             f"(top conf {max(_scores.values()):.2f})")
        for _i in _pick:
            try:
                human_click(page, _cells.nth(_i))
                time.sleep(random.uniform(0.4, 0.9))
            except Exception:
                pass
        try:
            page.screenshot(
                path=str(_DEBUG_DIR / f"recaptcha_picked_r{_round + 1}.png"))
            _say(f"post-pick screenshot saved (round {_round + 1})")
        except Exception:
            pass
        try:
            human_click(page, _bframe.locator("#recaptcha-verify-button"))
        except Exception:
            pass
        for _ in range(15):
            page.wait_for_timeout(1000)
            if _recaptcha_is_checked(page):
                _say("SOLVED - checkbox checked", GREEN)
                return True
            try:
                if _bframe.locator("#rc-imageselect").count() == 0:
                    return _recaptcha_is_checked(page)
            except Exception:
                pass
    return _recaptcha_is_checked(page)


# ----------------------------------------------------------------------
# Arkose MatchKey press-and-hold
# ----------------------------------------------------------------------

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
    widget at all returns False."""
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


# ----------------------------------------------------------------------
# Public entry
# ----------------------------------------------------------------------

def solve_captcha(page):
    """Try to auto-solve whatever captcha is on the page. Returns True
    when the challenge cleared, False when there is nothing to solve or
    the solve did not clear it (caller keeps the manual-watch path)."""
    _t = captcha_type(page)
    if _t == "recaptcha":
        _say("reCAPTCHA found - solving")
        return _recaptcha_solve(page)
    if _t == "arkose":
        _say("Arkose press-and-hold found - solving")
        return _arkose_solve_press_hold(page)
    return False

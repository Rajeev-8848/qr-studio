"""QR Studio - a small QR code generator built with Flask.
Routes
  GET    /                    the web page
  POST   /api/generate        create a QR code (JSON in, JSON out)
  GET    /api/history         list recently generated QR codes
  GET    /api/qr/<id>.<ext>   get a QR code image (png or svg)
"""
import json
import re
import threading
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
import qrcode
from flask import Flask, abort, jsonify, render_template, request, send_file
from PIL import Image
from qrcode.constants import (
    ERROR_CORRECT_H,
    ERROR_CORRECT_L,
    ERROR_CORRECT_M,
    ERROR_CORRECT_Q,
)
from qrcode.exceptions import DataOverflowError
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "generated"      
HISTORY_FILE = DATA_DIR / "history.json"
MAX_HISTORY = 12                       
MAX_TEXT_LENGTH = 1000

ERROR_LEVELS = {"L": ERROR_CORRECT_L, "M": ERROR_CORRECT_M,
                "Q": ERROR_CORRECT_Q, "H": ERROR_CORRECT_H}
ALLOWED_SIZES = {256, 512, 1024}
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ITEM_ID = re.compile(r"^[0-9a-f]{32}$")
app = Flask(
    __name__,
    template_folder=".",
    static_folder=".",
    static_url_path="/static"
)
DATA_DIR.mkdir(exist_ok=True)
lock = threading.Lock()                
class ValidationError(Exception):
    """Raised when the user's input is not valid."""
def build_payload(kind, content):
    """Check the input and return the text that will be stored in the QR code."""
    content = (content or "").strip()
    if not content:
        raise ValidationError("Please enter some content first.")
    if kind == "url":
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", content):
            content = "https://" + content       # allow "example.com"
        parts = urlparse(content)
        if parts.scheme not in ("http", "https") or "." not in parts.netloc:
            raise ValidationError("Enter a valid URL, for example https://example.com.")
        return content
    if kind == "text":
        if len(content) > MAX_TEXT_LENGTH:
            raise ValidationError(f"Text must be {MAX_TEXT_LENGTH} characters or fewer.")
        return content
    if kind == "email":
        if not EMAIL.match(content):
            raise ValidationError("Enter a valid email address, for example name@example.com.")
        return "mailto:" + content
    if kind == "phone":
        if not re.match(r"^\+?[\d\s().-]+$", content):
            raise ValidationError("Phone numbers can only contain digits, spaces, + ( ) and -.")
        digits = re.sub(r"\D", "", content)
        if not 7 <= len(digits) <= 15:
            raise ValidationError("Enter a phone number with 7 to 15 digits.")
        return "tel:" + ("+" if content.startswith("+") else "") + digits
    raise ValidationError("Choose a content type.")
def luminance(hex_color):
    """Relative luminance of a #RRGGBB color (used for the contrast check)."""
    channels = []
    for i in (1, 3, 5):
        c = int(hex_color[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
def check_colors(fg, bg):
    if not (HEX_COLOR.match(fg or "") and HEX_COLOR.match(bg or "")):
        raise ValidationError("Colors must be valid hex values like #000000.")
    lighter, darker = sorted((luminance(fg), luminance(bg)), reverse=True)
    if (lighter + 0.05) / (darker + 0.05) < 3:
        raise ValidationError("Foreground and background colors are too similar to scan. "
                              "Choose colors with more contrast.")
def make_qr(payload, ec, border=4):
    qr = qrcode.QRCode(version=None, error_correction=ERROR_LEVELS[ec],
                       box_size=10, border=border)
    qr.add_data(payload)
    qr.make(fit=True)
    return qr
def render_png(qr, fg, bg, size):
    """Draw the QR code large, then scale it to exactly size x size pixels."""
    modules = qr.modules_count + 2 * qr.border
    box = max(1, -(-size // modules)) * 2            # draw at 2x for sharp edges
    qr.box_size = box
    image = qr.make_image(fill_color=fg, back_color=bg).get_image().convert("RGB")
    image = image.resize((size, size), Image.LANCZOS)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
def render_svg(qr, fg, bg, size):
    """Build an SVG by hand: one path with a horizontal bar per run of dark modules."""
    matrix = qr.get_matrix()                           # includes the quiet-zone border
    n = len(matrix)
    bars = []
    for y, row in enumerate(matrix):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                bars.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" '
            f'width="{size}" height="{size}" shape-rendering="crispEdges">'
            f'<rect width="{n}" height="{n}" fill="{bg}"/>'
            f'<path d="{"".join(bars)}" fill="{fg}"/></svg>')
def read_history():
    if not HISTORY_FILE.exists():
        return []
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
def write_history(items):
    HISTORY_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")
def with_urls(item):
    item = dict(item)
    item["png_url"] = f"/api/qr/{item['id']}.png"
    item["svg_url"] = f"/api/qr/{item['id']}.svg"
    return item
@app.get("/")
def index():
    return render_template("index.html")
@app.post("/api/generate")
def generate():
    data = request.get_json(silent=True) or {}
    kind = data.get("type", "")
    ec = data.get("ec", "M")
    fg = data.get("fg", "")
    bg = data.get("bg", "")
    try:
        size = int(data.get("size", 512))
        if size not in ALLOWED_SIZES or ec not in ERROR_LEVELS:
            raise ValidationError("Choose a valid size and error correction level.")
        payload = build_payload(kind, data.get("content"))
        check_colors(fg, bg)
        qr = make_qr(payload, ec)
    except ValueError:
        return jsonify(error="Choose a valid size and error correction level."), 400
    except ValidationError as error:
        return jsonify(error=str(error)), 400
    except DataOverflowError:
        return jsonify(error="That content is too long for a QR code. Try something shorter."), 400
    item_id = uuid.uuid4().hex
    (DATA_DIR / f"{item_id}.png").write_bytes(render_png(qr, fg, bg, size))
    (DATA_DIR / f"{item_id}.svg").write_text(render_svg(qr, fg, bg, size), encoding="utf-8")
    item = {
        "id": item_id,
        "type": kind,
        "content": payload,
        "created": datetime.now(timezone.utc).isoformat(),
        "fg": fg, "bg": bg, "size": size, "ec": ec,
    }
    with lock:
        history = [item] + read_history()
        for old in history[MAX_HISTORY:]:   
            for ext in ("png", "svg"):
                (DATA_DIR / f"{old['id']}.{ext}").unlink(missing_ok=True)
        write_history(history[:MAX_HISTORY])
    return jsonify(item=with_urls(item)), 201
@app.get("/api/history")
def history():
    with lock:
        items = read_history()
    return jsonify(items=[with_urls(item) for item in items])
@app.get("/api/qr/<item_id>.<ext>")
def get_qr(item_id, ext):
    if not ITEM_ID.match(item_id) or ext not in ("png", "svg"):
        abort(404)
    path = DATA_DIR / f"{item_id}.{ext}"
    if not path.exists():
        abort(404)
    mimetype = "image/png" if ext == "png" else "image/svg+xml"
    return send_file(path, mimetype=mimetype,
                     as_attachment=request.args.get("download") == "1",
                     download_name=f"qr-studio-{item_id[:8]}.{ext}")
if __name__ == "__main__":
    app.run(debug=True)
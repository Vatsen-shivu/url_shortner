import os
import re
import sqlite3
import string
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

from flask import Flask, jsonify, redirect, render_template_string, request


DB_PATH = os.environ.get("URL_SHORTENER_DB", "url_shortener.sqlite3")
CODE_ALPHABET = string.digits + string.ascii_lowercase + string.ascii_uppercase  # base62
CODE_MIN_LEN = 6
MAX_URL_LEN = 2048


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS urls (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              code TEXT UNIQUE NOT NULL,
              long_url TEXT NOT NULL,
              created_at TEXT NOT NULL,
              clicks INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_urls_code ON urls(code);")


def base62_encode(num: int) -> str:
    if num < 0:
        raise ValueError("num must be >= 0")
    if num == 0:
        return CODE_ALPHABET[0]
    base = len(CODE_ALPHABET)
    out = []
    while num > 0:
        num, rem = divmod(num, base)
        out.append(CODE_ALPHABET[rem])
    return "".join(reversed(out))


def normalize_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("URL is required")
    if len(raw) > MAX_URL_LEN:
        raise ValueError(f"URL too long (max {MAX_URL_LEN})")

    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = "https://" + raw

    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only http/https URLs are supported")
    if not parsed.netloc:
        raise ValueError("Invalid URL (missing host)")
    return raw


@dataclass(frozen=True)
class ShortenResult:
    code: str
    long_url: str
    short_url: str


def shorten_url(long_url: str, base_url: str) -> ShortenResult:
    normalized = normalize_url(long_url)

    with get_conn() as conn:
        # If URL already exists, return existing code.
        existing = conn.execute(
            "SELECT code, long_url FROM urls WHERE long_url = ? LIMIT 1", (normalized,)
        ).fetchone()
        if existing:
            code = str(existing["code"])
            return ShortenResult(code=code, long_url=normalized, short_url=base_url + code)

        cur = conn.execute(
            "INSERT INTO urls(code, long_url, created_at) VALUES(?, ?, ?)",
            ("", normalized, utc_now_iso()),
        )
        row_id = int(cur.lastrowid)
        code = base62_encode(row_id).rjust(CODE_MIN_LEN, CODE_ALPHABET[0])

        # Collision is extremely unlikely, but enforce uniqueness.
        conn.execute("UPDATE urls SET code = ? WHERE id = ?", (code, row_id))

    return ShortenResult(code=code, long_url=normalized, short_url=base_url + code)


def resolve_code(code: str) -> Optional[str]:
    code = (code or "").strip()
    if not code:
        return None
    with get_conn() as conn:
        row = conn.execute("SELECT id, long_url FROM urls WHERE code = ? LIMIT 1", (code,)).fetchone()
        if not row:
            return None
        conn.execute("UPDATE urls SET clicks = clicks + 1 WHERE id = ?", (int(row["id"]),))
        return str(row["long_url"])


def stats_for_code(code: str) -> Optional[dict]:
    code = (code or "").strip()
    if not code:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT code, long_url, created_at, clicks FROM urls WHERE code = ? LIMIT 1", (code,)
        ).fetchone()
        return dict(row) if row else None


INDEX_HTML = """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Python URL Shortener</title>
    <style>
      :root { color-scheme: light dark; }
      body { font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif; margin: 0; }
      .wrap { max-width: 860px; margin: 0 auto; padding: 32px 16px; }
      .card { border: 1px solid rgba(127,127,127,.35); border-radius: 16px; padding: 20px; backdrop-filter: blur(6px); }
      h1 { margin: 0 0 8px; font-size: 26px; }
      p { margin: 0 0 16px; opacity: .85; }
      form { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
      input[type="url"], input[type="text"] { flex: 1 1 520px; padding: 12px 12px; border-radius: 12px; border: 1px solid rgba(127,127,127,.4); background: transparent; }
      button { padding: 12px 14px; border-radius: 12px; border: 1px solid rgba(127,127,127,.4); cursor: pointer; background: rgba(127,127,127,.12); }
      .row { margin-top: 14px; display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
      .pill { padding: 10px 12px; border-radius: 12px; border: 1px dashed rgba(127,127,127,.5); word-break: break-all; }
      a { color: inherit; }
      .muted { opacity: .8; font-size: 14px; }
      .error { color: #b00020; }
      .ok { color: #0b7a28; }
      .footer { margin-top: 18px; opacity: .75; font-size: 13px; }
      code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
    </style>
  </head>
  <body>
    <div class="wrap">
      <div class="card">
        <h1>URL Shortener</h1>
        <p>Paste a long URL and get a short link that redirects.</p>

        <form id="f">
          <input id="u" name="url" type="url" placeholder="https://example.com/some/very/long/url" required />
          <button type="submit">Shorten</button>
        </form>

        <div class="row" id="out" style="display:none;">
          <div class="pill"><span class="muted">Short URL:</span> <a id="short" href="#" target="_blank" rel="noreferrer"></a></div>
          <button type="button" id="copy">Copy</button>
          <div class="pill muted" id="meta"></div>
        </div>
        <div class="row" id="err" style="display:none;">
          <div class="pill error" id="errtxt"></div>
        </div>

        <div class="footer">
          API: <code>POST /api/shorten</code> (JSON: <code>{"url": "..."}</code>) ·
          Stats: <code>GET /api/stats/&lt;code&gt;</code>
        </div>
      </div>
    </div>

    <script>
      const f = document.getElementById('f');
      const u = document.getElementById('u');
      const out = document.getElementById('out');
      const shortA = document.getElementById('short');
      const copyBtn = document.getElementById('copy');
      const meta = document.getElementById('meta');
      const err = document.getElementById('err');
      const errtxt = document.getElementById('errtxt');

      function showErr(msg) {
        err.style.display = '';
        errtxt.textContent = msg;
        out.style.display = 'none';
      }
      function showOk(data) {
        err.style.display = 'none';
        out.style.display = '';
        shortA.textContent = data.short_url;
        shortA.href = data.short_url;
        meta.textContent = `code=${data.code}`;
      }

      f.addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          const r = await fetch('/api/shorten', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: u.value })
          });
          const data = await r.json();
          if (!r.ok) throw new Error(data.error || 'Failed to shorten');
          showOk(data);
        } catch (e) {
          showErr(e.message || String(e));
        }
      });

      copyBtn.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(shortA.href);
          copyBtn.textContent = 'Copied';
          setTimeout(() => copyBtn.textContent = 'Copy', 900);
        } catch {
          showErr('Clipboard copy failed');
        }
      });
    </script>
  </body>
</html>
"""


app = Flask(__name__)
init_db()


@app.get("/health")
def health():
    return jsonify({"ok": True})


@app.get("/")
def index():
    return render_template_string(INDEX_HTML)


@app.post("/api/shorten")
def api_shorten():
    payload = request.get_json(silent=True) or {}
    long_url = payload.get("url") if isinstance(payload, dict) else None
    base_url = os.environ.get("BASE_URL") or request.host_url
    if not base_url.endswith("/"):
        base_url += "/"
    try:
        res = shorten_url(long_url, base_url=base_url)
        return jsonify({"code": res.code, "long_url": res.long_url, "short_url": res.short_url})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/stats/<code>")
def api_stats(code: str):
    data = stats_for_code(code)
    if not data:
        return jsonify({"error": "Not found"}), 404
    base_url = os.environ.get("BASE_URL") or request.host_url
    if not base_url.endswith("/"):
        base_url += "/"
    data["short_url"] = base_url + data["code"]
    return jsonify(data)


@app.get("/<code>")
def go(code: str):
    dest = resolve_code(code)
    if not dest:
        return jsonify({"error": "Not found"}), 404
    return redirect(dest, code=302)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="127.0.0.1", port=port, debug=True)


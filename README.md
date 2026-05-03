# URL Shortener (Python + Flask)

A simple URL shortener built with **Python**, **Flask**, and **SQLite**.
It lets you convert long URLs into short links, redirect using short codes, and view click statistics.

## Features

- Shorten long URLs using `POST /api/shorten`
- Redirect short URLs via `/<code>`
- Track clicks for each short URL
- View stats with `GET /api/stats/<code>`
- Built-in web UI at `/`
- URL validation and normalization
- Persistent storage using SQLite (`url_shortener.sqlite3`)
- Health check endpoint at `/health`

## Tech Stack

- Python 3
- Flask
- SQLite (built-in `sqlite3` module)

## Project Structure

- `url_shortener.py` - main Flask app, API endpoints, DB logic, and embedded frontend UI

## How It Works

1. A long URL is submitted from the UI or API.
2. The URL is validated and normalized (adds `https://` if missing).
3. The app stores the URL in SQLite and generates a unique short code using Base62 encoding.
4. Visiting `/<code>` redirects to the original URL and increments click count.
5. Stats can be fetched anytime using the stats endpoint.

## API Endpoints

### `GET /health`

Check if service is running.

**Response**

```json
{ "ok": true }
```

### `POST /api/shorten`

Create a short URL.

**Request Body**

```json
{ "url": "https://example.com/very/long/link" }
```

**Success Response**

```json
{
  "code": "00000a",
  "long_url": "https://example.com/very/long/link",
  "short_url": "http://127.0.0.1:8000/00000a"
}
```

**Error Response**

```json
{ "error": "Only http/https URLs are supported" }
```

### `GET /api/stats/<code>`

Get analytics for a short URL.

**Example Response**

```json
{
  "code": "00000a",
  "long_url": "https://example.com/very/long/link",
  "created_at": "2026-05-01T18:20:00+00:00",
  "clicks": 5,
  "short_url": "http://127.0.0.1:8000/00000a"
}
```

### `GET /<code>`

Redirects to the original long URL (`302`).

## Installation & Run

1. Clone the repository
2. Create and activate a virtual environment
3. Install Flask
4. Run the app

```bash
pip install flask
python url_shortener.py
```

Server starts at: `http://127.0.0.1:8000`

## Environment Variables

- `PORT` (default: `8000`)
- `BASE_URL` (optional; used in generated short URLs)
- `URL_SHORTENER_DB` (default: `url_shortener.sqlite3`)

## Example cURL Commands

Shorten URL:

```bash
curl -X POST http://127.0.0.1:8000/api/shorten \
  -H "Content-Type: application/json" \
  -d "{\"url\":\"example.com/docs\"}"
```

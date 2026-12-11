# AI Job Hunter PWA

Personal Automated Job Aggregator, AI Matcher, and Mobile Web Push Notifier — built to run at **$0/month** on free-tier infrastructure.

---

## 1. System Architecture

The system decouples heavy background scraping/AI scoring from the user-facing web dashboard, using **Supabase (PostgreSQL)** as the central state store:

```mermaid
flowchart LR
    GHA["GitHub Actions<br/>(Cron 3x/day WIB)"] -->|1. Scrape & Pre-filter| PyScrape["worker/scrape.py<br/>(python-jobspy)"]
    PyScrape -->|2. Upsert unique SHA-256| DB[("Supabase PostgreSQL<br/>jobs / user_preferences / push_subscriptions")]
    GHA -->|3. Score unscored jobs| PyScore["worker/scorer.py<br/>(Gemini API)"]
    PyScore <-->|Read CV & Update match_score| DB
    GHA -->|4. Push Alerts & Cleanup| PyNotify["worker/notifier.py<br/>(pywebpush + VAPID)"]
    PyNotify -->|Read subscriptions & >30d cleanup| DB
    PyNotify -->|Web Push| Phone["Mobile / Desktop PWA<br/>(sw.js)"]
    User["User"] <-->|Browse, Filter, Save/Apply, Settings| Next["Next.js App Router<br/>(Vercel Hobby)"]
    Next <-->|Server-side API Routes| DB
```

---

## 2. Tech Stack & Free-Tier Tools

| Layer | Technology / Tool | Role | Cost |
| --- | --- | --- | --- |
| **Job Scraper** | Python + `python-jobspy` | Fetches recent postings (`<= 24h`) from LinkedIn & Indeed with anti-blocking random jitter. | $0 |
| **Scheduler / Worker** | GitHub Actions (`.github/workflows/job_hunt.yml`) | Runs `scrape.py` → `scorer.py` → `notifier.py` 3× daily (`08:00`, `13:00`, `19:00` WIB). | $0 |
| **AI Scoring Engine** | Google Gemini API (`gemini-3.5-flash-lite`) via `google-genai` | Evaluates job descriptions against CV with Structured JSON Output (`match_score`, skills, red flags, summary). | $0 |
| **Database** | Supabase (PostgreSQL + RLS) | Stores `jobs`, `user_preferences`, and `push_subscriptions` (500 MB free tier). | $0 |
| **Frontend PWA** | Next.js (App Router), TypeScript, Tailwind CSS | Responsive dashboard, status tracking, settings editor, and installable PWA (`manifest.json`, `sw.js`). | $0 |
| **Hosting** | Vercel (Hobby Plan) | Serves `web/` over HTTPS (required for Service Workers & Web Push). | $0 |
| **Push Notifications** | Native Web Push (`pywebpush` + VAPID) | Sends direct browser/mobile push alerts without Firebase or third-party quotas. | $0 |

---

## 3. Core Mechanisms

### A. Job Collection, Pre-Filtering & Deduplication (`worker/scrape.py`, `worker/filters.py`)
1. Reads `target_roles`, `locations`, and `excluded_keywords` from `user_preferences` (or `.env` fallback).
2. Queries LinkedIn & Indeed via `python-jobspy` with random sleep jitter (`2–5s`) between queries to avoid `HTTP 429`.
3. **Deterministic Pre-Filter (FR-03):** Rejects rows missing required fields, non-Latin script titles, or matching `excluded_keywords` (via word-boundary regex) *before* database insertion to save LLM quota.
4. **Deduplication (FR-02):** Computes `SHA-256(normalized_company | normalized_title | normalized_location)` as `job_hash` and upserts with `ignore_duplicates=True`.

### B. AI Scoring Engine (`worker/scorer.py`)
1. Fetches unscored jobs (`match_score IS NULL`) and `user_preferences.cv_summary`.
2. Sends each posting to Gemini API with a Pydantic-enforced **Structured JSON Output** schema:
   - `match_score` (`0–100`)
   - `matched_skills` (`string[]`)
   - `missing_skills` (`string[]`)
   - `red_flags` (`string[]`)
   - `summary` (2 concise sentences)
3. Includes rate-limit pacing (`4.5s` delay) and exponential backoff with jitter on `429` / `5xx` errors.

### C. Web Push Notifications & Auto-Cleanup (`worker/notifier.py`)
1. Queries jobs where `match_score >= min_alert_score` and `notified = FALSE`.
2. Sends VAPID-signed Web Push payloads to all endpoints in `push_subscriptions` (automatically pruning expired `404`/`410` subscriptions), then marks `notified = TRUE`.
3. **Auto-Cleanup:** Deletes jobs older than `RETENTION_DAYS` (default `30` days) whose status is `new`, `rejected`, or `archived`, while preserving `saved` and `applied` jobs.

### D. PWA Dashboard & API (`web/`)
- **Dashboard (`/`):** Displays jobs sorted by `match_score` DESC, with quick filters (`All`, `High Match >= 80`, `Saved`, `Applied`), status actions (`Save`, `Applied`, `Skip`), and direct `Apply` links.
- **Settings (`/settings`):** Edits `cv_summary`, `target_roles`, `locations`, `excluded_keywords`, and `min_alert_score` in Supabase (takes effect on the next scrape/score run).
- **PWA & Push (`web/public/sw.js`, `PushSubscribeButton.tsx`):** Registers the Service Worker, subscribes via `PushManager` on user click (iOS Safari 16.4+ & Android Chrome), and opens the app on notification click.

### E. GitHub Actions Workflow (`.github/workflows/job_hunt.yml`)
- **Triggers:**
  - `schedule`: Runs 3× daily at `01:00`, `06:00`, and `12:00` UTC (`08:00`, `13:00`, `19:00` WIB).
  - `workflow_dispatch`: Supports manual runs with `dry_run` (`true`/`false`) and `scorer_limit` (default `25`) inputs.
- **Concurrency & Limits:** Uses `concurrency` group `ai-job-hunter-pipeline` (`cancel-in-progress: false`) and `timeout-minutes: 15` so overlapping runs do not collide.
- **Execution Steps (`scrape-and-score` job on `ubuntu-latest`):**
  1. `actions/checkout@v4` & `actions/setup-python@v5` (Python `3.12` with `pip` cache on `worker/requirements.txt`).
  2. Installs Python dependencies (`pip install -r worker/requirements.txt`).
  3. Runs `python worker/scrape.py` (or `--dry-run`).
  4. Runs `python worker/scorer.py` (or `--dry-run`).
  5. Runs `python worker/notifier.py` (or `--dry-run`) — sends Web Push alerts and executes 30-day auto-cleanup.
- **Secrets & Variables:**
  - **Required Secrets:** `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`.
  - **Optional Variables:** `SCRAPER_SITES`, `SCRAPER_HOURS_OLD`, `SCRAPER_RESULTS_WANTED`, `GEMINI_MODEL`, `SCORER_BATCH_SIZE`, `SCORER_DELAY_SEC`, `VAPID_SUBJECT`.

---

## 4. Database Schema (`supabase/migrations/001_initial_schema.sql`)
- `user_preferences` — CV summary, target roles, locations, excluded keywords, `min_alert_score`.
- `jobs` — Unique `job_hash`, job metadata, `match_score`, `ai_analysis` (`JSONB`), `status`, `notified`.
- `push_subscriptions` — Browser/device `endpoint`, `p256dh`, `auth`, `user_agent`.

---

## 5. Local Development

### Python Worker
```bash
# Run unit tests (13 tests)
worker/.venv/bin/python -m pytest -v worker/tests/

# Run scraper / scorer / notifier locally
worker/.venv/bin/python worker/scrape.py --dry-run
worker/.venv/bin/python worker/scorer.py --mock --dry-run --limit 5
worker/.venv/bin/python worker/notifier.py --dry-run
```

### Next.js PWA
```bash
cd web
npm run dev      # http://localhost:3000
npm run build    # Production build check
```


---

## 6. Usage Flow (Alur Penggunaan)

### 1. Setup Awal (Sekali Saja)
1. **Konfigurasi Kriteria (`/settings`):**
   - Buka halaman **Settings** di PWA, isi **CV / Profile Summary**, **Target Roles**, **Locations**, **Excluded Keywords**, dan **Minimum Alert Score** (misal `80%`), lalu klik **Save Preferences**.
2. **Install PWA & Aktifkan Notifikasi:**
   - Buka URL Vercel (`https://...vercel.app`) di HP (Android Chrome atau iOS Safari).
   - Pilih **Add to Home Screen** agar tampil seperti aplikasi native.
   - Buka aplikasi dari Home Screen, lalu tekan tombol **Enable Alerts** di pojok kanan atas dan izinkan notifikasi.

### 2. Alur Otomatis Harian (Berjalan di Background)
1. **Jadwal Cron (08:00, 13:00, 19:00 WIB):** GitHub Actions menjalankan pipeline secara otomatis.
2. **Collect & Filter:** `scrape.py` mengambil lowongan terbaru (`<= 24 jam`), membuang lowongan yang cocok dengan *excluded keywords* / bahasa non-Latin, dan mencegah duplikat lewat `job_hash`.
3. **AI Scoring:** `scorer.py` menilai setiap lowongan baru terhadap `cv_summary` kamu menggunakan Gemini API dan menyimpan `match_score`, `matched_skills`, `missing_skills`, `red_flags`, serta ringkasan 2 kalimat ke Supabase.
4. **Push Alert & Cleanup:** `notifier.py` mengirim notifikasi push ke HP untuk lowongan dengan `match_score >= min_alert_score`, menandai `notified = TRUE`, lalu membersihkan lowongan lama (`> 30 hari`) yang berstatus `new`/`rejected`/`archived`.

### 3. Alur Review & Melamar (Di HP / Desktop)
1. **Terima Notifikasi:** Ketuk notifikasi push di HP untuk langsung membuka dashboard.
2. **Tinjau Hasil AI:** Lihat badge skor kecocokan, ringkasan 2 kalimat, *skill* yang cocok/kurang, dan *red flags* tanpa perlu membaca deskripsi panjang satu per satu.
3. **Tindak Lanjut:**
   - Gunakan filter cepat (`All`, `High Match >= 80`, `Saved`, `Applied`).
   - Klik **Apply** untuk langsung membuka tautan lamaran asli, lalu ubah status kartu menjadi **Applied** (atau **Save** untuk disimpan nanti, **Skip** untuk diabaikan).

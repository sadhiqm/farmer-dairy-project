# How to Run DairySathi — Step by Step

This guide gets DairySathi running on your computer: what to install, **where each setting is configured**, how to **check the database**, everyday start/stop, opening it from a phone or another laptop, and running the tests. Commands are for **Windows PowerShell**; Linux/macOS differences are noted where they matter.

Moving the app to another computer or a server: [DEPLOYMENT.md](DEPLOYMENT.md). Features and design: [README.md](README.md), [TECH_README.md](TECH_README.md).

**Contents:** 1 Install · 2 Get the code · 3 Where to configure what · 4 Backend setup · 5 Frontend setup · 6 Start · 7 Check the database · 8 Real SMS with Twilio · 9 Log in · 10 Phone/other laptop · 11 Stop · 12 Tests · 13 Command list · 14 Troubleshooting

---

## 1. What you need (install once)

| Software | Version | Check with | Get it from |
| :--- | :--- | :--- | :--- |
| Python | 3.10 or newer (3.12 recommended) | `python --version` | python.org (tick "Add python.exe to PATH") |
| Node.js | 20 or newer | `node --version` | nodejs.org (LTS) |
| Git | any | `git --version` | git-scm.com |
| PostgreSQL | 16 or newer — **optional** | `psql --version` | postgresql.org |

Without PostgreSQL the app uses a local SQLite file (`backend/dairysathi.db`), which is fine for trying it on one computer. PostgreSQL is recommended for real use.

---

## 2. Get the code

```powershell
git clone <repository-url> farmer-dairy-project
cd farmer-dairy-project
```
(Or copy the project folder.)

---

## 3. Where to configure what

### 3.1 Backend settings — `backend/.env`

All server settings live in **one file: `backend/.env`** (create it from `backend/.env.example`, section 4.2). It is never committed to git because it holds passwords. **After changing it, restart the API** (Ctrl + C, then start again).

| Setting | What it controls | Typical value |
| :--- | :--- | :--- |
| `DATABASE_URL` | **Which database the app uses** | PostgreSQL: `postgresql+psycopg://postgres:<password>@localhost:5432/dairysathi_db`<br>SQLite: `sqlite:///./dairysathi.db`<br>MySQL: `mysql+pymysql://<user>:<password>@<host>:3306/dairysathi_db?charset=utf8mb4` |
| `SECRET_KEY` | Signs login sessions | 48+ random characters (command in section 4.2) |
| `APP_TIMEZONE` | The cooperative's time zone: what "today" is for milk entry, bills and reports (servers often run on UTC) | `Asia/Kolkata` |
| `ENVIRONMENT` | `development` or `production` (production enforces a strong `SECRET_KEY`) | `development` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | How long a login lasts | `480` (8 hours) |
| `CORS_ORIGINS` | Browser addresses allowed to call the API | `http://localhost:5174,http://127.0.0.1:5174` |
| `CORS_ORIGIN_REGEX` | Extra allowed addresses; empty = in development, any `localhost` / `10.x` / `192.168.x` / `172.16-31.x` address is allowed | (leave empty) |
| `COOKIE_SECURE` | Login cookie only over HTTPS | empty (auto: on only in production) |
| `COOKIE_SAMESITE` | Cookie cross-site rule | `lax` |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES` | Failed-login lockout | `5`, `15` |
| `SMS_PROVIDER` | `simulated` = SMS recorded but **not sent**; `twilio` = real SMS (section 8) | `simulated` |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | Twilio account and sender number (needed when `SMS_PROVIDER=twilio`) | `AC…`, secret, `+1…` |
| `TWILIO_MESSAGING_SERVICE_SID`, `TWILIO_STATUS_CALLBACK_URL` | Optional: send via a Messaging Service; delivery webhook on a public server | empty |
| `SMS_DEFAULT_COUNTRY_CODE` | Added to 10-digit mobile numbers | `91` |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | AI answers in the Cattle Care assistant (empty = built-in expert answers) | empty |

Passwords inside `DATABASE_URL` with special characters must be URL-encoded: `@` → `%40`, `#` → `%23`, `/` → `%2F`, `:` → `%3A`.

### 3.2 Other places

| What | Where | Notes |
| :--- | :--- | :--- |
| API address and port | start command: `python -m app --host 0.0.0.0 --port 8000` | defaults shown; `--host 127.0.0.1` = this computer only |
| Web app port and network access | `frontend/vite.config.js` (`port: 5174`, `host: true`) | or override once: `npm run dev -- --port 5175` |
| Which API the web app calls | `VITE_API_URL` — put `VITE_API_URL=http://<host>:<port>/api` in `frontend/.env` | **leave unset normally**: the web app then calls port 8000 on the same address it was opened from. Set it only if the API runs on another port/machine. Restart `npm run dev` after changing. |
| Stored database schema | `backend/schema/` (`tables/*.json`, `manifest.json`, `schema.sql`) | written by `--checkdbschema` / `schema save`; use another folder with `--schema-dir` |
| Database migrations (PostgreSQL) | `backend/migrations/*.sql` | applied by `python -m app migrate` |
| Demo data (cooperative, farmers, milk, bills) | `backend/app/seed.py` | loaded by `python -m app.seed` |
| SMS message templates | `frontend/src/pages/admin/sms/smsTemplates.js` | |
| Milk rate rules, farmers, cattle, announcements | **inside the app** (Admin portal) | stored in the database, not in files |
| Docker / server settings | `.env` next to `docker-compose.yml` (template `.env.docker.example`) | see DEPLOYMENT.md §7–8 |

---

## 4. First-time setup: backend (API)

Open PowerShell in the project folder.

**4.1 Virtual environment and packages**
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
- Your prompt now starts with `(venv)`; every backend command below assumes this.
- *"running scripts is disabled"* → run once `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then activate again.
- Linux/macOS: `source venv/bin/activate`.

**4.2 Create `backend/.env`**
```powershell
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Open `backend\.env` and set at least:
```ini
SECRET_KEY=<paste the printed value>
DATABASE_URL=postgresql+psycopg://postgres:<your-postgres-password>@localhost:5432/dairysathi_db
```
(or keep `DATABASE_URL=sqlite:///./dairysathi.db` to start without PostgreSQL). All other settings: section 3.1.

**4.3 Check the database connection**
```powershell
python -m app checkdb
```
Before the database exists you will see `does not exist` — that is expected; the next step creates it. Any other failure: section 7.1.

**4.4 Create the database and load demo data**
```powershell
python -m app migrate --create-database
python -m app.seed
python -m app checkdb
```
`migrate` creates the database (PostgreSQL) and all tables; `app.seed` loads the demo data (running it again does nothing); the final `checkdb` should end with `Application : OK`.

---

## 5. First-time setup: frontend (web app)

In a **second** PowerShell window:
```powershell
cd frontend
npm install
```

---

## 6. Start the application (every time)

Two terminals: one for the API, one for the web app.

**Terminal 1 — API (with the database schema check)**
```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m app --checkdbschema
```
Before the server starts it checks the database (section 7.2) and may ask a question — answer it and the server starts. Ready when you see `Uvicorn running on http://0.0.0.0:8000`.
- Without the check: `python -m app`
- During development, add `--reload` to restart automatically after backend code changes.

**Terminal 2 — web app**
```powershell
cd frontend
npm run dev
```
Ready when Vite prints `Local: http://localhost:5174/`.

**Open:** http://localhost:5174  API documentation: http://localhost:8000/docs

---

## 7. Check the database

### 7.1 Connection and health — `python -m app checkdb`

Run any time (the server does not need to be running):
```powershell
python -m app checkdb
```
Healthy output:
```
Database      : postgresql+psycopg://postgres:***@localhost:5432/dairysathi_db
Connection    : OK (PostgreSQL 18.x ...)
Tables        : 17
Rows          : cooperatives 1, farmers 5, milk_collections 135, payment_settlements 8, cattle 9, notifications 15
Application   : OK - every table and column the app needs exists
Stored schema : matches
```
| Line | Meaning | If it is not OK |
| :--- | :--- | :--- |
| `Database` | the `DATABASE_URL` in use (password hidden) | edit `backend/.env` |
| `Connection` | can the app log in to the database | the `Likely cause` line explains it: wrong password, server not running, database not created, host unreachable / firewall |
| `Application` | every table/column the code needs exists | `python -m app migrate` |
| `Stored schema` | database matches `backend/schema/` | see 7.2 / 7.3 |

It exits with code 1 when something is wrong (useful in scripts). To test a **different** database before switching to it:
```powershell
python -m app checkdb --database-url "postgresql+psycopg://user:password@10.215.40.50:5432/dairysathi_db"
```

### 7.2 Schema check at startup — `python -m app --checkdbschema`

Starting with `--checkdbschema` compares the live database with the stored schema in `backend/schema/`:
```
DairySathi database schema check
  database      : postgresql+psycopg://postgres:***@localhost:5432/dairysathi_db (postgresql, 17 tables)
  application   : OK - every table and column the application uses exists
  stored schema : ...\backend\schema (captured 2026-11-21T09:01:57+00:00 from postgresql, 17 tables)
  result        : 1 change(s) since the stored schema was saved
    (+ only in the database now, - only in the stored schema, ~ changed)
      ~ farmers: + column whatsapp_number VARCHAR(15) NULL
  Overwrite the stored schema in ...\backend\schema with the current database schema? [y/N]:
```
- **`y`** — the change is intended: the stored schema files are updated (commit `backend/schema/` afterwards).
- **`n`** / Enter — keep the stored files unchanged (investigate the difference).
- The server starts either way. **The database itself is never changed by this check.**
- First start with no stored schema: it offers to save one (Enter = yes).
- If tables/columns the app needs are missing, it says so and asks whether to start anyway (Enter = no) — run `python -m app migrate` first.
- `--yes` answers yes to every question (no prompts).

### 7.3 Without starting the server

```powershell
python -m app schema check     # list differences; exit code 1 if any
python -m app schema save      # store the current database schema in backend/schema/
```

### 7.4 Switch this computer from SQLite to PostgreSQL (keeping your data)

```powershell
# 1. backend\.env  ->  DATABASE_URL=postgresql+psycopg://postgres:<password>@localhost:5432/dairysathi_db
python -m app checkdb                          # 2. connection (the database may not exist yet)
python -m app migrate --create-database        # 3. create database + tables
python -m app transfer --from sqlite:///./dairysathi.db --to "postgresql+psycopg://postgres:<password>@localhost:5432/dairysathi_db"
python -m app checkdb                          # 4. rows are there
python -m app --checkdbschema                  # 5. answer y once: stored schema now describes PostgreSQL
```
`transfer` refuses to copy into a database that already has data (add `--replace` to overwrite it — you will be asked to type `yes`). Copying to another computer on the network: DEPLOYMENT.md §4.

---

## 8. Send real SMS with Twilio (optional)

Until this is set up, SMS is **simulated**: broadcasts, scheme alerts and vaccination reminders are recorded on the SMS page (yellow "Simulated" banner) but never reach a phone.

### 8.1 Prepare the Twilio account (twilio.com)

1. Sign up at https://www.twilio.com/try-twilio — the free trial includes credit for testing.
2. Twilio Console → **Account Info**: copy the **Account SID** (starts with `AC`) and the **Auth Token**.
3. Get a sender: Console → **Phone Numbers** → buy an **SMS-capable** number (a trial account gets one free). Write it in `+` form, e.g. `+1XXXXXXXXXX`.
4. Allow India: Console → **Messaging → Settings → Geo permissions** → tick **India** (otherwise every SMS fails with error 21408).
5. **Trial accounts only:** Console → **Phone Numbers → Verified Caller IDs** → add each mobile you will test with. A trial account can only text verified numbers, and every message starts with "Sent from your Twilio trial account".

### 8.2 Put the values in `backend/.env`

```ini
SMS_PROVIDER=twilio
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=<your auth token>
TWILIO_FROM_NUMBER=+1XXXXXXXXXX
```
- Using a Twilio **Messaging Service** instead of one number: set `TWILIO_MESSAGING_SERVICE_SID=MG…` (then `TWILIO_FROM_NUMBER` can stay empty).
- The Auth Token is a password: keep it only in `backend/.env` (never committed), don't paste it in chats or screenshots. If it leaks, rotate it in the Twilio Console.
- **Restart the API.** If a value is missing or wrong-looking, the API refuses to start and names the setting — it never silently falls back to "simulated".

### 8.3 Send one test SMS from the terminal

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m app sms-test --to 98XXXXXXXX
```
```
Gateway   : Twilio (from +1XXXXXXXXXX)
To        : +91 98XXX *****
Result    : accepted (submitted), message id SMxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
Status    : sent
Status    : delivered
```
It waits up to 30 seconds for the delivery report (`--wait 0` = don't wait; `--message "text"` for your own text). If it fails, the `Result`/`Status` line says why:

| Message contains | Fix |
| :--- | :--- |
| `20003` | Wrong `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` |
| `21608` | Trial account: verify this mobile (8.1 step 5) or upgrade the account |
| `21408` | Enable India in Geo permissions (8.1 step 4) |
| `21212`, `21606`, `21659` | `TWILIO_FROM_NUMBER` is wrong or not SMS-capable — copy it from Console → Phone Numbers |
| `30007`, `30008` | Filtered/dropped by the Indian operator — see 8.6 (DLT) |
| `Could not reach Twilio` | No internet, or a firewall/proxy blocks `api.twilio.com` |

### 8.4 Use it in the app

Admin → **SMS Notifications**: the banner turns green — *Live SMS gateway: Twilio (from +1…)*. From then on:
- **Broadcasts** (all farmers / one village / one farmer), **scheme announcements** with "send SMS", and **vaccination reminders** are sent through Twilio.
- **SMS Delivery Queue & Jobs** lists every message: *Pending* → *Sent / Delivered* or *Failed* (with the reason). Press **Refresh** to fetch the latest delivery status from Twilio; failed messages have a **Retry** button.
- ⚠ The **demo farmers have made-up numbers that may belong to real people**. Before testing a broadcast, change one demo farmer's phone to your own (verified) mobile and send to *Individual farmer* — don't broadcast to "All farmers" with demo data.

### 8.5 Automatic delivery reports (servers only, optional)

On a server reachable from the internet over HTTPS, set
```ini
TWILIO_STATUS_CALLBACK_URL=https://<your-domain>/api/sms/twilio/status
```
and Twilio pushes *delivered / failed* by itself (each report is verified with your Auth Token signature; forged ones are rejected). A laptop on a LAN can't receive these — use **Refresh** instead.

### 8.6 Good to know for India

- **Cost:** Twilio charges per SMS part. English: 160 characters per SMS (153 per part when longer). **Kannada uses Unicode: 70 characters per SMS (67 per part)**, so Kannada messages use more parts. The composer shows the part count before you send.
- **DLT rules:** Indian operators require business (A2P) SMS senders and templates to be DLT-registered. Messages from an unregistered international sender can be delayed or filtered (`30007`/`30008` in the jobs list). Testing usually works; for regular production use, follow Twilio's India sender/DLT registration guidelines, or use an Indian DLT-registered gateway.
- **Tests never send SMS:** the test suite forces the simulated gateway and blocks real network calls, even with Twilio configured.
- **Turn it off:** `SMS_PROVIDER=simulated` and restart.

---

## 9. Log in (demo accounts)

| Portal | Cooperative code | Login | Password / PIN |
| :--- | :--- | :--- | :--- |
| Admin | `KMF-MLN-108` | `admin` (or `admin@dairysathi.com`) | `admin123` |
| Farmer | `KMF-MLN-108` | `DS-FARM-101` (also 102–105) | PIN `1234` |

Things to try:
- **Admin:** record milk (Milk Collection); generate a bill and change its status (Payments & Settlements → *Change status…*); send an SMS by message type (SMS Notifications); Reports & Analytics.
- **Farmer:** My Milk passbook and **Download PDF**, My Payments, My Cows, the Cattle Care assistant (with microphone), notifications. Switch English / ಕನ್ನಡ at the top.

### 9.1 First thing on a real installation: change the default password

Logging in with `admin123` (or any weak password) shows a yellow banner. Go to **Users & Access → Change my password**. Then create a personal login for each staff member instead of sharing `admin`.

### 9.2 Managing logins

| Who | Where | What you can do | Rules |
| :--- | :--- | :--- | :--- |
| **Staff** (admin portal) | **Users & Access** (administrators only; supervisors see **My Password**) | add, edit, change role, reset password, deactivate / reactivate, delete | Roles: **Administrator** (everything incl. staff + deleting farmers) and **Supervisor** (daily work). Nobody can deactivate, demote or delete themselves; one active administrator always remains; staff who recorded anything can only be deactivated (their name stays in the history); deactivation signs them out at once. |
| **Farmers** | **Farmer Management → Profile & Account** | edit details (phone, village, bank, IFSC, SMS on/off), reset PIN, deactivate / reactivate, delete | **Deactivate only after all dues are cleared**: every litre billed and every bill paid or cancelled — the screen lists what is still open with a link to Payments. **Delete** only for farmers registered by mistake (no milk, no bills); otherwise deactivate. Two active farmers cannot share a mobile number (a deactivated member's number can be reused). PINs like 1111/1234 are refused. A PIN reset also lifts a login lock-out. |

Logins lock for 15 minutes after 5 wrong attempts **per account** (typing the number differently or from another device does not reset the count); an administrator's password/PIN reset lifts the lock.

---

## 10. Open it from a phone or another laptop (same Wi-Fi)

1. This computer's address: `ipconfig` → *Wireless LAN adapter Wi-Fi* → **IPv4 Address** (e.g. `10.215.40.102`).
2. Allow the ports through Windows Firewall (once, PowerShell **as Administrator**):
   ```powershell
   New-NetFirewallRule -DisplayName "DairySathi dev" -Direction Inbound -Protocol TCP -LocalPort 5174,8000 -Action Allow
   ```
3. On the other device open `http://<that-address>:5174`.

The web app automatically calls the API on the same address — nothing else to configure. Browsers allow the **microphone only on `https://` or `localhost`**, so voice input may be unavailable when opened by IP address.

---

## 11. Stop the application

Press **Ctrl + C** in each terminal; `deactivate` leaves the Python environment.

A port still busy afterwards ("address already in use")?
```powershell
Get-NetTCPConnection -State Listen -LocalPort 8000,5174 | Select-Object LocalPort, OwningProcess
Stop-Process -Id <OwningProcess> -Force
```

---

## 12. Run the tests (optional)

**Backend** — in a separate terminal, so the test database setting does not affect your running app:
```powershell
cd backend
.\venv\Scripts\Activate.ps1
$env:DATABASE_URL = "sqlite:///./test_run.db"
python -c "from app.main import app; from app.seed import seed_database; seed_database()"
python -m pytest -q
Remove-Item Env:DATABASE_URL
```
Expected: about 180 passed, 1 skipped (that one needs `TEST_POSTGRES_URL` pointing to an empty PostgreSQL database). Delete `backend\test_run.db` afterwards if you like.

**Frontend**
```powershell
cd frontend
npm run lint
npm test
npm run build
```

**Browser end-to-end test** (both portals in Chrome): it creates data, so run it against a throwaway setup — [README.md § 7](README.md#7-running-acceptance-tests).

---

## 13. Command list (in `backend`, venv active)

| Command | Purpose |
| :--- | :--- |
| `python -m app --help` | list all commands |
| `python -m app` / `python -m app --checkdbschema` | start the API / start after the schema check |
| `python -m app checkdb` | test the database connection and health |
| `python -m app migrate [--create-database]` | create/update tables after installing or pulling new code (never deletes data) |
| `python -m app schema check` / `schema save` | compare with / store `backend/schema/` |
| `python -m app.seed` | load demo data into an empty database |
| `python -m app export-data D:\backup` | save all data + schema to a folder |
| `python -m app import-data D:\backup` | load such a folder into an empty database |
| `python -m app transfer --to <database-url>` | copy all data to another database (e.g. another computer on the network) |
| `python -m app sms-test --to <mobile>` | send one SMS through the configured gateway and show the delivery result (section 8) |

Every command that takes a database also accepts `--database-url <url>` to work on a different one than `backend/.env`.

---

## 14. Troubleshooting

| Problem | What to do |
| :--- | :--- |
| `python` is not recognised | Reinstall Python with "Add python.exe to PATH" ticked, or use `py` instead of `python`. |
| `running scripts is disabled on this system` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or skip activation and call `.\venv\Scripts\python` directly. |
| `checkdb`: `password authentication failed` | Wrong user/password in `DATABASE_URL` (`backend/.env`); URL-encode special characters. |
| `checkdb`: `database "dairysathi_db" does not exist` | `python -m app migrate --create-database` |
| `checkdb`: `Connection refused` / timeout | PostgreSQL service not running (Windows: *Services* → `postgresql-x64-…` → Start), wrong host/port, or firewall. |
| `checkdb`: `Application : PROBLEM` | `python -m app migrate` |
| `no pq wrapper available` | Handled automatically when PostgreSQL is installed on Windows; otherwise install PostgreSQL (or its client tools). |
| Web app says "Network connection unavailable" | The API (Terminal 1) isn't running, `VITE_API_URL` points to the wrong place, or the firewall blocks port 8000 for other devices. |
| Changed `backend/.env` but nothing changed | Restart the API — settings are read at startup. |
| Blank page or old screens after an update | Hard refresh: **Ctrl + Shift + R**. |
| Code changes don't show with `--reload` | Windows' auto-reload occasionally stalls; Ctrl + C and start the API again. |
| Logged out right after logging in (on a server) | `COOKIE_SECURE=true` on a plain-HTTP site — use HTTPS or set it to `false` (DEPLOYMENT.md §7). |
| API won't start: `SMS_PROVIDER=twilio needs these settings…` | Fill in the named `TWILIO_*` values in `backend/.env` (section 8.2), or set `SMS_PROVIDER=simulated`. |
| SMS page still says "Simulated" after adding Twilio | Restart the API; check `SMS_PROVIDER=twilio` is spelled exactly. |
| SMS jobs show *Failed* | Hover the reason in *SMS Delivery Queue & Jobs*; error codes in section 8.3. |
| Port 8000 or 5174 already in use | Section 11, or use other ports (`--port 8001`; `npm run dev -- --port 5175` plus `VITE_API_URL` if the API port changed). |

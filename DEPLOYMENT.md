# Deploying and Moving DairySathi

This guide covers running DairySathi on PostgreSQL, moving it (code **and data**) to another computer or a server, and keeping the database schema in check. Commands assume you are in `backend/` with the virtual environment active unless stated otherwise.

**What makes up a running installation**

| Part | Where | Moves by |
| :--- | :--- | :--- |
| Code | this repository | `git clone` / copy |
| Settings | `backend/.env` (never committed) | re-create on the target (template: `backend/.env.example`) |
| Data | the database (PostgreSQL recommended) | `python -m app transfer` (network) or `export-data` / `import-data` (folder) |
| Stored schema | `backend/schema/` (committed) | travels with the code; refreshed with `--checkdbschema` |

---

## 1. Command reference (`python -m app`)

| Command | What it does |
| :--- | :--- |
| `python -m app [--checkdbschema] [--reload] [--port 8000]` | Start the API. With `--checkdbschema` the database is compared with `backend/schema/` first (see section 2). |
| `python -m app migrate [--database-url URL] [--create-database]` | Create/upgrade the schema. Never drops tables, columns or rows. `--create-database` creates a missing PostgreSQL database. |
| `python -m app schema check` / `schema save` | Compare with / store the schema non-interactively (`check` exits 1 if anything differs — handy in scripts). |
| `python -m app transfer --to URL [--from URL] [--replace]` | Copy **all data** from one database to another (any mix of SQLite / PostgreSQL / MySQL, local or across the LAN). |
| `python -m app export-data DIR` / `import-data DIR [--replace]` | Write schema + all rows (JSON Lines + checksums) to a folder / load it elsewhere. |

Database URLs:
```
postgresql+psycopg://USER:PASSWORD@HOST:5432/dairysathi_db
sqlite:///./dairysathi.db
mysql+pymysql://USER:PASSWORD@HOST:3306/dairysathi_db?charset=utf8mb4   (needs: pip install pymysql cryptography)
```
Special characters in a password must be URL-encoded (`@` → `%40`, `#` → `%23`, `/` → `%2F`).

Safety rules built into `transfer` / `import-data`: the target schema is created from the application models; a target that already has data is refused unless you pass `--replace` (which asks you to type `yes`, and only deletes rows — never tables); rows are copied in foreign-key order; PostgreSQL id sequences are reset; row counts are verified at the end; `import-data` verifies each file's SHA-256 before writing anything.

---

## 2. Stored schema and `--checkdbschema`

`backend/schema/` holds the database structure: `tables/<table>.json` (columns, types, nullability, defaults, primary key, foreign keys, indexes, unique constraints), `manifest.json` (database type, when captured — never the password) and a readable `schema.sql`.

Start the server with the check:
```bash
python -m app --checkdbschema            # add --reload during development
```
It prints, before the server starts:
1. **Application check** — every table and column the code needs exists. If not, it tells you to run `python -m app migrate`, and asks whether to start anyway (default **no**).
2. **Stored-schema comparison** — `+` only in the database now, `-` only in the stored schema, `~` changed (type, nullability, default, index, foreign key...). If anything differs it asks **"Overwrite the stored schema … with the current database schema? [y/N]"**. Only the files in `backend/schema/` are ever overwritten; the database is never changed by this check.
3. First run with no stored schema: offers to save it (default **yes**).

Without a terminal (Windows service, Docker, CI) prompts take their safe default: never overwrite, never start with missing columns. `--yes` answers yes to everything. Commit `backend/schema/` after accepting a change so the history shows when the schema changed.

---

## 3. This laptop: switch from SQLite to the local PostgreSQL

1. Put the connection in `backend/.env` (do not paste passwords into chat or commit them):
   ```
   DATABASE_URL=postgresql+psycopg://postgres:<password>@localhost:5432/dairysathi_db
   SECRET_KEY=<python -c "import secrets; print(secrets.token_urlsafe(48))">
   ```
2. Create the database and schema:
   ```bash
   python -m app migrate --create-database
   ```
3. Copy the existing demo data from the SQLite file into PostgreSQL:
   ```bash
   python -m app transfer --from sqlite:///./dairysathi.db --to "postgresql+psycopg://postgres:<password>@localhost:5432/dairysathi_db"
   ```
4. Store the PostgreSQL schema and start:
   ```bash
   python -m app --checkdbschema            # answer y to overwrite the stored (SQLite) schema once
   ```

> **Windows note:** on machines where Windows Application Control blocks psycopg's bundled DLL ("no pq wrapper available"), DairySathi automatically uses psycopg's pure-Python driver with the `libpq.dll` from your PostgreSQL installation (`C:\Program Files\PostgreSQL\<version>\bin`). Nothing to configure.

---

## 4. Move to another computer on the same network (direct transfer)

Keep both machines on the same Wi-Fi/LAN. Example: this laptop `10.215.40.102`, target `10.215.40.50`.

**On the target**
1. Install Python 3.12+, Node.js 20+, PostgreSQL 16+ and Git; clone this repository.
2. Create a database user (psql as `postgres`):
   ```sql
   CREATE USER dairysathi WITH PASSWORD '<strong-password>';
   CREATE DATABASE dairysathi_db OWNER dairysathi ENCODING 'UTF8';
   ```
3. Temporarily allow this laptop to connect:
   - `postgresql.conf`: `listen_addresses = '*'`
   - `pg_hba.conf`: `host  dairysathi_db  dairysathi  10.215.40.102/32  scram-sha-256` (only this laptop)
   - Windows firewall (admin PowerShell): `New-NetFirewallRule -DisplayName "PostgreSQL LAN" -Direction Inbound -Protocol TCP -LocalPort 5432 -RemoteAddress 10.215.40.102 -Action Allow`
     (Linux: `sudo ufw allow from 10.215.40.102 to any port 5432`)
   - restart PostgreSQL.

**On this laptop**
```bash
TARGET="postgresql+psycopg://dairysathi:<password>@10.215.40.50:5432/dairysathi_db"
python -m app migrate --database-url "$TARGET"          # schema on the target
python -m app transfer --to "$TARGET"                    # copies every row, verifies counts
python -m app schema check --database-url "$TARGET"     # optional: compare with backend/schema/
```

**Back on the target**
1. `backend/.env` with `DATABASE_URL=postgresql+psycopg://dairysathi:<password>@localhost:5432/dairysathi_db`, a new `SECRET_KEY`, and the production settings in section 7.
2. Backend: `python -m venv venv`, activate, `pip install -r requirements.txt`, `python -m app --checkdbschema`.
3. Frontend: section 6.
4. Remove the temporary `pg_hba.conf` line and firewall rule from step 3.

## 5. Move without a network connection (folder)
```bash
# on the old machine
python -m app export-data D:/dairysathi-export          # schema/ + data/*.jsonl + manifest.json
# copy the folder (USB drive, etc.), then on the new machine (after setting backend/.env)
python -m app migrate --create-database
python -m app import-data D:/dairysathi-export
```
Exports contain farmers' personal and bank details — keep the folder private and delete it after importing.

---

## 6. Serving the web app

Development: `npm run dev -- --port 5174` (calls the API on port 8000 of the same host).

Production: build once and let a web server serve the files and forward `/api` to the backend, so the browser sees one site:
```bash
cd frontend
npm ci
VITE_API_URL=/api npm run build        # PowerShell: $env:VITE_API_URL="/api"; npm run build
```
Serve `frontend/dist/` with nginx using `frontend/nginx.conf` (change `proxy_pass http://backend:8000;` to `http://127.0.0.1:8000;` outside Docker). Start the backend behind it with `python -m app --host 127.0.0.1 --port 8000 --forwarded-allow-ips 127.0.0.1` so the login throttle sees real client addresses.

Run the backend as a service — Linux systemd example (`/etc/systemd/system/dairysathi.service`):
```ini
[Unit]
Description=DairySathi API
After=network.target postgresql.service

[Service]
WorkingDirectory=/opt/dairysathi/backend
ExecStartPre=/opt/dairysathi/backend/venv/bin/python -m app migrate
ExecStart=/opt/dairysathi/backend/venv/bin/python -m app --host 127.0.0.1 --port 8000 --forwarded-allow-ips 127.0.0.1
Restart=always
User=dairysathi

[Install]
WantedBy=multi-user.target
```
On Windows use NSSM or Task Scheduler with the same commands. Run `python -m app --checkdbschema` interactively after each upgrade (services cannot answer prompts).

## 7. Production settings (`backend/.env`)

| Setting | Value |
| :--- | :--- |
| `ENVIRONMENT` | `production` (startup fails without a strong `SECRET_KEY`; no LAN CORS wildcard) |
| `SECRET_KEY` | 48+ random characters, different per installation |
| `DATABASE_URL` | the server's PostgreSQL |
| `COOKIE_SECURE` | `true` when served over HTTPS (recommended for anything internet-facing); `false` for plain-HTTP LAN installs, or logins will not stick |
| `CORS_ORIGINS` | the exact address users open, e.g. `https://dairy.example.org` |
| `SMS_PROVIDER` + `TWILIO_*` | `twilio` with the account values to send real SMS (steps.md section 8); verify with `python -m app sms-test --to <mobile>` |
| `TWILIO_STATUS_CALLBACK_URL` | on an internet-facing HTTPS server: `https://<domain>/api/sms/twilio/status` — Twilio then reports delivered/failed automatically (signature-checked). nginx already forwards `/api` |

Use HTTPS (e.g. nginx + Let's Encrypt `certbot`) for any server reachable from the internet.

---

## 8. Docker (any server with Docker)

Files: `docker-compose.yml` (PostgreSQL 16 + backend + nginx frontend), `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `.env.docker.example`.
```bash
cp .env.docker.example .env        # fill DB_PASSWORD, SECRET_KEY, CORS_ORIGINS, COOKIE_SECURE
docker compose up -d --build       # open http://<server-ip>/
```
The backend container runs `migrate --create-database` on every start. To load existing data: temporarily publish the database port (uncomment `ports` under `db`), then from this laptop run `python -m app transfer --to postgresql+psycopg://dairysathi:<DB_PASSWORD>@<server-ip>:5432/dairysathi_db`, and remove the port again. Data lives in the `dbdata` volume; back it up with `docker compose exec db pg_dump -U dairysathi dairysathi_db > backup.sql`.

> The Docker files follow standard practice but were **not run on the development laptop** (Docker is not installed there). Test them on the target server first.

---

## 9. Troubleshooting

| Symptom | Cause / fix |
| :--- | :--- |
| `password authentication failed` | wrong user/password in the URL, or `pg_hba.conf` method mismatch |
| `connection refused` / timeout to another machine | PostgreSQL not listening on the LAN (`listen_addresses`), `pg_hba.conf` lacks the client address, or firewall closed |
| `database "dairysathi_db" does not exist` | `python -m app migrate --create-database` |
| `The target database already has data` | transferring into a non-empty database: choose an empty one or add `--replace` (deletes the target's rows) |
| `no pq wrapper available` (Windows) | handled automatically if PostgreSQL is installed; otherwise install the PostgreSQL client or allow psycopg's DLL |
| Logged out immediately after login on a server | `COOKIE_SECURE=true` on a plain-HTTP site; use HTTPS or set it to `false` |
| Microphone does not work in the Cattle Care assistant | browsers allow the microphone only on `https://` or `localhost` pages |

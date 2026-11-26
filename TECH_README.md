# DairySathi — Technical Notes

This document explains **how and why** the system works the way it does: the security model, the money model, the ledger-integrity rules, the frontend structure, the tooling, configuration, and the known limits. For setup instructions and the complete list of changes, see [README.md](README.md).

---

## 1. Repository layout

```
backend/
  app/
    config.py        Settings (pydantic-settings) + startup validation
    security.py      Password hashing, JWT, session cookie, CSRF guard, login throttling, auth dependencies
    money.py         Exact decimal helpers (half-up rounding to paise)
    timeutil.py      utcnow() without the deprecated datetime.utcnow()
    models.py        SQLAlchemy models (Money / Rate / RateStep column types)
    schemas.py       Pydantic v2 request/response models
    routers/         auth, farmers, rates, milk, payments, cattle, passbook, assistant,
                     notifications, reports, sms, announcements
    migrate.py       Migration runner (see section 9)
  migrations/        0001 ... 0006 raw SQL (PostgreSQL)
  tests/             pytest suites (see section 8)
frontend/
  src/
    services/api.js  Single fetch wrapper used by every page
    context/         AuthContext (session state)
    components/      Shared UI (Navbar, Modal, Charts, ErrorBoundary, ...)
    pages/           Route components; the four largest are split into sub-folders (section 7)
    test/setup.js    Vitest setup
  eslint.config.js   ESLint 9 flat config
  vite.config.js     Vite + Vitest config
.github/workflows/ci.yml
```

---

## 2. Authentication & session model

### 2.1 Credentials and tokens
- Admins log in with `cooperative_code + username/email + password`; farmers with `cooperative_code + farmer UID/phone + 4-digit PIN`.
- The cooperative is matched on its **code only** (case-insensitive). Earlier versions also did a substring match on the cooperative *name*, which could resolve the wrong tenant.
- A successful login issues an HS256 JWT containing `role`, `user_id`, `cooperative_id`, and `exp`. Expiry defaults to **8 hours** (`ACCESS_TOKEN_EXPIRE_MINUTES=480`; it used to be 24 h).
- Token verification checks the signature (constant-time compare), requires `alg == HS256`, checks expiry with timezone-aware UTC time, and returns one generic error message instead of leaking the parser exception.
- **Every authenticated request** (not only admin/farmer-only routes) re-loads the token's subject in `get_current_user_payload` → `_load_principal` and requires it to exist, be `is_active` and belong to the token's `cooperative_id`; the object is cached on `request.state.principal` for `get_current_admin` / `get_current_farmer`. Deactivating a user therefore takes effect on their very next request, not when the token expires (before Phase 5 the 23 "any signed-in user" routes skipped this check). `/auth/me` applies the same checks.

### 2.2 Where the token lives (httpOnly cookie)
The web app **never sees or stores the token**:

| Aspect | Behaviour |
| :--- | :--- |
| Cookie | `dairysathi_session` (`COOKIE_NAME`), `HttpOnly`, `Path=/`, `Max-Age` = token lifetime |
| `Secure` | `COOKIE_SECURE`; defaults to **true only when `ENVIRONMENT=production`** |
| `SameSite` | `COOKIE_SAMESITE`, default `lax` |
| Set by | `POST /api/auth/admin/login`, `POST /api/auth/farmer/login` |
| Cleared by | `POST /api/auth/logout` |
| Frontend | `fetch(..., { credentials: 'include' })` on every call; `localStorage` keeps only a **non-secret profile hint** (`dairysathi_user`) used to decide whether to ask `/auth/me` on page load |

`get_current_user_payload` accepts **either** credential:
1. `Authorization: Bearer <token>` (API clients, tests, scripts) — takes precedence.
2. The session cookie (browser).

The login response body still contains `access_token` so non-browser clients keep working; the web client ignores it.

### 2.3 CSRF protection
Cookies are sent automatically, so cookie-authenticated **state-changing** requests (anything other than `GET/HEAD/OPTIONS`) must carry:

```
X-Requested-With: dairysathi-web        (value configurable via CSRF_HEADER_VALUE)
```

A custom header cannot be added cross-origin without a CORS preflight, and the preflight only succeeds for origins in `CORS_ORIGINS`. Bearer-token requests are exempt (no ambient credentials). Missing header → `403 Missing CSRF header`. `SameSite=Lax` is the second layer.

### 2.4 CORS
`allow_origins = CORS_ORIGINS` (comma-separated, default `http://localhost:5174,http://127.0.0.1:5174,http://localhost:5173`) **plus** `allow_origin_regex = CORS_ORIGIN_REGEX`. When `CORS_ORIGIN_REGEX` is unset it defaults to localhost and private-network addresses (`10.x`, `192.168.x`, `172.16-31.x`, any port) in development and to *nothing* in production, so LAN testing works out of the box while a production deployment only trusts `CORS_ORIGINS`. `allow_credentials=True`, methods `GET/POST/PUT/DELETE/OPTIONS`, headers `Authorization, Content-Type, X-Requested-With`, and `Content-Disposition` exposed for downloads. The previous `*` + credentials combination is gone.

> **Dev gotcha:** `localhost`, `127.0.0.1` and a LAN IP are different *sites*. The frontend therefore derives its default API URL from the page it was loaded from (`<page protocol>//<page hostname>:8000/api`, unless `VITE_API_URL` is set), so whichever hostname you open the app on is also used for the API and the session cookie stays same-site. For a deployment where web and API are on different registrable domains, set `COOKIE_SAMESITE=none` (requires HTTPS / `Secure`) and add the web origin to `CORS_ORIGINS`.

### 2.5 Login throttling
- Failed logins are counted in memory in a rolling window (`LOGIN_LOCKOUT_MINUTES`, default 15).
- **Per account** (`kind + cooperative + identifier`): locked after `LOGIN_MAX_ATTEMPTS` (default 5) failures → HTTP 429. A 4-digit PIN therefore cannot be brute-forced by rotating IPs.
- **Per client IP**: limit is `4 × LOGIN_MAX_ATTEMPTS`, so one noisy address cannot lock everyone but still cannot spray.
- A successful login clears the account counter.
- All failure paths return the same message (`Invalid cooperative code, ...`) so responses do not reveal whether the cooperative, user, or secret was wrong. Inactive accounts are only reported *after* the secret verified.
- Limitation: state is per process (see section 10).

### 2.6 Password / PIN hashing
- New format: `pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>` with **600,000** iterations and a 16-byte random salt.
- Legacy `salt$hash` values (100,000 iterations) still verify, and are **re-hashed to the new format on the next successful login** (`password_needs_rehash`), so no bulk migration is needed.
- New farmers must be created with an explicit 4-digit `initial_pin` (`^\d{4}$`); there is no default PIN. The admin form pre-fills a crypto-random PIN.

### 2.7 Startup validation (`config.py`)
- `SECRET_KEY` missing, shorter than 32 chars, or starting with `change-this`:
  - `ENVIRONMENT=production` → **startup fails**;
  - otherwise → a random per-process key is generated with a warning (tokens die on restart).
- `DATABASE_URL` no longer has baked-in credentials; it defaults to `sqlite:///./dairysathi.db`.

---

## 3. Money model

### 3.1 Why
Python `float` rounding is subtly wrong for money: `round(2.675, 2) == 2.67`, `round(1.005, 2) == 1.0`, and `0.1 + 0.2 + 0.3 == 0.6000000000000001`. Totals that drift by a paisa break reconciliation.

### 3.2 Storage
Declared once in `models.py`:

```python
Money    = Numeric(12, 2, asdecimal=False)   # amounts and per-litre rates in ledgers
Rate     = Numeric(10, 2, asdecimal=False)   # rule rates
RateStep = Numeric(8, 4,  asdecimal=False)   # fat/SNF step values (e.g. 0.4500)
```

| Table | Columns |
| :--- | :--- |
| `milk_rate_rules` | `flat_rate`, `base_rate`, `min_rate`, `max_rate` (`Rate`); `fat_rate_step`, `snf_rate_step` (`RateStep`) |
| `milk_collections` | `rate_per_litre`, `total_amount` (`Money`) |
| `milk_record_audits` | `previous_rate`, `new_rate`, `previous_amount`, `new_amount` (`Money`) |
| `payment_settlements` | `calculated_amount`, `approved_amount`, `paid_amount` (`Money`) |
| `passbook_download_audits` | `total_milk_value` (`Money`) |

In PostgreSQL these are exact `NUMERIC`. `asdecimal=False` means the ORM hands the application a `float` that is already 2-dp, so existing schemas and code keep working. Fat %, SNF %, litres, ages and yields remain `Float` (they are measurements, not money).

### 3.3 Arithmetic (`app/money.py`)
All calculations go through exact `Decimal` helpers with **half-up** rounding:

| Helper | Purpose |
| :--- | :--- |
| `q2(x)` | Round half-up to 2 dp, return `float` |
| `calc_amount(qty, rate)` | `qty × rate` → paise-exact amount |
| `money_sum(iterable)` | Exact sum (ignores `None`) |
| `clamp(v, lo, hi)` | Decimal clamp used for rule bounds |

`compute_rate` (rates router) now evaluates `base + (fat−base_fat)×10×fat_step + (snf−base_snf)×10×snf_step` in `Decimal`, clamps to `[min_rate, max_rate]`, and rounds once at the end. `milk` create/correct, `payments`, `passbook`, `farmers`, `reports` use `calc_amount` / `money_sum` / `q2`. SQL `SUM()` over `NUMERIC` is exact in PostgreSQL and is passed through `q2`.

### 3.4 Migration
`migrations/0006_money_columns_numeric.sql` converts the columns above with `ALTER COLUMN ... TYPE NUMERIC(...) USING ROUND(col::numeric, n)`. It is idempotent and contains no `BEGIN/COMMIT` (the runner already wraps a transaction). It is PostgreSQL-only; the SQLite dev database is built from the models and is type-lax.

---

## 4. Ledger integrity rules (milk, payments)

### 4.1 Recording milk (`POST /api/milk`)
1. Validate quantity (`0 < qty ≤ 1000`), session (`morning|evening`), date (**not in the future**), fat/SNF bounds (0–20).
2. The farmer must belong to the admin's cooperative and be active.
3. Look up an existing record for `(cooperative, farmer, date, session)`.
   - Exists and neither `allow_duplicate` nor `overwrite` → `409 Conflict`.
   - Exists with either flag → **one** overwrite path (they used to be two near-identical branches):
     - blocked with `409` if the record is already `approved` or `settled`;
     - writes a `MilkRecordAudit` row (previous/new quantity, fat, SNF, **rate** and amount);
     - sets `record_status="corrected"`, `payment_status="pending"`, updates rate rule and method.
4. The rate rule is resolved **by collection date** via `resolve_rate_rule` — the same resolver corrections and the preview use — so a back-dated entry gets the rule that was in force that day.
5. The server calculates rate and amount; client values are never trusted.
6. A farmer notification (English + Kannada) is created in the same transaction.

The database also enforces `UNIQUE(farmer_id, collection_date, session)` (model `UniqueConstraint` + migration 0005), so concurrent requests cannot both insert.

### 4.2 Correcting milk (`PUT /api/milk/{id}`)
Needs a reason (min 3 chars). Rejected with `409` when the record is `approved` or `settled`, because changing it would desynchronise the settlement it belongs to.

### 4.3 Rate rules
- `resolve_rate_rule`: (1) rule whose `[effective_date, effective_to]` window covers the date; (2) else the latest active rule; (3) else **HTTP 404** ("No milk rate rule is configured..."). It no longer inserts a "demo" rule as a side effect of a `GET`.
- `create_rate_rule` validates `effective_to >= effective_date` and `min_rate <= max_rate`, and closes the previous rule's window.
- The frontend `api.getCurrentRate()` returns `null` on a 404 so pages render instead of failing a `Promise.all`.

### 4.4 Payments (settlement workflow, Phase 5)
Milk records: **`pending` → `approved` (on a bill) → `settled` (bill paid)**. Bills (settlements):

```
approved ("Pending payment") --> completed | on_hold | failed | cancelled
on_hold                      --> approved (resume) | completed | cancelled
failed                       --> approved (retry)  | completed | cancelled
completed ("Paid")           --> final
cancelled                    --> final
```
- `SETTLEMENT_TRANSITIONS` in `routers/payments.py` is the single source of truth; the frontend mirror is `src/lib/paymentStatus.js` (UI only — the server rejects anything else with 409).
- `POST /payments/settle`: validates `period_start <= period_end`; bills only `payment_status == "pending"` collections, links them via `settlement_id` and marks them `approved`; writes the first history row.
- `PUT /payments/{id}` body (`SettlementUpdate`): `status` ∈ the five states, optional `note`, `paid_amount`, `payment_date`, `reference_no`, `payment_mode`.
  - `completed`: payment mode required; reference (≥ 4 chars) required unless the mode contains "cash"; date not in the future and not before `period_start`; `0 < paid ≤ approved`; paid < approved requires a note. Linked records (`settlement_id == id`) → `settled`.
  - `on_hold` / `failed` / `cancelled`: reason (≥ 5 chars) required, stored in `status_note`. `cancelled` sets linked records back to `pending` and unlinks them (`settlement_id = NULL`) so they can be re-billed.
  - `approved` (resume / retry): optional note.
  - Same state → 409; disallowed move → 409; final state → 409 ("can no longer be changed").
- Every change writes `settlement_status_history` (from, to, note, admin, time) and a bilingual farmer notification ("Payment Settled", "Payment On Hold", "Payment Failed", "Milk Bill Cancelled", "Payment Resumed").
- Responses (`PaymentSettlementResponse`) include `allowed_transitions`, `status_note`, `history` (with `admin_name`), and the farmer's bank account **last 4 digits** + IFSC for the confirmation dialog. `GET /payments/{id}` returns one bill (farmers: own only).

### 4.5 Notifications
- Single mark-read: farmers can only touch their own rows; unknown/foreign IDs return `404` (previously a silent success).
- `read-all` for farmers updates only their own rows. Broadcast rows (`farmer_id IS NULL`) share one `is_read` flag, so they are deliberately **not** bulk-updated by one farmer (see section 10).

---

## 5. Reporting & query efficiency
- `/milk/summary`, `/milk/today`, `/reports/summary`, and `/passbook` aggregate in SQL (`SUM`, `COUNT`, `AVG`, `CASE`) instead of loading rows and summing in Python. The passbook still returns the full record list for the period (it is the statement), but its totals, today/month figures and fat/SNF averages are SQL aggregates.
- `GET /farmers` uses three grouped queries (cattle count, month litres, pending amount) keyed by farmer instead of two queries per farmer (N+1).
- Bounds: `/milk` `limit` 1–500, `offset ≥ 0`; `/reports/trends` `days` 1–366.
- `/passbook` and the CSV export validate `start_date <= end_date`.
- CSV export neutralises spreadsheet formulas: text cells starting with `= + - @` (or tab/CR) are prefixed with `'`.
- `/milk/summary?farmer_id=` verifies the farmer belongs to the caller's cooperative (404 otherwise).

---

## 6. Backend housekeeping
- `app/timeutil.utcnow()` replaces every `datetime.utcnow()` (deprecated); naive-UTC values keep the existing `DateTime` columns compatible.
- `from_orm` → `model_validate`; `class Config` → `model_config = ConfigDict(from_attributes=True)`.
- `requirements.txt`: added `psycopg[binary]` (the default Postgres URL needs it) and pinned `sqlalchemy>=2.0.0,<2.1`.
- `.env.example`: placeholders only; documents every setting (`ENVIRONMENT`, `DATABASE_URL`, `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `CORS_ORIGINS`, cookie settings, throttle settings, integrations).

---

## 7. Frontend

### 7.1 API client (`services/api.js`)
- One `request()` wrapper: sends `credentials: 'include'` and the CSRF header; only sets `Content-Type` when there is a body; no token handling at all.
- Error text: FastAPI `detail` may be a string **or** a list of validation errors; `formatErrorDetail` turns lists into `field: message; ...` (previously rendered as `[object Object]`). Errors carry `.status`.
- `401` (except on the login endpoints) → clears the cached profile and dispatches `dairysathi:unauthorized`; `AuthContext` listens and signs the user out so routing follows.
- `buildQuery()` (URLSearchParams) replaces hand-built query strings; it drops empty values but keeps `false`/`0`.
- Downloads: `downloadPassbookPdf` and `downloadCollectionsCsv` fetch through `request()` (cookie + CSRF) and save a blob. The old `window.open(csvUrl)` could not authenticate and returned 401.
- `getCurrentRate` → `null` on 404; `204` → `null`; `calculateRatePreview` accepts `collection_date`.

### 7.2 Auth context
- `clearSession()` (local state only) vs `logout()` (calls `POST /auth/logout`, then clears even if the call fails).
- On mount, `/auth/me` is called **only if** a cached profile hint exists; `401/403` clears the session, a network error keeps it.

### 7.3 Routing & resilience
- All pages are `React.lazy` + `Suspense` (route-level code splitting).
- `ErrorBoundary` wraps the app and shows a "Something went wrong / Reload" screen.
- `FarmerHome` shows `—` instead of an invented ₹41 rate when no rule exists.
- `AdminFarmers`: PIN input accepts digits only (max 4) and is pre-filled with a crypto-random PIN.

### 7.4 Component split (no behaviour change)
Each large page keeps its original path and named export (the router imports them unchanged) and delegates to a sibling folder:

| Page (lines before → after) | New folder | Contents |
| :--- | :--- | :--- |
| `AdminSMSNotifications.jsx` (~1150 → 146) | `pages/admin/sms/` | `useSmsAdmin.js` (state + handlers), `smsTemplates.js`, `smsHelpers.js` (`getCharStats`), `SmsTabs`, `GatewayBanner`, `BroadcastComposer`, `PhonePreview`, `CampaignHistory`, `SchemesTab`, `JobsSummary`, `JobsTable`, `PreviewModal`, `SchemeModal` |
| `FarmerCattle.jsx` (843 → 84) | `pages/farmer/cattle/` | `useCattleData`, `useAddCattle`, `useEditCattle`, `speakReminder.js`, `CattleHeader`, `CattleTabs`, `CattleCard`, `CattleListTab`, `RemindersTab`, `BreedsTab`, `CattleModals` |
| `AdminMilkCollection.jsx` (826 → 134) | `pages/admin/milk/` | `rateUtils.js` (`computePreviewRate`), `useMilkCollections`, `useMilkEntryForm`, `useCorrection`, `useHistoryFilters`, `MilkEntryForm`, `RatePreviewBox`, `RatePolicyCard`, `CollectionsTable`, `DuplicateModal`, `CorrectionModal` |
| `AdminCattleCare.jsx` (874 → 160) | `pages/admin/cattlecare/` | `useCattleCare`, `reminderStyles.js` (`getReminderColors`), `ReminderCard`, `RemindersList`, `HerdTable`, `CompletionModal`, `ReminderModal`, `RegisterCattleModal`, `EditCattleModal` |

Conventions used: state + handlers live in custom hooks called unconditionally at the top of the page; presentational pieces take props; pure logic is extracted into plain `.js` helpers (which is what makes it unit-testable).

### 7.4b Lessons from the refactor (and what now guards them)
| Problem found | Cause | Guard |
| :--- | :--- | :--- |
| Browser error `does not provide an export named '_ArrowRightIcon'` | Automated unused-import cleanup renamed (instead of removed) imports that shared a line | `test/imports.test.js` |
| SMS Jobs tab crashed the page (`reading 'replace'` of undefined) | Pre-existing: UI used `job_type` / `farmer_name` / `phone_masked`, API sends `source_type` / `recipient_name` / `phone_number` | `test/pages.smoke.test.jsx` (mock data mirrors the API schema) |
| SMS summary showed blank "Pending" and `undefined%` | Pre-existing: UI read `pending` / `success_rate_percent`, API returns per-status counts | Derived in `summarizeJobs()` (`pages/admin/sms/JobsSummary.jsx`) |

| Assistant chips overlapped; phone page wider than the screen | Flex children shrunk inside a scrolling row; navbar right cluster too wide for phones | Found by rendering in headless Chrome and measuring element rectangles/`scrollWidth` at several viewport sizes (not covered by jsdom tests, which have no layout engine) |

Takeaway: a green build plus unit tests does **not** prove a page renders. The smoke tests mount real components, so schema drift between `schemas.py` and the UI fails in CI instead of in a farmer's browser. When an API response model changes, update the mock in `pages.smoke.test.jsx` too.

### 7.5 Pre-existing breakage that was repaired
The last commit before this work (`updation of project`) left the frontend **unbuildable**:
- `FarmerPassbook.jsx`: a wrapper `<div>` was closed with `</>`.
- `FarmerNotifications.jsx`: duplicate `SpeakerIcon` import and a duplicated `handleSpeakNotification`.
- `AdminCattleCare.jsx`: a half-applied redesign (mixed old/new markup, calls to non-existent handlers). It was rebuilt from the last working version, re-adding that commit's intended features (quick templates bar, edit-cattle modal + handlers, Hallikar breed, cattle notes field).

---

## 8. Tooling & tests

### 8.1 Backend (pytest) — 138 tests (Phase 5 suites: see section 11)
Tests require a **seeded** database. To run against a throwaway SQLite file:

```bash
cd backend
export DATABASE_URL=sqlite:///./test_run.db        # PowerShell: $env:DATABASE_URL="sqlite:///./test_run.db"
python -c "from app.main import app; from app.seed import seed_database; seed_database()"
python -m pytest -q
```

| File | Covers |
| :--- | :--- |
| `test_api_flow.py`, `test_full_suite.py`, `test_phase2_auth.py`, `test_phase3_milk.py`, `test_phase3_milk_rates.py`, `test_phase4_cattle.py` | Original suites (updated for the generic auth messages, validation-list `detail`, and date windows) |
| `test_review_fixes.py` | Login throttling (401×5 then 429), partial cooperative name rejected, PIN validation, settlement scoping + double-complete (409) + invalid status (422) + edit locks (409), notification ownership (404), CSV export auth |
| `test_cookie_auth_and_money.py` | `HttpOnly` + `SameSite=lax` cookie, cookie-only GET works, cookie POST without CSRF header → 403 (with header → 201), Bearer works without CSRF header, logout clears the session, `q2(2.675)==2.68`, `q2(1.005)==1.01`, exact `money_sum`, `compute_rate` formula/clamp/flat, CORS preflight allowed for localhost / private-LAN origins and rejected for public origins |
| `conftest.py` | Autouse fixture resetting the in-memory throttle between tests |

Note: `TestClient` keeps a cookie jar, so tests that assert "no credentials → 401" call `client.cookies.clear()` first.

### 8.2 Frontend (Vitest + Testing Library) — 77 tests (Phase 5 additions: see section 11)
```bash
cd frontend
npm test            # vitest run (jsdom)
npm run test:watch
```
| File | Covers |
| :--- | :--- |
| `services/api.test.js` | `buildQuery`, `formatErrorDetail`, cookie + CSRF header and **no** `Authorization`, Content-Type only with body, validation-error message + status, 401 → event + cleared profile, failed login ≠ session expiry, network error text, `getCurrentRate` 404 → `null`, `204` → `null`, authenticated CSV download |
| `context/AuthContext.test.jsx` | No `/auth/me` without a hint, session restore, 401 clears vs network error keeps, **login never writes a token to `localStorage`**, logout calls server and clears even on failure, unauthorized event signs out |
| `components/ErrorBoundary.test.jsx` | Renders children; fallback screen on error |
| `pages/admin/milk/rateUtils.test.js`, `pages/admin/sms/smsHelpers.test.js`, `pages/admin/cattlecare/reminderStyles.test.js` | Extracted pure helpers (formula/clamp/flat, GSM vs Unicode SMS parts incl. Kannada, status colours) |
| `test/imports.test.js` | **Import guard.** Walks `src/`, and for every relative `import { a } from './x'`, default import and lazy-route helper call (`named(() => import('./pages/X'), 'X')`), checks the target file really exports that name. Needed because esbuild, Rollup (for unused imports) and Vitest's module transform do not fail on a missing named export; only the browser does, at runtime |
| `test/pages.smoke.test.jsx` | **Render smoke tests** for all 16 pages (admin, farmer, public). The API module is mocked with backend-accurate shapes (taken from `schemas.py`), each page is mounted inside the `ErrorBoundary`, and then every button initially on screen is clicked (tab switches, modal openers). Fails if the boundary trips. Set `SMOKE_DEBUG=1` to print the underlying error. `src/test/setup.js` stubs `Element.prototype.scrollIntoView` because jsdom lacks it |

### 8.3 Lint
```bash
npm run lint        # eslint .
npm run lint:fix
```
`eslint.config.js` (ESLint 9 flat config): `@eslint/js` recommended, `eslint-plugin-react` (+ `jsx-runtime`), `react-hooks/rules-of-hooks` (error) and `exhaustive-deps` (warn), `prop-types` off, unused vars as warnings (ignore `_`-prefixed names and `React`). Current state: **0 errors, 10 warnings** — all `react-hooks/exhaustive-deps` on mount-only data-loading effects that were intentionally left (naively adding the function to the dependency array would re-fetch on every render). One real error (`no-control-regex`) was fixed by replacing the control-character regex in `getCharStats` with `Array.from(msg).some(ch => ch.codePointAt(0) > 0x7f)`.

41 unused imports/variables were removed (imports) or `_`-prefixed (unused state/locals) across 16 files during the lint pass.

### 8.4 CI (`.github/workflows/ci.yml`)
- **backend:** install, `compileall` (catches syntax errors like the `milk.py` one), seed a SQLite DB, `pytest`.
- **frontend:** `npm ci`, `npm run lint`, `npm test`, `npm run build`.

---

## 9. Migrations
- Files `migrations/0001`–`0007` are PostgreSQL SQL. `python -m app.migrate` runs `Base.metadata.create_all`; on PostgreSQL it then applies **every** `.sql` file in order, **each run**, splitting statements on `;` inside one transaction. On SQLite it only adds missing columns.
- Consequences for authors: migrations must be **idempotent** (`IF NOT EXISTS`, safe re-runs), must not contain `BEGIN/COMMIT`, and must not put a `;` inside a comment or string (it would split the file mid-statement). There is **no applied-migrations table** yet.
- `0005_milk_unique_session_and_indexes.sql`: unique index on `(farmer_id, collection_date, session)` + index on `(cooperative_id, collection_date)`. **Run the duplicate-check query in its header first** on databases with existing data, or the unique index will fail to build.
- `0006_money_columns_numeric.sql`: see section 3.4.
- `main.py` still calls `Base.metadata.create_all` at import, so a fresh SQLite database needs no migration step.

---

## 10. Known limitations / not done
- **Login throttle is per process, in memory.** With multiple workers/instances use a shared store (e.g. Redis).
- **Broadcast notifications** (`farmer_id IS NULL`) have one shared read flag; per-farmer read state would need a join table.
- **No migration version table** (section 9).
- **Hand-rolled JWT/PBKDF2** (hardened, but a vetted library such as PyJWT + argon2 would be preferable long term).
- `Base.metadata.create_all` at import time coexists with SQL migrations.
- Litres, fat %, SNF % remain `Float`; only money/rates are `NUMERIC`.
- 9 `exhaustive-deps` lint warnings remain by choice (section 8.3).
- Browser coverage: the E2E test drives the main two-portal flow and every page is scanned at four widths, but not every form path (milk corrections, duplicate-entry modal, cattle edit, reminders, scheme publishing) is driven in a real browser; a manual pass over those is still worthwhile.
- **PDF fonts:** the passbook uses the built-in Helvetica (WinAnsi) fonts, so Kannada text (e.g. a farmer name typed in Kannada) prints as `?`. Fixing it needs an embedded Unicode TTF font.
- `test_phase3_milk.py` and `test_phase4_cattle.py` have no `test_` functions, so pytest collects nothing from them.
- Cross-site deployments must configure `COOKIE_SAMESITE=none` + HTTPS (section 2.4).

---

## 11. Phase 5 — technical notes

### 11.1 Settlement workflow implementation
- Backend: section 4.4. Data: `payment_settlements.status_note`, `payment_settlements.updated_at`, table `settlement_status_history` (model `SettlementStatusHistory`, relationship `PaymentSettlement.history` ordered by id).
- Frontend:
  | File | Role |
  | :--- | :--- |
  | `src/lib/paymentStatus.js` | Status labels (EN/KN) and colours, `TRANSITIONS`, `actionLabel`, `consequences`, `QUICK_REASONS`, `validateStatusChange` (same rules as the server), `buildStatusPayload`, `summarizeSettlements`, `formatINR` — pure and unit-tested |
  | `src/components/PaymentStatusBadge.jsx` | Shared badge (admin + farmer), exposes `data-status` for tests |
  | `pages/admin/payments/SettlementsTable.jsx` | `StatusFilterBar` (count + amount per status) and the table; each open bill gets a `<select aria-label="Change status of settlement N">` listing only `allowed_transitions` |
  | `pages/admin/payments/StatusChangeModal.jsx` | Confirmation dialog: summary (farmer, period, amount, bank last-4/IFSC, from → to), consequences, per-target fields, mandatory tick, disabled Confirm until `validateStatusChange` returns `''`, server errors shown inline |
  | `pages/admin/payments/StatusHistory.jsx` | Collapsible audit trail |
  | `pages/admin/payments/GenerateSettlementModal.jsx` | Bill generator |
  | `pages/farmer/passbook/MyPayments.jsx` | Farmer view of bills; re-fetches whenever the passbook state changes (20 s polling) |
- Demo data: `seed_phase5_payment_workflow_if_needed()` (run by `python -m app.seed`, idempotent) bills existing unbilled milk into one pending, one on-hold and one failed bill with history.

### 11.2 SMS categories and audience safety
- `SMSCategory = scheme | vaccination_camp | cooperative_notice | payment | advisory` (default `cooperative_notice`, so older clients still work); `SMSAudience = all | locality | individual` (anything else → 422). Stored in `sms_campaigns.category`.
- `_audience_query()` in `routers/sms.py` is shared by preview and send. A `locality` audience without a village and an `individual` audience without a farmer raise 422; before, the missing filter was skipped and the query returned **every** active farmer.
- `CATEGORY_NOTIFICATION` maps category → notification heading prefix (EN/KN) and notification category (`vaccination_camp` → `cattle`, `payment` → `payment`, others → `announcement`), so the farmer notification centre shows the right icon/heading.
- `GET /api/sms/campaigns?category=` filters history. Frontend: `smsTemplates.js` holds `SMS_CATEGORIES` (labels/colours) and category-tagged templates; the composer validates the audience target before calling the API.

### 11.3 Reports
- `routers/reports.py`: `/reports/farmers` (one row per farmer with collections in range) and `/reports/collections` (one row per date), each with a `totals` object; CSV twins with a final TOTAL row. Aggregation is two SQL queries per report (`GROUP BY` rows + totals); row money via `q2`, totals via `money_sum` over rows so they always match.
- Paid = `settled`, approved = `approved`, pending = everything else, so paid + approved + pending always equals milk value. Averages of fat/SNF are simple (not litre-weighted), matching the passbook; average daily litres divides by days that had collections.
- Dates default to the current month (or the month of `end_date` when only that is given); start > end or a range over 366 days → 422. `csv_safe()` (module level) escapes `= + - @ \t \r` prefixes in every text cell of every CSV export.
- Frontend: `pages/admin/reports/` (`useReports` hook, `reportUtils`, `DateRangeBar`, `ReportSummaryCards`, `FarmerReportTable`, `DailyReportTable`, `CsvButton`, `EmptyState`).

### 11.4 PDF passbook
- `row_status()` in `pdf_service.py` prints the **payment** status (Pending / Approved / Settled) with "(Adj.)" for corrected records; previously `record_status` won, so "Settled" never appeared.
- Totals: second row with Paid (settled) / Approved, awaiting payment / Pending approval via `money_sum`.
- Footer: reference line at y=26, product line at y=15 (they used to share a baseline and overlap).
- `tests/test_pdf_passbook.py` parses the uncompressed content streams (`BT /F1 8 Tf … x y Td (text) Tj ET`) and checks content, totals against `/api/passbook`, page count at 0/1/14/15/44/45/74/75 rows, and layout: every string inside the page and no two strings on the same baseline overlapping (Helvetica widths approximated per character class).

### 11.5 Role-based access matrix
`tests/test_rbac_matrix.py` enumerates the routes FastAPI actually serves (FastAPI 0.165 wraps included routers in `_IncludedRouter`, so it reads `original_router.routes`) and classifies each by its dependency tree (`get_current_admin` / `get_current_farmer` / `get_current_user_payload` / none). The expected PUBLIC, ANY and FARMER sets are written out explicitly; any other route must be ADMIN. A new route that nobody classified fails the test. Parametrised checks: anonymous → 401 for every protected route; farmer → 403 for every admin route; plus deactivation, cross-cooperative isolation, and forged / `alg: none` / expired / garbage tokens.

### 11.6 Responsive admin layout
- Root cause of the admin overflow: `.admin-content-area` was a flex item with the default `min-width: auto`, so it grew to the widest table and the whole page (header included) became wider than the screen. It now has `min-width: 0`; tables scroll inside their `overflowX: auto` wrappers.
- `AdminLayout.jsx`: exported `ADMIN_MENU`; top bar shows the current section below 1024px and the cooperative name above; drawer closes on route change / Escape / ×, locks body scroll, `aria-expanded`/`aria-controls` on the menu button; header padding and main padding shrink below 640px; locality hidden below 768px.
- Grids: every `minmax(Npx, 1fr)` with N ≥ 200 became `minmax(min(Npx, 100%), 1fr)` (identical on wide screens, never wider than the screen on phones). Single-line `space-between` header rows in admin pages got `flexWrap: 'wrap'`.
- `index.css`: `.admin-main table { min-width: 560px }` (readable columns, scrolled not squashed), phone typography/card padding, `.modal-panel` padding, and the reusable **`stack-table`** pattern (below 700px rows become labelled cards using each `<td data-label>`).
- Verification: `site-scan` in headless Chrome over all 16 pages × 4 widths measures `scrollWidth`, console errors and error-boundary crashes (64/64 clean); screenshots were reviewed manually.

### 11.7 End-to-end test
- `frontend/e2e/portals.e2e.mjs`, run with `npm run e2e` (`puppeteer-core` + system Chrome; `CHROME_PATH`, `E2E_BASE`, `E2E_API`, `E2E_HEADFUL`). Fields are found by their visible label (as a user would), React-controlled inputs are set with the native value setter + input event, and every step screenshots on failure into `e2e/artifacts/` (git-ignored).
- It must run against a throwaway stack (README section 7): it creates a uniquely tagged farmer, milk, a bill and an SMS.
- CI job `e2e` seeds `e2e.db`, starts uvicorn on :8001 and Vite on :5175 with `VITE_API_URL`, waits for both, runs the test with `/usr/bin/google-chrome`, and uploads screenshots on failure.

### 11.8 Migration 0007
`0007_payment_workflow_and_sms_categories.sql` (PostgreSQL, idempotent, no `BEGIN/COMMIT`, no `;` in comments): `payment_settlements.status_note`, `payment_settlements.updated_at`, table `settlement_status_history` + index, `sms_campaigns.category`. On SQLite, `python -m app.migrate` adds the columns and `create_all` creates the table.

---

## 12. Database portability — technical notes

### 12.1 Launcher (`app/__main__.py`)
`python -m app` without a sub-command means `serve`. The schema check runs in the launcher process **before** `app.main` is imported (importing it runs `Base.metadata.create_all`, which would otherwise create missing tables before they could be reported). The server is then started with `uvicorn.run("app.main:app", …)`; `--reload` passes `reload_dirs=[app/]`; `--forwarded-allow-ips` enables proxy headers so the login throttle sees real client IPs behind nginx/Docker.

### 12.2 Schema snapshot (`app/schema_check.py`)
- `capture_schema(engine)` uses SQLAlchemy's inspector: per table, columns (type compiled for the live dialect, nullability, server default), primary key, foreign keys, named indexes and unique constraints; ordering is deterministic so the files diff cleanly in git.
- `save_snapshot()` writes `tables/<name>.json`, `manifest.json` (dialect, URL with the password hidden, capture time, table list) and `schema.sql` (DDL from a reflected `MetaData`); stale table files are removed.
- `diff_schemas(stored, live)` → readable lines; `check_models(engine)` → (errors: tables/columns the models need but the database lacks; warnings: model unique rules not enforced by the database).
- `run_schema_check()` is the interactive flow; `input()` hitting EOF (no terminal) returns the safe default (do not overwrite; do not start with missing columns).
- A snapshot taken from a different dialect is flagged ("types will differ") — expected once when moving from SQLite to PostgreSQL.

### 12.3 Data transfer (`app/data_portability.py`)
- Uses the model `Table` objects for both reading and writing, so values pass through the same column types on every dialect (dates, `NUMERIC` money as 2-dp floats, booleans). Only columns present in the source are read; columns new in the target get their defaults.
- Order: `Base.metadata.sorted_tables` (parents first); inserts in batches of 500 inside one transaction on the target.
- PostgreSQL: after copying, `setval(pg_get_serial_sequence(table,'id'), max(id))` for every table so new inserts don't collide with copied ids (SQLite/MySQL continue after the highest id automatically).
- Export format: `manifest.json` (source, dialect, time, per-table row count + SHA-256), `data/<table>.jsonl` (one JSON object per row, dates ISO-8601), `schema/` (snapshot). Import verifies every checksum before touching the target.

### 12.4 Migrations and drivers
- `run_migrations(engine)` accepts any engine. SQLite: adds missing columns and the `uq_milk_farmer_date_session` unique index (skipped with a warning if duplicates exist). PostgreSQL: runs `migrations/*.sql`. Other dialects (MySQL): schema from the models only — the SQL files are PostgreSQL syntax.
- `migrate --create-database` connects to the server's `postgres` database with `AUTOCOMMIT` and runs `CREATE DATABASE … ENCODING 'UTF8'` when the target database does not exist.
- `database.make_engine(url)` resolves relative SQLite paths against `backend/` and, for `postgresql+psycopg` on Windows, falls back to `PSYCOPG_IMPL=python` + the newest `C:\Program Files\PostgreSQL\*\bin\libpq.dll` when the compiled driver cannot load. Half-imported psycopg modules (which cache a failed libpq lookup) are removed from `sys.modules` before the retry.

## 13. SMS gateway (Twilio) — technical notes

### 13.1 What was wrong before
- `ProductionDLTProvider` (enabled by `SMS_GATEWAY_API_KEY`) built a payload, never sent it, and returned `status: submitted` with a made-up `DLT-…` reference — it would have reported live delivery for messages that never left the server. It and the `SMS_GATEWAY_API_KEY` / `SMS_SENDER_ID` settings are removed (`extra="ignore"` keeps old `.env` files loading).
- `POST /api/sms/send` never called a provider at all: it wrote jobs as `submitted` with `SIM-<id>`/`DLT-<id>` references. Only announcement and vaccination SMS went through `send_single`.
- The jobs table filtered on `pending` and offered *Cancel* for `pending`, a state the API never produces; the gateway banner was hard-coded to "Simulated".

### 13.2 Provider (`app/sms_service.py`)
- `get_sms_provider()` returns `SimulatedSMSProvider` or `TwilioSMSProvider` from `SMS_PROVIDER`. Both expose `is_mock`, `display_name`, `send_single()`, `fetch_status()`, `close()`.
- `TwilioSMSProvider` calls the REST API directly with `httpx` (already a dependency; no Twilio SDK): `POST /2010-04-01/Accounts/{SID}/Messages.json` with HTTP Basic auth (Account SID : Auth Token) and form fields `To`, `Body`, `From` **or** `MessagingServiceSid`, optional `StatusCallback`; `GET …/Messages/{sid}.json` for status. 15 s timeout; network errors become a `failed` result, never an exception.
- `to_e164()` normalises stored numbers (`98450 12345`, `09845012345`, `919845012345`, `0091…`, `+…`) to `+919845012345`, adding `SMS_DEFAULT_COUNTRY_CODE` to 10-digit numbers.
- Twilio states map to job states with `TWILIO_STATUS_MAP` (`queued/accepted/scheduled/sending → submitted`, `sent`, `delivered/read → delivered`, `undelivered/failed → failed`, `canceled → cancelled`). `describe_twilio_error()` appends a plain-language fix for common codes (20003, 21211, 21212, 21408, 21606, 21608, 21610, 21614, 21659, 30003–30008).
- `apply_delivery_update()` only moves a job forward (`queued 0 < submitted 1 < sent 2 < delivered|failed|cancelled 3`), so out-of-order callbacks (Twilio does not guarantee order) never turn `delivered` back into `sent`, and a final state is never replaced.
- `config.Settings._check_sms` validates at startup: `SMS_PROVIDER ∈ {simulated, twilio}`; for Twilio, SID + token + (from number or messaging service) are required and the SID must start with `AC`. A misconfigured live gateway stops the server instead of silently simulating.

### 13.3 Dispatch
- `POST /api/sms/send` stores the campaign, one `queued` job per valid number and the in-app notifications, commits, and schedules `dispatch_campaign_jobs(campaign_id)` as a FastAPI background task (runs in a worker thread after the response, so a large broadcast does not block the admin's request). The worker re-reads each job (skips any cancelled meanwhile), sends it, **commits per message** (a crash part-way never re-sends what was already accepted), and finally sets `sms_campaigns.delivery_status` (≤ 50 chars: `Sent to gateway (n of n)` / `Sent a of n, f failed` / `Simulated Delivery Logged (n recipients)`).
- Announcement and vaccination workers use the same `_send_job()`; the announcement worker also commits per message. Jobs left `queued` by a restart can be sent with **Retry** (allowed for any state except submitted/sent/delivered).

### 13.4 Delivery status
- **Polling:** `POST /api/sms/jobs/refresh-status` (admin) fetches the latest state of the cooperative's live jobs in `submitted`/`sent` from the last 7 days (max 200) — works on a LAN. The *Refresh* button calls it when the gateway is live, then reloads.
- **Webhook:** `POST /api/sms/twilio/status` (public, hidden from the OpenAPI schema). Returns 404 unless `SMS_PROVIDER=twilio` and `TWILIO_STATUS_CALLBACK_URL` are set. Verifies `X-Twilio-Signature` = Base64(HMAC-SHA1(auth token, callback URL + sorted `key+value` POST params)) with `hmac.compare_digest`, validating against the **configured** URL (not the request URL, which differs behind proxies). Unknown `MessageSid` → 204 (Twilio would otherwise retry). Not cookie-authenticated, so the CSRF header check does not apply. Listed as public in `test_rbac_matrix.py`.
- `SMSJobResponse` now includes `provider_ref` (Twilio `SM…` id, shown as a tooltip) and `updated_at`.

### 13.5 Safety in tests and tooling
- `tests/conftest.py` sets `SMS_PROVIDER=simulated` in the environment before the app is imported (environment variables override `backend/.env`) and installs an `httpx.MockTransport` that fails the test on any gateway request. The seeded farmers' numbers look like real Indian mobiles, so a test run must never reach Twilio.
- `tests/test_sms_twilio.py` swaps in a fake Twilio (`sms_service.HTTP_TRANSPORT`) and covers request shape, auth header, error hints, network failure, number normalisation, broadcast with a per-number failure + retry, webhook signature (forged/missing rejected), monotonic status, polling, startup validation and the CLI.
- `python -m app sms-test --to <mobile> [--message] [--wait 30]` sends one message with the configured provider, prints the masked number, Twilio message id and status updates (polls every 3 s), exits 1 on failure.

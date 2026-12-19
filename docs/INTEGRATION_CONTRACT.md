# ClinicOS ↔ MedGuard integration contract

> **Version 1.0** · written 2026-11-28 (M2) · source of truth for every point where the two
> systems touch. ClinicOS and MedGuard are separate projects (decision D2). This page is
> the *only* thing they share.

## 1. In plain words

ClinicOS is a building full of clinic records. MedGuard is a visitor that needs to read
some of them. This contract is the visitor's agreement, and it covers three things:

1. **Which rooms the visitor may enter** (the data contract, §3). MedGuard gets its own
   database login, `medguard_reader`, which works like a badge. The badge opens only the
   columns listed here, it can only *look*, never change anything, and passwords, PINs,
   secret links and private notes stay locked.
2. **How the visitor proves who sent it** (the identity contract, §4). When a doctor clicks
   "Ask MedGuard", ClinicOS hands over a signed 5-minute pass saying which doctor, which
   clinic and what they're allowed to see.
3. **Where the visitor appears** (the UI contract, §5): a panel inside the ClinicOS
   dashboard.

If either side wants to change any of this, the contract changes first, with a new version
number (§6).

## 2. Status

| # | ClinicOS side | MedGuard side | Module | Status |
|---|---|---|---|---|
| C1 | `medguard_reader` role (`contract/clinicos_reader.sql`) | M3 sync reads through it | **M2** | ✅ script + tests (`tests/test_clinicos_reader.py`) · ⬜ applied to ClinicOS production |
| C2 | Ed25519 signing key + `GET /.well-known/jwks.json` | Verifies tokens (§4) | M9, M10 | ⬜ |
| C3 | `POST /medguard/token` | Accepts `Authorization: Bearer` | M9, M10 | ⬜ |
| C4 | "Ask MedGuard" panel | `/v1/query` (SSE) | M9, M10 | ⬜ |
| C5 | MedGuard origin in CSP `connect-src` | CORS allows only ClinicOS | M10 | ⬜ |
| C6 *(later)* | `updated_at` on synced tables | Incremental sync | v2 | ⬜ |
| C7 *(later)* | `/medguard/authorize` redirect | Standalone console sign-in | v2 | ⬜ |

C1 needs **no ClinicOS code change**: it's one SQL script that the ClinicOS database owner
runs by hand (§7).

---

## 3. Data contract (C1)

### 3.1 The `medguard_reader` role

| It can | It cannot |
|---|---|
| Log in, with at most **2** connections at once | Write anything: insert, update, delete, truncate, advance a sequence |
| `SELECT` the columns in §3.2, naming them explicitly | `SELECT *` (column grants refuse it), or read any column or table not listed |
| | Create tables, schemas, functions or roles; alter or drop anything |
| | Become another role (it is a member of none, and `NOINHERIT`) |
| | Read server files or run programs (`pg_read_file`, `COPY … PROGRAM`) |

Every session starts with these defaults: `default_transaction_read_only = on`,
`statement_timeout = 30s`, `idle_in_transaction_session_timeout = 30s`,
`lock_timeout = 2s`. They are **safety belts**: Postgres lets a role change its own
defaults, so the privileges above are the real lock, and re-running the script restores
the belts. The script refuses to finish (and changes nothing) if anything would let the
role do more, including grants to `PUBLIC`, the Postgres < 15 default that lets every
role create tables in `public`, or any column it expects being missing.

The role's comment records the contract version (`MedGuard contract v1.0: …`), so the
database itself says which agreement it was given.

### 3.2 Columns MedGuard reads

Authoritative list: `app/contract/clinicos.py`. Tests fail if the SQL script or this table
ever differs from it. **Bold** columns are personal identifiers: MedGuard stores them
**encrypted** in its identity vault and never shows them to the AI (ARCHITECTURE §5.3).

<!-- contract-columns:start -->
| ClinicOS table | Columns MedGuard reads | Never read (examples) |
|---|---|---|
| `clinics` | id, city, plan_type, created_at | name, address, slug, plan limits |
| `clinic_doctors` | id, clinic_id, doctor_id, role, is_active, joined_at | — |
| `doctors` | id, **name**, specialization, city, created_at | email, phone, password_hash, pin_hash, token_version, medical_reg_number |
| `patients` | id, doctor_id, clinic_id, **name**, **phone**, age, gender, blood_group, referral_source, visit_count, first_visit, last_visit, created_at | notes, allergies, referral_source_other, consent fields |
| `appointments` | id, doctor_id, clinic_id, patient_id, visit_id, appointment_date, appointment_time, duration_mins, appointment_type, status, booked_by, is_emergency, arrival_status, follow_up_date, created_at | patient_notes, doctor_notes, reception_notes |
| `visits` | id, doctor_id, clinic_id, patient_id, appointment_id, visit_date, token_number, status, source, is_emergency, check_in_time, call_time, complete_time | notes, queue_position, created_by |
| `bills` | id, visit_id, doctor_id, clinic_id, patient_id, subtotal, discount, gst_amount, total, paid_amount, payment_mode, paid_at, created_at | notes, created_by |
| `bill_items` | id, bill_id, description, category, quantity, unit_price, total, gst_rate | — |
| `prescriptions` | id, doctor_id, patient_id, visit_id, diagnosis, follow_up, created_at, updated_at | advice |
| `prescription_items` | id, prescription_id, drug_name, dosage, frequency, duration, instructions | notes |
| `expenses` | id, doctor_id, clinic_id, category, amount, expense_date, created_at | description, recurring_id, created_by |
| `feedback` | id, doctor_id, patient_id, bill_id, rating, created_at, submitted_at | **token** (the patient's secret feedback link), review |
<!-- contract-columns:end -->

**Tables never read at all:** `password_resets`, `email_verifications`,
`clinic_doctor_invites`, `patient_notes`, `note_files`, `patient_documents`,
`subscriptions`, `notifications_log`, `pinned_patients`, `doctor_schedules`,
`blocked_dates`, `blocked_times`, `price_catalog`, `recurring_expenses`, and any table
ClinicOS adds later (new tables are invisible until the contract adds them).

### 3.3 How MedGuard reads (rules for the M3 sync)

- At most **one sync run at a time**, every 5 minutes, using one connection (the limit of
  2 leaves room for a human check).
- All tables are read inside **one** `REPEATABLE READ READ ONLY` transaction, so every
  table reflects the same instant (ARCHITECTURE §5.2).
- Every query names its columns; `SELECT *` is refused by design.
- `application_name = medguard-sync`, so ClinicOS can see the session in
  `pg_stat_activity`.
- TLS is required (`sslmode=require` at minimum). See §3.5 for the limits of that.
- The whole read transaction must be **short**: a target under 5 seconds at today's
  volume. §3.5 explains why this matters to ClinicOS.

### 3.4 Things MedGuard must work out itself (handled in M3)

ClinicOS's tables weren't designed for MedGuard, so the sync fills these gaps. None of
them needs a ClinicOS change.

| Gap | What M3 does |
|---|---|
| `prescriptions` and `feedback` have **no `clinic_id`** | Take it from the linked visit (`prescriptions.visit_id → visits.clinic_id`) or bill (`feedback.bill_id → bills.clinic_id`). If that link is empty, the row can't be attributed safely, so it is **held back and counted**, never guessed |
| `bill_items` and `prescription_items` have no doctor or clinic | Copied from the parent bill or prescription |
| Timestamps are `timestamp` **without time zone**; ClinicOS writes `datetime.utcnow()`, except `prescriptions`, which use `datetime.now()` (the server's local time) | Converted to `timestamptz` as UTC. The Railway server's time zone must be confirmed in M3 |
| Status and type columns may be Postgres enum types or plain `varchar`, depending on when the table was created (e.g. `patients.referral_source` is an enum in the model but was added as `VARCHAR(30)` by a startup `ALTER`) | Read as text; unknown values are reported, not dropped |
| Booleans are nullable in ClinicOS (`clinic_doctors.is_active`) | ClinicOS's own default is applied (`is_active` NULL → true) |
| Short free text that **is** read: `diagnosis`, `follow_up`, `bill_items.description`, `prescription_items.instructions` | Scrubbed for phone numbers and emails before loading |
| MedGuard's `ops.visits.created_at` has **no source column** (an M1 slip, docs/FAILURES.md) | A new migration in M3 removes it |

### 3.5 Known interaction: MedGuard's reads can delay ClinicOS's startup

Every time ClinicOS starts, it runs about 50 `ALTER TABLE … ADD COLUMN` statements. Most
fail harmlessly because the column already exists, but each one first needs an
**exclusive lock** on its table. If the sync is reading that table at that moment, the
`ALTER` waits for the sync to finish, and every ClinicOS request touching that table
queues behind the `ALTER`.

Verified on 2026-11-28 against a local copy: with a read transaction open on `clinics`,
`ALTER TABLE clinics ADD COLUMN city …` (a column that already exists) waited and timed
out (`LockNotAvailable`). Once the read ended, it returned at once with "column already
exists".

So:
- MedGuard keeps its read transaction short (§3.3). `statement_timeout` and
  `idle_in_transaction_session_timeout` (30 s each) cap the damage if something hangs.
- `lock_timeout = 2s` makes the *sync* give up instead of queueing if ClinicOS is
  mid-deploy. The sync simply retries 5 minutes later.
- *Suggestion for ClinicOS, not a contract requirement:* a short `lock_timeout` on its
  startup DDL would protect it from any long reader, not just MedGuard.
- On Postgres 17+, M3 will also set `transaction_timeout` to cap the whole transaction.

**TLS limit:** Railway's public database proxy encrypts the connection, but MedGuard
can't verify the server's certificate unless Railway provides its CA. `sslmode=require`
stops eavesdropping, not an active impersonator. The password is the remaining control,
which is why it is long, random and stored only in Secret Manager (THREAT_MODEL C8).

### 3.6 The contract test (built in M3)

Before every sync, MedGuard checks the live ClinicOS database and **stops the sync, raises
an alert and keeps the last good data** if any check fails:
1. The role's comment says the same contract version as `app/contract/clinicos.py`.
2. Every listed column exists, with a compatible type.
3. Status and type values are all known ones; new values are reported.

Answers keep showing "data as of HH:MM", so stale data is never presented as live.

---

## 4. Identity contract (C2, C3)

*Specified now, built in M9 (MedGuard) and M10 (ClinicOS).*

**The pass.** ClinicOS signs a JWT with an **Ed25519** private key that only it holds.
MedGuard verifies it with the matching **public** key. ClinicOS's own HS256 `SECRET_KEY` is
never shared (decision D3): whoever holds that key can forge ClinicOS logins.

| Claim | Value |
|---|---|
| header | `{"alg": "EdDSA", "typ": "JWT", "kid": "<key id>"}` |
| `iss` | ClinicOS's public base URL |
| `aud` | `"medguard"` |
| `sub` | `"doctor:<id>"` |
| `clinic_id` | the active clinic's id, or `null` for a solo doctor |
| `role` | `owner` \| `associate` \| `solo` |
| `scopes` | subset of `ops:read`, `finance:read`, `clinic:admin` |
| `plan`, `tv` | ClinicOS plan (quota) and `token_version` (audit) |
| `jti`, `iat`, `exp` | unique id; issued at; `exp = iat + 300` (5 minutes) |

**ClinicOS mints only what it would allow itself** (ARCHITECTURE §4.3):
- only for a logged-in, active doctor whose cookie `tv` is current;
- `clinic:admin` only for the **owner** of the *active* clinic;
- `finance:read` only while the PIN session is valid;
- `POST /medguard/token` is cookie-authenticated, CSRF-protected and rate-limited, and
  returns `{"token": "…", "expires_in": 300}`. Tokens are never logged.

**MedGuard accepts a pass only if** `alg` is exactly `EdDSA` (so `none` and `HS256` are
rejected), `kid` matches a key in ClinicOS's JWKS, `iss` and `aud` match exactly, `exp` is
in the future (30 s leeway), the lifetime is at most 300 s, and the claims are consistent
(`solo` ⇔ `clinic_id` null; `clinic:admin` ⇒ `owner` with a clinic). Anything else → 401.
The pass becomes a `TenantContext` (`app/db/tenant.py`): `is_clinic_admin` from
`clinic:admin`, and `can_read_finance` from `finance:read`.

**JWKS.** `GET /.well-known/jwks.json` (public, `Cache-Control: max-age=600`) serves
`{"keys": [{"kty": "OKP", "crv": "Ed25519", "x": "…", "kid": "…", "use": "sig", "alg": "EdDSA"}]}`.
Key rotation: publish the new key → wait longer than the cache time → start signing with
it → remove the old key once its last tokens have expired.

## 5. UI contract (C4, C5)

The "Ask MedGuard" panel in the ClinicOS dashboard fetches a pass (§4), then calls
MedGuard's API with `Authorization: Bearer <pass>` and streams the answer. ClinicOS adds
MedGuard's API origin to its CSP `connect-src` (otherwise the browser silently blocks the
call). MedGuard's CORS allows only ClinicOS's origin.

---

## 6. Changing the contract

| Change | Version | Example |
|---|---|---|
| ClinicOS adds a table or column | none | MedGuard doesn't see it until the contract adds it |
| MedGuard starts reading one more column | **minor** (1.0 → 1.1) | Adding `patients.language_pref` |
| A listed column is renamed, removed, changes type or changes meaning | **major** (1.x → 2.0) | Renaming `visits.status` |

**How:** update `app/contract/clinicos.py`, `contract/clinicos_reader.sql` and §3.2
**together** (tests enforce that they match), bump the version in all three, then the
ClinicOS owner re-runs the script. Until they do, M3's contract test sees the old version
and stops the sync, which is the intended, loud failure.

**For ClinicOS developers:** before renaming or dropping any column in §3.2, check this
contract. An unannounced change won't break ClinicOS, but MedGuard will stop syncing until
the contract catches up.

## 7. Operations (for the ClinicOS database owner)

**Apply or re-apply.** Run this from the MedGuard folder. Keep the admin URL out of chat,
files and git.
```bash
read -rs CLINICOS_ADMIN_URL && export CLINICOS_ADMIN_URL   # paste Railway's DATABASE_PUBLIC_URL, press Enter
psql "$CLINICOS_ADMIN_URL" -v ON_ERROR_STOP=1 -f contract/clinicos_reader.sql
psql "$CLINICOS_ADMIN_URL" -c '\password medguard_reader'  # a long random password, kept in a password manager
```
No `psql` on the laptop? The Postgres image we already use has it:
```bash
docker run --rm -it -v "$PWD/contract:/contract:ro" pgvector/pgvector:0.8.0-pg16 \
  psql "$CLINICOS_ADMIN_URL" -v ON_ERROR_STOP=1 -f /contract/clinicos_reader.sql
```
The script ends by printing the 12 tables and their readable columns. A `WARNING` about
temporary tables is expected and optional to act on.

**Emergency off switch** (ClinicOS stays in control; takes effect immediately):
```sql
ALTER ROLE medguard_reader NOLOGIN;
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'medguard_reader';
```
To switch it back on: `ALTER ROLE medguard_reader LOGIN;` (or re-run the script).

**Rotate the password:** `\password medguard_reader`, then update the secret on the
MedGuard side.

**Remove MedGuard entirely:** `DROP OWNED BY medguard_reader; DROP ROLE medguard_reader;`

## 8. What proves it

`tests/test_clinicos_reader.py` builds a ClinicOS-shaped database
(`tests/fixtures/clinicos_schema.sql`, structure only), runs the script exactly as above,
then **logs in as `medguard_reader`** and checks that:

- it can read every contract column and sees real rows;
- its grants equal the contract **exactly**;
- every one of the 100+ other columns, all 7 sensitive tables and `SELECT *` are refused;
- 15 write and escalation attempts are refused even with read-only switched off;
- a third connection is refused;
- sessions start read-only with the timeouts above;
- re-running the script removes grants and settings added since (by hand, or by the role
  itself);
- the script aborts and changes nothing if a contract column is missing, if `PUBLIC` may
  create in `public`, or if a table is open to `PUBLIC`.

`tests/test_contract.py` (no Docker needed) checks that the script, §3.2 and
`app/contract/clinicos.py` list the same columns and the same version.

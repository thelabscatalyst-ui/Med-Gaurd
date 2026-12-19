-- =============================================================================
-- medguard_reader: MedGuard's read-only login on the ClinicOS database
-- Integration contract v1.0 · docs/INTEGRATION_CONTRACT.md · THREAT_MODEL C1, C2
--
-- WHO RUNS IT   The ClinicOS database owner, by hand, on the ClinicOS database.
--               Never run automatically, never from a MedGuard job.
-- HOW           psql "<ClinicOS admin URL>" -v ON_ERROR_STOP=1 -f contract/clinicos_reader.sql
--               then, still in psql as the admin:  \password medguard_reader
--               (the password is typed at a prompt, never written in a file)
-- RE-RUNNABLE   Yes. Every run resets the role to exactly this contract, which also
--               removes anything granted to it by hand since.
-- ALL OR NOTHING  One transaction. If any step or self-check fails, nothing changes.
--
-- The role CAN:    log in (at most 2 connections) and SELECT the columns listed below.
-- The role CANNOT: write anything; read any other column or table (passwords, PINs,
--                  emails, reset and feedback-link tokens, notes); create objects;
--                  become another role.
-- The column list must match app/contract/clinicos.py (a test compares them).
-- =============================================================================

BEGIN;

-- 1. The role -----------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'medguard_reader') THEN
        -- No password yet, so nobody can log in as it until the admin sets one.
        CREATE ROLE medguard_reader LOGIN;
    END IF;
END $$;

ALTER ROLE medguard_reader
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS
    CONNECTION LIMIT 2;

-- Safety belts: defaults for every session of this role. The role can change them for
-- itself (Postgres allows that), so the real locks are the privileges in step 2. These stop
-- accidents: a runaway query, or a sync left idle inside a transaction while holding locks
-- that would block ClinicOS's own ALTER TABLE statements at startup (CONTRACT §3.5).
-- RESET ALL first: settings are stored on the role and survive a re-run otherwise, so a
-- default the role switched off itself would stay off (docs/FAILURES.md 2026-11-28).
ALTER ROLE medguard_reader RESET ALL;
DO $$
BEGIN
    EXECUTE format('ALTER ROLE medguard_reader IN DATABASE %I RESET ALL', current_database());
END $$;
ALTER ROLE medguard_reader SET default_transaction_read_only = on;
ALTER ROLE medguard_reader SET statement_timeout = '30s';
ALTER ROLE medguard_reader SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE medguard_reader SET lock_timeout = '2s';

-- The database itself records which contract version it was given (M3 checks this).
COMMENT ON ROLE medguard_reader IS
    'MedGuard contract v1.0: read-only sync login. See MedGuard docs/INTEGRATION_CONTRACT.md';

-- 2. Privileges: start from nothing, then grant exactly the contract --------------
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM medguard_reader;  -- also drops column grants
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM medguard_reader;
REVOKE ALL ON SCHEMA public FROM medguard_reader;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO medguard_reader', current_database());
END $$;
GRANT USAGE ON SCHEMA public TO medguard_reader;

-- Column-level grants: SELECT * is refused, so MedGuard must name every column it reads.
-- Names and phones (doctors.name, patients.name, patients.phone) go only into MedGuard's
-- encrypted identity vault, never to the AI.
GRANT SELECT (id, city, plan_type, created_at)
    ON public.clinics TO medguard_reader;
GRANT SELECT (id, clinic_id, doctor_id, role, is_active, joined_at)
    ON public.clinic_doctors TO medguard_reader;
GRANT SELECT (id, name, specialization, city, created_at)
    ON public.doctors TO medguard_reader;
GRANT SELECT (id, doctor_id, clinic_id, name, phone, age, gender, blood_group,
              referral_source, visit_count, first_visit, last_visit, created_at)
    ON public.patients TO medguard_reader;
GRANT SELECT (id, doctor_id, clinic_id, patient_id, visit_id, appointment_date,
              appointment_time, duration_mins, appointment_type, status, booked_by,
              is_emergency, arrival_status, follow_up_date, created_at)
    ON public.appointments TO medguard_reader;
GRANT SELECT (id, doctor_id, clinic_id, patient_id, appointment_id, visit_date,
              token_number, status, source, is_emergency, check_in_time, call_time,
              complete_time)
    ON public.visits TO medguard_reader;
GRANT SELECT (id, visit_id, doctor_id, clinic_id, patient_id, subtotal, discount,
              gst_amount, total, paid_amount, payment_mode, paid_at, created_at)
    ON public.bills TO medguard_reader;
GRANT SELECT (id, bill_id, description, category, quantity, unit_price, total, gst_rate)
    ON public.bill_items TO medguard_reader;
GRANT SELECT (id, doctor_id, patient_id, visit_id, diagnosis, follow_up, created_at,
              updated_at)
    ON public.prescriptions TO medguard_reader;
GRANT SELECT (id, prescription_id, drug_name, dosage, frequency, duration, instructions)
    ON public.prescription_items TO medguard_reader;
GRANT SELECT (id, doctor_id, clinic_id, category, amount, expense_date, created_at)
    ON public.expenses TO medguard_reader;
GRANT SELECT (id, doctor_id, patient_id, bill_id, rating, created_at, submitted_at)
    ON public.feedback TO medguard_reader;

-- 3. Self-checks: if any fails, the whole script rolls back -------------------------
-- They test what the role can EFFECTIVELY do, including anything granted to PUBLIC
-- (every role), which step 2 cannot revoke on its own.
DO $$
DECLARE
    problem text;
BEGIN
    -- Each privilege function sits inside CASE WHEN <relkind filter>: Postgres doesn't
    -- promise to apply the WHERE filters in order, and has_sequence_privilege() errors on
    -- anything that isn't a sequence (found on the first run, docs/FAILURES.md 2026-11-28).
    PERFORM 1 FROM pg_roles
     WHERE rolname = 'medguard_reader'
       AND rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
       AND NOT rolreplication AND NOT rolbypassrls AND rolconnlimit = 2;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'medguard_reader: role attributes are not what this script sets';
    END IF;

    -- Member of no other role, so it can't inherit or SET ROLE to anything.
    SELECT string_agg(r.rolname, ', ') INTO problem
      FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid
     WHERE m.member = 'medguard_reader'::regrole;
    IF problem IS NOT NULL THEN
        RAISE EXCEPTION 'medguard_reader is a member of role(s) %: revoke that first', problem;
    END IF;

    -- No table-level privilege of any kind, on any table or view (only column-level SELECT).
    SELECT string_agg(format('%I.%I', n.nspname, c.relname), ', ') INTO problem
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
       AND CASE WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f')
                THEN has_table_privilege('medguard_reader', c.oid,
                         'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                ELSE false END;
    IF problem IS NOT NULL THEN
        RAISE EXCEPTION 'medguard_reader has table-level privileges on: %', problem;
    END IF;

    -- No column-level write privilege either.
    SELECT string_agg(format('%I.%I', n.nspname, c.relname), ', ') INTO problem
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
       AND CASE WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f')
                THEN has_any_column_privilege('medguard_reader', c.oid,
                         'INSERT, UPDATE, REFERENCES')
                ELSE false END;
    IF problem IS NOT NULL THEN
        RAISE EXCEPTION 'medguard_reader can write columns of: %', problem;
    END IF;

    -- No sequences (nextval() would be a write).
    SELECT string_agg(format('%I.%I', n.nspname, c.relname), ', ') INTO problem
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE CASE WHEN c.relkind = 'S'
                THEN has_sequence_privilege('medguard_reader', c.oid, 'USAGE, SELECT, UPDATE')
                ELSE false END;
    IF problem IS NOT NULL THEN
        RAISE EXCEPTION 'medguard_reader can use sequence(s): %', problem;
    END IF;

    -- Cannot create objects in any schema, or new schemas.
    SELECT string_agg(nspname, ', ') INTO problem
      FROM pg_namespace
     WHERE has_schema_privilege('medguard_reader', oid, 'CREATE');
    IF problem IS NOT NULL THEN
        RAISE EXCEPTION 'medguard_reader can CREATE in schema(s): %. Before Postgres 15, '
            'every role may create in "public" by default. Fix: REVOKE CREATE ON SCHEMA '
            'public FROM PUBLIC; (the ClinicOS app connects as the owner, so it is unaffected)',
            problem;
    END IF;
    IF has_database_privilege('medguard_reader', current_database(), 'CREATE') THEN
        RAISE EXCEPTION 'medguard_reader can create schemas in this database';
    END IF;

    -- Temporary tables: a PUBLIC default. Harmless to ClinicOS data, so only a warning.
    IF has_database_privilege('medguard_reader', current_database(), 'TEMPORARY') THEN
        RAISE WARNING 'medguard_reader can create temporary tables (a PUBLIC default). '
            'Optional hardening: REVOKE TEMPORARY ON DATABASE % FROM PUBLIC;',
            current_database();
    END IF;
END $$;

COMMIT;

-- 4. What was granted (for the person running this) ---------------------------------
SELECT table_name, string_agg(column_name, ', ' ORDER BY column_name) AS readable_columns
  FROM information_schema.column_privileges
 WHERE grantee = 'medguard_reader' AND table_schema = 'public'
 GROUP BY table_name
 ORDER BY table_name;

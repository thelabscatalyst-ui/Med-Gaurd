-- A ClinicOS-shaped database for MedGuard's tests. STRUCTURE ONLY: no real data, ever.
--
-- Copied by hand from ClinicOS database/models.py at ClinicOS commit 52f50df (2026-11-28),
-- with the types SQLAlchemy creates on Postgres: String(n) → varchar(n), DateTime →
-- timestamp (no time zone), Time → time, SAEnum(X) → a Postgres enum type named `x`.
--
-- Subset: the 12 tables in the integration contract, plus 7 tables MedGuard must never
-- read (auth secrets, invites, notes, documents, payments, messages) so tests can prove
-- the reader role is refused. The REAL production schema is checked separately, before
-- every sync, by the M3 contract test.

CREATE TYPE plantype AS ENUM ('trial', 'solo', 'clinic', 'enterprise', 'duo', 'hospital', 'basic', 'pro');
CREATE TYPE appointmentstatus AS ENUM ('scheduled', 'completed', 'cancelled', 'no_show');
CREATE TYPE appointmenttype AS ENUM ('new_patient', 'follow_up', 'emergency');
CREATE TYPE bookedby AS ENUM ('doctor', 'patient', 'staff_shared', 'walk_in', 'staff');
CREATE TYPE visitstatus AS ENUM ('waiting', 'serving', 'on_hold', 'billing_pending', 'done', 'cancelled', 'no_show', 'skipped');
CREATE TYPE visitsource AS ENUM ('walk_in', 'appointment', 'follow_up', 'referral');
CREATE TYPE referralsource AS ENUM ('instagram', 'facebook', 'youtube', 'google', 'pamphlet', 'hoarding', 'referral_friend', 'walk_by', 'other');
CREATE TYPE paymentmode AS ENUM ('cash', 'upi', 'card', 'insurance', 'free', 'partial');
CREATE TYPE expensecategory AS ENUM ('rent', 'salaries', 'medicines', 'equipment', 'utilities', 'marketing', 'misc');
CREATE TYPE notificationtype AS ENUM ('confirmation', 'reminder_24h', 'reminder_2h', 'no_show', 'follow_up', 'walkin_queue', 'bill_receipt');
CREATE TYPE notificationchannel AS ENUM ('whatsapp', 'sms');

-- ── In the contract ──────────────────────────────────────────────────────────

CREATE TABLE clinics (
    id                    serial PRIMARY KEY,
    name                  varchar(150) NOT NULL,
    address               text,
    city                  varchar(100),
    slug                  varchar(100) UNIQUE,
    plan_type             varchar(20),
    plan_expires_at       timestamp,
    owner_doctor_id       integer,
    created_at            timestamp,
    plan_grace_until      timestamp,
    max_doctors           integer,
    max_staff             integer,
    billing_access_staff  boolean
);

CREATE TABLE clinic_doctors (
    id         serial PRIMARY KEY,
    clinic_id  integer NOT NULL,
    doctor_id  integer NOT NULL,
    role       varchar(20),
    is_active  boolean,
    joined_at  timestamp
);

CREATE TABLE doctors (
    id                  serial PRIMARY KEY,
    name                varchar(100) NOT NULL,
    email               varchar(150) NOT NULL UNIQUE,
    phone               varchar(15)  NOT NULL UNIQUE,
    password_hash       varchar(255) NOT NULL,
    specialization      varchar(100),
    clinic_name         varchar(150),
    clinic_address      text,
    city                varchar(100),
    languages           varchar(200),
    slug                varchar(100) UNIQUE,
    pin_hash            varchar(255),
    is_active           boolean,
    plan_type           plantype,
    trial_ends_at       timestamp,
    plan_expires_at     timestamp,
    doctor_mode         varchar(30),
    walkin_policy       varchar(20),
    avg_consult_mins    integer,
    plan_seats          integer,
    medical_reg_number  varchar(50),
    is_verified         boolean,
    email_verified_at   timestamp,
    token_version       integer NOT NULL DEFAULT 0,
    created_at          timestamp
);

CREATE TABLE patients (
    id                     serial PRIMARY KEY,
    doctor_id              integer NOT NULL,
    clinic_id              integer,
    name                   varchar(100) NOT NULL,
    phone                  varchar(15)  NOT NULL,
    age                    integer,
    gender                 varchar(10),
    blood_group            varchar(10),
    allergies              text,
    preferred_contact      varchar(20),
    language_pref          varchar(20),
    notes                  text,
    referral_source        referralsource,
    referral_source_other  varchar(120),
    visit_count            integer,
    first_visit            date,
    last_visit             date,
    wa_consent             boolean,
    wa_consent_at          timestamp,
    created_at             timestamp
);

CREATE TABLE appointments (
    id                 serial PRIMARY KEY,
    doctor_id          integer NOT NULL,
    patient_id         integer NOT NULL,
    clinic_id          integer,
    staff_id           integer,
    appointment_date   date NOT NULL,
    appointment_time   time NOT NULL,
    duration_mins      integer,
    appointment_type   appointmenttype,
    status             appointmentstatus,
    patient_notes      text,
    doctor_notes       text,
    reminder_24h_sent  boolean,
    reminder_2h_sent   boolean,
    booked_by          bookedby,
    is_emergency       boolean,
    visit_id           integer,
    arrival_status     varchar(20),
    reception_notes    text,
    follow_up_date     date,
    created_at         timestamp
);

CREATE TABLE visits (
    id              serial PRIMARY KEY,
    doctor_id       integer NOT NULL,
    patient_id      integer NOT NULL,
    clinic_id       integer,
    appointment_id  integer,
    visit_date      date    NOT NULL,
    token_number    integer NOT NULL,
    queue_position  integer,
    status          visitstatus NOT NULL,
    is_emergency    boolean,
    source          visitsource,
    check_in_time   timestamp,
    call_time       timestamp,
    complete_time   timestamp,
    bill_id         integer,
    notes           text,
    created_by      integer,
    UNIQUE (doctor_id, clinic_id, visit_date, token_number)
);

CREATE TABLE bills (
    id            serial PRIMARY KEY,
    visit_id      integer NOT NULL UNIQUE,
    doctor_id     integer NOT NULL,
    clinic_id     integer,
    patient_id    integer NOT NULL,
    subtotal      numeric(10, 2),
    discount      numeric(10, 2),
    gst_amount    numeric(10, 2),
    total         numeric(10, 2),
    paid_amount   numeric(10, 2),
    payment_mode  paymentmode,
    paid_at       timestamp,
    notes         text,
    created_by    integer,
    created_at    timestamp
);

CREATE TABLE bill_items (
    id           serial PRIMARY KEY,
    bill_id      integer NOT NULL,
    description  varchar(200) NOT NULL,
    category     varchar(50),
    quantity     integer,
    unit_price   numeric(10, 2) NOT NULL,
    total        numeric(10, 2) NOT NULL,
    gst_rate     numeric(4, 2)
);

CREATE TABLE prescriptions (
    id          serial PRIMARY KEY,
    doctor_id   integer NOT NULL,
    patient_id  integer NOT NULL,
    visit_id    integer,
    diagnosis   text,
    advice      text,
    follow_up   varchar(100),
    created_at  timestamp,
    updated_at  timestamp
);

CREATE TABLE prescription_items (
    id               serial PRIMARY KEY,
    prescription_id  integer NOT NULL,
    drug_name        varchar(150) NOT NULL,
    dosage           varchar(80),
    frequency        varchar(80),
    duration         varchar(60),
    instructions     varchar(200),
    notes            text
);

CREATE TABLE expenses (
    id            serial PRIMARY KEY,
    doctor_id     integer NOT NULL,
    clinic_id     integer,
    category      expensecategory NOT NULL,
    amount        numeric(10, 2) NOT NULL,
    expense_date  date NOT NULL,
    description   varchar(300),
    recurring_id  integer,
    created_by    integer,
    created_at    timestamp
);

CREATE TABLE feedback (
    id            serial PRIMARY KEY,
    doctor_id     integer NOT NULL,
    patient_id    integer NOT NULL,
    bill_id       integer,
    token         varchar(64) NOT NULL UNIQUE,
    rating        integer,
    review        text,
    created_at    timestamp,
    submitted_at  timestamp
);

-- ── Never read by MedGuard ───────────────────────────────────────────────────

CREATE TABLE password_resets (
    id            serial PRIMARY KEY,
    doctor_id     integer NOT NULL,
    token_hash    varchar(255) NOT NULL,
    expires_at    timestamp NOT NULL,
    consumed_at   timestamp,
    requested_ip  varchar(64),
    created_at    timestamp
);

CREATE TABLE email_verifications (
    id           serial PRIMARY KEY,
    doctor_id    integer NOT NULL,
    email        varchar(150) NOT NULL,
    code_hash    varchar(255) NOT NULL,
    expires_at   timestamp NOT NULL,
    consumed_at  timestamp,
    attempts     integer NOT NULL DEFAULT 0,
    created_at   timestamp
);

CREATE TABLE clinic_doctor_invites (
    id          serial PRIMARY KEY,
    clinic_id   integer NOT NULL,
    email       varchar(200) NOT NULL,
    token       varchar(100) NOT NULL UNIQUE,
    expires_at  timestamp NOT NULL,
    used_at     timestamp
);

CREATE TABLE patient_notes (
    id          serial PRIMARY KEY,
    patient_id  integer NOT NULL,
    doctor_id   integer NOT NULL,
    note_text   text NOT NULL,
    created_at  timestamp
);

CREATE TABLE patient_documents (
    id             serial PRIMARY KEY,
    doctor_id      integer NOT NULL,
    patient_id     integer NOT NULL,
    original_name  varchar(255) NOT NULL,
    stored_name    varchar(255) NOT NULL,
    file_size      integer NOT NULL,
    mime_type      varchar(100),
    category       varchar(50),
    description    text,
    uploaded_at    timestamp,
    deleted_at     timestamp
);

CREATE TABLE subscriptions (
    id          serial PRIMARY KEY,
    doctor_id   integer NOT NULL,
    clinic_id   integer,
    plan_name   varchar(50) NOT NULL,
    amount      integer NOT NULL,
    payment_id  varchar(100),
    start_date  date NOT NULL,
    end_date    date NOT NULL,
    status      varchar(20)
);

CREATE TABLE notifications_log (
    id              serial PRIMARY KEY,
    appointment_id  integer,
    type            notificationtype NOT NULL,
    channel         notificationchannel NOT NULL,
    message_body    text,
    status          varchar(20),
    sent_at         timestamp
);

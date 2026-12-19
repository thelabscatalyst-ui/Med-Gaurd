"""The ClinicOS → MedGuard data contract, as code: exactly which ClinicOS columns MedGuard reads.

This list is the single source of truth. Three other places must agree with it, and a test
checks each one:
  * contract/clinicos_reader.sql grants SELECT on exactly these columns to medguard_reader
    (tests/test_clinicos_reader.py compares the database's real grants with this list);
  * docs/INTEGRATION_CONTRACT.md §3.2 lists them for humans (tests/test_contract.py);
  * the M3 sync will SELECT exactly these columns, never `SELECT *`.

To change it: edit this file, the SQL and the doc in the same change, bump CONTRACT_VERSION,
and re-run the SQL on the ClinicOS database.

Columns MedGuard never reads (passwords, PINs, emails, reset and feedback-link tokens, every
free-text note) are simply absent. The database refuses them, not just this file.
"""

CONTRACT_VERSION = "1.0"
READER_ROLE = "medguard_reader"

# ClinicOS table (schema `public`) → the columns medguard_reader may SELECT.
# Kept compact on purpose (the formatter would put one column per line): humans review it.
# fmt: off
READ_COLUMNS: dict[str, tuple[str, ...]] = {
    "clinics": ("id", "city", "plan_type", "created_at"),
    "clinic_doctors": ("id", "clinic_id", "doctor_id", "role", "is_active", "joined_at"),
    "doctors": ("id", "name", "specialization", "city", "created_at"),
    "patients": (
        "id", "doctor_id", "clinic_id", "name", "phone", "age", "gender", "blood_group",
        "referral_source", "visit_count", "first_visit", "last_visit", "created_at",
    ),
    "appointments": (
        "id", "doctor_id", "clinic_id", "patient_id", "visit_id", "appointment_date",
        "appointment_time", "duration_mins", "appointment_type", "status", "booked_by",
        "is_emergency", "arrival_status", "follow_up_date", "created_at",
    ),
    "visits": (
        "id", "doctor_id", "clinic_id", "patient_id", "appointment_id", "visit_date",
        "token_number", "status", "source", "is_emergency", "check_in_time", "call_time",
        "complete_time",
    ),
    "bills": (
        "id", "visit_id", "doctor_id", "clinic_id", "patient_id", "subtotal", "discount",
        "gst_amount", "total", "paid_amount", "payment_mode", "paid_at", "created_at",
    ),
    "bill_items": (
        "id", "bill_id", "description", "category", "quantity", "unit_price", "total", "gst_rate",
    ),
    "prescriptions": (
        "id", "doctor_id", "patient_id", "visit_id", "diagnosis", "follow_up", "created_at",
        "updated_at",
    ),
    "prescription_items": (
        "id", "prescription_id", "drug_name", "dosage", "frequency", "duration", "instructions",
    ),
    "expenses": (
        "id", "doctor_id", "clinic_id", "category", "amount", "expense_date", "created_at",
    ),
    "feedback": (
        "id", "doctor_id", "patient_id", "bill_id", "rating", "created_at", "submitted_at",
    ),
}
# fmt: on

# Personal identifiers MedGuard reads ONLY to store them encrypted in identity_vault. They
# never reach the `ops` tables or the LLM (ARCHITECTURE §5.3).
IDENTITY_COLUMNS: frozenset[tuple[str, str]] = frozenset(
    {("doctors", "name"), ("patients", "name"), ("patients", "phone")}
)

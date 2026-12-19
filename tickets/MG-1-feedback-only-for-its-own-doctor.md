# MG-1 · Clinic owners can see patient feedback about other doctors

| | |
|---|---|
| **Type** | Bug · security (data visible to someone who shouldn't see it) |
| **Priority** | P1: fix before M3 loads real feedback |
| **Status** | To do |
| **Reporter** | Claude (found while writing the M2 contract, 2026-11-28) |
| **Assignee** | Meher |
| **Estimate** | 2–3 sessions; the first is mostly understanding |
| **Area** | `ops.feedback` Row-Level Security (module M1) |
| **Level** | 1 (predict) + one blank (level 2). See "How we'll split it" |

## How we'll split it

| You | Claude |
|---|---|
| Answer the 7 questions below, in plain words | Corrects and explains |
| Write the plan: what changes, and how you'll prove it | Reviews it |
| Write the new visibility rule **in English first**, then fill in the one blank in the migration: `USING (____)`. That condition is the heart of the bug | Turns the English into SQL with you if you get stuck |
| Before each other piece, say what it should do | Types it: the rest of the migration, the seed row, the test, the doc edits |
| Run the commands, read the final diff, commit | Answers every "why" |

## Background

MedGuard has a rule (ARCHITECTURE §4.3): **MedGuard never shows anyone more than ClinicOS
would.** MedGuard may be *stricter* than ClinicOS, but never looser.

In ClinicOS, a patient's feedback rating (1–5 stars) appears in only one place: the patient
list. There, a doctor sees ratings only for **their own** feedback. ClinicOS
`routers/patients.py`, lines 192–207, filters on `Feedback.doctor_id == doctor.id`. No
ClinicOS page shows a doctor's ratings to anyone else, **not even to the clinic owner.**

## The problem

`ops.feedback` uses the same visibility rule as most tables (`TENANT_PREDICATE` in migration
0003). Under that rule a **clinic owner sees every doctor's rows** in their clinic. So once M8
exists, owner Dr 10 could ask "which doctor in my clinic gets the worst ratings?" and see Dr
11's ratings, which ClinicOS never shows them.

**Why every test still passes:** the test world (`tests/pg.py`) seeds feedback only for
doctors 10, 20 and 30. There is no feedback for associate Dr 11, so no test ever checks
whether the owner can see an associate's feedback. An empty case hides a broken rule
(the same lesson as M1's seed comment).

## What "fixed" means (acceptance criteria)

- [ ] Owner Dr 10, working in clinic 1, sees **only** feedback where `doctor_id = 10`, never Dr 11's.
- [ ] Associate Dr 11 in clinic 1 sees only their own feedback in clinic 1 (unchanged).
- [ ] Clinic isolation and solo practice work as before.
- [ ] With no tenant context, reading `ops.feedback` is still an **error**, never rows.
- [ ] The change is a **new migration, `0005`**. Migration 0003 is not edited.
- [ ] `downgrade` puts back the old rule exactly.
- [ ] The test world contains feedback for Dr 11 in clinic 1.
- [ ] A new test that **fails on today's code and passes with your migration**. Paste both runs
      in the notes below.
- [ ] All tests pass: `uv run pytest` and `uv run pytest -m integration`. Lint is clean.
- [ ] Docs updated: `docs/THREAT_MODEL.md` (row B2's test column), `CLAUDE.md` (the migrations
      list in the code map and the change log), and a `docs/FAILURES.md` entry (M1 shipped
      this bug, so it counts).

## Out of scope

- Changing ClinicOS. It already behaves correctly.
- Letting owners see clinic-wide ratings. That may be a good product idea, but it's a
  decision for ClinicOS first. If ClinicOS adds it, MedGuard follows.
- Any other table.

## Before you code: answer these in your own words

Write the answers under "My answers" below, or just type them to Claude in chat and Claude
will paste them in. They're the real work of this ticket, and wrong answers are fine;
that's what review is for.

1. Read `TENANT_PREDICATE` in `migrations/versions/0003_ops_tables_with_rls.py`. In plain
   words, who can see a row? **Which exact part** lets an owner see another doctor's rows?
2. What's the difference between a **grant** and a **policy**? Which of the two must change here?
3. Why must this be a new migration and not an edit to 0003? (See `docs/MIGRATIONS.md`, rule 1.)
4. Postgres can change a policy in two ways: `DROP POLICY` + `CREATE POLICY`, or `ALTER
   POLICY … USING (…)`. Which would you pick, and what does each mean for your `downgrade`?
5. `ctx_is_clinic_admin()` and `ctx_doctor_id()` both raise an error when there's no
   context. If your new rule drops the admin part, is "no context → error" still guaranteed?
   Why?
6. ClinicOS doesn't filter feedback by clinic at all. MedGuard's rule does. Is MedGuard
   allowed to be stricter? Give one example of a doctor who sees *less* in MedGuard than
   in ClinicOS.
7. Which existing test will automatically check your `downgrade` without you writing
   anything? (Look in `tests/test_migrations.py`.)

## Where to look

| File | Why |
|---|---|
| `migrations/versions/0003_ops_tables_with_rls.py` | The current rule and how policies are created |
| `migrations/versions/0002_roles_and_tenant_context.py` | The `ctx_*` functions the rule calls |
| `migrations/script.py.mako` | The template a new migration starts from |
| `tests/pg.py`, the `seed()` function | Where the test world's feedback rows are created |
| `tests/test_rls.py` | `OWNER_1`, `ASSOCIATE_1`; `test_associate_sees_only_their_own_patients` is a good pattern to copy |
| `tests/test_migrations.py` | The round-trip test (question 7) |
| `docs/MIGRATIONS.md` §6 | The review checklist for every migration |
| ClinicOS `routers/patients.py` 192–207 (read only, don't edit) | The behaviour MedGuard must match |

## Useful commands

```bash
uv run alembic revision --rev-id 0005 -m "feedback visible only to its own doctor"
uv run pytest -m integration -k feedback        # run only tests with "feedback" in the name
uv run alembic upgrade head                     # apply to your dev database
uv run alembic downgrade -1 && uv run alembic upgrade head   # try undo + redo locally
```

## Definition of done

Every box above is ticked, Claude has reviewed the change and every comment is answered,
you've committed it, and "What I learned" is filled in.

---

## My answers
*(Meher)*

## My plan
*(Meher: 3–6 bullets, then ask Claude to review it before coding)*

## Notes, test runs and review comments
*(Meher)*

## What I learned
*(Meher, at the end)*

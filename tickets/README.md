# Tickets: working on MedGuard like a company

Each file here is one ticket, written the way a real team writes them. **You (Meher) own the
ticket:** you do the thinking and make the decisions. Claude types most of the code for now,
and only what you decided, in small pieces you can check. Over time you type more (the skill
levels below).

## Who does what

| # | Step | You | Claude | Why companies do it |
|---|---|---|---|---|
| 1 | **Pick up** | Set status to `In progress` | — | Everyone sees who's on what |
| 2 | **Understand** | Answer the "Before you code" questions in your own words | Corrects and explains | Most bugs come from changing code nobody understood |
| 3 | **Plan** | Say in plain words what must change and how you'll prove it | Reviews the plan, asks questions | A wrong plan costs minutes; wrong code costs hours |
| 4 | **Branch** | `git switch -c mg-1-short-name` | — | Nobody works directly on `main` |
| 5 | **Build** | Before each piece, say what it should do | Writes one small piece at a time, exactly to your plan | Small steps make every mistake easy to find |
| 6 | **Check each piece** | Explain it back in your words; approve it or ask "why" | Explains any line you ask about | You must be able to defend every line |
| 7 | **Prove it** | Run the tests yourself: the new test **fails before** the fix, **passes after** | — | A test that has never failed proves nothing |
| 8 | **Review** | Read the whole `git diff` with the checklist | Answers questions; points out anything you missed | The main way teams catch bugs |
| 9 | **Merge** | You commit and push (you own git) | — | — |
| 10 | **Close** | Fill in "What I learned" | — | Turns one ticket into lasting knowledge |

**The rule:** Claude never writes something you didn't decide, and nothing gets committed
until you can explain it. If you can't explain a line yet, that line is the next thing we
talk about.

## Skill levels: how you go from thinking to typing

You move up a level only when the current one feels easy. Each ticket states its level.

| Level | What you do | Example |
|---|---|---|
| **0 · Explain** | Claude writes, you explain each line back | "This line removes the old rule" |
| **1 · Predict** | Before seeing the code, you say what it must do; then compare | "It needs to drop the policy, then create the new one" |
| **2 · Fill the blank** | Claude writes everything except 1–3 small blanks (`____`) that you fill | The condition inside `USING (____)` |
| **3 · Edit** | You change existing code: copy a test and adapt it, change a value | Copy a test, change the doctor and the expected count |
| **4 · Write** | You write a small piece from scratch; Claude reviews | A whole new test |

Reading comes before writing: every level-0 line you explain makes the next level easier.
SQL comes first because it reads almost like English.

## How hints work

When you're stuck, ask for a hint. They come in levels, and you choose how far to go:

1. **Where to look:** which file or function.
2. **What idea you need:** the concept, explained.
3. **A similar example:** the same pattern elsewhere in the code.
4. **"Show me":** the answer, explained line by line. Use it when you've really tried, then
   explain it back in your own words.

Being stuck is normal. Saying "I don't understand X" is what good engineers do every day.

## Board

| Ticket | Type | Covers | Status |
|---|---|---|---|
| [MG-1](MG-1-feedback-only-for-its-own-doctor.md) Feedback is visible to other doctors | Bug · security · level 1 + one blank | M1: migrations, RLS, test data, tests | To do |
| MG-2 Bug hunt: "an associate can see the owner's bills" (Claude plants a bug) | Bug · debugging | M1, the six debugging steps | Backlog |
| MG-3 `/health/ready` should report the database's migration version | Feature | M0: FastAPI, the pool, Alembic's version table | Backlog |
| MG-4 Contract v1.1: MedGuard starts reading one more ClinicOS column | Change | M2: the contract-change process | Backlog |

Then **M3** (the sync) starts, built by Claude, with new tickets on it for you.

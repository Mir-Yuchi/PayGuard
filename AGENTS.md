# PayGuard

PayGuard is a team entry for the Sea × OpenAI Regional Codex Hackathon in Malaysia on 5 December 2026. Mir owns the product scope and technical decisions.

## Team

- Mir owns engineering, integration, deployment and the live technical demo.
- Nurs and Olzhas own pitch, data and supporting evidence. Their individual assignments in TASKS.md are proposed for kickoff.
- Echo (Codex) builds the product with Mir in the main checkout.

## Working agreement

- Read `docs/PROGRESS.md` at session start when present. After substantive work, update its current focus and append the outcome, verification and next step. Keep this ledger local.
- Take only tasks assigned to you in TASKS.md and update their status with the work.
- Keep code, comments, commits and pull requests in English. Communicate with Mir in Russian.
- Before reporting a feature as working, run it and record the command and result.
- Keep a short record of meaningful Codex contributions with the relevant change and verification. Use real examples in the submission.
- Never read or commit local secrets, including .env, keys and tokens.

## Event

- All hackathon work takes place on-site. Hacking begins at 10:00 MYT.
- Plan around the submission slide's 16:30 MYT cutoff. The agenda lists 17:00. Team targets are a working demo by 15:30 and submission by 16:15.
- One [Google Form submission](https://forms.gle/6F2eppo4P4nQFu6aA) per team. The form requires a public GitHub repository and a write-up of at most 1,500 characters covering problem, solution, build direction and Codex use. Supply the group number, team name, contact name and email, and declare prior work. A hosted demo link is optional.
- The briefing also asks for a Google Doc with project details, code assets and links. The form currently has no dedicated document field. Prepare the Doc and link it from the README so judges can reach it from the required repository URL.
- Both rounds allow six minutes for demo and pitch. Q&A is two minutes in preliminaries and four in the top-five final.
- [Participant briefing, pages 2–7](https://drive.google.com/file/d/1fwRsemt_RqWFgN2uiPqa0r1xBRqYp17K/view) · [Build directions](https://luma.com/rugks7th) · [Initial concept](docs/dossier.md)

## Stack and commands

- Working stack: Python, FastAPI, PostgreSQL, TypeScript, React and Vite. The [design brief](docs/design.md) describes the payment review workflow.
- Start screening with `uv run --locked uvicorn payguard.main:app`. Open `/docs` for the editable request example.
- Verify with `uv run --locked pytest -q` and `uv run --locked ruff check payguard tests`.

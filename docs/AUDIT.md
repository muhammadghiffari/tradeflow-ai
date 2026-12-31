# Audit of the whole repository

**Historical audit:** statuses below record an earlier review. The worker now renews job leases, and `.mcp.json` was removed from public tracking. See [audit-v6.md](audit-v6.md) for current behavior.

**What this repo does:** It reads the three papers of an import shipment with a model, checks each value with plain code, lets a person correct and approve them, and sends the approved version to a customs simulator. A web app, an API and a background worker share one PostgreSQL database.

**Assumed load:** a few companies, some tens of people, some hundred shipments a day, one worker.

Each finding was checked with a test or a search in the whole tree. The status says what was done with it.

## Must fix

1. **The worker ended when the database restarted** (`apps/api/src/worker.py`, `run`)
   - **What this is:** The worker is the program that reads documents and sends declarations in the background.
   - **Problem:** When PostgreSQL restarted, one failed query ended the whole program. Without Docker nothing started it again, so no document was read any more.
   - **Fix:** Catch the connection error, wait a second and go on.
   - **If we skip it:** Every database update stops the work until someone notices.
   - **Status:** fixed in `fe75002`. `test_the_worker_survives_a_database_that_is_away_for_a_moment` failed before and passes now.

2. **The declaration page stopped refreshing after one failed request** (`apps/web/src/app/(dashboard)/batches/[id]/page.tsx`)
   - **What this is:** The page asks every two seconds whether the work is done, and says "This page changes by itself".
   - **Problem:** One failed answer, for example while the API restarts, ended the asking for good.
   - **Fix:** Ask again after five seconds, unless the API clearly refused.
   - **If we skip it:** A person waits for a result that is already there.
   - **Status:** fixed in `9584fb1`. The browser test "the page goes on by itself" failed before and passes now.

3. **The image of the web app for a server could not be built** (`apps/web/Dockerfile`)
   - **What this is:** The recipe that packs the web app for Docker.
   - **Problem:** The last stage copied a folder that the build never makes. It also took packages from another registry and ignored the lockfile, so nobody knew which versions were inside.
   - **Fix:** One short recipe with the locked packages and a real build.
   - **If we skip it:** `compose.prod.yaml` cannot start.
   - **Status:** rewritten in `1169f1f`. CI builds it and opens the app in every run (job `compose`).

## Should fix

4. **With two workers, a slow model reads the same papers twice** (`apps/api/src/modules/jobs.py`, `claim`)
   - **What this is:** A worker holds a job for 300 seconds. After that another worker may take it, in case the first one died.
   - **Problem:** A small model on a laptop can need more than 300 seconds for three papers. A second worker then starts the same work. After five times the job counts as dead and the person gets empty fields.
   - **Fix:** Renew the hold while a model reads.
   - **If we skip it:** Nothing with one worker, which is what `docker-compose.yml` and `demo.py` start. No declaration can be sent twice by this; that is checked separately.
   - **Status:** not changed. The limit is written in `src/worker.py`.

5. **`.mcp.json` starts tools that this project does not use** (`.mcp.json`)
   - **What this is:** A list of helper programs for coding assistants: Supabase, Linear, Sentry, Vercel and PostHog.
   - **Problem:** Supabase and the others are gone from the project. Each entry runs the newest version of a package from the internet, with an access key from the environment.
   - **Fix:** Delete all entries except `github`.
   - **If we skip it:** A bad release of one of these packages runs on the owner's computer with that key.
   - **Status:** not changed, because this is the owner's tool setup. It is in `docs/HUMAN.md`.

6. **A stranger can lock an account** (`apps/api/src/modules/auth/service.py`)
   - **What this is:** Five wrong passwords lock an account for a while.
   - **Problem:** Anyone who knows the e-mail address can keep it locked. There is no limit for each network address.
   - **Fix:** A limit for each address in the https server in front, before the app is public.
   - **If we skip it:** Fine on one computer. Not fine on a public server.
   - **Status:** accepted for now (docs/DECISIONS.md).

7. **No way to change a password or to block a user** (`apps/api/src/modules/auth/`)
   - **What this is:** An admin can add users, and that is all.
   - **Problem:** When someone leaves the company, the account still works.
   - **Fix:** One command that sets a new password and ends the sessions.
   - **If we skip it:** The owner must do it in the database.
   - **Status:** not built: the PRD does not ask for it. It is a limit in the README.

## Nice to have

8. **`turbo` had nothing to do** (`turbo.json`, `package.json`)
   - **What this is:** A tool that orders the builds of many JavaScript projects.
   - **Problem:** There is only one. It also reports usage to its maker by default.
   - **Fix:** Delete it.
   - **If we skip it:** One more package to update.
   - **Status:** deleted in `1169f1f`.

9. **Files that nothing used** (`packages/db/carrier_profiles.json`, `tools/kaggle/nb2_chromadb_index.ipynb`, `docs/DESIGN.md`, `parse_field` in `numbers.py`, parts of the simulator)
   - **What this is:** Rests of the hackathon version.
   - **Problem:** They describe parts that do not exist any more.
   - **Fix:** Delete them.
   - **If we skip it:** A reader looks for a program that is not there.
   - **Status:** deleted in `7ac82d0`, after a search in the whole tree.

10. **The list shows only the newest 100 declarations** (`apps/api/src/modules/intake/`)
    - **What this is:** The first page after sign-in.
    - **Problem:** An older one opens only through its address or the history.
    - **Fix:** A "Show older" button, as the history already has.
    - **If we skip it:** Nothing in a demo. The page says that it stops at 100.
    - **Status:** not changed.

## A separate reviewer tried to break approval and submission

It did not write the code, worked in its own copy, and had to prove each break with a running test. It found **no way to submit without an approval through the API**, and no way to send other data than the approved data without writing in the database directly. It proved 12 weaknesses. All 12 are fixed. The tests are in `apps/api/tests/test_attack.py`: the ones named `test_broke_…` failed before the fix (14 failed, now all pass), the ones named `test_holds_…` show the attacks that failed.

| # | What went wrong | Fix |
|---|---|---|
| 1 | A weight typed as `016.250` was stored as 16.25, and the comparison with 16250 was skipped | The zero in front does not hide the doubt any more, and the rules compare exactly the stored number |
| 2 | With two workers, a corrected and newly approved declaration could be lost without a message | Each approval has its own place in the flow (D83) |
| 3 | After a lost answer, "refused" without our number was believed, so a second declaration was possible | It counts as unclear (D85) |
| 4 | Customs could repair a rejected declaration by itself while a person sent a corrected one | Such a rejection is waited for (D85) |
| 5 | Version 1 was used before and after reading, so another program could approve unseen data | Before reading it is version 0 (D84) |
| 6 | Two different importers on two papers were not noticed | New rule CV013 blocks (D87) |
| 7 | A stranger could send an endless request and fill the memory | Cut off at 1 MB (D88) |
| 8 | An answer that drips in slowly kept the worker busy | A limit for the whole call (D88) |
| 9 | A B/L number of invisible letters was accepted | Such letters are removed first, so the value is empty |
| 10 | Data and SHA-256 changed together in the database were sent | The history must have the same SHA-256 (D86) |
| 11 | One history row with a very high number stopped all later approvals | The api role cannot choose the number (D86) |
| 12 | A number that another installation had used was shown as our success | The B/L number in the answer is compared; the next version gets a new number |

4, 10, 11 and 12 were forced by the test: they need direct access to the database, a simulator that is told to behave so, or a very rare chance.

### Second round: the same reviewer attacked the fixes

Six of the twelve fixes were too narrow, one of them made a new problem, and one older problem came up. All nine are fixed. The tests are in `apps/api/tests/test_attack2.py` (`test_again_...` failed before, 14 cases). Nobody attacked these last fixes again: that is a limit of this audit.

| | What still went wrong | Fix |
|---|---|---|
| A | New, from fix 12: customs wrote our B/L number without dashes, and we called an accepted declaration refused | Only letters and digits are compared, and a real difference is unclear, never refused |
| B | A rejection at the sending that customs repairs by itself was final | It is waited for there too |
| C | After an unclear call, "number already used" was believed | We first ask customs what it has |
| D | A late worker could end the flow of a new attempt, and nothing was sent | Every attempt has its own place in the flow |
| E | While waiting for the repair, the reason of customs was lost | The reason is shown |
| F | A packed answer of 6 KB became 400 MB in memory | Packed answers are not asked for and not opened |
| G | Other invisible letters were still accepted | A text needs at least one letter or digit |
| H | A cancelled approval could be revived in the database | The history must not say that it was cancelled |
| I | One odd history row could still stop all approvals | The database accepts only a row that follows the last one |

A, B, C, E and F need a customs server that answers so; ours does not. D needs two workers in a short moment. H and I need the database password of the api.

**Open, not proven or accepted:**
- The same three papers uploaded twice make two declarations. There is no check for this.
- If the last step for a dead job fails too, the batch could stay in "Being submitted". Nobody reproduced it.

`Verdict:` healthy for a demo on one computer. Before a public server: findings 3, 6 and 7, and a real run of Docker.

`Lean:` nothing larger left. Finding 5 removes five entries of one file.

`Not checked:` Docker and CI (never run), a real model in Ollama, Gemini, the olmOCR server on a GPU, Firefox and Safari, a screen reader, the notebooks and `finetune/` line by line, the skills in `.claude/`, many users at the same time.

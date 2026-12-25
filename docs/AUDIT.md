# Audit of the whole repository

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
   - **Status:** rewritten in `1169f1f`. **Not shown:** Docker is off, so the new recipe was never built.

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


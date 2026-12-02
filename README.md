# WorkSphere — Standalone Streamlit Edition

WorkSphere is a multi-tenant project and workflow workspace. This edition keeps the product's core workflows in one Python + Streamlit application and removes the need to run a separate web frontend, Node API, PostgreSQL server, Redis server, S3-compatible storage, SMTP server, reverse proxy, or Docker stack.

It is designed for local evaluation, small teams, coursework demonstrations, and self-hosted use on one computer or one local network host.

## What is included

- **Accounts and access:** sign-in, PBKDF2 password hashing, invitation acceptance, password changes, platform administrator accounts, and organisation roles.
- **Organisation separation:** users see data only for organisations they belong to. The platform administrator has an explicitly separate cross-organisation control plane.
- **Projects:** create and edit projects, track status, manage milestones, and view completion progress.
- **Tasks:** task board grouped by To do / In progress / Blocked / Done, task priorities, assignees, due dates, milestone links, filtering, and status updates.
- **Collaboration:** task comments, subtasks, locally stored file attachments, in-app notifications, activity history, and audit history.
- **People and teams:** organisation membership views, team creation, invitations with expiring single-use tokens, and invitation acceptance.
- **Automation:** local workflow rules that create in-app notifications when a task status changes.
- **Analytics:** workload, status and priority distributions, project completion, saved snapshots, and CSV exports.
- **Planning and administration:** calendar export (`.ics`), task export, local plan records, organisation administration, and local storage health details.

## Run it on Windows

**Requirements:** Python 3.10 or newer. Python 3.11 or 3.12 is recommended. Git is optional when downloading the ZIP.

1. Download the repository using **Code → Download ZIP** and extract it, or clone it:

   ```powershell
   git clone https://github.com/shobhit75/worksphere-streamlit.git
   cd worksphere-streamlit
   ```

2. Open PowerShell in the extracted `worksphere-streamlit` folder and create a virtual environment:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. Start WorkSphere:

   ```powershell
   streamlit run app.py
   ```

4. Open the local address printed by Streamlit (normally `http://localhost:8501`).

### One-click Windows start

After Python is installed, double-click `start_windows.bat`. It creates `.venv` when needed, installs the Python packages, and starts Streamlit. The first installation needs internet access to retrieve the Python packages. Once installed, the app itself does not call external APIs or require external service accounts.

## Run it on macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

Or run `./start.sh` after making it executable with `chmod +x start.sh`.

## Demo accounts

The first launch creates a local demo workspace and these accounts. The demo password is `Password123!` for each one.

| Role | Email | Organisation |
|---|---|---|
| Platform administrator | `admin@atlas.local` | Platform control plane |
| Organisation owner | `owner@acme.local` | Acme Delivery |
| Project manager | `pm@acme.local` | Acme Delivery |
| Team member | `member@acme.local` | Acme Delivery |
| Auditor (read-only) | `auditor@acme.local` | Acme Delivery |
| Second organisation owner | `owner@other.local` | Other Corp |

**Change demo passwords before allowing other people to access your instance.** Use the **Account & security** page after signing in. The demo accounts are conveniences for local evaluation, not production credentials.

## Data and backups

All application state is created locally on first run:

```text
data/
  worksphere.db       # SQLite database; users, organisations, projects, tasks, activity, etc.
  uploads/            # Local task attachments, separated by organisation and task
```

The database uses SQLite write-ahead logging and foreign-key enforcement. No database server is needed. To back up the app, stop Streamlit and copy the entire `data/` directory. Restoring that directory restores the records and attachment files together.

To reset the demo completely, stop Streamlit and delete the `data/` directory. The next start recreates the seed data. **This permanently deletes local records and uploaded files.**

## Roles and access

| Capability | Owner | Project manager | Team member | Auditor |
|---|:---:|:---:|:---:|:---:|
| View organisation projects and tasks | ✓ | ✓ | ✓ | ✓ |
| Create and edit projects | ✓ | ✓ | — | — |
| Create tasks and assign members | ✓ | ✓ | — | — |
| Update tasks assigned to the member | ✓ | ✓ | ✓ | — |
| Add comments | ✓ | ✓ | ✓ | — |
| Manage teams and invitations | ✓ | — | — | — |
| Configure automation rules | ✓ | ✓ | — | — |
| View audit history | ✓ | — | — | ✓ |
| Manage organisation plan record | ✓ | — | — | — |

Platform administrators have a separate platform control plane and can inspect organisations across the local instance.

## No external services required at runtime

| Original service responsibility | Standalone replacement |
|---|---|
| PostgreSQL | SQLite database file in `data/` |
| Redis / BullMQ | In-process event handling and synchronous local workflow rules |
| S3 / MinIO object storage | Organisation-scoped files under `data/uploads/` |
| SMTP / Mailpit email | In-app notifications; invitation tokens are shown for secure manual sharing |
| FastAPI analytics service | Pandas calculations inside the Streamlit process |
| Next.js + Express | One Streamlit Python application |
| Nginx / Docker Compose | Streamlit's built-in local server |

The Streamlit edition keeps the main user-facing workflows, but it is not a byte-for-byte or infrastructure-equivalent replacement for the distributed deployment. In particular:

- Notifications update when a user refreshes or interacts with the app; this edition does not use Socket.IO push events.
- Invitations are created locally and their single-use token must be shared manually; there is no email delivery service.
- Workflow rules create local in-app notifications; they do not deliver outbound webhooks.
- The plan page stores a local demonstration plan record; it does not charge cards or create real subscriptions.
- SQLite is intended for a single-host deployment and small-team usage, not a horizontally scaled, high-write production cluster.

These integrations are replaced or clearly marked rather than silently pretending an external operation succeeded.

## Run tests

The database and permission tests use Python's standard library and do not require Streamlit to be installed:

```bash
python -m unittest discover -s tests -v
python -m py_compile app.py worksphere/db.py
```

## Privacy and network exposure

By default, Streamlit binds to localhost. To allow other devices on your trusted local network to connect, run:

```bash
streamlit run app.py --server.address 0.0.0.0
```

Only do this on a network you control, change all demo passwords first, and protect the host computer and its `data/` directory. This standalone edition is not hardened as an internet-facing multi-tenant SaaS service.

## Project structure

```text
app.py                 Streamlit UI and page flows
worksphere/db.py       SQLite schema, authentication, RBAC, and domain operations
worksphere/__init__.py Python package marker
tests/test_db.py       Permission, tenant, workflow, and persistence tests
requirements.txt       Minimal runtime dependencies
start_windows.bat      Windows setup and start helper
start.sh               macOS/Linux setup and start helper
```

## Source project

This is the standalone edition of [WorkSphere](https://github.com/shobhit75/advance_task). The original multi-service implementation remains separate and is not modified by this repository.
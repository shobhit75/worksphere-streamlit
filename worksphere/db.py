from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DB_PATH = DATA_DIR / "worksphere.db"
UPLOAD_DIR = DATA_DIR / "uploads"

ROLES = ("organisation_owner", "project_manager", "team_member", "auditor")
TASK_STATUSES = ("todo", "in_progress", "blocked", "done")
TASK_PRIORITIES = ("low", "medium", "high", "urgent")
PROJECT_STATUSES = ("active", "on_hold", "completed", "archived")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return str(uuid.uuid4())


def slugify(value: str) -> str:
    value = "-".join("".join(c.lower() if c.isalnum() else " " for c in value).split())
    return value.strip("-")[:60] or "workspace"


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 20000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL, password_hash TEXT NOT NULL,
  is_platform_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS organisations (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, slug TEXT NOT NULL UNIQUE COLLATE NOCASE,
  settings TEXT NOT NULL DEFAULT '{}', plan TEXT NOT NULL DEFAULT 'Community', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK(role IN ('organisation_owner','project_manager','team_member','auditor')),
  created_at TEXT NOT NULL, UNIQUE(organisation_id,user_id)
);
CREATE TABLE IF NOT EXISTS teams (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  name TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(organisation_id,name)
);
CREATE TABLE IF NOT EXISTS team_members (
  organisation_id TEXT NOT NULL, team_id TEXT NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  PRIMARY KEY(team_id,user_id)
);
CREATE TABLE IF NOT EXISTS invitations (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  email TEXT NOT NULL COLLATE NOCASE, role TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
  expires_at TEXT NOT NULL, accepted_at TEXT, invited_by TEXT REFERENCES users(id), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  name TEXT NOT NULL, slug TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active', created_by TEXT REFERENCES users(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(organisation_id,slug)
);
CREATE TABLE IF NOT EXISTS project_members (
  organisation_id TEXT NOT NULL, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, PRIMARY KEY(project_id,user_id)
);
CREATE TABLE IF NOT EXISTS milestones (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL, due_date TEXT, status TEXT NOT NULL DEFAULT 'planned', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  milestone_id TEXT REFERENCES milestones(id) ON DELETE SET NULL, title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'todo', priority TEXT NOT NULL DEFAULT 'medium',
  assignee_id TEXT REFERENCES users(id), due_date TEXT, created_by TEXT REFERENCES users(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subtasks (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  author_id TEXT NOT NULL REFERENCES users(id), body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attachments (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  stored_path TEXT NOT NULL, filename TEXT NOT NULL, content_type TEXT NOT NULL,
  size_bytes INTEGER NOT NULL, uploaded_by TEXT REFERENCES users(id), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activity_events (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, actor_id TEXT REFERENCES users(id),
  entity_type TEXT NOT NULL, entity_id TEXT, action TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_logs (
  id TEXT PRIMARY KEY, organisation_id TEXT, actor_id TEXT REFERENCES users(id), action TEXT NOT NULL,
  resource_type TEXT NOT NULL, resource_id TEXT, metadata TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_rules (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, trigger_event TEXT NOT NULL,
  trigger_value TEXT NOT NULL, action_type TEXT NOT NULL, action_title TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL, body TEXT NOT NULL, read_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notification_prefs (
  user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  email_enabled INTEGER NOT NULL DEFAULT 0, in_app_enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS analytics_snapshots (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webhook_endpoints (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, url TEXT NOT NULL, secret_hint TEXT NOT NULL,
  events TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS billing_events (
  id TEXT PRIMARY KEY, organisation_id TEXT NOT NULL, event_type TEXT NOT NULL,
  plan TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_org_status ON tasks(organisation_id,status);
CREATE INDEX IF NOT EXISTS idx_tasks_org_project ON tasks(organisation_id,project_id);
CREATE INDEX IF NOT EXISTS idx_activity_org_time ON activity_events(organisation_id,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_org_time ON audit_logs(organisation_id,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_user_time ON notifications(user_id,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
"""


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return
        _seed(conn)


def _seed(conn: sqlite3.Connection) -> None:
    stamp = now()
    password_hash = hash_password("Password123!")
    demo_users = [
        ("admin@atlas.local", "Platform Admin", 1),
        ("owner@acme.local", "Avery Owner", 0),
        ("pm@acme.local", "Parker Manager", 0),
        ("member@acme.local", "Taylor Member", 0),
        ("auditor@acme.local", "Riley Auditor", 0),
        ("owner@other.local", "Other Org Owner", 0),
    ]
    ids: dict[str, str] = {}
    for email, name, is_admin in demo_users:
        uid = new_id(); ids[email] = uid
        conn.execute("INSERT INTO users VALUES(?,?,?,?,?,?)", (uid,email,name,password_hash,is_admin,stamp))
        conn.execute("INSERT INTO notification_prefs(user_id) VALUES(?)", (uid,))
    org_a, org_b = new_id(), new_id()
    conn.execute("INSERT INTO organisations VALUES(?,?,?,?,?,?)", (org_a,"Acme Delivery","acme",json.dumps({"timezone":"Asia/Kolkata"}),"Community",stamp))
    conn.execute("INSERT INTO organisations VALUES(?,?,?,?,?,?)", (org_b,"Other Corp","other", "{}","Community",stamp))
    roles = [("owner@acme.local","organisation_owner"),("pm@acme.local","project_manager"),("member@acme.local","team_member"),("auditor@acme.local","auditor"),("owner@other.local","organisation_owner")]
    for email, role in roles:
        conn.execute("INSERT INTO memberships VALUES(?,?,?,?,?)", (new_id(), org_b if email == "owner@other.local" else org_a, ids[email], role, stamp))
    team = new_id()
    conn.execute("INSERT INTO teams VALUES(?,?,?,?)", (team,org_a,"Core Delivery",stamp))
    conn.execute("INSERT INTO team_members VALUES(?,?,?)", (org_a,team,ids["pm@acme.local"]))
    conn.execute("INSERT INTO team_members VALUES(?,?,?)", (org_a,team,ids["member@acme.local"]))
    project = new_id()
    conn.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?)", (project,org_a,"Website Launch","website-launch","Public launch of the customer portal","active",ids["owner@acme.local"],stamp,stamp))
    conn.execute("INSERT INTO project_members VALUES(?,?,?)", (org_a,project,ids["pm@acme.local"]))
    conn.execute("INSERT INTO project_members VALUES(?,?,?)", (org_a,project,ids["member@acme.local"]))
    milestone = new_id()
    conn.execute("INSERT INTO milestones VALUES(?,?,?,?,?,?,?)", (milestone,org_a,project,"Beta","2026-12-15","in_progress",stamp))
    task = new_id()
    conn.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (task,org_a,project,milestone,"Design checkout flow","Wireframes and implementation","in_progress","high",ids["member@acme.local"],"2026-12-10",ids["pm@acme.local"],stamp,stamp))
    conn.execute("INSERT INTO subtasks VALUES(?,?,?,?,?,?)", (new_id(),org_a,task,"Mobile mockups",0,stamp))
    conn.execute("INSERT INTO comments VALUES(?,?,?,?,?,?)", (new_id(),org_a,task,ids["pm@acme.local"],"Please include guest checkout.",stamp))
    conn.execute("INSERT INTO workflow_rules VALUES(?,?,?,?,?,?,?,?,?,?)", (new_id(),org_a,project,"Notify on done",1,"task.status_changed","done","notify_assignee","Task completed",stamp))
    conn.execute("INSERT INTO activity_events VALUES(?,?,?,?,?,?,?,?)", (new_id(),org_a,ids["owner@acme.local"],"project",project,"created",json.dumps({"name":"Website Launch"}),stamp))
    conn.execute("INSERT INTO audit_logs VALUES(?,?,?,?,?,?,?,?)", (new_id(),org_a,ids["admin@atlas.local"],"seed","organisation",org_a,json.dumps({"source":"seed"}),stamp))


def get_user(user_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT id,email,name,is_platform_admin,created_at FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(row) if row else None


def authenticate(email: str, password: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE", (email.strip(),)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return None
        return {"id":row["id"],"email":row["email"],"name":row["name"],"is_platform_admin":bool(row["is_platform_admin"])}


def memberships(user_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("""SELECT m.organisation_id,m.role,o.name,o.slug FROM memberships m
            JOIN organisations o ON o.id=m.organisation_id WHERE m.user_id=? ORDER BY o.name""", (user_id,)).fetchall()
        return [dict(r) for r in rows]


def membership_role(user_id: str, org_id: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT role FROM memberships WHERE user_id=? AND organisation_id=?", (user_id,org_id)).fetchone()
        return row["role"] if row else None


def allowed(user: dict[str, Any], org_id: str, capability: str, resource_owner_id: str | None = None) -> bool:
    if user.get("is_platform_admin"):
        return True
    role = membership_role(user["id"], org_id)
    if not role:
        return False
    rules = {
        "read": set(ROLES), "project_write": {"organisation_owner","project_manager"},
        "task_write": {"organisation_owner","project_manager"}, "comment_write": {"organisation_owner","project_manager","team_member"},
        "own_task_write": {"team_member"}, "org_write": {"organisation_owner"},
        "invite": {"organisation_owner"}, "audit": {"organisation_owner","auditor"},
        "workflow": {"organisation_owner","project_manager"}, "admin": set(),
    }
    if role not in rules.get(capability, set()):
        return False
    if capability == "own_task_write":
        return resource_owner_id == user["id"]
    return True


def require(user: dict[str, Any], org_id: str, capability: str, resource_owner_id: str | None = None) -> None:
    if not allowed(user, org_id, capability, resource_owner_id):
        raise PermissionError("You do not have permission to perform this action in the active organisation.")


def record(conn: sqlite3.Connection, org_id: str, user_id: str | None, entity_type: str,
           entity_id: str | None, action: str, payload: dict[str, Any] | None = None,
           audit: bool = True) -> None:
    stamp = now(); payload_json = json.dumps(payload or {}, ensure_ascii=False)
    conn.execute("INSERT INTO activity_events VALUES(?,?,?,?,?,?,?,?)", (new_id(),org_id,user_id,entity_type,entity_id,action,payload_json,stamp))
    if audit:
        conn.execute("INSERT INTO audit_logs VALUES(?,?,?,?,?,?,?,?)", (new_id(),org_id,user_id,action,entity_type,entity_id,payload_json,stamp))


def notify(conn: sqlite3.Connection, org_id: str, user_id: str | None, title: str, body: str) -> None:
    if not user_id:
        return
    conn.execute("INSERT INTO notifications VALUES(?,?,?,?,?,?,?)", (new_id(),org_id,user_id,title,body,None,now()))


def create_project(user: dict[str, Any], org_id: str, name: str, slug: str, description: str = "") -> str:
    require(user,org_id,"project_write")
    if len(name.strip()) < 2:
        raise ValueError("Project name must contain at least 2 characters.")
    project_id = new_id(); stamp = now(); slug = slugify(slug or name)
    with connect() as conn:
        conn.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?)", (project_id,org_id,name.strip(),slug,description.strip(),"active",user["id"],stamp,stamp))
        conn.execute("INSERT OR IGNORE INTO project_members VALUES(?,?,?)", (org_id,project_id,user["id"]))
        record(conn,org_id,user["id"],"project",project_id,"created",{"name":name.strip()})
    return project_id


def create_milestone(user: dict[str, Any], org_id: str, project_id: str, name: str, due_date: str | None) -> str:
    require(user,org_id,"project_write")
    milestone_id = new_id()
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=? AND organisation_id=?", (project_id,org_id)).fetchone():
            raise ValueError("Project not found in this organisation.")
        conn.execute("INSERT INTO milestones VALUES(?,?,?,?,?,?,?)", (milestone_id,org_id,project_id,name.strip(),due_date or None,"planned",now()))
        record(conn,org_id,user["id"],"milestone",milestone_id,"created",{"name":name,"project_id":project_id})
    return milestone_id


def create_task(user: dict[str, Any], org_id: str, project_id: str, title: str, description: str = "",
                priority: str = "medium", assignee_id: str | None = None, due_date: str | None = None,
                milestone_id: str | None = None) -> str:
    require(user,org_id,"task_write")
    if len(title.strip()) < 2:
        raise ValueError("Task title must contain at least 2 characters.")
    if priority not in TASK_PRIORITIES:
        raise ValueError("Invalid priority.")
    task_id = new_id(); stamp = now()
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=? AND organisation_id=?", (project_id,org_id)).fetchone():
            raise ValueError("Project not found in this organisation.")
        if assignee_id and not conn.execute("SELECT 1 FROM memberships WHERE organisation_id=? AND user_id=?", (org_id,assignee_id)).fetchone():
            raise ValueError("Assignee must be a member of this organisation.")
        if milestone_id and not conn.execute("SELECT 1 FROM milestones WHERE id=? AND project_id=? AND organisation_id=?", (milestone_id,project_id,org_id)).fetchone():
            raise ValueError("Milestone must belong to the selected project.")
        conn.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (task_id,org_id,project_id,milestone_id,title.strip(),description.strip(),"todo",priority,assignee_id,due_date or None,user["id"],stamp,stamp))
        record(conn,org_id,user["id"],"task",task_id,"created",{"title":title.strip(),"project_id":project_id})
        if assignee_id and assignee_id != user["id"]:
            notify(conn,org_id,assignee_id,"New task assigned",title.strip())
    return task_id


def update_task(user: dict[str, Any], org_id: str, task_id: str, **changes: Any) -> None:
    with connect() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id=? AND organisation_id=?", (task_id,org_id)).fetchone()
        if not task:
            raise ValueError("Task not found in this organisation.")
        capability = "own_task_write" if membership_role(user["id"],org_id)=="team_member" else "task_write"
        require(user,org_id,capability,task["assignee_id"])
        allowed_fields = {"status","priority","assignee_id","due_date","title","description"}
        updates = {k:v for k,v in changes.items() if k in allowed_fields and v is not None}
        if not updates:
            return
        if capability == "own_task_write" and set(updates) - {"status"}:
            raise PermissionError("Team members can update the status of tasks assigned to them, but cannot edit task ownership or priority.")
        if "status" in updates and updates["status"] not in TASK_STATUSES:
            raise ValueError("Invalid task status.")
        if "priority" in updates and updates["priority"] not in TASK_PRIORITIES:
            raise ValueError("Invalid task priority.")
        if "assignee_id" in updates and updates["assignee_id"] and not conn.execute("SELECT 1 FROM memberships WHERE organisation_id=? AND user_id=?",(org_id,updates["assignee_id"])).fetchone():
            raise ValueError("Assignee must be a member of this organisation.")
        old_status = task["status"]
        setters = ",".join(f"{key}=?" for key in updates)
        conn.execute(f"UPDATE tasks SET {setters},updated_at=? WHERE id=? AND organisation_id=?", (*updates.values(),now(),task_id,org_id))
        record(conn,org_id,user["id"],"task",task_id,"updated",updates)
        if updates.get("assignee_id") and updates["assignee_id"] != user["id"]:
            notify(conn,org_id,updates["assignee_id"],"Task assigned to you",task["title"])
        new_status = updates.get("status",old_status)
        if new_status != old_status:
            rules = conn.execute("SELECT * FROM workflow_rules WHERE organisation_id=? AND enabled=1 AND trigger_event='task.status_changed' AND trigger_value=? AND (project_id IS NULL OR project_id=?)", (org_id,new_status,task["project_id"])).fetchall()
            for rule in rules:
                if rule["action_type"] == "notify_assignee":
                    notify(conn,org_id,task["assignee_id"],rule["action_title"],task["title"])


def add_comment(user: dict[str, Any], org_id: str, task_id: str, body: str) -> str:
    require(user,org_id,"comment_write")
    if len(body.strip()) < 1:
        raise ValueError("Comment cannot be empty.")
    comment_id = new_id()
    with connect() as conn:
        task = conn.execute("SELECT title,assignee_id,created_by FROM tasks WHERE id=? AND organisation_id=?",(task_id,org_id)).fetchone()
        if not task: raise ValueError("Task not found in this organisation.")
        conn.execute("INSERT INTO comments VALUES(?,?,?,?,?,?)",(comment_id,org_id,task_id,user["id"],body.strip(),now()))
        record(conn,org_id,user["id"],"comment",comment_id,"created",{"task_id":task_id})
        for recipient in {task["assignee_id"],task["created_by"]} - {None,user["id"]}:
            notify(conn,org_id,recipient,"New task comment",task["title"])
    return comment_id


def add_subtask(user: dict[str, Any], org_id: str, task_id: str, title: str) -> str:
    task_id_new = new_id()
    with connect() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id=? AND organisation_id=?",(task_id,org_id)).fetchone()
        if not task: raise ValueError("Task not found.")
        cap = "own_task_write" if membership_role(user["id"],org_id)=="team_member" else "task_write"
        require(user,org_id,cap,task["assignee_id"])
        conn.execute("INSERT INTO subtasks VALUES(?,?,?,?,?,?)",(task_id_new,org_id,task_id,title.strip(),0,now()))
        record(conn,org_id,user["id"],"subtask",task_id_new,"created",{"task_id":task_id})
    return task_id_new


def toggle_subtask(user: dict[str, Any], org_id: str, subtask_id: str, done: bool) -> None:
    with connect() as conn:
        row = conn.execute("SELECT s.*,t.assignee_id FROM subtasks s JOIN tasks t ON t.id=s.task_id WHERE s.id=? AND s.organisation_id=?",(subtask_id,org_id)).fetchone()
        if not row: raise ValueError("Subtask not found.")
        cap = "own_task_write" if membership_role(user["id"],org_id)=="team_member" else "task_write"
        require(user,org_id,cap,row["assignee_id"])
        conn.execute("UPDATE subtasks SET done=? WHERE id=? AND organisation_id=?",(int(done),subtask_id,org_id))
        record(conn,org_id,user["id"],"subtask",subtask_id,"completed" if done else "reopened",{"task_id":row["task_id"]})


def create_team(user: dict[str, Any], org_id: str, name: str) -> str:
    require(user,org_id,"org_write")
    team_id = new_id()
    with connect() as conn:
        conn.execute("INSERT INTO teams VALUES(?,?,?,?)",(team_id,org_id,name.strip(),now()))
        record(conn,org_id,user["id"],"team",team_id,"created",{"name":name.strip()})
    return team_id


def create_invitation(user: dict[str, Any], org_id: str, email: str, role: str) -> str:
    require(user,org_id,"invite")
    if role not in ROLES or role == "organisation_owner" and membership_role(user["id"],org_id)!="organisation_owner" and not user.get("is_platform_admin"):
        raise PermissionError("Only an organisation owner can invite another owner.")
    token = secrets.token_urlsafe(32); invite_id = new_id()
    with connect() as conn:
        if conn.execute("SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.organisation_id=? AND u.email=? COLLATE NOCASE",(org_id,email.strip())).fetchone():
            raise ValueError("That email is already a member of this organisation.")
        conn.execute("INSERT INTO invitations VALUES(?,?,?,?,?,?,?,?,?)",(invite_id,org_id,email.strip(),role,hashlib.sha256(token.encode()).hexdigest(),(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(timespec="seconds"),None,user["id"],now()))
        record(conn,org_id,user["id"],"invitation",invite_id,"created",{"email":email.strip(),"role":role})
    return token


def accept_invitation(token: str, name: str, password: str) -> str:
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with connect() as conn:
        invite = conn.execute("SELECT * FROM invitations WHERE token_hash=? AND accepted_at IS NULL",(token_hash,)).fetchone()
        if not invite or invite["expires_at"] < now():
            raise ValueError("Invitation is invalid, expired, or already used.")
        if len(password) < 12:
            raise ValueError("Choose a password with at least 12 characters.")
        user = conn.execute("SELECT * FROM users WHERE email=? COLLATE NOCASE",(invite["email"],)).fetchone()
        if user:
            if not verify_password(password, user["password_hash"]):
                raise ValueError("That email already has an account. Enter its existing password to accept the invitation.")
            user_id = user["id"]
        else:
            user_id = new_id()
            conn.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",(user_id,invite["email"],name.strip(),hash_password(password),0,now()))
            conn.execute("INSERT INTO notification_prefs(user_id) VALUES(?)",(user_id,))
        conn.execute("INSERT OR IGNORE INTO memberships VALUES(?,?,?,?,?)",(new_id(),invite["organisation_id"],user_id,invite["role"],now()))
        conn.execute("UPDATE invitations SET accepted_at=? WHERE id=?",(now(),invite["id"]))
        record(conn,invite["organisation_id"],user_id,"invitation",invite["id"],"accepted",{"email":invite["email"]})
    return user_id


def create_workflow(user: dict[str, Any], org_id: str, name: str, project_id: str | None,
                    trigger_value: str, action_title: str) -> str:
    require(user,org_id,"workflow")
    workflow_id = new_id()
    with connect() as conn:
        if project_id and not conn.execute("SELECT 1 FROM projects WHERE id=? AND organisation_id=?",(project_id,org_id)).fetchone():
            raise ValueError("Project not found in this organisation.")
        conn.execute("INSERT INTO workflow_rules VALUES(?,?,?,?,?,?,?,?,?,?)",(workflow_id,org_id,project_id,name.strip(),1,"task.status_changed",trigger_value,"notify_assignee",action_title.strip(),now()))
        record(conn,org_id,user["id"],"workflow",workflow_id,"created",{"name":name})
    return workflow_id


def list_tasks(org_id: str, project_id: str | None = None) -> list[dict[str, Any]]:
    sql = """SELECT t.*,p.name AS project_name,u.name AS assignee_name,creator.name AS creator_name
             FROM tasks t JOIN projects p ON p.id=t.project_id
             LEFT JOIN users u ON u.id=t.assignee_id LEFT JOIN users creator ON creator.id=t.created_by
             WHERE t.organisation_id=?"""
    args: list[Any] = [org_id]
    if project_id:
        sql += " AND t.project_id=?"; args.append(project_id)
    sql += " ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,t.due_date IS NULL,t.due_date"
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql,args).fetchall()]


def list_projects(org_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("""SELECT p.*,COUNT(t.id) AS task_count,
            SUM(CASE WHEN t.status='done' THEN 1 ELSE 0 END) AS done_count
            FROM projects p LEFT JOIN tasks t ON t.project_id=p.id AND t.organisation_id=p.organisation_id
            WHERE p.organisation_id=? GROUP BY p.id ORDER BY p.updated_at DESC""",(org_id,)).fetchall()
        return [dict(r) for r in rows]


def rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql,params).fetchall()]


def one(sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(sql,params).fetchone()
        return dict(row) if row else None


def create_organisation(user: dict[str, Any], name: str, slug: str) -> str:
    if not user.get("is_platform_admin"):
        raise PermissionError("Platform administrator access is required.")
    org_id = new_id(); slug = slugify(slug or name)
    with connect() as conn:
        conn.execute("INSERT INTO organisations VALUES(?,?,?,?,?,?)",(org_id,name.strip(),slug,"{}","Community",now()))
        conn.execute("INSERT INTO memberships VALUES(?,?,?,?,?)",(new_id(),org_id,user["id"],"organisation_owner",now()))
        record(conn,org_id,user["id"],"organisation",org_id,"created",{"name":name.strip()})
    return org_id


def update_project(user: dict[str, Any], org_id: str, project_id: str, **changes: Any) -> None:
    require(user,org_id,"project_write")
    fields = {k:v for k,v in changes.items() if k in {"name","description","status"} and v is not None}
    if "status" in fields and fields["status"] not in PROJECT_STATUSES: raise ValueError("Invalid project status.")
    if not fields: return
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=? AND organisation_id=?",(project_id,org_id)).fetchone():
            raise ValueError("Project not found.")
        sql = ",".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE projects SET {sql},updated_at=? WHERE id=? AND organisation_id=?",(*fields.values(),now(),project_id,org_id))
        record(conn,org_id,user["id"],"project",project_id,"updated",fields)


def change_password(user_id: str, current_password: str, new_password: str) -> None:
    if len(new_password) < 12:
        raise ValueError("New password must contain at least 12 characters.")
    with connect() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if not row or not verify_password(current_password, row["password_hash"]):
            raise PermissionError("Current password is incorrect.")
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new_password), user_id))
        memberships_rows = conn.execute("SELECT organisation_id FROM memberships WHERE user_id=?", (user_id,)).fetchall()
        for membership in memberships_rows:
            record(conn,membership["organisation_id"],user_id,"user",user_id,"password_changed",audit=True)

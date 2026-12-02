from __future__ import annotations

import json
import mimetypes
import html
import sqlite3
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from worksphere import db

st.set_page_config(page_title="WorkSphere", page_icon="◈", layout="wide", initial_sidebar_state="expanded")
db.init_db()

# -----------------------------------------------------------------------------
# Visual system — based on WorkSphere's dark graphite / electric-lime identity.
# -----------------------------------------------------------------------------
st.markdown("""
<style>
:root { --ws-bg:#0e120f; --ws-panel:#171d18; --ws-panel-2:#1c241d; --ws-line:#2b382d; --ws-text:#edf2e9; --ws-muted:#9ba99b; --ws-accent:#c4f542; }
html, body, [class*="css"] { font-family:Arial,sans-serif; }
.stApp { background:radial-gradient(ellipse at 78% 0%, #19251a 0%, #0e120f 48%); color:var(--ws-text); }
[data-testid="stHeader"] { background:transparent; }
[data-testid="stSidebar"] { background:#111711; border-right:1px solid var(--ws-line); }
[data-testid="stSidebar"] > div { padding-top:1.5rem; }
.ws-brand { font:600 1.15rem Consolas,monospace; letter-spacing:.16em; text-transform:uppercase; margin:.25rem 0 .3rem; }
.ws-brand span { color:var(--ws-accent); }
.ws-kicker { color:var(--ws-muted); text-transform:uppercase; font:500 .68rem Consolas,monospace; letter-spacing:.16em; }
.ws-title { font:500 2.2rem 'Playfair Display',serif; color:var(--ws-text); margin:0; }
.ws-subtitle { color:var(--ws-muted); margin:.25rem 0 1.2rem; }
.ws-rule { border-top:1px solid var(--ws-line); margin:1rem 0; }
.ws-card { background:linear-gradient(145deg,#1b241c,#151b16); border:1px solid var(--ws-line); padding:1rem 1.1rem; border-radius:8px; min-height:112px; }
.ws-metric { color:var(--ws-muted); font:500 .7rem Consolas,monospace; letter-spacing:.1em; text-transform:uppercase; }
.ws-value { font:500 2rem Georgia,serif; color:var(--ws-text); margin:.35rem 0 .15rem; }
.ws-note { color:var(--ws-muted); font-size:.8rem; }
.ws-tag { display:inline-block; border:1px solid var(--ws-line); border-radius:99px; padding:.18rem .55rem; font:500 .68rem Consolas,monospace; color:var(--ws-muted); }
.ws-tag.lime { color:var(--ws-accent); border-color:#596c32; background:#222e16; }
.ws-muted { color:var(--ws-muted); }
.ws-task { border:1px solid var(--ws-line); background:#151c16; border-radius:7px; padding:.8rem; margin:.45rem 0; }
.ws-task-title { font-weight:600; color:var(--ws-text); }
.ws-small { font:400 .72rem Consolas,monospace; color:var(--ws-muted); }
div.stButton > button, div.stDownloadButton > button { border:1px solid #647b2e; background:var(--ws-accent); color:#10150c; border-radius:5px; font-weight:700; }
div.stButton > button:hover, div.stDownloadButton > button:hover { border-color:var(--ws-accent); background:#d7ff69; color:#10150c; }
button[kind="secondary"] { background:#1b241c; color:var(--ws-text); border:1px solid var(--ws-line); }
.stTextInput input, .stTextArea textarea, .stNumberInput input, .stDateInput input, .stSelectbox div[data-baseweb="select"] > div, .stMultiSelect div[data-baseweb="select"] > div { background:#111811; border-color:var(--ws-line); color:var(--ws-text); }
[data-testid="stForm"] { background:#151c16; border:1px solid var(--ws-line); border-radius:8px; padding:1rem; }
[data-testid="stMetric"] { background:#171f18; border:1px solid var(--ws-line); border-radius:7px; padding:.75rem; }
[data-testid="stMetricLabel"] { color:var(--ws-muted); }
[data-testid="stMetricValue"] { color:var(--ws-text); }
[data-testid="stDataFrame"] { border:1px solid var(--ws-line); border-radius:7px; }
.stAlert { border-radius:7px; }
hr { border-color:var(--ws-line); }
footer { visibility:hidden; }
@media (max-width:800px) { .ws-title {font-size:1.8rem;} }
</style>
""", unsafe_allow_html=True)


def page_header(title: str, subtitle: str, eyebrow: str = "WORKSPACE") -> None:
    st.markdown(f'<div class="ws-kicker">{eyebrow}</div><h1 class="ws-title">{title}</h1><div class="ws-subtitle">{subtitle}</div>', unsafe_allow_html=True)


def card_metric(label: str, value: str | int, note: str = "") -> None:
    st.markdown(f'<div class="ws-card"><div class="ws-metric">{label}</div><div class="ws-value">{value}</div><div class="ws-note">{note}</div></div>', unsafe_allow_html=True)


def tag(value: str, lime: bool = False) -> str:
    klass = "ws-tag lime" if lime else "ws-tag"
    return f'<span class="{klass}">{value.replace("_", " ")}</span>'


def notify_error(action) -> None:
    try:
        action()
    except (ValueError, PermissionError, sqlite3.Error) as exc:  # noqa: F821
        st.error(str(exc))


def active_context():
    user = st.session_state.get("user")
    if not user:
        return None, None, None
    org_id = st.session_state.get("active_org")
    orgs = db.memberships(user["id"])
    if user.get("is_platform_admin"):
        all_orgs = db.rows("SELECT id AS organisation_id,'organisation_owner' AS role,name,slug FROM organisations ORDER BY name")
        available = all_orgs
    else:
        available = orgs
    if not available:
        return user, None, None
    ids = [o["organisation_id"] for o in available]
    if org_id not in ids:
        org_id = ids[0]
        st.session_state["active_org"] = org_id
    current = next(o for o in available if o["organisation_id"] == org_id)
    return user, org_id, current


def logout() -> None:
    for key in ("user", "active_org", "org_switch", "page_nav", "selected_project", "selected_task"):
        st.session_state.pop(key, None)
    st.rerun()


def login_screen() -> None:
    left, center, right = st.columns([1, 1.2, 1])
    with center:
        st.markdown("<div style='height:8vh'></div><div class='ws-kicker'>A calmer way to move work forward</div><h1 class='ws-title' style='font-size:3rem'>Work<span style='color:#c4f542'>Sphere</span></h1><p class='ws-subtitle'>Projects, people, and progress — in one workspace.</p>", unsafe_allow_html=True)
        tab_login, tab_accept = st.tabs(["Sign in", "Accept invitation"])
        with tab_login:
            with st.form("login_form"):
                email = st.text_input("Email", value="owner@acme.local")
                password = st.text_input("Password", type="password", value="Password123!")
                submitted = st.form_submit_button("Enter workspace", use_container_width=True)
            if submitted:
                user = db.authenticate(email, password)
                if user:
                    st.session_state["user"] = user
                    orgs = db.memberships(user["id"])
                    if orgs:
                        st.session_state["active_org"] = orgs[0]["organisation_id"]
                    elif user.get("is_platform_admin"):
                        all_orgs = db.rows("SELECT id AS organisation_id FROM organisations ORDER BY name LIMIT 1")
                        if all_orgs: st.session_state["active_org"] = all_orgs[0]["organisation_id"]
                    st.rerun()
                else:
                    st.error("Email or password is incorrect.")
        with tab_accept:
            st.caption("Use the invitation token shared by your organisation owner. Tokens expire after seven days.")
            with st.form("accept_invite_form"):
                invite_token = st.text_input("Invitation token")
                invite_name = st.text_input("Your name")
                invite_password = st.text_input("Create password (12+ characters)", type="password")
                accept = st.form_submit_button("Accept invitation", use_container_width=True)
            if accept:
                try:
                    user_id = db.accept_invitation(invite_token.strip(), invite_name, invite_password)
                    st.success("Invitation accepted. Sign in with your email and new password.")
                except Exception as exc:
                    st.error(str(exc))
        st.markdown("<div class='ws-rule'></div><div class='ws-small'>LOCAL DEMO ACCOUNTS · Password123!</div>", unsafe_allow_html=True)
        demo = pd.DataFrame([
            ["Organisation owner", "owner@acme.local"], ["Project manager", "pm@acme.local"],
            ["Team member", "member@acme.local"], ["Auditor · read only", "auditor@acme.local"],
            ["Platform admin", "admin@atlas.local"], ["Second organisation", "owner@other.local"]
        ], columns=["Role", "Email"])
        st.dataframe(demo, hide_index=True, use_container_width=True)
        st.warning("Demo credentials are for local evaluation only. Change all passwords before exposing an instance to a network.")


def sidebar(user: dict, org_id: str | None, current_org: dict | None) -> str:
    with st.sidebar:
        st.markdown('<div class="ws-brand">Work<span>Sphere</span></div><div class="ws-kicker">LOCAL WORKSPACE</div>', unsafe_allow_html=True)
        st.markdown("<div class='ws-rule'></div>", unsafe_allow_html=True)
        st.markdown(f"**{html.escape(user['name'])}**  \n<span class='ws-small'>{html.escape(user['email'])}</span>", unsafe_allow_html=True)
        options = db.rows("SELECT id AS organisation_id,name,slug,'organisation_owner' AS role FROM organisations ORDER BY name") if user.get("is_platform_admin") else db.memberships(user["id"])
        if options:
            label_by_id = {o["organisation_id"]: o["name"] for o in options}
            selected = st.selectbox("Active organisation", list(label_by_id), format_func=lambda x: label_by_id[x], key="org_switch")
            if selected != st.session_state.get("active_org"):
                st.session_state["active_org"] = selected
                st.session_state.pop("selected_project", None)
                st.rerun()
            role = "platform administrator" if user.get("is_platform_admin") else db.membership_role(user["id"], selected)
            st.markdown(tag(role or "admin", True), unsafe_allow_html=True)
        else:
            st.info("No organisation membership yet.")
        st.markdown("<div class='ws-rule'></div><div class='ws-kicker'>NAVIGATION</div>", unsafe_allow_html=True)
        role = "platform_administrator" if user.get("is_platform_admin") else (db.membership_role(user["id"],org_id) if org_id else "")
        pages = ["Overview", "Projects", "Task board", "People & teams", "Analytics", "Activity", "Notifications", "Audit log", "Automation", "Calendar & exports", "Workspace plan", "Account & security"]
        if user.get("is_platform_admin"):
            pages.append("Platform admin")
        if role == "auditor":
            pages = ["Overview", "Projects", "Task board", "Analytics", "Activity", "Audit log", "Calendar & exports"]
        if role == "team_member":
            pages = ["Overview", "Projects", "Task board", "Notifications", "Activity", "Calendar & exports", "Account & security"]
        active = st.radio("", pages, label_visibility="collapsed", key="page_nav")
        st.markdown("<div class='ws-rule'></div>", unsafe_allow_html=True)
        if st.button("Sign out", use_container_width=True, type="secondary"):
            logout()
        st.markdown("<div class='ws-small' style='margin-top:1rem'>WORKSPHERE · OFFLINE EDITION</div>", unsafe_allow_html=True)
    return active


def page_overview(user: dict, org_id: str, org: dict) -> None:
    page_header("Your workspace", "A clear view of delivery, ownership, and what needs attention.", org["name"].upper())
    projects = db.list_projects(org_id); tasks = db.list_tasks(org_id)
    open_tasks = [t for t in tasks if t["status"] != "done"]
    done_tasks = [t for t in tasks if t["status"] == "done"]
    overdue = [t for t in open_tasks if t["due_date"] and t["due_date"] < date.today().isoformat()]
    people = db.rows("SELECT u.id,u.name,u.email,m.role FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.organisation_id=? ORDER BY u.name",(org_id,))
    c1,c2,c3,c4 = st.columns(4)
    with c1: card_metric("Active projects", sum(p["status"] == "active" for p in projects), f"{len(projects)} total projects")
    with c2: card_metric("Open tasks", len(open_tasks), f"{len(done_tasks)} completed")
    with c3: card_metric("Overdue", len(overdue), "Needs a decision" if overdue else "No overdue work")
    with c4: card_metric("People", len(people), "Across this organisation")
    st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
    left,right = st.columns([1.5,1])
    with left:
        st.subheader("Delivery pulse")
        if tasks:
            counts = pd.DataFrame([{"Status":s.replace("_"," ").title(),"Tasks":sum(t["status"]==s for t in tasks)} for s in db.TASK_STATUSES])
            st.bar_chart(counts.set_index("Status"), height=240)
        else: st.info("Create a project and add your first task to start tracking delivery.")
        st.subheader("Project portfolio")
        if projects:
            frame = pd.DataFrame([{ "Project":p["name"],"Status":p["status"].replace("_"," ").title(),"Tasks":p["task_count"],"Done":p["done_count"] or 0,
                                   "Progress":f"{round(100*(p['done_count'] or 0)/p['task_count'])}%" if p["task_count"] else "—"} for p in projects])
            st.dataframe(frame,hide_index=True,use_container_width=True)
        else: st.caption("No projects yet.")
    with right:
        st.subheader("Needs attention")
        if overdue:
            for t in overdue[:6]:
                st.markdown(f"<div class='ws-task'><div class='ws-task-title'>{t['title']}</div><div class='ws-small'>{t['project_name']} · due {t['due_date']}</div></div>",unsafe_allow_html=True)
        else: st.success("No overdue tasks in this workspace.")
        st.subheader("Recent activity")
        events = db.rows("SELECT a.*,u.name AS actor FROM activity_events a LEFT JOIN users u ON u.id=a.actor_id WHERE a.organisation_id=? ORDER BY a.created_at DESC LIMIT 7",(org_id,))
        for e in events:
            st.markdown(f"**{html.escape(e['actor'] or 'System')}** {html.escape(e['action'])} {html.escape(e['entity_type'])}  \n<span class='ws-small'>{e['created_at'][:16].replace('T',' ')}</span>",unsafe_allow_html=True)
        if not events: st.caption("Activity will appear here as the team works.")
    st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
    if db.allowed(user,org_id,"project_write"):
        with st.expander("＋ Create a project", expanded=False):
            with st.form("quick_project"):
                name = st.text_input("Project name")
                slug = st.text_input("Project slug", placeholder="e.g. customer-portal")
                desc = st.text_area("Description")
                submit = st.form_submit_button("Create project")
            if submit:
                try:
                    db.create_project(user,org_id,name,slug or name,desc); st.success("Project created."); st.rerun()
                except Exception as exc: st.error(str(exc))


def page_projects(user: dict, org_id: str) -> None:
    page_header("Projects", "Milestones, plans, and focused delivery spaces.", "DELIVERY")
    projects = db.list_projects(org_id)
    role = db.membership_role(user["id"],org_id)
    if db.allowed(user,org_id,"project_write"):
        with st.expander("＋ New project", expanded=not projects):
            with st.form("create_project"):
                c1,c2 = st.columns(2)
                name = c1.text_input("Project name", placeholder="Customer portal")
                slug = c2.text_input("Slug", placeholder="customer-portal")
                desc = st.text_area("Purpose and scope")
                submitted = st.form_submit_button("Create project")
            if submitted:
                try: db.create_project(user,org_id,name,slug or name,desc); st.success("Project created."); st.rerun()
                except Exception as exc: st.error(str(exc))
    if not projects:
        st.info("There are no projects in this organisation yet.")
        return
    query = st.text_input("Find a project", placeholder="Search by name, slug, description")
    status_filter = st.selectbox("Status", ["All"] + list(db.PROJECT_STATUSES), format_func=lambda x: x.replace("_"," ").title())
    filtered = [p for p in projects if (query.lower() in (p["name"]+p["slug"]+p["description"]).lower()) and (status_filter == "All" or p["status"] == status_filter)]
    for start in range(0,len(filtered),2):
        cols = st.columns(2)
        for col,p in zip(cols,filtered[start:start+2]):
            with col:
                total = p["task_count"] or 0; done = p["done_count"] or 0; progress = done/total if total else 0
                st.markdown(f"<div class='ws-card'><div class='ws-kicker'>{html.escape(p['slug'])}</div><div style='font:500 1.4rem Georgia;margin:.4rem 0'>{html.escape(p['name'])}</div><div class='ws-note'>{html.escape(p['description'] or 'A focused delivery workspace.')}</div><div style='margin-top:.8rem'>{tag(p['status'],p['status']=='active')}　{tag(f'{done}/{total} tasks')}</div></div>",unsafe_allow_html=True)
                st.progress(progress,text=f"{round(progress*100)}% complete")
                if st.button("Open project →",key=f"open_project_{p['id']}"):
                    st.session_state["selected_project"] = p["id"]
                    st.rerun()
    selected_id = st.session_state.get("selected_project")
    if selected_id and any(p["id"]==selected_id for p in projects):
        st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
        project_detail(user,org_id,selected_id)


def project_detail(user: dict, org_id: str, project_id: str) -> None:
    project = db.one("SELECT * FROM projects WHERE id=? AND organisation_id=?",(project_id,org_id))
    if not project:
        st.warning("That project is no longer available in this organisation."); return
    st.subheader(project["name"])
    st.caption(project["description"] or "A focused delivery workspace.")
    if db.allowed(user,org_id,"project_write"):
        with st.expander("Edit project details"):
            with st.form(f"edit_project_{project_id}"):
                name = st.text_input("Name",project["name"])
                desc = st.text_area("Description",project["description"])
                status = st.selectbox("Status",db.PROJECT_STATUSES,index=db.PROJECT_STATUSES.index(project["status"]))
                save = st.form_submit_button("Save changes")
            if save:
                try: db.update_project(user,org_id,project_id,name=name,description=desc,status=status); st.success("Project updated."); st.rerun()
                except Exception as exc: st.error(str(exc))
    milestones = db.rows("SELECT * FROM milestones WHERE project_id=? AND organisation_id=? ORDER BY due_date",(project_id,org_id))
    tasks = db.list_tasks(org_id,project_id)
    c1,c2 = st.columns(2)
    with c1:
        st.markdown("**Milestones**")
        for m in milestones: st.write(f"• {m['name']} — {m['status'].replace('_',' ')} — {m['due_date'] or 'No date'}")
        if db.allowed(user,org_id,"project_write"):
            with st.expander("Add milestone"):
                with st.form(f"milestone_{project_id}"):
                    mname = st.text_input("Milestone name")
                    mdate = st.date_input("Due date",value=date.today()+timedelta(days=14))
                    ms = st.form_submit_button("Add milestone")
                if ms:
                    try: db.create_milestone(user,org_id,project_id,mname,mdate.isoformat()); st.success("Milestone added."); st.rerun()
                    except Exception as exc: st.error(str(exc))
    with c2:
        st.markdown("**Project members**")
        members = db.rows("SELECT u.name,u.email,m.role FROM project_members pm JOIN users u ON u.id=pm.user_id JOIN memberships m ON m.user_id=u.id AND m.organisation_id=pm.organisation_id WHERE pm.project_id=? AND pm.organisation_id=? ORDER BY u.name",(project_id,org_id))
        for m in members: st.write(f"• {m['name']} · {m['role'].replace('_',' ')}")
    st.markdown("**Tasks in this project**")
    if tasks:
        st.dataframe(pd.DataFrame([{ "Task":t["title"],"Status":t["status"].replace("_"," "),"Priority":t["priority"],"Assignee":t["assignee_name"] or "Unassigned","Due":t["due_date"] or "—"} for t in tasks]),hide_index=True,use_container_width=True)
    else: st.caption("No tasks have been added to this project.")
    if db.allowed(user,org_id,"task_write"):
        with st.expander("＋ Add task to this project"):
            task_form(user,org_id,project_id,prefix=f"project_task_{project_id}")


def task_form(user: dict, org_id: str, project_id: str | None = None, prefix: str = "task") -> None:
    projects = db.list_projects(org_id)
    if not projects:
        st.info("Create a project before adding tasks."); return
    project_map = {p["id"]:p["name"] for p in projects}
    project_id = project_id or st.selectbox("Project",list(project_map),format_func=lambda x:project_map[x],key=f"{prefix}_project")
    members = db.rows("SELECT u.id,u.name,u.email FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.organisation_id=? ORDER BY u.name",(org_id,))
    assignee_map = {"": "Unassigned", **{m["id"]:f"{m['name']} · {m['email']}" for m in members}}
    milestones = db.rows("SELECT id,name FROM milestones WHERE project_id=? AND organisation_id=? ORDER BY due_date",(project_id,org_id)) if project_id else []
    with st.form(f"{prefix}_form"):
        title = st.text_input("Task title")
        description = st.text_area("Description",height=70)
        c1,c2,c3 = st.columns(3)
        priority = c1.selectbox("Priority",db.TASK_PRIORITIES,index=1)
        assignee = c2.selectbox("Assignee",list(assignee_map),format_func=lambda x:assignee_map[x])
        has_due = c3.checkbox("Set due date",value=False)
        due = c3.date_input("Due date",value=date.today()+timedelta(days=7),key=f"{prefix}_due") if has_due else None
        milestone_id = st.selectbox("Milestone (optional)",[""]+[m["id"] for m in milestones],format_func=lambda x:"No milestone" if not x else next(m["name"] for m in milestones if m["id"]==x))
        submit = st.form_submit_button("Create task")
    if submit:
        try:
            db.create_task(user,org_id,project_id,title,description,priority,assignee or None,due.isoformat() if due else None,milestone_id or None)
            st.success("Task created."); st.rerun()
        except Exception as exc: st.error(str(exc))


def page_task_board(user: dict, org_id: str) -> None:
    page_header("Task board", "A current view of what is moving, blocked, and complete.", "EXECUTION")
    if db.allowed(user,org_id,"task_write") and db.list_projects(org_id):
        with st.expander("＋ Create a task"):
            task_form(user,org_id,prefix="board_task")
    tasks = db.list_tasks(org_id)
    if not tasks:
        st.info("No tasks yet. Add one from a project to get started."); return
    search = st.text_input("Filter tasks",placeholder="Search title, project, assignee or priority")
    project_filter = st.selectbox("Project",["All"]+sorted({t["project_id"] for t in tasks}),format_func=lambda x:"All projects" if x=="All" else next(t["project_name"] for t in tasks if t["project_id"]==x))
    visible = [t for t in tasks if search.lower() in f"{t['title']} {t['project_name']} {t['assignee_name'] or ''} {t['priority']}".lower() and (project_filter=="All" or t["project_id"]==project_filter)]
    cols = st.columns(4)
    for col,status in zip(cols,db.TASK_STATUSES):
        current = [t for t in visible if t["status"]==status]
        with col:
            st.markdown(f"### {status.replace('_',' ').title()}  `{len(current)}`")
            for task in current:
                st.markdown(f"<div class='ws-task'><div class='ws-task-title'>{html.escape(task['title'])}</div><div class='ws-small'>{html.escape(task['project_name'])}</div><div style='margin:.45rem 0'>{tag(task['priority'],task['priority'] in ('urgent','high'))}</div><div class='ws-small'>{html.escape(task['assignee_name'] or 'Unassigned')} · {task['due_date'] or 'No due date'}</div></div>",unsafe_allow_html=True)
                can_edit = db.allowed(user,org_id,"task_write") or (db.membership_role(user["id"],org_id)=="team_member" and task["assignee_id"]==user["id"])
                if can_edit:
                    with st.popover("Update"):
                        new_status = st.selectbox("Status",db.TASK_STATUSES,index=db.TASK_STATUSES.index(status),key=f"status_{task['id']}")
                        member_only = db.membership_role(user["id"],org_id) == "team_member"
                        new_priority = task["priority"] if member_only else st.selectbox("Priority",db.TASK_PRIORITIES,index=db.TASK_PRIORITIES.index(task["priority"]),key=f"priority_{task['id']}")
                        if st.button("Save",key=f"save_{task['id']}"):
                            try:
                                if member_only: db.update_task(user,org_id,task["id"],status=new_status)
                                else: db.update_task(user,org_id,task["id"],status=new_status,priority=new_priority)
                                st.success("Task updated."); st.rerun()
                            except Exception as exc: st.error(str(exc))
                if st.button("Details ↗",key=f"detail_{task['id']}",type="secondary"):
                    st.session_state["selected_task"] = task["id"]
                    st.rerun()
    selected = st.session_state.get("selected_task")
    if selected:
        task_detail(user,org_id,selected)


def task_detail(user: dict, org_id: str, task_id: str) -> None:
    task = db.one("SELECT t.*,p.name AS project_name,u.name AS assignee_name FROM tasks t JOIN projects p ON p.id=t.project_id LEFT JOIN users u ON u.id=t.assignee_id WHERE t.id=? AND t.organisation_id=?",(task_id,org_id))
    if not task: st.warning("Task not found in this organisation."); return
    st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
    st.subheader(task["title"])
    st.caption(f"{html.escape(task['project_name'])} · {task['status'].replace('_',' ')} · {task['priority']} · {html.escape(task['assignee_name'] or 'Unassigned')}")
    editable = db.allowed(user,org_id,"task_write") or (db.membership_role(user["id"],org_id)=="team_member" and task["assignee_id"]==user["id"])
    c1,c2 = st.columns(2)
    with c1:
        st.markdown("**Description**")
        st.write(task["description"] or "No description")
        st.markdown("**Subtasks**")
        subs = db.rows("SELECT * FROM subtasks WHERE task_id=? AND organisation_id=? ORDER BY created_at",(task_id,org_id))
        for sub in subs:
            val = st.checkbox(sub["title"],value=bool(sub["done"]),key=f"sub_{sub['id']}",disabled=not editable)
            if val != bool(sub["done"]):
                try: db.toggle_subtask(user,org_id,sub["id"],val); st.rerun()
                except Exception as exc: st.error(str(exc))
        if editable:
            with st.form(f"add_sub_{task_id}"):
                sub_title = st.text_input("New subtask")
                if st.form_submit_button("Add subtask"):
                    try: db.add_subtask(user,org_id,task_id,sub_title); st.rerun()
                    except Exception as exc: st.error(str(exc))
    with c2:
        st.markdown("**Discussion**")
        comments = db.rows("SELECT c.*,u.name AS author FROM comments c JOIN users u ON u.id=c.author_id WHERE c.task_id=? AND c.organisation_id=? ORDER BY c.created_at",(task_id,org_id))
        for c in comments:
            st.markdown(f"<div class='ws-task'><b>{html.escape(c['author'])}</b><div>{html.escape(c['body'])}</div><div class='ws-small'>{c['created_at'][:16].replace('T',' ')}</div></div>",unsafe_allow_html=True)
        if db.allowed(user,org_id,"comment_write"):
            with st.form(f"comment_{task_id}"):
                body = st.text_area("Add a comment",height=75)
                send = st.form_submit_button("Post comment")
            if send:
                try: db.add_comment(user,org_id,task_id,body); st.rerun()
                except Exception as exc: st.error(str(exc))
        else:
            st.caption("This account has read-only access to discussion.")
        st.markdown("**Attachments**")
        if editable:
            upload = st.file_uploader("Add file",key=f"upload_{task_id}")
            if upload is not None and st.button("Save attachment",key=f"save_upload_{task_id}"):
                try:
                    filename = Path(upload.name).name
                    ext = Path(filename).suffix[:12]
                    stored_name = f"{uuid.uuid4().hex}{ext}"
                    org_dir = db.UPLOAD_DIR / org_id / task_id; org_dir.mkdir(parents=True,exist_ok=True)
                    path = org_dir / stored_name; path.write_bytes(upload.getvalue())
                    with db.connect() as conn:
                        conn.execute("INSERT INTO attachments VALUES(?,?,?,?,?,?,?,?,?)",(db.new_id(),org_id,task_id,str(path.relative_to(db.ROOT)),filename,upload.type or mimetypes.guess_type(filename)[0] or "application/octet-stream",len(upload.getvalue()),user["id"],db.now()))
                        db.record(conn,org_id,user["id"],"attachment",None,"uploaded",{"task_id":task_id,"filename":filename})
                    st.success("Attachment stored locally."); st.rerun()
                except Exception as exc: st.error(str(exc))
        attachments = db.rows("SELECT * FROM attachments WHERE task_id=? AND organisation_id=? ORDER BY created_at DESC",(task_id,org_id))
        for a in attachments:
            full = db.ROOT / a["stored_path"]
            if full.exists():
                st.download_button(f"Download · {a['filename']}",full.read_bytes(),file_name=a["filename"],mime=a["content_type"],key=f"download_{a['id']}")
            else: st.caption(f"Missing local file: {a['filename']}")


def page_people(user: dict, org_id: str) -> None:
    page_header("People & teams", "Build the team around the work. Membership always belongs to one organisation.", "ORGANISATION")
    people = db.rows("SELECT u.id,u.name,u.email,m.role,m.created_at FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.organisation_id=? ORDER BY u.name",(org_id,))
    teams = db.rows("SELECT * FROM teams WHERE organisation_id=? ORDER BY name",(org_id,))
    c1,c2 = st.columns([1.2,1])
    with c1:
        st.subheader("Members")
        st.dataframe(pd.DataFrame([{ "Name":p["name"],"Email":p["email"],"Role":p["role"].replace("_"," ")} for p in people]),hide_index=True,use_container_width=True)
        st.subheader("Teams")
        if teams:
            for team in teams:
                st.markdown(f"**{team['name']}**")
                members = db.rows("SELECT u.id,u.name FROM team_members tm JOIN users u ON u.id=tm.user_id WHERE tm.team_id=? AND tm.organisation_id=? ORDER BY u.name",(team["id"],org_id))
                st.caption(", ".join(m["name"] for m in members) or "No members assigned")
        else: st.caption("No teams created yet.")
    with c2:
        if db.allowed(user,org_id,"org_write"):
            with st.expander("＋ Create team",expanded=not teams):
                with st.form("create_team"):
                    team_name = st.text_input("Team name")
                    selected_members = st.multiselect("Add members",[p["id"] for p in people],format_func=lambda x:next(p["name"] for p in people if p["id"]==x))
                    create = st.form_submit_button("Create team")
                if create:
                    try:
                        tid = db.create_team(user,org_id,team_name)
                        with db.connect() as conn:
                            for uid in selected_members: conn.execute("INSERT OR IGNORE INTO team_members VALUES(?,?,?)",(org_id,tid,uid))
                            db.record(conn,org_id,user["id"],"team",tid,"members_added",{"users":selected_members})
                        st.success("Team created."); st.rerun()
                    except Exception as exc: st.error(str(exc))
            with st.expander("Invite a teammate"):
                with st.form("invite_member"):
                    email = st.text_input("Email address")
                    role = st.selectbox("Workspace role",db.ROLES,index=2,format_func=lambda x:x.replace("_"," ").title())
                    send = st.form_submit_button("Create invitation")
                if send:
                    try:
                        token = db.create_invitation(user,org_id,email,role)
                        st.success("Invitation created. Share this token securely; email delivery is intentionally not required.")
                        st.code(token)
                    except Exception as exc: st.error(str(exc))
        else:
            st.info("Only an organisation owner can create teams or invite members.")
    st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
    st.subheader("Invitations")
    invites = db.rows("SELECT i.*,u.name AS inviter FROM invitations i LEFT JOIN users u ON u.id=i.invited_by WHERE i.organisation_id=? ORDER BY i.created_at DESC",(org_id,))
    if invites:
        st.dataframe(pd.DataFrame([{ "Email":i["email"],"Role":i["role"].replace("_"," "),"Status":"Accepted" if i["accepted_at"] else ("Expired" if i["expires_at"] < db.now() else "Pending"),"Created":i["created_at"][:10],"Expires":i["expires_at"][:10]} for i in invites]),hide_index=True,use_container_width=True)
    else: st.caption("No invitations have been created.")
    st.caption("Invitation tokens are shown only once when created. Use the Accept invitation tab on the sign-in screen; tokens expire after seven days.")


def page_analytics(user: dict, org_id: str) -> None:
    page_header("Analytics", "Read-only workload signals generated directly from this organisation's local records.", "INSIGHTS")
    tasks = db.list_tasks(org_id); projects = db.list_projects(org_id)
    if not tasks:
        st.info("Analytics will appear as soon as this organisation has tasks."); return
    df = pd.DataFrame(tasks)
    assigned = int(df["assignee_id"].notna().sum()); total = len(df); completed = int((df["status"]=="done").sum())
    a,b,c,d = st.columns(4)
    with a: card_metric("Completion",f"{round(completed/total*100)}%",f"{completed} of {total} tasks")
    with b: card_metric("Assigned",assigned,f"{total-assigned} unassigned")
    with c: card_metric("High urgency",int(df["priority"].isin(["high","urgent"]).sum()),"High or urgent priority")
    with d: card_metric("Projects",len(projects),"In active workspace")
    l,r = st.columns(2)
    with l:
        st.subheader("Tasks by status")
        status_counts = df["status"].value_counts().reindex(db.TASK_STATUSES,fill_value=0)
        st.bar_chart(status_counts)
        st.subheader("Priority distribution")
        st.bar_chart(df["priority"].value_counts().reindex(db.TASK_PRIORITIES,fill_value=0))
    with r:
        st.subheader("Team workload")
        workload = df.assign(assignee=df["assignee_name"].fillna("Unassigned")).groupby("assignee").size().sort_values(ascending=False)
        st.bar_chart(workload)
        st.subheader("Project completion")
        project_rows=[]
        for p in projects:
            project_rows.append({"Project":p["name"],"Total":p["task_count"],"Completed":p["done_count"] or 0,
                                 "Completion %":round(100*(p["done_count"] or 0)/p["task_count"]) if p["task_count"] else 0})
        st.dataframe(pd.DataFrame(project_rows),hide_index=True,use_container_width=True)
    st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
    csv = df[["title","project_name","status","priority","assignee_name","due_date","created_at","updated_at"]].to_csv(index=False).encode("utf-8")
    st.download_button("Export workload CSV",csv,file_name=f"worksphere-workload-{date.today().isoformat()}.csv",mime="text/csv")
    if st.button("Save analytics snapshot"):
        with db.connect() as conn:
            payload = {"total":total,"completed":completed,"assigned":assigned,"by_status":status_counts.to_dict(),"by_priority":df["priority"].value_counts().to_dict()}
            conn.execute("INSERT INTO analytics_snapshots VALUES(?,?,?,?,?)",(db.new_id(),org_id,"workload",json.dumps(payload),db.now()))
            db.record(conn,org_id,user["id"],"analytics_snapshot",None,"created",{"kind":"workload"})
        st.success("Snapshot saved to the local database.")
    snapshots = db.rows("SELECT * FROM analytics_snapshots WHERE organisation_id=? ORDER BY created_at DESC LIMIT 10",(org_id,))
    if snapshots:
        with st.expander("Saved snapshots"):
            for s in snapshots: st.write(f"{s['created_at'][:16]} · {s['kind']} · {s['payload']}")


def page_activity(user: dict, org_id: str) -> None:
    page_header("Activity", "A chronological record of changes across this organisation.", "TIMELINE")
    events = db.rows("SELECT a.*,u.name AS actor FROM activity_events a LEFT JOIN users u ON u.id=a.actor_id WHERE a.organisation_id=? ORDER BY a.created_at DESC LIMIT 300",(org_id,))
    if not events: st.info("No activity has been recorded yet."); return
    filter_type = st.selectbox("Filter by record",["All"]+sorted({e["entity_type"] for e in events}))
    for event in events:
        if filter_type != "All" and event["entity_type"] != filter_type: continue
        payload = json.loads(event["payload"] or "{}")
        details = ", ".join(f"{k.replace('_',' ')}: {v}" for k,v in payload.items())
        st.markdown(f"<div class='ws-task'><div><b>{html.escape(event['actor'] or 'System')}</b> {html.escape(event['action'])} <b>{html.escape(event['entity_type'])}</b></div><div class='ws-note'>{html.escape(details)}</div><div class='ws-small'>{event['created_at'][:19].replace('T',' ')}</div></div>",unsafe_allow_html=True)


def page_notifications(user: dict, org_id: str) -> None:
    page_header("Notifications", "Assignments, comments, and workflow outcomes in one place.", "INBOX")
    items = db.rows("SELECT * FROM notifications WHERE user_id=? AND organisation_id=? ORDER BY created_at DESC LIMIT 100",(user["id"],org_id))
    unread = sum(not n["read_at"] for n in items)
    st.caption(f"{unread} unread · {len(items)} total")
    if not items: st.success("You are all caught up."); return
    for item in items:
        c1,c2 = st.columns([5,1])
        with c1:
            marker = "● " if not item["read_at"] else ""
            st.markdown(f"**{marker}{html.escape(item['title'])}**  \n{html.escape(item['body'])}  \n<span class='ws-small'>{item['created_at'][:16].replace('T',' ')}</span>",unsafe_allow_html=True)
        with c2:
            if not item["read_at"] and st.button("Mark read",key=f"read_{item['id']}"):
                with db.connect() as conn:
                    conn.execute("UPDATE notifications SET read_at=? WHERE id=? AND user_id=? AND organisation_id=?",(db.now(),item["id"],user["id"],org_id))
                    db.record(conn,org_id,user["id"],"notification",item["id"],"read",audit=False)
                st.rerun()
        st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)


def page_audit(user: dict, org_id: str) -> None:
    page_header("Audit log", "An accountable record of security-relevant and workspace actions.", "GOVERNANCE")
    if not db.allowed(user,org_id,"audit"):
        st.error("Your role does not have permission to read audit records."); return
    logs = db.rows("SELECT a.*,u.email AS actor_email FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id WHERE a.organisation_id=? ORDER BY a.created_at DESC LIMIT 500",(org_id,))
    if not logs: st.info("No audit entries yet."); return
    st.dataframe(pd.DataFrame([{ "Action":l["action"],"Resource":l["resource_type"],"Resource ID":l["resource_id"] or "—","Actor":l["actor_email"] or "system","When":l["created_at"],"Details":l["metadata"]} for l in logs]),hide_index=True,use_container_width=True)
    if logs:
        csv = pd.DataFrame(logs).to_csv(index=False).encode("utf-8")
        st.download_button("Download audit CSV",csv,"worksphere-audit.csv","text/csv")


def page_automation(user: dict, org_id: str) -> None:
    page_header("Automation", "Local workflow rules run when matching task events are saved.", "WORKFLOWS")
    if not db.allowed(user,org_id,"workflow"):
        st.info("Only owners and project managers can configure workflow rules."); return
    projects = db.list_projects(org_id)
    with st.expander("＋ Add workflow rule",expanded=False):
        with st.form("new_workflow"):
            name = st.text_input("Rule name",placeholder="Notify owner when a task is blocked")
            project_options = {"": "All projects", **{p["id"]:p["name"] for p in projects}}
            project_id = st.selectbox("Scope",list(project_options),format_func=lambda x:project_options[x])
            trigger = st.selectbox("When task status becomes",db.TASK_STATUSES,index=3,format_func=lambda x:x.replace("_"," ").title())
            title = st.text_input("Notification title",value="Task status changed")
            save = st.form_submit_button("Save workflow")
        if save:
            try: db.create_workflow(user,org_id,name,project_id or None,trigger,title); st.success("Workflow saved."); st.rerun()
            except Exception as exc: st.error(str(exc))
    rules = db.rows("SELECT w.*,p.name AS project_name FROM workflow_rules w LEFT JOIN projects p ON p.id=w.project_id WHERE w.organisation_id=? ORDER BY w.created_at DESC",(org_id,))
    if rules:
        for rule in rules:
            c1,c2 = st.columns([5,1])
            with c1: st.markdown(f"**{rule['name']}**  \nWhen status becomes `{rule['trigger_value']}` in {rule['project_name'] or 'all projects'}, create notification: _{rule['action_title']}_")
            with c2:
                enabled = st.toggle("Enabled",bool(rule["enabled"]),key=f"wf_{rule['id']}")
                if int(enabled)!=rule["enabled"]:
                    with db.connect() as conn:
                        conn.execute("UPDATE workflow_rules SET enabled=? WHERE id=? AND organisation_id=?",(int(enabled),rule["id"],org_id))
                        db.record(conn,org_id,user["id"],"workflow",rule["id"],"enabled" if enabled else "disabled",audit=True)
                    st.rerun()
    else: st.caption("No workflow rules yet.")
    st.caption("The offline edition executes notification workflows locally. It does not send external webhooks or emails.")


def page_calendar(user: dict, org_id: str) -> None:
    page_header("Calendar & exports", "A portable view of milestones and due dates from your local database.", "PLANNING")
    rows = db.rows("""SELECT 'Milestone' AS kind,m.name AS title,m.due_date,p.name AS project_name,m.status
        FROM milestones m JOIN projects p ON p.id=m.project_id WHERE m.organisation_id=? AND m.due_date IS NOT NULL
        UNION ALL SELECT 'Task',t.title,t.due_date,p.name,t.status FROM tasks t JOIN projects p ON p.id=t.project_id
        WHERE t.organisation_id=? AND t.due_date IS NOT NULL ORDER BY due_date""",(org_id,org_id))
    if rows:
        st.dataframe(pd.DataFrame([{ "Date":r["due_date"],"Type":r["kind"],"Item":r["title"],"Project":r["project_name"],"Status":r["status"].replace("_"," ")} for r in rows]),hide_index=True,use_container_width=True)
        def ics_escape(v: str) -> str:
            return v.replace("\\","\\\\").replace(";",r"\;").replace(",",r"\,").replace("\n",r"\n")
        lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//WorkSphere//Offline Calendar//EN"]
        for item in rows:
            dt = item["due_date"].replace("-","")
            lines += ["BEGIN:VEVENT",f"UID:{uuid.uuid4()}@worksphere.local",f"DTSTART;VALUE=DATE:{dt}",f"SUMMARY:{ics_escape(item['title'])}",f"DESCRIPTION:{ics_escape(item['project_name']+' · '+item['kind'])}","END:VEVENT"]
        lines.append("END:VCALENDAR")
        st.download_button("Download calendar (.ics)","\r\n".join(lines),"worksphere-calendar.ics","text/calendar")
    else: st.info("There are no dated milestones or tasks yet.")
    tasks = db.list_tasks(org_id)
    if tasks:
        csv=pd.DataFrame(tasks).to_csv(index=False).encode("utf-8")
        st.download_button("Export all tasks (.csv)",csv,"worksphere-tasks.csv","text/csv")


def page_plan(user: dict, org_id: str, org: dict) -> None:
    page_header("Workspace plan", "A local plan record for demonstration. No payment provider or external billing service is connected.", "WORKSPACE SETTINGS")
    st.markdown(f"<div class='ws-card'><div class='ws-kicker'>CURRENT PLAN</div><div class='ws-value'>{org.get('plan','Community')}</div><div class='ws-note'>Local-only edition · no subscription charges</div></div>",unsafe_allow_html=True)
    if db.allowed(user,org_id,"org_write"):
        plan = st.selectbox("Plan",["Community","Team","Business"])
        note = st.text_input("Change note",placeholder="Internal evaluation only")
        if st.button("Save local plan record"):
            with db.connect() as conn:
                conn.execute("UPDATE organisations SET plan=? WHERE id=?",(plan,org_id))
                conn.execute("INSERT INTO billing_events VALUES(?,?,?,?,?,?)",(db.new_id(),org_id,"plan_changed",plan,note or "Updated locally",db.now()))
                db.record(conn,org_id,user["id"],"billing",org_id,"plan_changed",{"plan":plan,"note":note})
            st.success("Local plan record updated."); st.rerun()
    events=db.rows("SELECT * FROM billing_events WHERE organisation_id=? ORDER BY created_at DESC",(org_id,))
    if events: st.dataframe(pd.DataFrame(events),hide_index=True,use_container_width=True)
    st.caption("A real payment checkout, invoicing, tax calculation, and subscription billing are intentionally not simulated as live services.")


def page_account(user: dict, org_id: str) -> None:
    page_header("Account & security", "Manage the credentials for this local WorkSphere account.", "PERSONAL SETTINGS")
    st.markdown(f"<div class='ws-card'><div class='ws-kicker'>SIGNED IN AS</div><div class='ws-value' style='font-size:1.5rem'>{html.escape(user['name'])}</div><div class='ws-note'>{html.escape(user['email'])}</div></div>",unsafe_allow_html=True)
    with st.form("change_password"):
        current = st.text_input("Current password",type="password")
        new = st.text_input("New password · at least 12 characters",type="password")
        confirm = st.text_input("Confirm new password",type="password")
        submit = st.form_submit_button("Update password")
    if submit:
        if new != confirm:
            st.error("The new passwords do not match.")
        else:
            try:
                db.change_password(user["id"],current,new)
                st.success("Password updated. Use the new password the next time you sign in.")
            except Exception as exc: st.error(str(exc))
    st.markdown("<div class='ws-rule'></div>",unsafe_allow_html=True)
    st.subheader("Data stored on this computer")
    st.write(f"Database: `{db.DB_PATH}`")
    st.write(f"Attachments: `{db.UPLOAD_DIR}`")
    st.caption("Back up the complete data directory while the app is stopped. It contains the SQLite database and all uploaded files.")


def page_admin(user: dict) -> None:
    page_header("Platform control plane", "Local instance administration across all organisations.", "ADMINISTRATION")
    if not user.get("is_platform_admin"):
        st.error("Platform administrator access is required."); return
    orgs=db.rows("SELECT o.*,COUNT(m.user_id) AS people FROM organisations o LEFT JOIN memberships m ON m.organisation_id=o.id GROUP BY o.id ORDER BY o.name")
    a,b,c=st.columns(3)
    with a: card_metric("Organisations",len(orgs),"This local database")
    with b: card_metric("Users",db.one("SELECT COUNT(*) AS n FROM users")["n"],"Registered local accounts")
    with c: card_metric("Attachments",db.one("SELECT COUNT(*) AS n FROM attachments")["n"],"Stored in local filesystem")
    with st.expander("＋ Create organisation"):
        with st.form("admin_org"):
            name=st.text_input("Organisation name"); slug=st.text_input("Slug")
            create=st.form_submit_button("Create organisation")
        if create:
            try: db.create_organisation(user,name,slug or name); st.success("Organisation created."); st.rerun()
            except Exception as exc: st.error(str(exc))
    st.subheader("Organisations")
    if orgs: st.dataframe(pd.DataFrame([{ "Name":o["name"],"Slug":o["slug"],"Plan":o["plan"],"Members":o["people"],"Created":o["created_at"][:10]} for o in orgs]),hide_index=True,use_container_width=True)
    st.subheader("Local service health")
    st.json({"database":str(db.DB_PATH),"database_exists":db.DB_PATH.exists(),"uploads_directory":str(db.UPLOAD_DIR),"uploads_exists":db.UPLOAD_DIR.exists(),"journal_mode":"WAL","external_dependencies":[]})
    st.caption("The platform administrator can see all organisations here. Ordinary accounts remain restricted to their memberships.")


def main() -> None:
    user = st.session_state.get("user")
    if not user:
        login_screen(); return
    user = db.get_user(user["id"])
    if not user:
        logout(); return
    orgs = db.memberships(user["id"])
    if not orgs and not user["is_platform_admin"]:
        st.error("This account is not attached to an organisation.")
        if st.button("Sign out"): logout()
        return
    user,org_id,org = active_context()
    if not org_id:
        st.warning("Create an organisation to begin.")
        if user.get("is_platform_admin") and st.button("Open platform admin"):
            page_admin(user)
        return
    page = sidebar(user,org_id,org)
    if page == "Overview": page_overview(user,org_id,org)
    elif page == "Projects": page_projects(user,org_id)
    elif page == "Task board": page_task_board(user,org_id)
    elif page == "People & teams": page_people(user,org_id)
    elif page == "Analytics": page_analytics(user,org_id)
    elif page == "Activity": page_activity(user,org_id)
    elif page == "Notifications": page_notifications(user,org_id)
    elif page == "Audit log": page_audit(user,org_id)
    elif page == "Automation": page_automation(user,org_id)
    elif page == "Calendar & exports": page_calendar(user,org_id)
    elif page == "Workspace plan": page_plan(user,org_id,org)
    elif page == "Account & security": page_account(user,org_id)
    elif page == "Platform admin": page_admin(user)


if __name__ == "__main__":
    main()

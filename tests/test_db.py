import tempfile
import unittest
from pathlib import Path

from worksphere import db


class WorkSphereDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.original = (db.DATA_DIR, db.DB_PATH, db.UPLOAD_DIR, db.ROOT)
        db.DATA_DIR = root / "data"
        db.DB_PATH = db.DATA_DIR / "worksphere.db"
        db.UPLOAD_DIR = db.DATA_DIR / "uploads"
        db.ROOT = root
        db.init_db()
        self.owner = db.authenticate("owner@acme.local", "Password123!")
        self.org = db.memberships(self.owner["id"])[0]["organisation_id"]

    def tearDown(self):
        db.DATA_DIR, db.DB_PATH, db.UPLOAD_DIR, db.ROOT = self.original
        self.tmp.cleanup()

    def test_demo_seed_and_password_hashing(self):
        self.assertIsNotNone(self.owner)
        self.assertIsNone(db.authenticate("owner@acme.local", "incorrect"))
        stored = db.one("SELECT password_hash FROM users WHERE id=?", (self.owner["id"],))["password_hash"]
        self.assertNotIn("Password123!", stored)

    def test_project_task_update_and_activity(self):
        project_id = db.create_project(self.owner, self.org, "Release Prep", "release-prep", "Ship the next release")
        task_id = db.create_task(self.owner, self.org, project_id, "Prepare release notes", priority="high")
        task = db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        self.assertEqual(task["status"], "todo")
        db.update_task(self.owner, self.org, task_id, status="done")
        self.assertEqual(db.one("SELECT status FROM tasks WHERE id=?", (task_id,))["status"], "done")
        self.assertTrue(db.rows("SELECT * FROM activity_events WHERE organisation_id=? AND entity_id=?", (self.org, task_id)))

    def test_tenant_boundaries_and_assignee_validation(self):
        outsider = db.authenticate("owner@other.local", "Password123!")
        other_org = db.memberships(outsider["id"])[0]["organisation_id"]
        project_id = db.create_project(self.owner, self.org, "Private Project", "private-project")
        with self.assertRaises(ValueError):
            db.create_task(outsider, other_org, project_id, "Cross tenant write")
        with self.assertRaises(PermissionError):
            db.create_project(db.authenticate("auditor@acme.local", "Password123!"), self.org, "Denied", "denied")

    def test_assigned_member_can_update_only_assigned_task(self):
        member = db.authenticate("member@acme.local", "Password123!")
        project_id = db.create_project(self.owner, self.org, "Member Work", "member-work")
        assigned = db.create_task(self.owner, self.org, project_id, "Assigned", assignee_id=member["id"])
        unassigned = db.create_task(self.owner, self.org, project_id, "Not assigned")
        db.update_task(member, self.org, assigned, status="in_progress")
        with self.assertRaises(PermissionError):
            db.update_task(member, self.org, unassigned, status="done")

    def test_comments_notifications_and_workflow(self):
        member = db.authenticate("member@acme.local", "Password123!")
        project_id = db.create_project(self.owner, self.org, "Workflow Test", "workflow-test")
        task_id = db.create_task(self.owner, self.org, project_id, "Ship feature", assignee_id=member["id"])
        db.create_workflow(self.owner, self.org, "Notify on completion", project_id, "done", "Completed")
        db.add_comment(self.owner, self.org, task_id, "Please review this task")
        db.update_task(self.owner, self.org, task_id, status="done")
        notes = db.rows("SELECT title FROM notifications WHERE user_id=?", (member["id"],))
        self.assertTrue(any(n["title"] == "Completed" for n in notes))

    def test_auditor_is_read_only(self):
        auditor = db.authenticate("auditor@acme.local", "Password123!")
        project_id = db.create_project(self.owner, self.org, "Audit View", "audit-view")
        task_id = db.create_task(self.owner, self.org, project_id, "Review access")
        with self.assertRaises(PermissionError):
            db.add_comment(auditor, self.org, task_id, "This should not be allowed")

    def test_password_change_requires_current_password(self):
        with self.assertRaises(PermissionError):
            db.change_password(self.owner["id"], "wrong-password", "a-very-long-new-password")
        db.change_password(self.owner["id"], "Password123!", "a-very-long-new-password")
        self.assertIsNotNone(db.authenticate("owner@acme.local", "a-very-long-new-password"))
        self.assertIsNone(db.authenticate("owner@acme.local", "Password123!"))

    def test_invitation_token_is_single_use(self):
        token = db.create_invitation(self.owner, self.org, "new.person@example.test", "team_member")
        user_id = db.accept_invitation(token, "New Person", "a-very-long-demo-password")
        self.assertTrue(db.membership_role(user_id, self.org))
        with self.assertRaises(ValueError):
            db.accept_invitation(token, "New Person", "a-very-long-demo-password")


if __name__ == "__main__":
    unittest.main()

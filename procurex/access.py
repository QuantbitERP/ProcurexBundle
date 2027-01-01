"""Which parts of ProcureX each user may see. The UI and the APIs both use this."""

import frappe
from frappe import _

MANAGER_ROLE = "Supplier Manager"
FULL_ACCESS_ROLES = ("Administrator", "System Manager", "Purchase Manager", "Finance Controller")

MANAGER_AREAS = ["supplier-360", "supplier-portal"]
ALL_AREAS = MANAGER_AREAS + [
	"avl", "spend-analytics", "contracts", "procurement-ai", "project", "finance", "sales",
]


def get_staff_role(user):
	"""The role that makes this user internal ProcureX staff, or None."""
	if user == "Guest":
		return None
	if user == "Administrator":
		return "Administrator"

	roles = frappe.get_roles(user)
	for role in ("Purchase Manager", "System Manager", "Administrator", "Finance Controller", MANAGER_ROLE):
		if role in roles:
			return role
	return None


def get_access(user):
	staff_role = get_staff_role(user)
	if staff_role == MANAGER_ROLE:
		return list(MANAGER_AREAS)
	if staff_role:
		return list(ALL_AREAS)
	if user != "Guest" and "Supplier" in frappe.get_roles(user):
		return ["supplier-portal"]
	return []


def require(area):
	if area not in get_access(frappe.session.user):
		frappe.throw(_("You do not have access to this part of ProcureX."), frappe.PermissionError)


def ensure_roles():
	if not frappe.db.exists("Role", MANAGER_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": MANAGER_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)

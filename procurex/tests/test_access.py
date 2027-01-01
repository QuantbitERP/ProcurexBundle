import unittest
from unittest.mock import patch

import frappe

from procurex import access, api

ALL = set(access.ALL_AREAS)


def as_roles(*roles):
	return patch("frappe.get_roles", return_value=list(roles))


class TestAccess(unittest.TestCase):
	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user("someone@example.com")

	def test_areas_by_role(self):
		cases = {
			("System Manager",): ALL,
			("Purchase Manager",): ALL,
			("Supplier Manager",): {"supplier-360", "supplier-portal"},
			("Supplier",): {"supplier-portal"},
			("Supplier", "Supplier Manager"): {"supplier-360", "supplier-portal"},
			("Employee",): set(),
		}
		for roles, expected in cases.items():
			with as_roles(*roles):
				self.assertEqual(set(access.get_access("someone@example.com")), expected, roles)
		self.assertEqual(set(access.get_access("Administrator")), ALL)
		self.assertEqual(access.get_access("Guest"), [])

	def test_endpoints_refuse_users_without_the_area(self):
		for roles in (("Supplier",), ("Employee",)):
			with as_roles(*roles):
				self.assertRaises(frappe.PermissionError, api.get_all_suppliers)
				self.assertRaises(frappe.PermissionError, api.get_avl_data)
		with as_roles("Supplier Manager"):
			self.assertRaises(frappe.PermissionError, api.get_avl_data)
			self.assertIn("total_count", api.get_all_suppliers())
			self.assertIsInstance(api.get_rfqs(), (list, dict))

	def test_current_user_reports_access(self):
		frappe.set_user("Administrator")
		self.assertEqual(set(api.get_current_supplier()["access"]), ALL)

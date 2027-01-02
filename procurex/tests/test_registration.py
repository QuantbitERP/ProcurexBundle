import unittest
from unittest.mock import patch

import frappe

from procurex import api, registration

EMAIL = "registration.test@example.com"
# GST checks and fields exist only where India Compliance is installed
HAS_GST = "india_compliance" in frappe.get_installed_apps()


def field(fieldname, fieldtype="Data", **kw):
	return frappe._dict({"fieldname": fieldname, "label": fieldname.title(), "fieldtype": fieldtype, "reqd": 1, **kw})


def meta_with(*fields):
	return frappe._dict(fields=list(fields))


class TestRegistration(unittest.TestCase):
	def setUp(self):
		# Nothing here may be committed, mailed or queued.
		for target in ("frappe.db.commit", "frappe.sendmail", "frappe.enqueue"):
			patcher = patch(target)
			patcher.start()
			self.addCleanup(patcher.stop)
		# Skip per-user notification setup, which is unrelated to registration.
		patcher = patch("frappe.core.doctype.user.user.create_notification_settings")
		patcher.start()
		self.addCleanup(patcher.stop)
		self.addCleanup(frappe.db.rollback)
		frappe.set_user("Administrator")

	def test_indian_states_without_india_compliance(self):
		with patch.object(registration, "_has_india_compliance", return_value=False):
			states = registration.get_states("India")
		self.assertIn("Maharashtra", states)
		self.assertIn("Jammu and Kashmir", states)
		self.assertTrue(all(state.isascii() for state in states))

	def extra(self, *fields):
		with patch("procurex.registration.frappe.get_meta", return_value=meta_with(*fields)):
			return registration.get_extra_supplier_fields()

	def test_states_follow_country(self):
		self.assertIn("Maharashtra", registration.get_states("India"))
		self.assertNotIn("Other Countries", registration.get_states("India"))
		self.assertIn("Dubai", " ".join(registration.get_states("United Arab Emirates")).replace("Dubayy", "Dubai"))
		self.assertEqual(registration.get_states(""), [])

	def test_extra_fields_only_cover_what_the_form_cannot_fill(self):
		out = self.extra(
			field("supplier_name"),
			field("has_default", default="x"),
			field("optional", reqd=0),
			field("msme_no"),
			field("tier", "Select", options="\nA\nB"),
			field("documents", "Table"),
			field("owner_user", "Link", options="User"),
		)
		self.assertEqual([f["fieldname"] for f in out["fields"]], ["msme_no", "tier"])
		self.assertEqual(out["fields"][1]["options"], ["A", "B"])
		self.assertEqual(out["unsupported"], ["Documents", "Owner_User"])

	def test_additional_details_are_required_and_filtered(self):
		fields = [{"fieldname": "tier", "label": "Tier", "fieldtype": "Select", "options": ["A", "B"], "reqd": True}]
		with patch.object(registration, "get_extra_supplier_fields", return_value={"fields": fields, "unsupported": []}):
			self.assertEqual(registration.clean_additional_details('{"tier": "A", "disabled": 1}'), {"tier": "A"})
			self.assertRaises(frappe.ValidationError, registration.clean_additional_details, "{}")
			self.assertRaises(frappe.ValidationError, registration.clean_additional_details, {"tier": "Z"})

	def msme(self):
		"""A conditional setup like a site would build in Customize Form."""
		custom = dict(reqd=0, is_custom_field=1, is_system_generated=0)
		return self.extra(
			field("plain_custom", **custom),
			field("is_msme", "Check", **custom),
			field("msme_section", "Section Break", reqd=0, depends_on="is_msme"),
			field("msme_category", "Select", options="\nMicro\nSmall", **{**custom, "mandatory_depends_on": "eval:doc.is_msme"}),
			field("udyam_no", **{**custom, "depends_on": "eval:doc.msme_category == 'Micro'",
				"mandatory_depends_on": "eval:doc.msme_category === 'Micro'"}),
			field("udyam_certificate", "Attach", **{**custom, "depends_on": "eval:doc.msme_category"}),
			field("standard_dependent", reqd=0, depends_on="eval:doc.supplier_type == 'Individual'"),
			field("app_dependent", **{**custom, "depends_on": "is_msme", "is_system_generated": 1}),
		)

	def test_conditional_fields_are_offered_with_their_rules(self):
		fields = {f["fieldname"]: f for f in self.msme()["fields"]}
		self.assertEqual(list(fields), ["is_msme", "msme_category", "udyam_no", "udyam_certificate"])
		self.assertFalse(fields["is_msme"]["reqd"])
		# The rule on the surrounding section applies to the field too
		self.assertEqual(fields["udyam_no"]["depends_on"], "eval:(!!doc.is_msme) && (doc.msme_category == 'Micro')")
		self.assertEqual(fields["udyam_no"]["section"], "Msme_Section")

	def clean(self, definition, values, **context):
		with patch.object(registration, "get_extra_supplier_fields", return_value=definition):
			return registration.clean_additional_details(values, context)

	def test_conditional_fields_are_required_only_when_they_apply(self):
		definition = self.msme()
		url = frappe.get_doc({"doctype": "File", "file_name": "udyam.txt", "content": "x", "is_private": 1}).insert().file_url
		# Not an MSME: nothing else is asked, and stale answers are dropped
		self.assertEqual(self.clean(definition, {"msme_category": "Micro", "udyam_no": "U-1"}), {"is_msme": 0})
		self.assertRaisesRegex(frappe.MandatoryError, "Msme_Category", self.clean, definition, {"is_msme": 1})
		self.assertRaisesRegex(frappe.MandatoryError, "Udyam_No", self.clean, definition, {"is_msme": 1, "msme_category": "Micro"})
		self.assertEqual(self.clean(definition, {"is_msme": 1, "msme_category": "Small", "udyam_no": "U-1"}),
			{"is_msme": 1, "msme_category": "Small"})
		full = {"is_msme": 1, "msme_category": "Micro", "udyam_no": "U-1", "udyam_certificate": url}
		self.assertEqual(self.clean(definition, full), full)
		self.assertRaises(frappe.ValidationError, self.clean, definition, {**full, "udyam_certificate": "/etc/passwd"})

	def test_conditions(self):
		doc = {"country": "India", "n": 2, "empty": ""}
		for expression, expected in (
			("country", True), ("empty", False),
			("eval:doc.country=='India' && doc.n > 1", True),
			("eval:doc.country !== \"India\" || !doc.empty", True),
			("eval:in_list(['India', 'Nepal'], doc.country)", True),
			("eval:['Nepal'].includes(doc.country)", False),
			("eval:!!doc.missing", False),
			("eval:doc.country == 'a && b'", False),
			# Rules the server cannot read are left to the browser
			("eval:frappe.user.has_role('X')", None),
			("eval:doc.items.length", None),
		):
			self.assertIs(registration.evaluate_condition(expression, doc), expected, expression)

	def test_location_and_tax_validation(self):
		check = registration.validate_location_and_tax
		india = dict(country="India", state="Maharashtra", pincode="400001", pan="ABCPE1234F", gstin="", gst_category="Unregistered")
		self.assertEqual(check(**india)["gst_category"], "Unregistered")
		bad_values = [{"state": "Texas"}, {"country": "Nowhere"}, {"pincode": ""}]
		if HAS_GST:
			bad_values += [{"pan": "123"}, {"gst_category": "Registered Regular"}]
		for bad in bad_values:
			self.assertRaises(frappe.ValidationError, check, **{**india, **bad})
		abroad = check(country="United Arab Emirates", state=registration.get_states("United Arab Emirates")[0],
			pincode="", pan="TRN-100", gstin="ignored", gst_category="Unregistered")
		self.assertEqual((abroad["gstin"], abroad["gst_category"]), ("", "Overseas"))

	def approve(self, **values):
		# The setup wizard creates this group; a freshly installed site has not run it
		if not frappe.db.exists("Supplier Group", "All Supplier Groups"):
			frappe.get_doc({"doctype": "Supplier Group", "supplier_group_name": "All Supplier Groups", "is_group": 1}).insert(
				ignore_permissions=True
			)
		if not frappe.db.exists("Address Template", {"is_default": 1}):
			frappe.get_doc({"doctype": "Address Template", "country": "India", "is_default": 1}).insert(ignore_permissions=True)
		doc = frappe.get_doc({
			"doctype": "Supplier Details", "email_address": EMAIL, "contact_no": "9876543210",
			"status": "Pending Approval",
		}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "User", "email": EMAIL, "first_name": "Reg", "send_welcome_email": 0}).insert(ignore_permissions=True)
		doc.update({"supplier_name": "Registration Test Co", "address_line1": "1 Lane", "city": "Mumbai",
			"state": "Maharashtra", "country": "India", "pincode": "400001", "tax_id": "ABCPE1234F", **values})
		doc.approve()
		return frappe.get_doc("Supplier", doc.supplier)

	def test_approve_copies_extra_fields_and_tax_details(self):
		fields = [{"fieldname": "website", "label": "Website", "fieldtype": "Data", "options": []}]
		with patch.object(registration, "get_extra_supplier_fields", return_value={"fields": fields, "unsupported": []}):
			supplier = self.approve(additional_details='{"website": "https://example.com"}', gst_category="Unregistered")
		self.assertEqual(supplier.website, "https://example.com")
		self.assertEqual((supplier.country, supplier.tax_id), ("India", "ABCPE1234F"))
		if HAS_GST:
			self.assertEqual((supplier.pan, supplier.gst_category), ("ABCPE1234F", "Unregistered"))

		# The approved supplier can load their profile, with or without India Compliance
		info = api.get_supplier_info(EMAIL, supplier.name)
		self.assertEqual((info["supplierName"], info["pan"]), ("Registration Test Co", "ABCPE1234F"))

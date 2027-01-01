"""Lookups and checks for the supplier registration form."""

import unicodedata

import frappe
import pycountry
from frappe import _
from frappe.utils import cint, flt

# Supplier fields that the registration form and approval already fill in.
HANDLED_FIELDS = {
	"naming_series", "supplier_name", "supplier_type", "supplier_group", "country",
	"pan", "tax_id", "gstin", "gst_category", "portal_users",
}
LAYOUT_FIELDS = {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Fold"}
INPUT_FIELDS = {
	"Data", "Phone", "Small Text", "Text", "Long Text", "Select", "Link",
	"Int", "Float", "Currency", "Percent", "Check", "Date",
}
# Self-registered users must not be able to list these records.
PRIVATE_DOCTYPES = {"User", "Employee", "Customer", "Supplier", "Contact", "Address", "Lead", "DocType"}
MAX_OPTIONS = 500


def _has_india_compliance():
	return "india_compliance" in frappe.get_installed_apps()


def _without_accents(text):
	return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


@frappe.whitelist()
def get_countries():
	return frappe.get_all("Country", pluck="name", order_by="name asc")


@frappe.whitelist()
def get_states(country=None):
	if not country:
		return []

	# India Compliance rejects any Indian state name outside its own list.
	if country == "India" and _has_india_compliance():
		from india_compliance.gst_india.constants import STATE_NUMBERS

		return sorted(s for s in STATE_NUMBERS if s != "Other Countries")

	code = frappe.db.get_value("Country", country, "code")
	if not code:
		return []

	subdivisions = pycountry.subdivisions.get(country_code=code.upper()) or []
	names = {s.name for s in subdivisions if not s.parent_code}

	# pycountry writes "Mahārāshtra"; Indian addresses and GST use the unaccented spelling.
	if country == "India":
		names = {_without_accents(name) for name in names}

	return sorted(names)


@frappe.whitelist()
def get_cities(country=None, state=None):
	"""City names already saved on addresses, offered as suggestions."""
	if not country:
		return []

	filters = {"country": country, "city": ["is", "set"]}
	if state:
		filters["state"] = state

	return frappe.get_all(
		"Address", filters=filters, pluck="city", distinct=True, order_by="city asc", limit=MAX_OPTIONS
	)


def _link_options(doctype):
	"""Names to choose from, or None if they cannot be offered on the form."""
	if not doctype or doctype in PRIVATE_DOCTYPES:
		return None

	meta = frappe.get_meta(doctype)
	filters = {}
	if meta.has_field("disabled"):
		filters["disabled"] = 0
	if meta.has_field("is_group"):
		filters["is_group"] = 0

	names = frappe.get_all(doctype, filters=filters, pluck="name", order_by="name asc", limit=MAX_OPTIONS + 1)
	return names if 0 < len(names) <= MAX_OPTIONS else None


@frappe.whitelist()
def get_extra_supplier_fields():
	"""Mandatory Supplier fields on this site that the form does not already cover.

	Read on every call, so customizations made after installation are picked up.
	"""
	fields, unsupported = [], []

	for df in frappe.get_meta("Supplier").fields:
		if (
			not df.get("reqd")
			or df.fieldname in HANDLED_FIELDS
			or df.fieldtype in LAYOUT_FIELDS
			or df.get("default")
			or df.get("fetch_from")
		):
			continue

		options = []
		if df.fieldtype == "Select":
			options = [o for o in (df.get("options") or "").split("\n") if o]
		elif df.fieldtype == "Link":
			options = _link_options(df.get("options"))

		if df.fieldtype not in INPUT_FIELDS or options is None or df.get("hidden") or df.get("read_only"):
			unsupported.append(_(df.label or df.fieldname))
			continue

		fields.append({
			"fieldname": df.fieldname,
			"label": _(df.label or df.fieldname),
			"fieldtype": df.fieldtype,
			"options": options,
		})

	return {"fields": fields, "unsupported": unsupported}


def clean_additional_details(values):
	"""Validate the extra answers and drop anything that was not asked for."""
	values = frappe.parse_json(values) if values else {}
	cleaned, missing = {}, []

	for df in get_extra_supplier_fields()["fields"]:
		value = values.get(df["fieldname"])
		if df["fieldtype"] in ("Int", "Check"):
			value = cint(value)
		elif df["fieldtype"] in ("Float", "Currency", "Percent"):
			value = flt(value) if value not in (None, "") else None
		elif isinstance(value, str):
			value = value.strip()

		if value in (None, "") or (df["fieldtype"] == "Check" and not value):
			missing.append(df["label"])
			continue

		if df["fieldtype"] in ("Select", "Link") and value not in df["options"]:
			frappe.throw(_("{0} is not a valid value for {1}.").format(value, df["label"]))

		cleaned[df["fieldname"]] = value

	if missing:
		frappe.throw(_("Please fill in: {0}").format(", ".join(missing)), frappe.MandatoryError)

	return cleaned


def validate_location_and_tax(country, state, pincode, pan, gstin, gst_category):
	"""Check at submission what would otherwise only fail at approval."""
	country = country or "India"
	if not frappe.db.exists("Country", country):
		frappe.throw(_("{0} is not a valid Country.").format(country))

	states = get_states(country)
	if states and state not in states:
		frappe.throw(_("Please select a valid State for {0}.").format(country))

	pan = (pan or "").strip()
	gstin = (gstin or "").strip().upper()

	if country != "India":
		return {"country": country, "pan": pan, "gstin": "", "gst_category": "Overseas"}

	if not (pincode or "").strip():
		frappe.throw(_("Pincode is required for Indian addresses."))

	pan = pan.upper()
	gst_category = gst_category or ("Registered Regular" if gstin else "Unregistered")
	if gst_category == "Unregistered":
		gstin = ""

	if _has_india_compliance():
		from india_compliance.gst_india.constants import STATE_NUMBERS
		from india_compliance.gst_india.utils import is_valid_pan, validate_gst_category, validate_gstin

		if pan and not is_valid_pan(pan):
			frappe.throw(_("Invalid PAN format"))

		gstin = validate_gstin(gstin) or ""
		validate_gst_category(gst_category, gstin)

		if gstin and int(gstin[:2]) != int(STATE_NUMBERS[state]):
			frappe.throw(_("GST No does not belong to the state {0}.").format(state))

	return {"country": country, "pan": pan, "gstin": gstin, "gst_category": gst_category}

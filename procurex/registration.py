"""Lookups and checks for the supplier registration form."""

import unicodedata

import re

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
	"Int", "Float", "Currency", "Percent", "Check", "Date", "Attach", "Attach Image",
}
# Self-registered users must not be able to list these records.
PRIVATE_DOCTYPES = {"User", "Employee", "Customer", "Supplier", "Contact", "Address", "Lead", "DocType"}
MAX_OPTIONS = 500
# The parts of a JavaScript condition that can also be read on the server
TOKEN = re.compile(
	r"""\s*(?:(?P<str>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")|(?P<num>\d+(?:\.\d+)?)|doc\.(?P<field>\w+)"""
	r"""|(?P<name>[A-Za-z_]\w*)|(?P<op>===|!==|==|!=|>=|<=|&&|\|\||!|>|<|\(|\)|\[|\]|,|;))"""
)
WORDS = {"true": "True", "false": "False", "null": "None", "undefined": "None", "in_list": "in_list"}
OPERATORS = {"===": "==", "!==": "!=", "&&": "and", "||": "or", ";": ""}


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


def _expression(raw):
	"""A depends_on value as a plain JavaScript expression."""
	raw = (raw or "").strip()
	if not raw or raw.startswith("fn:"):
		return ""
	if raw.startswith("eval:"):
		return raw[5:].strip().rstrip(";")
	return f"!!doc.{raw}"


def _join(*raw):
	parts = [part for part in map(_expression, raw) if part]
	if len(parts) > 1:
		parts = [f"({part})" for part in parts]
	return "eval:" + " && ".join(parts) if parts else ""


def _referenced(*expressions):
	return {name for e in expressions for name in re.findall(r"""\bdoc(?:\.|\[['"])(\w+)""", e or "")}


def evaluate_condition(expression, doc):
	"""True or False, or None for a rule only the browser can read."""
	code = _expression(expression)
	code = re.sub(r"(\[[^\[\]]*\])\.includes\(\s*(doc\.\w+)\s*\)", r"in_list(\1, \2)", code)
	values = {"in_list": lambda options, value: value in (options or [])}
	out, negations, position = [], 0, 0

	while position < len(code.rstrip()):
		match = TOKEN.match(code, position)
		if not match:
			return None
		position = match.end()
		kind, token = match.lastgroup, match.group(match.lastgroup)
		if token == "!":
			negations += 1
			continue
		if kind == "field":
			values[f"d_{token}"] = doc.get(token)
			token = f"d_{token}"
		elif kind == "name":
			if token not in WORDS:
				return None
			token = WORDS[token]
		elif kind == "op":
			token = OPERATORS.get(token, token)
		if negations:
			# In JavaScript "!" binds to the value next to it, before any comparison
			if kind == "field":
				token = "(" + "not (" * negations + token + ")" * negations + ")"
			else:
				out.extend(["not"] * negations)
			negations = 0
		out.append(token)

	try:
		return bool(frappe.safe_eval(" ".join(out), None, values))
	except Exception:
		return None


def _supplier_layout():
	"""Every Supplier field with its section and the rules that show and require it."""
	tab = tab_rule = section = section_rule = ""
	for df in frappe.get_meta("Supplier").fields:
		if df.fieldtype == "Tab Break":
			tab, tab_rule, section, section_rule = df.get("label") or "", df.get("depends_on"), "", ""
		elif df.fieldtype == "Section Break":
			section, section_rule = df.get("label") or "", df.get("depends_on")
		elif df.fieldtype not in LAYOUT_FIELDS:
			yield frappe._dict(
				df=df,
				section=_(section or tab) if (section or tab) else "",
				depends_on=_join(tab_rule, section_rule, df.get("depends_on")),
				mandatory_depends_on=_join(df.get("mandatory_depends_on")),
			)


def _fields_to_ask():
	"""Mandatory fields, this site's own conditional fields, and the fields their rules read."""
	layout = {
		row.df.fieldname: row
		for row in _supplier_layout()
		if row.df.fieldname not in HANDLED_FIELDS and not row.df.get("fetch_from")
	}
	wanted = []
	for name, row in layout.items():
		df = row.df
		mandatory = (df.get("reqd") or row.mandatory_depends_on) and not df.get("default")
		# Added through Customize Form, not by an installed app
		own_conditional = (
			df.get("is_custom_field")
			and not df.get("is_system_generated")
			and (row.depends_on or row.mandatory_depends_on)
			and not df.get("hidden")
			and not df.get("read_only")
		)
		if mandatory or own_conditional:
			wanted.append(name)

	for name in wanted:  # grows while iterating, so chains of rules are followed
		row = layout[name]
		for controller in _referenced(row.depends_on, row.mandatory_depends_on):
			if controller in layout and controller not in wanted:
				wanted.append(controller)

	return [row for name, row in layout.items() if name in wanted]


@frappe.whitelist()
def get_extra_supplier_fields():
	"""Supplier fields on this site that the form does not already cover.

	Read on every call, so customizations made after installation are picked up.
	"""
	fields, unsupported = [], []

	for row in _fields_to_ask():
		df = row.df
		options = []
		if df.fieldtype == "Select":
			options = [o for o in (df.get("options") or "").split("\n") if o]
		elif df.fieldtype == "Link":
			options = _link_options(df.get("options"))

		if df.fieldtype not in INPUT_FIELDS or options is None or df.get("hidden") or df.get("read_only"):
			if df.get("reqd"):
				unsupported.append(_(df.label or df.fieldname))
			continue

		fields.append({
			"fieldname": df.fieldname,
			"label": _(df.label or df.fieldname),
			"fieldtype": df.fieldtype,
			"options": options,
			"link_doctype": df.get("options") if df.fieldtype == "Link" else "",
			"section": row.section,
			"default": df.get("default") or "",
			"reqd": bool(df.get("reqd")),
			"depends_on": row.depends_on,
			"mandatory_depends_on": row.mandatory_depends_on,
		})

	return {"fields": fields, "unsupported": unsupported}


def clean_additional_details(values, context=None, owner=None):
	"""Validate the extra answers, applying the same show and require rules as the form."""
	values = frappe.parse_json(values) if values else {}
	fields = get_extra_supplier_fields()["fields"]
	answers = {}

	for df in fields:
		value = values.get(df["fieldname"])
		if isinstance(value, str):
			value = value.strip()
		if df["fieldtype"] == "Check":
			answers[df["fieldname"]] = cint(value)
		elif value not in (None, ""):
			if df["fieldtype"] == "Int":
				value = cint(value)
			elif df["fieldtype"] in ("Float", "Currency", "Percent"):
				value = flt(value)
			answers[df["fieldname"]] = value

	# A hidden answer must not keep the fields that depend on it visible
	doc = {**(context or {}), **answers}
	hidden = set()
	while True:
		newly = {
			df["fieldname"]
			for df in fields
			if df["fieldname"] not in hidden
			and df.get("depends_on")
			and evaluate_condition(df["depends_on"], doc) is False
		}
		if not newly:
			break
		hidden |= newly
		doc.update(dict.fromkeys(newly))

	cleaned, missing = {}, []
	for df in fields:
		name = df["fieldname"]
		if name in hidden:
			continue

		value = answers.get(name)
		shown = not df.get("depends_on") or evaluate_condition(df["depends_on"], doc) is True
		required = shown and bool(
			df.get("reqd")
			or (df.get("mandatory_depends_on") and evaluate_condition(df["mandatory_depends_on"], doc))
		)
		if required and (value in (None, "") or (df["fieldtype"] == "Check" and not value)):
			missing.append(df["label"])
		if value is None:
			continue

		if df["fieldtype"] in ("Select", "Link") and value not in df["options"]:
			frappe.throw(_("{0} is not a valid value for {1}.").format(value, df["label"]))
		if df["fieldtype"] in ("Attach", "Attach Image"):
			owners = [o for o in (owner, frappe.session.user) if o]
			if not frappe.db.exists("File", {"file_url": value, "owner": ["in", owners]}):
				frappe.throw(_("Please upload the file for {0} again.").format(df["label"]))

		cleaned[name] = value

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

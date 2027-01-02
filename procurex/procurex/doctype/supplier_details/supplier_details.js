// Copyright (c) 2026, Quantbit Technologies Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on('Supplier Details', {
	refresh: function(frm) {
		render_additional_details(frm);

		if (frm.doc.status === 'Pending Approval' || frm.doc.status === 'Draft') {
			frm.add_custom_button(__('Approve'), function() {
				frappe.confirm(__('Are you sure you want to approve this supplier? This will create a standard Supplier, Address, and Contact record.'), function() {
					frm.call('approve').then(r => {
						frappe.show_alert({message: __('Supplier approved successfully'), indicator: 'green'});
						frm.reload_doc();
					});
				});
			}).addClass('btn-primary');

			frm.add_custom_button(__('Reject'), function() {
				frappe.confirm(__('Are you sure you want to reject this supplier? This will disable their login.'), function() {
					frm.call('reject').then(r => {
						frappe.show_alert({message: __('Supplier rejected'), indicator: 'red'});
						frm.reload_doc();
					});
				});
			}).addClass('btn-danger');
		}

		if (frm.doc.status === 'Approved') {
			frm.add_custom_button(__('Suspend'), function() {
				frappe.confirm(__('Are you sure you want to suspend this supplier? This will disable their login.'), function() {
					frm.call('suspend').then(r => {
						frappe.show_alert({message: __('Supplier suspended'), indicator: 'orange'});
						frm.reload_doc();
					});
				});
			}).addClass('btn-danger');
		}
	}
});

// Shows the site's extra Supplier fields as ordinary inputs, stored together in "additional_details"
function render_additional_details(frm) {
	frappe.call('procurex.registration.get_extra_supplier_fields').then(({ message }) => {
		const wrapper = frm.fields_dict.additional_details_html.$wrapper.empty();
		const stored = JSON.parse(frm.doc.additional_details || '{}');
		const read_only = frm.doc.status === 'Approved' ? 1 : 0;
		const known = new Set(message.fields.map((df) => df.fieldname));
		const others = Object.keys(stored).filter((name) => !known.has(name)).map((name) => ({
			fieldname: name, label: frappe.unscrub(name), fieldtype: 'Data', section: __('Other Saved Values'), read_only: 1,
		}));
		const definitions = message.fields.concat(others);
		if (!definitions.length) {
			wrapper.html(`<p class="text-muted">${__('Supplier has no additional fields to fill on this site.')}</p>`);
			return;
		}

		let loading = true;
		const save = () => {
			if (loading) return;
			const values = group.get_values(true);
			const updated = Object.assign({}, stored);
			message.fields.forEach((df) => {
				const value = values[df.fieldname];
				if (value === undefined || value === null || value === '') delete updated[df.fieldname];
				else updated[df.fieldname] = value;
			});
			const json = JSON.stringify(updated, null, 2);
			if (json !== JSON.stringify(JSON.parse(frm.doc.additional_details || '{}'), null, 2)) {
				frm.set_value('additional_details', json);
			}
		};

		const fields = [];
		const sections = [...new Set(definitions.map((df) => df.section))];
		sections.forEach((section) => {
			const in_section = definitions.filter((df) => df.section === section);
			fields.push({ fieldtype: 'Section Break', label: section });
			in_section.forEach((df, i) => {
				if (i === Math.ceil(in_section.length / 2)) fields.push({ fieldtype: 'Column Break' });
				let options = df.link_doctype;
				if (df.fieldtype === 'Select') options = [''].concat(df.options).join('\n');
				fields.push({
					fieldname: df.fieldname,
					label: df.label,
					fieldtype: df.fieldtype,
					options,
					reqd: df.reqd ? 1 : 0,
					default: df.fieldname in stored ? undefined : df.default || undefined,
					depends_on: df.depends_on,
					mandatory_depends_on: df.mandatory_depends_on,
					read_only: df.read_only || read_only,
					change: save,
				});
			});
		});

		// Rules read the saved answers and the supplier's main fields from "doc"
		const doc = frm.doc;
		const context = {
			supplier_name: doc.supplier_name,
			supplier_type: doc.supplier_type,
			supplier_group: doc.supplier_group,
			country: doc.country,
			tax_id: doc.tax_id,
			pan: doc.country === 'India' ? doc.tax_id : '',
			gstin: doc.gstin,
			gst_category: doc.gst_category,
		};
		const group = new frappe.ui.FieldGroup({ fields, body: wrapper[0], doc: Object.assign(context, stored) });
		group.make();
		// Let the controls finish drawing before treating a change as the administrator's edit
		frappe.after_ajax(() => {
			group.refresh_dependency();
			loading = false;
		});
	});
}

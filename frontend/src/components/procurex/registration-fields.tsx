import { useEffect, useState } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { toast } from "sonner";
import { SearchableSelect } from "@/components/procurex/SearchableSelect";

export type ExtraField = {
  fieldname: string;
  label: string;
  fieldtype: string;
  options: string[];
  section: string;
  default: string;
  reqd: boolean;
  depends_on: string;
  mandatory_depends_on: string;
};

export type VisibleField = { field: ExtraField; value: string; required: boolean };

/** Reads a whitelisted procurex.registration method, falling back while loading or on error. */
export function useRegistrationData<T>(method: string, params: Record<string, string>, fallback: T): T {
  const query = new URLSearchParams(params).toString();
  const key = `${method}?${query}`;
  const [result, setResult] = useState<{ key: string; data: T } | null>(null);

  useEffect(() => {
    let active = true;
    fetch(`/api/method/procurex.registration.${key}`, { credentials: "include" })
      .then((res) => (res.ok ? res.json() : Promise.reject(res.status)))
      .then((body) => active && setResult({ key, data: body.message }))
      .catch((err) => console.error(`Could not load ${method}`, err));
    return () => {
      active = false;
    };
  }, [key, method]);

  // Never show the previous country's states or cities while the new ones load
  return result?.key === key ? result.data : fallback;
}

const NUMERIC = ["Int", "Float", "Currency", "Percent"];

/** Runs a show or require rule written by this site's administrator, as Desk does. */
function holds(expression: string, doc: Record<string, unknown>): boolean | null {
  if (!expression) return null;
  try {
    return Boolean(new Function("doc", `return (${expression.replace(/^eval:/, "")});`)(doc));
  } catch (err) {
    console.error(`Could not read the rule: ${expression}`, err);
    return null;
  }
}

/** The fields that apply to the answers so far, with their values and whether each is required. */
export function visibleFields(
  fields: ExtraField[],
  answers: Record<string, string>,
  context: Record<string, string>,
): VisibleField[] {
  const doc: Record<string, unknown> = { ...context };
  for (const f of fields) {
    const raw = answers[f.fieldname] ?? f.default;
    doc[f.fieldname] = f.fieldtype === "Check" || (NUMERIC.includes(f.fieldtype) && raw !== "") ? Number(raw) : raw;
  }

  // A hidden answer must not keep the fields that depend on it visible
  const hidden = new Set<string>();
  let changed = true;
  while (changed) {
    changed = false;
    for (const f of fields) {
      if (!hidden.has(f.fieldname) && holds(f.depends_on, doc) === false) {
        hidden.add(f.fieldname);
        doc[f.fieldname] = undefined;
        changed = true;
      }
    }
  }

  return fields
    .filter((f) => !hidden.has(f.fieldname))
    .map((field) => ({
      field,
      value: answers[field.fieldname] ?? field.default,
      required: field.reqd || holds(field.mandatory_depends_on, doc) === true,
    }));
}

async function uploadPrivateFile(file: File): Promise<string> {
  const body = new FormData();
  body.append("file", file, file.name);
  body.append("is_private", "1");
  const token = (window as { csrf_token?: string }).csrf_token;
  const res = await fetch("/api/method/upload_file", {
    method: "POST",
    credentials: "include",
    headers: token ? { "X-Frappe-CSRF-Token": token } : {},
    body,
  });
  if (!res.ok) throw new Error(`Upload failed with status ${res.status}`);
  return (await res.json()).message.file_url;
}

function AttachInput({ id, value, onChange }: { id: string; value: string; onChange: (value: string) => void }) {
  const [busy, setBusy] = useState(false);

  return (
    <div className="space-y-1">
      <Input
        id={id}
        type="file"
        accept=".pdf,.png,.jpg,.jpeg,.doc,.docx,.xls,.xlsx"
        disabled={busy}
        onChange={async (e) => {
          const file = e.target.files?.[0];
          if (!file) return;
          setBusy(true);
          onChange("");
          try {
            onChange(await uploadPrivateFile(file));
          } catch (err) {
            console.error(err);
            toast.error(`Could not upload ${file.name}. Use a PDF, image or Office document.`);
          } finally {
            setBusy(false);
          }
        }}
      />
      <p className="text-xs text-muted-foreground">
        {busy ? "Uploading..." : value ? `Uploaded: ${value.split("/").pop()}` : "PDF, image or Office document"}
      </p>
    </div>
  );
}

export function ExtraFieldInput({
  field,
  value,
  required,
  onChange,
}: {
  field: ExtraField;
  value: string;
  required: boolean;
  onChange: (value: string) => void;
}) {
  const id = `extra-${field.fieldname}`;
  const label = (
    <Label htmlFor={id}>
      {field.label} {required && <span className="text-destructive">*</span>}
    </Label>
  );

  if (field.fieldtype === "Check") {
    return (
      <div className="flex items-center gap-2">
        <Checkbox id={id} checked={value === "1"} onCheckedChange={(v) => onChange(v === true ? "1" : "")} />
        {label}
      </div>
    );
  }

  const isText = ["Small Text", "Text", "Long Text"].includes(field.fieldtype);

  return (
    <div className="space-y-1.5">
      {label}
      {field.fieldtype.startsWith("Attach") ? (
        <AttachInput id={id} value={value} onChange={onChange} />
      ) : field.fieldtype === "Select" || field.fieldtype === "Link" ? (
        <SearchableSelect id={id} value={value} options={field.options} placeholder={`Select ${field.label}`} onChange={onChange} />
      ) : isText ? (
        <Textarea id={id} required={required} value={value} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <Input
          id={id}
          required={required}
          type={field.fieldtype === "Date" ? "date" : NUMERIC.includes(field.fieldtype) ? "number" : "text"}
          step={NUMERIC.includes(field.fieldtype) && field.fieldtype !== "Int" ? "any" : undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </div>
  );
}

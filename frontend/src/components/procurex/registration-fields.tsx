import { useEffect, useState } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { SearchableSelect } from "@/components/procurex/SearchableSelect";

export type ExtraField = {
  fieldname: string;
  label: string;
  fieldtype: string;
  options: string[];
};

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

export function ExtraFieldInput({
  field,
  value,
  onChange,
}: {
  field: ExtraField;
  value: string;
  onChange: (value: string) => void;
}) {
  const id = `extra-${field.fieldname}`;
  const label = (
    <Label htmlFor={id}>
      {field.label} <span className="text-destructive">*</span>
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
      {field.fieldtype === "Select" || field.fieldtype === "Link" ? (
        <SearchableSelect id={id} value={value} options={field.options} placeholder={`Select ${field.label}`} onChange={onChange} />
      ) : isText ? (
        <Textarea id={id} required value={value} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <Input
          id={id}
          required
          type={field.fieldtype === "Date" ? "date" : NUMERIC.includes(field.fieldtype) ? "number" : "text"}
          step={NUMERIC.includes(field.fieldtype) && field.fieldtype !== "Int" ? "any" : undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </div>
  );
}

/** Page areas, matching procurex/access.py. */
export function areaFor(path: string): string {
  if (path === "/") return "supplier-360";
  return path.split("/")[1];
}

export function homeFor(access: string[] = []): "/" | "/supplier-portal" {
  return access.includes("supplier-360") ? "/" : "/supplier-portal";
}

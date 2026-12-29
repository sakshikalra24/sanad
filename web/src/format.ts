export function money(value: string | number | null, currency: string | null = "AED"): string {
  if (value === null) return "";
  const amount = Number(value);
  const digits = Number.isInteger(amount) ? 0 : 2;
  const shown = amount.toLocaleString("en", { minimumFractionDigits: digits, maximumFractionDigits: 2 });
  return `${currency ?? "AED"} ${shown}`;
}

export const figure = (value: string) =>
  Number(value).toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const quantity = (value: string) => Number(value).toLocaleString("en", { maximumFractionDigits: 4 });

export const day = (value: string) =>
  new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export const time = (value: string) =>
  new Date(value).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

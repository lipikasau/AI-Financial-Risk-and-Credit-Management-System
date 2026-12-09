export function formatINR(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Number(value) || 0);
}

export function formatINRCompact(value) {
  const num = Number(value) || 0;
  if (num >= 10_000_000) return `₹${(num / 10_000_000).toFixed(2)} Cr`;
  if (num >= 100_000) return `₹${(num / 100_000).toFixed(2)} L`;
  if (num >= 1_000) return `₹${(num / 1_000).toFixed(1)}k`;
  return `₹${num.toFixed(0)}`;
}

export function formatPct(value, decimals = 2) {
  return `${(Number(value) || 0).toFixed(decimals)}%`;
}

export function formatIST(isoValue) {
  if (!isoValue) return "N/A";
  let normalized = isoValue;
  if (typeof isoValue === "string") {
    const trimmed = isoValue.trim();
    // Treat naive SQLite/Python ISO timestamps without offset as UTC before converting to IST
    if (
      /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(trimmed) &&
      !/(Z|[+-]\d{2}:?\d{2})$/i.test(trimmed)
    ) {
      normalized = `${trimmed.replace(" ", "T")}Z`;
    }
  }
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return String(isoValue);
  const formatted = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  }).format(date);
  return `${formatted} IST`;
}

export function formatFeatureDisplayValue(feature, value) {
  if (value === null || value === undefined || value === "") return "N/A";
  if (["annual_income", "loan_amount", "existing_debt"].includes(feature)) {
    return formatINR(value);
  }
  if (feature === "debt_to_income_ratio") {
    return formatPct(Number(value) * 100, 2);
  }
  if (["employment_duration", "credit_history_length"].includes(feature)) {
    return `${Number(value).toFixed(1)} yrs`;
  }
  if (feature === "age") {
    return `${Math.round(Number(value))} yrs`;
  }
  if (["credit_score", "previous_defaults", "existing_loans_count"].includes(feature)) {
    return `${Math.round(Number(value))}`;
  }
  return String(value);
}

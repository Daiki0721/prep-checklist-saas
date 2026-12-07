// 金額・日時のフォーマット用ヘルパー
export function formatAmount(amountCents: number, currency: string): string {
  const code = (currency || "usd").toUpperCase();
  // 日本円などゼロ小数通貨はそのまま、USD等は100で割る
  const zeroDecimalCurrencies = new Set(["JPY", "KRW"]);
  const value = zeroDecimalCurrencies.has(code)
    ? amountCents
    : amountCents / 100;

  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency: code,
    }).format(value);
  } catch {
    return `${value} ${code}`;
  }
}
// ISO 8601形式の日時文字列をローカルタイムで表示する
export function formatDateTime(isoString: string | null): string {
  if (!isoString) return "—";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString();
}

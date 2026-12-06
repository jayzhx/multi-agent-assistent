export function bookingTotal(
  startValue: string,
  endValue: string,
  unitPrice: number,
): { duration: number; amount: number } | null {
  if (!startValue || !endValue || !Number.isFinite(unitPrice)) return null;
  const start = new Date(`${startValue}T00:00:00Z`);
  const end = new Date(`${endValue}T00:00:00Z`);
  if (
    Number.isNaN(start.getTime()) ||
    Number.isNaN(end.getTime()) ||
    startValue !== start.toISOString().slice(0, 10) ||
    endValue !== end.toISOString().slice(0, 10)
  ) return null;
  const duration = Math.round((end.getTime() - start.getTime()) / 86400000);
  return duration > 0 ? { duration, amount: unitPrice * duration } : null;
}

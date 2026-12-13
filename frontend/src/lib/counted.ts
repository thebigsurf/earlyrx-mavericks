/** What live (approved) orders added to an alert, from GET /api/counted/{alert_id}. */

export interface CountedLine {
  pin: string;
  sku_id: string;
  brand: string;
  units: number;
  unit: string;
  orders: number;
}

export interface Counted {
  alert_id: string;
  group: string;
  lines: CountedLine[];
  total_units: number;
}

/** "+5 ORS Sachet from today's approved orders, pin 400022". */
export function countedText(line: CountedLine): string {
  const n = Number.isInteger(line.units) ? String(line.units) : line.units.toFixed(1);
  return `+${n} ${line.brand} from today's approved orders, pin ${line.pin}`;
}

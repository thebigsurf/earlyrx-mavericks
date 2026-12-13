import { Download } from "lucide-react";
import { api } from "../../api";
import { buttonClass } from "../ui/Button";

/** Download an approved order as a CSV file the billing software can import. A file export: nothing is sent there. */
export function BillingExport({ orderId }: { orderId: string }) {
  return (
    <a href={api.orderExportUrl(orderId)} download className={buttonClass("secondary")}>
      <Download size={16} aria-hidden="true" />
      Download for billing (CSV)
    </a>
  );
}

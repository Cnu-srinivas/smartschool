/* Mirrors apps/backend/app/modules/payments/schemas.py and fees OfflineSubmissionRead */

export type GatewayProvider = "stripe" | "razorpay" | "paypal";

export interface Gateway {
  provider: GatewayProvider;
  display_name: string;
  is_enabled: boolean;
  is_configured: boolean;
  webhook_configured: boolean;
  mode: string;
  webhook_url: string;
  public_key: string | null;
}

export interface PaymentIntent {
  id: number;
  public_ref: string;
  student_id: number;
  student_name: string;
  admission_no: string;
  created_by_id: number;
  provider: GatewayProvider;
  amount: string;
  currency: string;
  status: "created" | "pending" | "succeeded" | "failed" | "expired";
  provider_order_id: string | null;
  provider_payment_id: string | null;
  fee_payment_id: number | null;
  receipt_no: string | null;
  failure_reason: string | null;
  expires_at: string;
  verified_at: string | null;
  last_checked_at: string | null;
  check_count: number;
  created_at: string;
}

export interface OfflineSubmission {
  id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  submitted_by_id: number;
  amount: string;
  requested_lines: { line_id: number; amount: string }[];
  paid_on: string;
  bank_from: string | null;
  bank_account_to: string | null;
  reference: string;
  note: string | null;
  slip_file_id: number;
  status: "pending" | "approved" | "rejected";
  reviewed_by_id: number | null;
  reviewed_at: string | null;
  review_note: string | null;
  payment_id: number | null;
  receipt_no: string | null;
  created_at: string;
}

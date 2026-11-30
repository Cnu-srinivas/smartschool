# 32 — Online Payment Gateways

> Paths are relative to `application/`, and `sql:NNNN` means `controllers/install/database.sql`. **No secrets are reproduced here.** Where credentials are hard-coded, only the file and line are given. The `payment_settings` table has no seed rows in the install SQL.
> I reviewed the code by reading it. I did not execute any of it. Behaviour that depends on runtime (for example a fatal error on a missing method) is marked **(inferred)**.
> Related docs: [30-module-fees.md](30-module-fees.md) (fee ledger, `amount_detail` JSON) and [31](31-module-income-expense-payroll.md) §3 (currency conversion).

---

## 1. Architecture at a glance

| Folder | Purpose | Base class and auth |
|---|---|---|
| `controllers/user/gateway/*.php` (24 gateways plus `Payment.php`) | A logged-in student or parent pays **student fees** (fee groups and transport). | `Studentgateway_Controller` (`core/MY_Controller.php:160-172`), which requires a student or parent login |
| `controllers/onlineadmission/*.php` (24 gateways plus `Checkout.php`) | A public applicant pays the **online admission form fee**. | `OnlineAdmission_Controller` (`core/MY_Controller.php:198-207`), with **no authentication** |
| `controllers/gateway_ins/*.php` (PayFast, PayHere, Skrill, Toyyibpay, 2Checkout, iHela) | **Server-to-server notification handlers** (IPN/ITN/status callbacks) for asynchronous gateways, plus a poller for iHela. They move a pending payment into the ledger or mark an admission paid. | `Front_Controller`, with **no authentication** |
| `controllers/Webhooks.php` | Meant to receive Instamojo webhooks. It is broken (§6). | `CI_Controller` |
| `libraries/` | `Paypal_payment.php` (Omnipay PayPal_Express), `Stripe_payment.php` (Omnipay Stripe charge), `Paytm_lib/`, `Midtrans_lib.php`, `Pesapal_lib.php`, `Billplz_lib.php`, `Walkingm_lib.php`, `Ccavenue_crypto.php` (AES for CCAvenue). **Unused**: `Paypal_lib.php`, `Twocheckout_payment.php`, `Paymongo.php`, `Mpesa_lib.php`. `Paymentgateway.php` is **not a payment library**: it only sends a registration e-mail and calls an undefined method. | |
| `third_party/omnipay/` | Composer vendor tree (Omnipay core, PayPal, Stripe) | |

**Routing.** `config/routes.php` has no gateway routes, so everything uses CodeIgniter's default mapping: `user/gateway/<gw>/<method>`, `onlineadmission/<gw>/<method>`, `gateway_ins/<gw>` and `webhooks/<method>`.

**CSRF.** CSRF protection is **globally off** (`config/config.php:444`, `csrf_protection = FALSE`). No POST endpoint, including the admin payment-settings forms, has CSRF protection.

**Only one gateway can be active at a time.** `Paymentsetting_model::getActiveMethod()` returns the row with `is_active='yes'` (`models/Paymentsetting_model.php:24-29`).

---

## 2. Admin configuration (`admin/paymentsettings`)

- `controllers/admin/Paymentsettings.php`:
  - `index()` (`:16-30`) checks `payment_methods:can_view` (`:18`) and renders one tab per gateway (`views/admin/payment_setting/paymentsettingList.php`).
  - Each gateway has an AJAX save method (for example `paypal` `:32`, `stripe` `:68`, …, `onepay` `:789`). Each one validates its fields and calls `Paymentsetting_model::add()` (`:31-79`), which upserts by `payment_type`.
  - `setting()` (`:873-905`) chooses the **active gateway** through `Paymentsetting_model::active()` (`:107-121`). That sets the chosen row to `is_active='yes'` and every other row to `'no'`; choosing `none` disables online payment.
  - `payment_gateway_config()` (`:827-871`) sets the **processing charge** (`charge_type` = `percentage` or `fix`, plus `charge_value`) on the active gateway.
- **Security:** `hasPrivilege` appears only once in the controller (`:18`). **Every save and activate endpoint lacks an RBAC check**, and with CSRF off, a staff member's browser can be made to change gateway credentials or switch the active gateway. Secrets are shown in plain-text inputs in the settings view.
- **Schema:** `payment_settings` (sql:2483-2503) has these columns: `payment_type`, `api_username`, `api_secret_key`, `salt`, `api_publishable_key`, `api_password`, `api_signature`, `api_email`, `paypal_demo`, `account_no`, `is_active`, `gateway_mode` (comment "0 Testing, 1 live"), `paytm_website`, `paytm_industrytype`, `charge_type`, `charge_value`.
  - **No code reads `gateway_mode` or `paypal_demo`.** Sandbox or live is hard-coded per gateway (§5.3).

---

## 3. Common flow: student fee payment

```
Student fees page (views/user/student/fees.php, getfees.php)
   │ POST fee ids (single: pay, multiple: grouppay)
   ▼
user/gateway/payment/pay | grouppay         (controllers/user/gateway/Payment.php)
   │ recompute balances from DB, compute discount & processing charge,
   │ store everything in session 'params', redirect by active payment_type
   ▼
user/gateway/<gw>/index                     render gateway page / create order
   │ (browser → gateway hosted page / JS widget)
   ▼
return / callback URL  ──────────────►  (async gateways) gateway_ins/<gw> IPN
   │ [verification varies — see §5]           │
   ▼                                          ▼
Studentfeemaster_model::fee_deposit_bulk   Gateway_ins_model::fee_deposit_bulk
   │ append entries to student_fees_deposite.amount_detail, insert student_applied_discounts
   ▼
mailsms('fee_submission') → redirect user/gateway/payment/successinvoice
   (async: redirect payment/paymentprocessing → mailsms('fee_processing'))
```

### 3.1 Initiate (`Payment.php`)

- **`grouppay()`** (`:31-380`):
  - The fee IDs come from POST: `row_counter[]`, `fee_category_N`, `trans_fee_id_N`, `fee_groups_feetype_id_N`, `student_fees_master_id_N` (`:36-53`).
  - **Balances and fines are recomputed on the server** from the DB. It sums existing JSON payments and applies fix, percentage or cumulative fines (`:56-129`).
  - `student_id` comes from the session (`:135`).
  - No discount is applied (`applied_fee_discount = 0`).
- **`pay()`** (`:382-833`), which handles a single fee line:
  - The balance is recomputed on the server.
  - **`student_id` comes from POST** (`:394`). The student record, e-mail and phone are loaded for that ID.
  - **The discount IDs `fee_discount_group[]` also come from POST** (`:443`). The discount amount is computed by `Studentfeemaster_model::get_discount_amount()` (`:558-568`; model `:662-670`), which:
    - does not check that the discount belongs to the student,
    - ignores `discount_limit` and `expire_date`,
    - **puts the IDs directly into an `IN (...)` clause, so it is SQL injectable**.
  - The chosen IDs are later written to `student_applied_discounts`.
- **No ownership check.** Neither method checks that the posted `student_fees_master_id` or `student_transport_fee_id` belongs to the logged-in student. `Studentfeemaster_model::studentDeposit()` concatenates those IDs into SQL (`models/Studentfeemaster_model.php:1049-1060`), another injection point reachable by a student.
- **Processing charge:** `charge_type='percentage'` gives `balance × charge_value / 100`; `'fix'` gives `charge_value` (`Payment.php:144-151`, `:570-577`). It is stored in the JSON entry as `gateway_processing_charge`.
- **Session `params`** (`:152-171`, `:590-613`) holds:
  - `key`: **the gateway secret key, copied into the session file**
  - `api_publishable_key`
  - `total`, `fine_amount_balance`, `applied_fee_discount`, `gateway_processing_charge`
  - `student_fees_master_array`: per line, the IDs, `amount_balance`, `fine_balance` and `applied_fee_discount`
  - `fee_discount_group`
  - contact details
- **Amount sent to the gateway:** normally `fine_amount_balance + total − applied_fee_discount + gateway_processing_charge`. It is converted to the student's display currency with `convertBaseAmountCurrencyFormat()`, and the student's currency code is sent. PayPal is the exception (§5).
- `pay1()` (`:835-1052`) is dead legacy code that redirects to a non-existent `students/<gw>` controller.

### 3.2 Record the deposit

- **Synchronous gateways** build one `amount_detail` entry per line from the **session** values, not from the gateway response. The fields are:
  - `amount = amount_balance`, `amount_fine = fine_balance`, `amount_discount`
  - `processing_charge_type`, `gateway_processing_charge`
  - `description = "<lang string> <transaction id>"`
  - `received_by = ''`, `payment_mode = 'Paypal' | 'Razorpay' | …`

  They then call `Studentfeemaster_model::fee_deposit_bulk($bulk_fees, $params['fee_discount_group'])` (`models/Studentfeemaster_model.php:502-589`, a transaction).
  - Example: `user/gateway/Paypal.php:125-150`.
  - Stripe (`Stripe.php:114,257`) and Billplz (`Billplz.php:108`) mistakenly pass the guardian phone as the discount argument. Stripe also hard-codes `amount_discount = 0`.
- **The transaction ID is stored only inside the free-text `description`.** There is **no unique transaction column and no duplicate check**, and **the session `params` are never cleared after success** (`unset_userdata('params')` is called only at the start of `Payment.php`). Any callback that can be re-submitted records the fee again.
- **Asynchronous gateways** (PayFast, PayHere, Skrill, Toyyibpay, 2Checkout):
  - Before redirecting, `index()` inserts a `gateway_ins` row (`Gateway_ins_model::add_gateway_ins`, `models/Gateway_ins_model.php:41-45`) with a `unique_id` order reference and `parameter_details` (a JSON copy of the request).
  - It writes pending rows to `student_fees_processing` (`fee_processing()`, `:82-100`).
  - The student admin view shows these as "processing" fees (`Studentfee::getProcessingfees`).
  - The `gateway_ins/<gw>` handler later copies them to `student_fees_deposite` (`Gateway_ins_model::fee_deposit_bulk`, `:102-140`), deletes the processing rows (`:67-71`), logs `gateway_ins_response` and updates `gateway_ins.payment_status`.
  - The browser return page (`success()`) only reads `gateway_ins.payment_status`.

### 3.3 Notifications and receipt

- **Success:** `mailsmsconf->mailsms('fee_submission', $obj_mail)` with `send_type='group'` (for example `Paypal.php:215-235`), then a redirect to `user/gateway/payment/successinvoice` (`Payment.php:1094-1102`). That page only renders `user/invoice`; the student prints the receipt from the fee page.
- **Async pending:** `payment/paymentprocessing` (`Payment.php:1066-1092`) sends `fee_processing`.
- **Failure:** `payment/paymentfailed` (`:1054-1064`).
- The `gateway_ins` handlers send **no** notifications.

---

## 4. Common flow: online admission fee

1. The applicant finishes the public form. The review page (`views/themes/*/pages/online_admission_review.php`) POSTs `admission_id` to `onlineadmission/checkout`.
2. `Checkout::index()` (`controllers/onlineadmission/Checkout.php:18-76`) saves the posted `admission_id` in the session as `reference` (`:21-23`) **without checking that it belongs to this visitor**; IDs are sequential. It then redirects to `onlineadmission/<active gateway>`.
3. The amount is computed on the server as `sch_settings.online_admission_amount` plus `Customlib::getGatewayProcessingFees()` (for example `onlineadmission/Paypal.php:16,41`). Instamojo and Midtrans leave out the processing fee.
4. Recording uses `Onlinestudent_model::paymentSuccess()` (`models/Onlinestudent_model.php:408-417`):
   - sets `online_admissions.paid_status` (1 = paid, 2 = pending) and `form_status=1`
   - inserts `online_admission_payment` (`online_admission_id`, `paid_amount`, `payment_mode`, `payment_type='online'`, `transaction_id`, `note`, `date`, processing-charge fields; sql:2462-2475)
   - Several controllers set `form_status=1` **before** payment is confirmed (Instamojo `pay()`, Midtrans `complete()`, Onepay `pay()`).
5. It sends `online_admission_fees_submission`, or `online_admission_fees_processing` for pending payments, and redirects to `onlineadmission/checkout/successinvoice/<reference>` (`Checkout.php:78-94`).
6. **Async gateways:**
   - `gateway_ins.module_type='online_admission'`.
   - The return page records `paid_status=2` (pending) unless the status is cancelled or failed, and does so **on every reload**, inserting duplicate payment rows (for example `onlineadmission/Payfast.php:107-129`).
   - The IPN handler calls `Gateway_ins_model::onlineAdmissionStatus()` (`:73-80`).

Because no login is involved, every forgeable callback in §5 lets **any internet user mark any application as paid**.

---

## 5. Gateway catalogue

Legend: **UA** = `controllers/user/gateway/X.php` (student fees), **OA** = `controllers/onlineadmission/X.php`, **INS** = `controllers/gateway_ins/X.php`.

### 5.1 Location, contexts, configuration, and callback URLs

| # | Gateway (`payment_type`) | Controllers / libraries | Contexts | `payment_settings` columns used (names only) | Callback / return URLs |
|---|---|---|---|---|---|
| 1 | PayPal (`paypal`) | UA, OA; `libraries/Paypal_payment.php` (Omnipay PayPal_Express) | Fees, Admission | `api_username`, `api_password`, `api_signature` | `user/gateway/paypal/getsuccesspayment` (return and cancel, `Paypal.php:76-77`); `onlineadmission/paypal/getsuccesspayment` |
| 2 | Stripe (`stripe`) | UA, OA; `libraries/Stripe_payment.php`; `backend/js/stripe-checkout.js` | Fees, Admission | `api_secret_key`, `api_publishable_key` | `user/gateway/stripe/complete` (form); JS calls `…/create_payment_intent`, `…/create_customer`, `…/insert_payment` |
| 3 | PayU (`payu`) | UA, OA | Fees, Admission | `api_secret_key` (merchant key), `salt` | `user/gateway/payu/success` (surl, furl and curl, `Payu.php:53-55`); `onlineadmission/payu/success` |
| 4 | CCAvenue (`ccavenue`) | UA, OA; `libraries/Ccavenue_crypto.php` | Fees, Admission | `api_secret_key` (merchant id), `salt` (working key), `api_publishable_key` (access code) | `user/gateway/ccavenue/success`, `/cancel` (`:39-40`); OA equivalents |
| 5 | Instamojo (`instamojo`) | UA, OA; `controllers/Webhooks.php` | Fees, Admission | `api_secret_key` (API key), `api_publishable_key` (auth token), `salt` | `user/gateway/instamojo/success`; webhook `webhooks/insta_webhook` (`Instamojo.php:66-68`); `onlineadmission/instamojo/complete` |
| 6 | Paystack (`paystack`) | UA, OA | Fees, Admission | `api_secret_key` | `user/gateway/paystack/verify_payment/<ref>` (`:62`); `onlineadmission/paystack/complete/<ref>` |
| 7 | Razorpay (`razorpay`) | UA, OA | Fees, Admission | `api_publishable_key` (key id), `api_secret_key` | `user/gateway/razorpay/callback` (`Razorpay.php:31`); `onlineadmission/razorpay/complete` |
| 8 | Paytm (`paytm`) | UA, OA; `libraries/Paytm_lib/` | Fees, Admission | `api_publishable_key` (MID), `api_secret_key` (merchant key), `paytm_website`, `paytm_industrytype` | `user/gateway/paytm/paytm_response` (`:52`); `onlineadmission/paytm/complete` |
| 9 | Midtrans (`midtrans`) | UA, OA; `libraries/Midtrans_lib.php` | Fees, Admission | `api_secret_key` (server key) | `user/gateway/midtrans/success` (POST `result_data` from Snap JS); `onlineadmission/midtrans/complete` |
| 10 | Pesapal (`pesapal`) | UA, OA; `libraries/Pesapal_lib.php`, `third_party/pesapal` | Fees, Admission | `api_publishable_key` (consumer key), `api_secret_key` (consumer secret) | `user/gateway/pesapal/pesapal_response` (`:69`); `onlineadmission/pesapal/complete` |
| 11 | Flutterwave (`flutterwave`) | UA, OA | Fees, Admission | `api_publishable_key`, `api_secret_key` | `user/gateway/flutterwave/success` (`:63`); `onlineadmission/flutterwave/complete` |
| 12 | iPay Africa (`ipayafrica`) | UA, OA | Fees, Admission | `api_publishable_key` (vendor id), `api_secret_key` (hash key) | `user/gateway/ipayafrica/success` (`:80`); `onlineadmission/ipayafrica/complete` |
| 13 | JazzCash (`jazzcash`) | UA, OA | Fees, Admission | `api_secret_key` (merchant id), `api_password` | `user/gateway/jazzcash/callback` (`:47`); `onlineadmission/jazzcash/complete` |
| 14 | Billplz (`billplz`) | UA, OA; `libraries/Billplz_lib.php` | Fees, Admission | `api_secret_key`, `api_email` | `user/gateway/billplz/callback` (`:48`); `onlineadmission/billplz/complete` |
| 15 | SSLCommerz (`sslcommerz`) | UA, OA | Fees, Admission | `api_publishable_key` (store id), `api_password` (store password) | `user/gateway/sslcommerz/success`, `/fail`, `/cancel` (`:43-45`) |
| 16 | WalkingM (`walkingm`) | UA, OA; `libraries/Walkingm_lib.php` | Fees, Admission | `api_publishable_key` (client id), `api_secret_key` (client secret) | `user/gateway/walkingm/success`, `/cancel` (`:47-48`) |
| 17 | Mollie (`mollie`) | UA, OA | Fees, Admission | `api_publishable_key` (holds the API key) | `user/gateway/mollie/success` (`:51`); `onlineadmission/mollie/complete` |
| 18 | Cashfree (`cashfree`) | UA, OA | Fees, Admission | `api_publishable_key` (app id), `api_secret_key` | `user/gateway/cashfree/success?order_id=…`; notify `webhooks/cashfree` (`:53,67`), **which doesn't exist** |
| 19 | PayFast (`payfast`) | UA, OA, **INS** | Fees, Admission | `api_publishable_key` (merchant id), `api_secret_key` (merchant key), `salt` (passphrase) | return `user/gateway/payfast/success`, cancel `/cancel`, **notify `gateway_ins/payfast`** (`:65-67`) |
| 20 | toyyibPay (`toyyibpay`) | UA, OA, **INS** | Fees, Admission | `api_secret_key`, `api_signature` (category code) | return `user/gateway/toyyibpay/success`, **callback `gateway_ins/toyyibpay`** (`:59-60`) |
| 21 | Skrill (`skrill`) | UA, OA, **INS** | Fees (the INS handler has no admission branch) | `api_email` (pay_to_email); `salt` is saved but unused | return `…/skrill/success`, cancel `/cancel`, **status `gateway_ins/skrill`** (`:69-71`) |
| 22 | PayHere (`payhere`) | UA, OA, **INS** | Fees, Admission | `api_publishable_key` (merchant id), `api_secret_key` (merchant secret) | return `…/payhere/success`, cancel `/cancel`, **notify `gateway_ins/payhere`** (`:51-53`) |
| 23 | OnePay (`onepay`, Vietnam) | UA, OA | Fees, Admission | `api_publishable_key` (vpc_Merchant), `salt` (vpc_AccessCode), `api_signature` (secure secret) | `user/gateway/onepay/success` (`:72`); `onlineadmission/onepay/complete` |
| 24 | 2Checkout (`twocheckout`) | UA, OA (stubs), **INS**; `libraries/Twocheckout_payment.php` (unused) | none that work | `api_publishable_key` (merchant code), `api_secret_key` | JS posts to `user/gateway/twocheckout/success` |
| 25 | iHela | **INS only** (`gateway_ins/Ihela.php`) | none: no initiating controller or admin form | `api_publishable_key`, `api_secret_key` | `gateway_ins/ihela` (unauthenticated poller) |
| 26 | M-Pesa | `libraries/Mpesa_lib.php` only | not wired | none; configuration is hard-coded in the library | — |
| 27 | PayMongo | `libraries/Paymongo.php` only | not wired | none; credentials are hard-coded | — |

### 5.2 Server-side verification: student fees (UA and INS)

Columns:
- **Sig**: the gateway signature or hash is verified.
- **S2S**: the app queries the gateway's API to confirm status.
- **Amt**: the paid amount is compared with the expected amount.
- **Replay**: the same transaction cannot be recorded twice.

**Verdict** is whether a user can get fees recorded without paying.

| Gateway | Sig | S2S | Amt | Replay | Verdict | Evidence |
|---|---|---|---|---|---|---|
| PayPal | n/a | ✅ Omnipay `completePurchase` (DoExpressCheckoutPayment) and `PAYMENTINFO_0_ACK=='Success'` | ⚠️ | ✅ PayPal refuses a second capture of the same token | **Verified** | `Paypal.php:112-118`. The capture amount (`fine+total`, `:93`) differs from the checkout amount (`fine+total−discount+charge`, `:60`), which can make capture fail when a discount or charge applies. Live mode is hard-coded: `setTestMode(FALSE)` in `libraries/Paypal_payment.php:29,40`. PayPal sends the **base** amount with the **school** currency (`:16`), unlike every other gateway. |
| Stripe | n/a | ⚠️ the charge is created on the server | ❌ **the amount comes from the client** | ❌ | **Under-payment possible** | `complete()` passes `$this->input->post()` to `Stripe_payment::payment()` (`Stripe.php:217-222`), which charges `$data['total']` (`libraries/Stripe_payment.php:28`). `total` is a hidden form field (`views/user/gateway/stripe/index.php:161`), and the full session balances are then recorded. The current Payment Element flow (`create_payment_intent`, `create_customer`, `insert_payment`, `Stripe.php:39-215`, called by `backend/js/stripe-checkout.js:57,86,138`) calls `PaymentIntent`, `AddCustomer` and `InsertTransaction`, **none of which exist in `Stripe_payment.php`**, so it would fatal-error (**inferred**). |
| PayU | ❌ reverse hash not checked | ❌ | ❌ | ❌ | **Forgeable** | `Payu.php:105-111` trusts POST `status=="success"` and checks only that POST `txnid` equals the session `txn_id`, which is visible in the page form. |
| CCAvenue | ✅ implicit (AES decrypt with the working key) | ❌ | ❌ | ❌ | **Replayable** | `Ccavenue.php:66-67`. `order_id` and amount are not matched to the session, so a captured `encResp` can be re-posted. Currency is hard-coded to INR (`:38`). |
| Instamojo | ❌ | ❌ | ❌ | ❌ | **Forgeable (GET)** | `Instamojo.php:97-100`: `if ($_GET['payment_status']=='Credit')`. The webhook is broken (§6). |
| Paystack | n/a | ✅ `GET /transaction/verify/<ref>`, status `success` | ❌ | ❌ | **Replayable / re-usable reference** | `Paystack.php:97-120`. `ref` comes from the URL and is not tied to the session, so any successful reference (including a cheap one) settles the session's full balance. TLS peer verification is disabled (`:70-71,104-105`). |
| Razorpay | ❌ `razorpay_signature` never checked | ❌ | ❌ | ❌ | **Forgeable (POST)** | `Razorpay.php:67-101` records from POST `razorpay_payment_id` alone. The order is created on the server (`:40-62`), but the order and payment are never verified. |
| Paytm | ✅ `verifychecksum_e` | ❌ | ❌ | ❌ | **Replayable** | `Paytm.php:75`. `ORDER_ID` and amount are not matched to the session. Staging URL hard-coded (`:57`); `Paytm_lib` forces TEST (line 11 overrides line 10, `libraries/Paytm_lib/Paytm_lib.php:10-11`). |
| Midtrans | ❌ | ❌ | ❌ | ❌ | **Forgeable (POST)** | `Midtrans.php:45-78` decodes the client's POST `result_data` and records the deposit with no status check. `Midtrans_lib` is in sandbox mode, but the view loads production Snap (**inferred**). |
| Pesapal | ✅ OAuth-signed status query | ✅ `querypaymentstatus` | ❌ | ❌ | **Replayable** | `Pesapal.php:106-160`. The reference and tracking ID come from GET and are not tied to the session. TLS verification is disabled (`:137`). |
| Flutterwave | n/a | ✅ `/v2/verify` | ✅ amount **and** currency | ❌ | **Verified** (functional bug) | `Flutterwave.php:126-156`. The success redirect tests an undefined `$inserted_id` (`:282`), so the user sees "failed" even though the payment was recorded. `print_r` of API errors (`:96-103`). TLS verification is disabled (`:137`). |
| iPay Africa | ❌ | ❌ | ❌ | ❌ | **Forgeable (GET)** | `Ipayafrica.php:98`: `if(!empty($_GET['status']))`. |
| JazzCash | ❌ | ❌ | ❌ | ❌ | **Forgeable (POST)** | `Jazzcash.php:91`: `$_POST['pp_ResponseCode']=='000'`. The request hash is computed in browser JS; the view uses sandbox URLs; currency is hard-coded to PKR. |
| Billplz | ❌ `x_signature` ignored | ❌ | ❌ | ❌ | **Forgeable (GET)** | `Billplz.php:78`: `$_GET['billplz']['paid']=='true'`. |
| SSLCommerz | ❌ `verify_sign` ignored | ❌ validation API not called | ❌ | ❌ | **Forgeable (POST)** | `Sslcommerz.php:100`: `$_POST['status']=='VALID'`. Sandbox URL (`:67`). `fail` and `cancel` redirect to the non-existent `students/payment/...`. |
| WalkingM | ❌ | ❌ | ❌ | ❌ | **Forgeable (query string)** | `Walkingm.php:65-68` base64-decodes `QUERY_STRING` and tests `$payment_responce->status=200`. That is an **assignment, so it is always true**. The app also collects the payer's WalkingM e-mail and password and posts them to WalkingM from the server (`Walkingm_lib.php:19-31`). |
| Mollie | n/a | ✅ `GET /v2/payments/<id>` using the ID stored in the session | ❌ | ❌ | **Verified, but replayable on reload** | `Mollie.php:96-115`. |
| Cashfree | n/a | ✅ `GET /pg/orders/<order_id>`, status `PAID` | ❌ | ❌ | **Replayable / re-usable order** | `Cashfree.php:114-129`. `order_id` comes from `$_GET` and is not tied to the session. `order_status="ACTIVE"` is an assignment (`:93`). The notify URL returns 404. |
| PayFast (INS) | ✅ MD5 signature with passphrase | ✅ `/eng/query/validate` | ✅ against the amount stored in `gateway_ins` | ⚠️ processing rows are deleted after posting | **Verified (best implementation)** | `gateway_ins/Payfast.php:138-197`. The source check uses `HTTP_REFERER`, which can be spoofed (`:138`). `SANDBOX_MODE` is hard-coded to `true` (`:23`); UA `testingMode=true` (`user/gateway/Payfast.php:120`). |
| toyyibPay (INS) | ❌ | ❌ | ❌ | ⚠️ | **Forgeable, no login needed** | `gateway_ins/Toyyibpay.php:14-22` trusts POST `status==1`, `order_id` and `refno`. |
| Skrill (INS) | ❌ `md5sig` ignored | ❌ | ❌ | ⚠️ | **Forgeable, no login needed** | `gateway_ins/Skrill.php:16-22` trusts POST `status==2` and `transaction_id`. |
| PayHere (INS) | ❌ computed but **ignored**: both branches set `$status=$status_code` | ❌ | ❌ | ⚠️ | **Forgeable, no login needed** | `gateway_ins/Payhere.php:24-36`. The secret is read from an undefined `$PayFast_details` (`:26`). The UA view posts to sandbox. |
| OnePay | ✅ HMAC-SHA256 of the `vpc_*` fields | ❌ | ❌ | ❌ | **Replayable** | `Onepay.php:99-133`. Test host `mtf.onepay.vn` and test order info are hard-coded. |
| 2Checkout | — | — | — | — | **Non-functional** | UA `pay()` creates no `gateway_ins` row; `success()` looks up gateway `'toyyibpay'` (`Twocheckout.php:58`, a copy-paste bug); the INS handler is a copy of Toyyibpay with no IPN hash check; OA `success()` is empty. |
| iHela (INS) | — | stub returns `true` | — | — | **Non-functional** | `Ihela.php:97` returns immediately; the deposit code is commented out (`:55-62`). Literal merchant credentials are at `:28-29` (not reproduced). |

**Summary:**
- **PayPal, Flutterwave and PayFast** verify properly on the server.
- **Mollie, Paystack, Cashfree, Pesapal, Paytm, CCAvenue and OnePay** do some verification but don't bind the gateway transaction to the order or check the amount, so they can be replayed or re-used.
- **Razorpay, Instamojo, Midtrans, iPay Africa, JazzCash, Billplz, SSLCommerz, WalkingM, PayU, toyyibPay, Skrill and PayHere** do **no effective verification**.
- **Stripe** charges an amount the client chooses.

### 5.3 Online admission (OA) differences

The OA controllers mostly mirror UA, with these differences:
- **PayU:** only needs `status=="success"` and a non-empty `txnid` (`onlineadmission/Payu.php:101-104`).
- **Stripe:** `complete()` overrides `total` on the server (`onlineadmission/Stripe.php:223`), which is safer than UA. Its PaymentIntent endpoints have the same missing-method problem.
- **Midtrans:** records with no status check (`onlineadmission/Midtrans.php:42-68`).
- **WalkingM:** records `payment_mode='billplz'`.
- **Sandbox and live URLs differ from UA:**
  - Cashfree OA uses sandbox (`:78,127`), while UA uses production.
  - SSLCommerz OA uses production (`:71`), while UA uses sandbox.
  - PayFast OA sets `testingMode=false`, but the shared ITN validates against sandbox. Live admission ITNs therefore probably fail validation and stay pending (**inferred**).
- **Twocheckout:** `success()` is empty (`:47-50`).
- **Async return pages:** they record a pending payment row on every reload, even when the `gateway_ins` row is missing (for example `onlineadmission/Payfast.php:107-129`).

### 5.4 Hard-coded environment modes

`payment_settings.gateway_mode` is ignored, so the environment is fixed in code:

| Gateway | Setting | Location |
|---|---|---|
| PayFast | `SANDBOX_MODE true`; UA `testingMode=true` | `gateway_ins/Payfast.php:23`; `user/gateway/Payfast.php:120` |
| Paytm | UA staging URL | `Paytm.php:57` |
| SSLCommerz | UA sandbox | `Sslcommerz.php:67` |
| OnePay | test host | UA `:79`, OA `:72` |
| PayHere | UA view posts to sandbox | view |
| JazzCash | sandbox | views |
| Cashfree | OA sandbox | OA controller |
| Midtrans | `isProduction` off | `Midtrans_lib.php` |

A school that switches to live keys will see some gateways fail and others silently process in test mode.

---

## 6. `controllers/Webhooks.php`

- **`insta_webhook()`** (`:13-41`) is meant to be Instamojo's webhook. `user/gateway/Instamojo.php:68` registers it as `webhooks/insta_webhook`.
  - It calls `$this->paymentsetting_model->insta_webhooksalt()` (`:14`). **That method doesn't exist anywhere in the codebase**, so the webhook fatal-errors (**inferred**).
  - Even if that call worked, the HMAC-SHA1 check (`:29-30`, compared with `==`) leads to **empty branches for both success and failure** (`:31-37`). It records nothing.
  - The PHP version test on `:22` is also wrong, although it only changes the sort function.
- **There is no `cashfree()` method**, so Cashfree's `notify_url` (`webhooks/cashfree`) returns 404.

Instamojo and Cashfree therefore rely only on the browser return, and Instamojo's return is unverified.

---

## 7. What the `gateway_ins` controllers are for

These are **inbound server-to-server notification endpoints** (IPN, ITN or callback) for the gateways that confirm payment asynchronously: PayFast, PayHere, Skrill, toyyibPay and (nominally) 2Checkout. iHela is a status **poller**.

Flow:
1. `user/gateway/<gw>/index` creates a `gateway_ins` row (`gateway_name`, `module_type` = `fees` or `online_admission`, `unique_id`, `parameter_details`; sql:1528-1538) and `student_fees_processing` rows.
2. The gateway POSTs to `gateway_ins/<gw>`. The handler looks up the row by `unique_id`:
   - **fees:** copy the processing rows to `student_fees_deposite` (`Gateway_ins_model::fee_deposit_bulk`) and delete them.
   - **online admission:** `onlineAdmissionStatus()` updates `paid_status`, deleting payment rows when the status is 0.
3. It logs to `gateway_ins_response` (sql:1546-1553: `gateway_ins_id`, `posted_data`, `response`) and updates `gateway_ins.payment_status`.

Problems:
- **No handler authenticates the caller.** Only PayFast verifies the signature, amount and server confirmation. Skrill, toyyibPay and 2Checkout accept any POST, and PayHere ignores its own hash check. Anyone who knows or guesses a pending `unique_id` (patterns like `time()` plus a small random number) can mark a fee or admission as paid.
- The `gateway_ins_response` insert uses an array key containing a **newline** (`'response\n        '`, for example `gateway_ins/Payfast.php:107-108`, and the same in the PayHere, Skrill, Toyyibpay and Twocheckout handlers). This probably causes an "unknown column" DB error. With `db_debug` on, that aborts before `payment_status` is updated, so return pages show "processing" forever (**inferred**).
- No notifications are sent.

---

## 8. Consolidated security findings (with severity)

| Sev | Finding | Where |
|---|---|---|
| **Critical** | Student-fee success callbacks can be forged by any logged-in student: Razorpay, Instamojo, Midtrans, iPay Africa, JazzCash, Billplz, SSLCommerz, WalkingM, PayU | §5.2 |
| **Critical** | Admission-fee callbacks can be forged **without login**, and `admission_id` is chosen by the client | `onlineadmission/Checkout.php:21-23`, §5.3 |
| **Critical** | Unauthenticated IPN handlers with no signature check: toyyibPay, Skrill, PayHere, 2Checkout | `controllers/gateway_ins/*` |
| **Critical** | Stripe charges a `total` supplied by the client but records the full balance | `user/gateway/Stripe.php:217-222`, `libraries/Stripe_payment.php:28` |
| High | The gateway transaction is never bound to the order and there is no duplicate-transaction check; session `params` are never cleared, so a real payment can be replayed | Paystack, Cashfree, Pesapal, CCAvenue, Paytm, OnePay, Mollie; `fee_deposit_bulk` |
| High | The paid amount is not compared with the expected amount, except in Flutterwave and PayFast | §5.2 |
| High | IDOR: `pay()` accepts `student_id`, fee IDs and discount IDs from POST; any student's fees and any discount can be used, and discount limit and expiry are ignored | `Payment.php:388-394,443,558-568` |
| High | SQL injection reachable by a student: `get_discount_amount` and `studentDeposit` | `models/Studentfeemaster_model.php:662-670, 1049-1060` |
| High | Payment-settings save and activate endpoints have no RBAC; CSRF is globally off | `admin/Paymentsettings.php` (only `:18` checks), `config/config.php:444` |
| Medium | Gateway secret copied into the session `params['key']`; secrets shown in plain text in the admin view | `Payment.php:153,591` |
| Medium | TLS peer verification disabled (Paystack, Flutterwave, Pesapal, `Paytm_lib`, `Mpesa_lib`) | see §5.2 rows |
| Medium | Hard-coded credentials (values not copied): `libraries/Mpesa_lib.php:9-19` (appear to be sandbox), `libraries/Paymongo.php:22-28` (also a literal test card, then `print_r`), `gateway_ins/Ihela.php:28-29` | — |
| Medium | Debug output: Flutterwave `print_r`; curl errors echoed (Razorpay `:54` then `die`, SSLCommerz, Mollie, Cashfree); `Billplz_lib` echoes the raw response | — |
| Medium | Sandbox and live mode hard-coded and inconsistent; `gateway_mode` column ignored | §5.4 |
| Low | Broken or dead code: Webhooks, iHela, 2Checkout, `Payment::pay1`, `Paymentgateway` library, `Stripe_payment` URLs pointing at `parent/payment/...` | — |

### Recommended minimum remediation

1. For every gateway, verify the signature **and** confirm the status server-to-server.
2. Match the order ID and amount against a server-side order record (reuse `gateway_ins` for **all** gateways, not just the async ones).
3. Add a unique `transaction_id` column to prevent duplicate recording, and clear the session `params` after posting.
4. Take the student ID from the session only, and check ownership of fee lines and discounts.
5. Add RBAC checks and CSRF protection to the admin payment settings.
6. Honour `gateway_mode` for sandbox or live.
7. Remove the unused libraries that contain hard-coded credentials.

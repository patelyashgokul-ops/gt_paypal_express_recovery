# PayPal Express Checkout Recovery

Golok Technology · Odoo 20 Community · OPL-1 · USD 119

Phase 01 tracks new native PayPal wallet redirects for one website quotation at its full price in the order currency. Use the existing PayPal onboarding and credentials. The addon never sends a recovery request.

## Setup

1. Install gt_paypal_express_recovery with the matching Community source and its native dependencies. Use a separate staging database first.
2. In the native PayPal provider form, a Settings administrator opens PayPal Recovery and enables tracking. An active provider, seller account ID and a supported checkout are required. Existing attempts are left untouched. Verification and notification preferences default on, capture defaults off. All automation is inactive.
3. Assign PayPal Recovery Viewer, Operator or Manager to internal users in the relevant companies. In Website → PayPal Recovery, open Recovery Workbench, Payment Exceptions or Recovery History. Managers can assign cases. Native source documents require their own permissions. Recovery History lists attempts and stays empty until operational functionality exists.
4. To stop tracking, clear Track wallet payments. Existing cases retain their original merchant, environment and financial snapshot. Reconnects and environment changes require separate review.

The recovery status is independent of the payment status. Check the native payment transaction for settlement and processing. No automatic retry, reconciliation, refund, token, card, partial payment, cart shortcut or subscription recovery is provided. Never treat a stored ID as proof of payment.

See [native integration and future coordination](docs/native-and-capture.md) for source evidence, policy and unresolved operational risks. Automated tests live in tests and use the native PayPal test helpers with the provider API mocked. Use a disposable database with demo data disabled. Run the module install or upgrade with --test-tags=/gt_paypal_express_recovery and --stop-after-init.

Support and demos at patelyash.gokul@gmail.com.

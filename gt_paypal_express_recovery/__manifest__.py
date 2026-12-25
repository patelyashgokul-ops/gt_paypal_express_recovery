{
    "name": "PayPal Express Checkout Recovery",
    "version": "20.0.1.0.0",
    "category": "Website/eCommerce",
    "summary": "Track native PayPal wallet orders and capture identities for website sales",
    "description": """
        Read-only monitoring for full website payments through native PayPal wallet checkout.
        Keeps the original order identity alongside capture evidence across processing.
        Automatic verification and recovery are inactive in this foundation version.
    """,
    "author": "Golok Technology",
    "support": "patelyash.gokul@gmail.com",
    "license": "OPL-1",
    "price": 119.0,
    "currency": "USD",
    "depends": ["payment", "payment_paypal", "sale", "website", "website_sale"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "views/recovery.xml",
        "views/native.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}

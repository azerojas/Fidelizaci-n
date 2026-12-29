import re

ROUTES: dict[str, dict[str, list[str]]] = {
    "c": {
        "identity": [
            "POST /auth/otp",
            "POST /auth/otp/verify",
            "GET /public/branches/{}",
            "GET /me",
            "POST /me/businesses",
            "GET /me/businesses/{}/branches",
            "PUT /me/consents/marketing",
            "PUT /me/consents/location",
            "POST /me/erase",
        ],
        "loyalty": [
            "GET /me/cards",
            "POST /me/cards",
            "GET /public/logos/{}",
            "POST /me/redemption-tokens",
            "GET /me/network",
            "POST /me/network-tokens",
        ],
        "payments": [
            "POST /me/payment-intents",
            "GET /me/payment-intents/{}",
            "POST /me/payment-claims",
        ],
        "booking": [
            "POST /me/catalog",
            "POST /me/slots",
            "GET /me/bookings",
            "POST /me/bookings",
            "POST /me/bookings/{}/cancel",
            "POST /me/waitlist",
        ],
        "engagement": [
            "GET /me/notices",
            "GET /me/reviews",
            "PUT /me/location",
            "DELETE /me/location",
            "POST /me/notices/read",
            "POST /me/push-subscriptions",
            "DELETE /me/push-subscriptions",
        ],
    },
    "b": {
        "identity": [
            "POST /auth/signup",
            "POST /auth/signup/complete",
            "POST /auth/login",
            "POST /auth/totp",
            "POST /auth/totp/recover",
            "POST /auth/password/forgot",
            "POST /auth/password/reset",
            "POST /auth/invitations/accept",
            "POST /auth/devices",
            "POST /auth/cashier",
            "POST /auth/cashier/activate",
            "GET /business",
            "GET /branches",
            "POST /branches",
            "POST /branches/{}/rotate-code",
            "GET /staff",
            "POST /staff",
            "POST /staff/{}/invitation",
            "POST /staff/{}/disable",
            "GET /devices",
            "POST /devices/enrollments",
            "POST /devices/{}/revoke",
            "POST /recovery-codes",
            "POST /customers/{}/whatsapp-link",
        ],
        "loyalty": [
            "GET /programs",
            "POST /programs",
            "PUT /programs/{}",
            "POST /programs/{}/rewards",
            "GET /programs/{}/rewards",
            "GET /card-logo",
            "PUT /card-logo",
            "DELETE /card-logo",
            "GET /public/logos/{}",
            "POST /redemptions",
            "GET /debts",
            "POST /debts/{}/resolve",
            "GET /network/agreements",
            "POST /network/agreements",
            "POST /network/agreements/{}/accept",
            "POST /network/agreements/{}/suspend",
            "POST /network/agreements/{}/settlements",
            "POST /network/redemptions",
        ],
        "payments": [
            "GET /payment-sources",
            "POST /payment-sources",
            "DELETE /payment-sources/{}",
            "GET /payment-settings",
            "PUT /payment-settings",
            "GET /payments",
            "GET /payers",
            "POST /payments/{}/confirm",
            "GET /payment-requests",
            "POST /payment-requests/{}/approve",
            "POST /payment-requests/{}/reject",
            "POST /payments/{}/refund",
        ],
        "booking": [
            "GET /services",
            "POST /services",
            "DELETE /services/{}",
            "GET /resources",
            "POST /resources",
            "DELETE /resources/{}",
            "PUT /resources/{}/openings",
            "GET /bookings",
            "POST /bookings/{}/complete",
            "POST /bookings/{}/no-show",
            "POST /bookings/{}/cancel",
            "GET /refund-cases",
        ],
        "engagement": [
            "GET /promotions",
            "POST /promotions",
            "POST /promotions/{}/cancel",
            "GET /promotions/{}/results",
            "GET /customers",
            "GET /insights",
            "GET /insights/customers",
            "GET /reviews",
            "PUT /reviews/{}",
            "DELETE /reviews/{}",
            "GET /nearby",
            "PUT /nearby/{}",
            "DELETE /nearby/{}",
        ],
    },
}
SESSION_ROUTES = {"/auth/otp/verify", "/auth/totp", "/auth/cashier", "/auth/cashier/activate"}
DEVICE_ROUTES = {"/auth/cashier", "/auth/cashier/activate"}

COMPILED = [
    (audience, method, re.compile(path.replace("{}", "[A-Za-z0-9-]{1,64}")), service)
    for audience, services in ROUTES.items()
    for service, entries in services.items()
    for method, path in (entry.split() for entry in entries)
]


def find_service(audience: str, method: str, path: str) -> str | None:
    for item_audience, item_method, pattern, service in COMPILED:
        if (item_audience, item_method) == (audience, method) and pattern.fullmatch(path):
            return service
    return None

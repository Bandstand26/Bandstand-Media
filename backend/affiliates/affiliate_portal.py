"""Invite-only affiliate reporting. No owner API or Stripe credentials."""
import logging
import os
from datetime import datetime

from affiliate_crm import CODE, PARTITION, PRODUCTS, db, key, reply, valid

DOMAIN = "https://bandstand-affiliates-950725739970.auth.us-east-2.amazoncognito.com"
INDEX = "SalesByPartner"
PAGE_LIMIT = 20
HISTORY_LIMIT = 100


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Unexpected report date")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Unexpected report timezone")
    return parsed.isoformat(timespec="seconds")


def report(code):
    partner = db().get_item(Key=key("PARTNER#", code), ConsistentRead=True).get("Item")
    if not partner:
        return reply(403, {"message": "Your affiliate account has not been linked."})
    totals = {product: {"sales": 0, "paid": 0, "unpaid": 0} for product in PRODUCTS}
    rows, cursor = [], None
    for _ in range(PAGE_LIMIT):
        args = {
            "IndexName": INDEX, "KeyConditionExpression": "#code = :code",
            "ExpressionAttributeValues": {":code": code},
            "ExpressionAttributeNames": {"#code": "code", "#product": "product",
                                         "#recorded": "recordedAt", "#payout": "payoutAt"},
            "ProjectionExpression": "#code, #product, #recorded, #payout",
            "Limit": 100,
        }
        if cursor:
            args["ExclusiveStartKey"] = cursor
        page = db().query(**args)
        for sale in page["Items"]:
            product = sale.get("product")
            if sale.get("code") != code or product not in PRODUCTS:
                raise ValueError("Unexpected affiliate record")
            recorded = timestamp(sale.get("recordedAt"))
            paid = timestamp(sale["payoutAt"]) if "payoutAt" in sale else None
            totals[product]["sales"] += 1
            totals[product]["paid" if paid else "unpaid"] += 1
            rows.append({"product": product, "recordedAt": recorded, "payoutAt": paid})
        cursor = page.get("LastEvaluatedKey")
        if not cursor:
            break
    if cursor:
        # Never display partial totals as complete.
        return reply(503, {"message": "The complete sales report is not available right now."})
    rows.sort(key=lambda item: datetime.fromisoformat(item["recordedAt"]), reverse=True)
    return reply(200, {"partner": {"name": partner["name"], "code": code},
                       "totals": totals, "sales": rows[:HISTORY_LIMIT], "nextCursor": None})


def handler(event, context):
    route = event.get("routeKey")
    client = os.environ.get("AFFILIATE_PORTAL_CLIENT")
    issuer = os.environ.get("AFFILIATE_PORTAL_ISSUER")
    if route == "GET /affiliate-portal-config":
        if not client:
            return reply(503, {"message": "Affiliate sign-in is not configured."})
        return reply(200, {"domain": DOMAIN, "clientId": client})
    if route != "GET /affiliate/me":
        return reply(404, {"message": "Not found."})
    jwt = (event.get("requestContext", {}).get("authorizer", {})
           .get("jwt", {}).get("claims", {}))
    code = jwt.get("custom:partner_code")
    if (not client or not issuer or jwt.get("aud") != client or jwt.get("iss") != issuer or
            jwt.get("token_use") != "id" or not valid(code, CODE)):
        return reply(403, {"message": "Affiliate sign-in is required."})
    # No request parameter, posted body, or public share URL selects a partner.
    try:
        return report(code)
    except Exception as exc:
        logging.getLogger(__name__).error("affiliate_portal report failed kind=%s", type(exc).__name__)
        return reply(503, {"message": "The complete sales report is not available right now."})

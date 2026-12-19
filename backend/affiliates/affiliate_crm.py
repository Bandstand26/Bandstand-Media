"""Private affiliate workspace; public outbound-click aggregates only."""
import base64
import json
import logging
import os
import re
import secrets
from datetime import datetime, timezone

CODE = re.compile(r"[A-Za-z0-9_-]{1,64}")
INVITE_EMAIL = re.compile(r"[a-z0-9][a-z0-9._+%'-]{0,63}@[a-z0-9-]+(?:\.[a-z0-9-]+)+")
PAYMENT = re.compile(r"pi_[A-Za-z0-9]{8,80}")
PRODUCTS = {"ecriture": "ecritureClicks", "podiumora": "podiumoraClicks"}
ORIGIN = "https://bandstandmedia.org"
PARTITION = "PROGRAM"
_table = None
_idp = None


def db():
    global _table
    if _table is None:
        import boto3
        from botocore.config import Config
        _table = boto3.resource("dynamodb", config=Config(
            connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 2}
        )).Table(os.environ["AFFILIATE_TABLE"])
    return _table


def reply(status, payload=None):
    return {"statusCode": status, "headers": {
        "content-type": "application/json", "cache-control": "private, no-store",
        "access-control-allow-origin": ORIGIN, "vary": "Origin",
    }, "body": "" if payload is None else json.dumps(payload)}


def valid(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def is_conflict(exc):
    return getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def key(prefix, value):
    return {"pk": PARTITION, "sk": prefix + value}


def value(obj, attr):
    return obj.get(attr) if isinstance(obj, dict) else None


def owner(event):
    jwt = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    sub = os.environ.get("AFFILIATE_OWNER_SUB")
    client = os.environ.get("AFFILIATE_CLIENT_ID")
    return bool(sub and client and jwt.get("sub") == sub and
                jwt.get("token_use") == "id" and jwt.get("aud") == client and
                str(jwt.get("email_verified", "")).lower() == "true")


def body(event):
    data = event.get("body") or ""
    if not isinstance(data, str) or len(data) > 3072:
        raise ValueError()
    if event.get("isBase64Encoded"):
        data = base64.b64decode(data, validate=True)
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError()
    return obj


def click(event):
    origin = next((v for k, v in (event.get("headers") or {}).items() if k.lower() == "origin"), None)
    if origin != ORIGIN:
        return reply(403, {"message": "Origin not allowed"})
    item = body(event)
    code, product = item.get("code"), item.get("product")
    if not valid(code, CODE) or not isinstance(product, str) or product not in PRODUCTS:
        raise ValueError()
    try:
        db().update_item(Key=key("PARTNER#", code),
                         UpdateExpression="ADD #counter :one",
                         ConditionExpression="attribute_exists(sk) AND active = :enabled",
                         ExpressionAttributeNames={"#counter": PRODUCTS[product]},
                         ExpressionAttributeValues={":one": 1, ":enabled": True})
    except Exception as exc:
        if not is_conflict(exc):
            raise
    # Never expose whether a partner code exists.
    return reply(204)


def list_workspace():
    records, cursor = [], None
    for _ in range(12):
        args = {"KeyConditionExpression": "pk = :p", "ExpressionAttributeValues": {":p": PARTITION},
                "ConsistentRead": True, "Limit": 100}
        if cursor:
            args["ExclusiveStartKey"] = cursor
        page = db().query(**args)
        records.extend(page["Items"])
        cursor = page.get("LastEvaluatedKey")
        if not cursor:
            break
    if cursor:
        return reply(503, {"message": "Workspace is too large for a complete report."})
    partners, sales = [], []
    for row in records:
        if row["sk"].startswith("PARTNER#"):
            partners.append(dict(code=row["sk"][8:], name=row["name"], active=row["active"],
                                 inviteStatus=row.get("inviteStatus", "not_sent"),
                                 clicks={p: int(row.get(field, 0)) for p, field in PRODUCTS.items()}))
        elif row["sk"].startswith("SALE#"):
            sales.append(dict(payment=row["sk"][5:], code=row["code"], product=row["product"],
                              recordedAt=row["recordedAt"], payoutAt=row.get("payoutAt")))
    partners.sort(key=lambda row: row["name"].casefold())
    sales.sort(key=lambda row: row["recordedAt"], reverse=True)
    return reply(200, {"partners": partners, "sales": sales})


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def idp():
    global _idp
    if _idp is None:
        import boto3
        from botocore.config import Config
        # An ambiguous result must be checked by the owner, not automatically retried.
        _idp = boto3.client("cognito-idp", config=Config(
            connect_timeout=2, read_timeout=5, retries={"total_max_attempts": 1}
        ))
    return _idp


def provider_error(exc):
    return getattr(exc, "response", {}).get("Error", {}).get("Code")


def invite(obj):
    code, raw = obj.get("code"), obj.get("email")
    if not valid(code, CODE) or not isinstance(raw, str) or obj.get("ownerConfirmed") is not True:
        raise ValueError()
    email = raw.strip().lower()
    if not 3 <= len(email) <= 254 or ".." in email or not INVITE_EMAIL.fullmatch(email):
        raise ValueError()
    pool = os.environ.get("AFFILIATE_INVITE_POOL_ID")
    if not pool:
        return reply(503, {"message": "Affiliate invitations are not configured."})
    partner_key = key("PARTNER#", code)
    table = db()
    partner = table.get_item(Key=partner_key, ConsistentRead=True).get("Item")
    if not partner or partner.get("active") is not True:
        return reply(409, {"code": "partner_inactive", "message": "Choose an active partner."})
    attempt = secrets.token_hex(16)
    try:
        table.update_item(Key=partner_key,
                          UpdateExpression="SET #state = :sending, inviteAttempt = :attempt",
                          ConditionExpression="attribute_exists(sk) AND active = :enabled AND attribute_not_exists(#state)",
                          ExpressionAttributeNames={"#state": "inviteStatus"},
                          ExpressionAttributeValues={":sending": "sending", ":enabled": True, ":attempt": attempt})
    except Exception as exc:
        if not is_conflict(exc):
            raise
        return reply(409, {"code":"invite_already_started",
                           "message":"An invite for this partner was already started. Check before retrying."})
    try:
        idp().admin_create_user(
            UserPoolId=pool, Username=email, DesiredDeliveryMediums=["EMAIL"], ForceAliasCreation=False,
            UserAttributes=[{"Name":"email","Value":email}, {"Name":"custom:partner_code","Value":code}],
        )
    except Exception as exc:
        if provider_error(exc) not in {"UsernameExistsException", "AliasExistsException"}:
            # Retain the lock: the user may have been created even if the response was lost.
            return reply(503, {"message": "Could not confirm the email. Check the affiliate user pool before retrying."})
        try:
            table.update_item(Key=partner_key,
                              UpdateExpression="REMOVE #state, inviteAttempt",
                              ConditionExpression="#state = :sending AND inviteAttempt = :attempt",
                              ExpressionAttributeNames={"#state": "inviteStatus"},
                              ExpressionAttributeValues={":sending": "sending", ":attempt": attempt})
        except Exception as unlock_error:
            logging.getLogger(__name__).error("affiliate invite duplicate lock review required kind=%s",
                                              type(unlock_error).__name__)
        return reply(409, {"code":"already_invited","message":"This email already has an affiliate account."})
    try:
        table.update_item(Key=partner_key,
                          UpdateExpression="SET #state = :submitted REMOVE inviteAttempt",
                          ConditionExpression="#state = :sending AND inviteAttempt = :attempt",
                          ExpressionAttributeNames={"#state": "inviteStatus"},
                          ExpressionAttributeValues={":sending": "sending", ":submitted": "submitted",
                                                     ":attempt": attempt})
    except Exception as exc:
        # The request was accepted even if the status write failed. The original
        # lock remains, so the same partner will not be invited again.
        logging.getLogger(__name__).error("affiliate invite status update failed kind=%s", type(exc).__name__)
    return reply(201, {"invited": True})


def write(obj):
    action = obj.get("action")
    if action == "invite":
        return invite(obj)
    if action == "partner":
        name = obj.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100 or any(ord(c) < 32 for c in name):
            raise ValueError()
        code = secrets.token_urlsafe(12)
        db().put_item(Item={**key("PARTNER#", code), "name": name.strip(), "active": True},
                      ConditionExpression="attribute_not_exists(sk)")
        return reply(201, {"code": code})
    if action == "status":
        code, enabled = obj.get("code"), obj.get("active")
        if not valid(code, CODE) or type(enabled) is not bool:
            raise ValueError()
        db().update_item(Key=key("PARTNER#", code), UpdateExpression="SET active = :enabled",
                         ConditionExpression="attribute_exists(sk)",
                         ExpressionAttributeValues={":enabled": enabled})
        return reply(200, {"saved": True})
    payment = obj.get("payment")
    if not valid(payment, PAYMENT):
        raise ValueError()
    if action == "sale":
        code, product = obj.get("code"), obj.get("product")
        if (not valid(code, CODE) or not isinstance(product, str) or product not in PRODUCTS or
                obj.get("ownerConfirmed") is not True):
            raise ValueError()
        if not db().get_item(Key=key("PARTNER#", code), ConsistentRead=True).get("Item"):
            return reply(400, {"message": "Choose an existing partner."})
        db().put_item(Item={**key("SALE#", payment), "code": code, "product": product, "recordedAt": now()},
                      ConditionExpression="attribute_not_exists(sk)")
        return reply(201, {"saved": True})
    if action == "payout":
        db().update_item(Key=key("SALE#", payment), UpdateExpression="SET payoutAt = :now",
                         ConditionExpression="attribute_exists(sk) AND attribute_not_exists(payoutAt)",
                         ExpressionAttributeValues={":now": now()})
        return reply(200, {"saved": True})
    raise ValueError()


def handler(event, context):
    route = value(event, "routeKey")
    if route not in ("GET /admin/affiliates", "POST /admin/affiliates", "POST /affiliate-click"):
        return reply(404, {"message": "Not found"})
    if route != "POST /affiliate-click" and not owner(event):
        return reply(403, {"message": "Owner access required"})
    try:
        if route == "POST /affiliate-click":
            return click(event)
        if route.startswith("GET "):
            return list_workspace()
        return write(body(event))
    except ValueError:
        return reply(400, {"message": "Check the fields and try again."})
    except Exception as exc:
        if is_conflict(exc):
            return reply(409, {"message": "Already recorded or no longer available. Refresh first."})
        logging.getLogger(__name__).error("affiliate_crm request failed route=%s kind=%s", route, type(exc).__name__)
        return reply(503, {"message": "Affiliate workspace is temporarily unavailable."})

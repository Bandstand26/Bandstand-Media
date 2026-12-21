import hashlib
import json
import os
import re
import time
import uuid
from decimal import Decimal
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ["TABLE_NAME"]

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)
PROGRAM_INTEREST_TABLE_NAME = os.getenv("PROGRAM_INTEREST_TABLE_NAME", "").strip()

SIGNUP_SOURCES = {"homepage_signup", "homepage_vendor_signup", "vendor_page_signup"}
SIGNUP_ROLES = {
    "Band Director", "Auxiliary Coach", "Creator / Media Team", "Vendor",
    "Record Label", "Band Member", "Alumni / Fan", "Other",
}
VENDOR_SOURCES = {"homepage_vendor_signup", "vendor_page_signup", "vendor_questionnaire"}
LEGACY_SOURCE = "BandStand Media website"
SUBSCRIBER_DETAILS = (
    "businessName", "contactName", "phone", "city", "state", "businessType",
    "website", "eventsInterestedIn", "menuDescription", "setupNotes",
)
VENDOR_QUESTIONNAIRE_DETAILS = (
    "businessName", "contactName", "industry", "industryOther", "city", "state",
    "website", "businessDescription", "eventsInterestedIn", "setupNotes",
)
VENDOR_INDUSTRIES = {
    "Apparel & merchandise", "Food & beverage", "Instruments & music supplies",
    "Education & college recruitment", "Media & technology", "Travel & transportation",
    "Professional services", "Community & nonprofit", "Retail & specialty goods", "Other",
}
VENDOR_OPPORTUNITIES = {
    "Battle of the Bands booth", "College fair exhibit", "Food vendor space",
    "Event sponsorship", "Digital advertising", "Not sure yet",
}
MUSIC_EXCHANGE_TYPE = "music_exchange_interest_v1"
MUSIC_EXCHANGE_SOURCE = "music_exchange_interest"
MUSIC_EXCHANGE_ROLES = {"Record label", "Independent artist", "DJ", "Producer / beatmaker",
                        "Songwriter / composer", "Publisher / rights holder", "Artist manager",
                        "Other music professional"}
MUSIC_EXCHANGE_FIELDS = ("contactName", "profileName", "role", "website", "notes")
DISTRICT_QUOTE_TYPE = "district_quote_v1"
DISTRICT_QUOTE_SOURCE = "district_quote"
DISTRICT_QUOTE_FIELDS = ("districtName", "contactName", "region", "product", "schoolCount",
                         "notes", "referralCode")
PROGRAM_DETAILS = (
    "name", "email", "phone", "role", "school", "schoolLevel", "city", "state",
    "programName", "programSize", "interests", "notes",
)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ALLOWED_BUSINESS_TYPES = {
    "Food truck",
    "Food trailer",
    "Restaurant",
    "Caterer",
    "Tent or booth vendor",
    "Dessert or specialty food",
    "Beverage vendor",
    "Other",
}
ALLOWED_EVENT_INTERESTS = {
    "Battle of the Bands",
    "College fairs",
    "High school band events",
    "College band events",
    "Other marching arts events",
}


def response(status, message=None):
    result = {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "POST,OPTIONS",
            "Access-Control-Allow-Headers": "content-type",
        },
    }

    if message is not None:
        result["body"] = json.dumps({"message": message})

    return result


def clean_text(value, field, max_length, required=False):
    value = str(value or "").strip()
    if required and not value:
        raise ValueError(f"Please provide {field}.")
    if len(value) > max_length:
        raise ValueError(f"{field} is too long.")
    return value


def save_food_vendor_inquiry(body):
    business_name = clean_text(body.get("businessName"), "your business name", 120, True)
    contact_name = clean_text(body.get("contactName"), "your contact name", 100, True)
    email = clean_text(body.get("email"), "a valid contact email", 254, True).lower()
    phone = clean_text(body.get("phone"), "phone number", 30)
    city = clean_text(body.get("city"), "business city", 80, True)
    state = clean_text(body.get("state"), "business state", 40, True)
    business_type = clean_text(body.get("businessType"), "business type", 50, True)
    website = clean_text(body.get("website"), "website or social link", 300)
    menu_description = clean_text(body.get("menuDescription"), "menu description", 1200)
    setup_notes = clean_text(body.get("setupNotes"), "setup requirements", 1200)

    if not EMAIL_REGEX.match(email):
        raise ValueError("Please enter a valid email address.")
    if business_type not in ALLOWED_BUSINESS_TYPES:
        raise ValueError("Please select a valid food business type.")

    raw_events = body.get("eventsInterestedIn") or []
    if not isinstance(raw_events, list):
        raise ValueError("Please select event interests using the provided options.")
    events = sorted({str(item) for item in raw_events if str(item) in ALLOWED_EVENT_INTERESTS})

    if body.get("consent") is not True:
        raise ValueError("Please provide consent before submitting your inquiry.")

    inquiry_id = str(uuid.uuid4())
    table.put_item(
        Item={
            # Existing table partition key is email. Prefixing a unique key
            # preserves multiple inquiries and existing mailing-list records.
            "email": f"food-vendor#{inquiry_id}",
            "recordType": "food_vendor_inquiry",
            "contactEmail": email,
            "businessName": business_name,
            "contactName": contact_name,
            "phone": phone,
            "city": city,
            "state": state,
            "businessType": business_type,
            "website": website,
            "eventsInterestedIn": events,
            "menuDescription": menu_description,
            "setupNotes": setup_notes,
            "consent": True,
            "consentRecordedAt": int(time.time()),
            "createdAt": int(time.time()),
            "source": "BandStand Media food vendor inquiry form",
        },
        ConditionExpression="attribute_not_exists(email)",
    )


def save_vendor_questionnaire(body):
    answers = body.get("answers")
    if not isinstance(answers, dict) or body.get("consent") is not True:
        raise ValueError("Complete the questionnaire and provide consent before submitting.")
    request_id = body.get("submissionId")
    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", request_id):
        raise ValueError("Invalid submission ID. Reload the page and try again.")

    def field(name, label, limit, required=False):
        value = answers.get(name)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"Please provide text for {label}.")
        return clean_text(value, label, limit, required)

    email = field("email", "your business email", 254, True).lower()
    if not EMAIL_REGEX.fullmatch(email):
        raise ValueError("Please enter a valid business email address.")
    industry = field("industry", "your industry", 60, True)
    if industry not in VENDOR_INDUSTRIES:
        raise ValueError("Please select an industry from the list.")
    opportunities = answers.get("eventsInterestedIn")
    if (not isinstance(opportunities, list) or not opportunities or len(opportunities) > len(VENDOR_OPPORTUNITIES)
            or any(not isinstance(entry, str) or entry not in VENDOR_OPPORTUNITIES for entry in opportunities)):
        raise ValueError("Please select at least one opportunity from the list.")
    key_suffix = hashlib.sha256(f"{email}:{request_id}".encode()).hexdigest()
    now = int(time.time())
    item = {
        "email": f"vendor-questionnaire#{key_suffix}",
        "recordType": "vendor_signup", "formSource": "vendor_questionnaire",
        "source": LEGACY_SOURCE, "role": "Vendor",
        "contactEmail": email,
        "businessName": field("businessName", "your business name", 120, True),
        "contactName": field("contactName", "your name", 100, True),
        "industry": industry,
        "industryOther": field("industryOther", "your industry description", 80, True) if industry == "Other" else "",
        "city": field("city", "your business city", 80, True),
        "state": field("state", "your state or region", 60, True),
        "website": field("website", "your website or social link", 300),
        "businessDescription": field("businessDescription", "your products or services", 600, True),
        "eventsInterestedIn": list(dict.fromkeys(opportunities)),
        "setupNotes": field("setupNotes", "your booth or setup notes", 400),
        "consent": True, "consentRecordedAt": now, "createdAt": now,
    }
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        return False
    return True


def decimal_json_default(value):
    """Convert DynamoDB Decimal values into JSON-safe numeric values."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    raise TypeError("Object of type %s is not JSON serializable" % type(value).__name__)


def admin_email_from_event(event):
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    email = str(claims.get("email", "")).strip().lower()
    verified = str(claims.get("email_verified", "")).lower() == "true"
    if email != "fansb2270@gmail.com" or not verified:
        return None
    return email


def scan_records(source_table, fields, **kwargs):
    # DynamoDB rejects repeated paths in a projection, even with different aliases.
    keys = {f"#f{i}": key for i, key in enumerate(dict.fromkeys(fields))}
    query = {
        "Limit": 250, "ProjectionExpression": ", ".join(keys),
        "ExpressionAttributeNames": keys, **kwargs,
    }
    while True:
        result = source_table.scan(**query)
        yield from result.get("Items", [])
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            return
        query["ExclusiveStartKey"] = last_key


def submission_record(source, record_id, created_at, answers, vendor_key=None, status=None):
    result = {
        "formSource": source,
        "submissionId": str(record_id),
        "createdAt": created_at,
        "answers": {key: value for key, value in answers.items() if value not in (None, "", [])},
    }
    if vendor_key:
        result.update(vendorKey=vendor_key, status=status or "New")
    return result


def save_music_exchange(body):
    answers = body.get("answers")
    if not isinstance(answers, dict) or body.get("consent") is not True:
        raise ValueError("Enter your information and agree to be contacted about Music Exchange.")

    def read(field, label, limit, required=False):
        value = answers.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"Please enter {label}.")
        return clean_text(value, label, limit, required)

    email = read("email", "a valid email address", 254, True).lower()
    if not EMAIL_REGEX.fullmatch(email):
        raise ValueError("Please enter a valid email address.")
    role = read("role", "your music role", 60, True)
    if role not in MUSIC_EXCHANGE_ROLES:
        raise ValueError("Please select a listed music role.")
    website = read("website", "your public music link", 600)
    if website and not re.fullmatch(r"https?://[^/\s?#@]+(?:[/?#][^\s]*)?", website, re.I):
        raise ValueError("Enter a public link beginning with https:// or http://.")
    item = {
        "email": "music-exchange#" + hashlib.sha256(email.encode()).hexdigest(),
        "contactEmail": email,
        "contactName": read("contactName", "your contact name", 100, True),
        "profileName": read("profileName", "your label, artist or project name", 120, True),
        "role": role, "website": website, "notes": read("notes", "your note", 500),
        "recordType": MUSIC_EXCHANGE_SOURCE, "formSource": MUSIC_EXCHANGE_SOURCE,
        "createdAt": int(time.time()), "contactConsent": True,
        "contactConsentTextVersion": MUSIC_EXCHANGE_TYPE,
    }
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
        return True
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        return False


def save_district_quote(body):
    answers = body.get("answers")
    if not isinstance(answers, dict) or body.get("consent") is not True:
        raise ValueError("Enter your information and agree to be contacted about the district quote.")
    request_id = body.get("requestId")
    if not isinstance(request_id, str) or not re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", request_id
    ):
        raise ValueError("Reload the page and try submitting the district quote request again.")

    def read(field, label, limit, required=False):
        value = answers.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"Please enter {label}.")
        return clean_text(value, label, limit, required)

    email = read("email", "your work email", 254, True).lower()
    if not EMAIL_REGEX.fullmatch(email):
        raise ValueError("Please enter a valid work email address.")
    product = read("product", "the product you're interested in", 40, True)
    if product not in {"Écriture", "Podiumora", "Both", "Not sure yet"}:
        raise ValueError("Please select one of the product options.")
    count = read("schoolCount", "the estimated number of schools", 5)
    if count and (not re.fullmatch(r"[0-9]{1,5}", count) or not 1 <= int(count) <= 10000):
        raise ValueError("Enter a whole number of schools between 1 and 10,000, or leave it blank.")
    ref = read("referralCode", "the referral code", 64)
    if ref and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ref):
        raise ValueError("This referral link is invalid.")
    info = {
        "contactEmail": email,
        "contactName": read("contactName", "your name", 100, True),
        "districtName": read("districtName", "your school district name", 150, True),
        "region": read("region", "your state or region", 80, True),
        "product": product, "schoolCount": str(int(count)) if count else "",
        "notes": read("notes", "your purchasing notes", 750),
        "referralCode": ref,
    }
    fingerprint = hashlib.sha256(
        json.dumps([request_id, info], sort_keys=True).encode()
    ).hexdigest()
    item = {
        **info, "email": "district-quote#" + fingerprint,
        "recordType": DISTRICT_QUOTE_SOURCE, "formSource": DISTRICT_QUOTE_SOURCE,
        "createdAt": int(time.time()), "contactConsent": True,
        "contactConsentTextVersion": DISTRICT_QUOTE_TYPE,
    }
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise


def admin_submissions():
    fields = (*dict.fromkeys((*SUBSCRIBER_DETAILS, *VENDOR_QUESTIONNAIRE_DETAILS, *MUSIC_EXCHANGE_FIELDS, *DISTRICT_QUOTE_FIELDS)), "email", "contactEmail", "createdAt",
              "recordType", "source", "formSource", "role", "leadStatus")
    records = []
    for item in scan_records(table, fields):
        kind, source = item.get("recordType"), item.get("formSource")
        key = item.get("email")
        if kind == "food_vendor_inquiry":
            answers = {field: item.get(field) for field in SUBSCRIBER_DETAILS}
            answers["email"] = item.get("contactEmail")
            vendor_key = key
            source = "food_vendor_inquiry"
        elif not kind and item.get("source") == LEGACY_SOURCE:
            answers = {"email": key}
            vendor_key = None
            source = "unknown"
        elif kind == DISTRICT_QUOTE_SOURCE and source == DISTRICT_QUOTE_SOURCE:
            answers = {field: item.get(field) for field in DISTRICT_QUOTE_FIELDS}
            answers["email"] = item.get("contactEmail")
            vendor_key = None
        elif kind == MUSIC_EXCHANGE_SOURCE and source == MUSIC_EXCHANGE_SOURCE:
            answers = {field: item.get(field) for field in MUSIC_EXCHANGE_FIELDS}
            answers["email"] = item.get("contactEmail")
            vendor_key = None
        elif kind == "vendor_signup" and source == "vendor_questionnaire":
            answers = {field: item.get(field) for field in VENDOR_QUESTIONNAIRE_DETAILS}
            answers.update(email=item.get("contactEmail"), role=item.get("role"))
            vendor_key = key
        elif (kind == "vendor_signup" and source in VENDOR_SOURCES) or (
            kind == "newsletter_signup" and source == "homepage_signup"
        ):
            answers = {"email": item.get("contactEmail"), "role": item.get("role")}
            vendor_key = key if kind == "vendor_signup" else None
        else:
            continue
        records.append(submission_record(source, key, item.get("createdAt"), answers,
                                         vendor_key, item.get("leadStatus")))
    program_available = False
    if PROGRAM_INTEREST_TABLE_NAME:
        try:
            program_table = dynamodb.Table(PROGRAM_INTEREST_TABLE_NAME)
            program_records = [
                submission_record("program_interest", f"program#{item.get('submissionId')}",
                                  item.get("createdAt"), {f: item.get(f) for f in PROGRAM_DETAILS})
                for item in scan_records(program_table, (*PROGRAM_DETAILS, "submissionId", "createdAt"))
            ]
            records.extend(program_records)
            program_available = True
        except ClientError as error:
            print("Program interest inbox unavailable:", error.response.get("Error", {}).get("Code", "unknown"))
    records.sort(key=lambda item: int(item.get("createdAt") or 0), reverse=True)
    return {"submissions": records, "programInterestAvailable": program_available}


def save_signup(body, email):
    source = body.get("formSource")
    if source is not None and (not isinstance(source, str) or source not in SIGNUP_SOURCES):
        raise ValueError("Unrecognized signup form.")
    item = {"email": email, "createdAt": int(time.time()), "source": LEGACY_SOURCE}
    if source is None:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
        return
    role = clean_text(body.get("role"), "role", 60)
    if role and role not in SIGNUP_ROLES:
        raise ValueError("Please select a valid role.")
    if source in VENDOR_SOURCES:
        role = "Vendor"
    item.update(
        formSource=source, contactEmail=email, role=role,
        recordType="vendor_signup" if source in VENDOR_SOURCES else "newsletter_signup",
    )
    if "newsletterConsent" in body or "newsletterConsentVersion" in body:
        if (source != "homepage_signup" or body.get("newsletterConsent") is not True
                or body.get("newsletterConsentVersion") != "bandstand-newsletter-v1"):
            raise ValueError("Please agree to receive the BandStand Media newsletter.")
        item["marketingConsent"] = {
            "version": "bandstand-newsletter-v1",
            "at": datetime.now(timezone.utc).isoformat(),
        }
    key_suffix = hashlib.sha256(email.encode()).hexdigest()
    if source in VENDOR_SOURCES:
        # Distinguish a separate vendor inquiry even when the contact already joined the mailing list.
        item["email"] = f"signup#{source}#{key_suffix}"
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
        return
    try:
        # Keep the existing mailing-list email key where possible.
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        current = table.get_item(Key={"email": email}, ConsistentRead=True).get("Item", {})
        if current.get("recordType") == "newsletter_signup":
            record_newsletter_consent(item, email)
            return
        # Never reclassify an older, ambiguous row. Record the newly identified form separately.
        item["email"] = f"signup#{source}#{key_suffix}"
        try:
            table.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
        except ClientError as fallback_error:
            if fallback_error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            record_newsletter_consent(item, email)


def record_newsletter_consent(item, email):
    # Never reactivate an opted-out row or change the original evidence on retry.
    if "marketingConsent" not in item:
        return
    try:
        table.update_item(
            Key={"email": item["email"]},
            ConditionExpression="recordType = :kind AND formSource = :source AND contactEmail = :email "
                                "AND attribute_not_exists(marketingUnsubscribedAt) "
                                "AND attribute_not_exists(marketingConsent)",
            UpdateExpression="SET marketingConsent = :consent",
            ExpressionAttributeValues={
                ":kind": "newsletter_signup", ":source": "homepage_signup",
                ":email": email, ":consent": item["marketingConsent"],
            },
        )
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise


def admin_vendor_records():
    records = []
    scan_kwargs = {"Limit": 250}
    while True:
        result = table.scan(**scan_kwargs)
        for item in result.get("Items", []):
            record_type = item.get("recordType")
            source = item.get("source")
            if record_type in {"food_vendor_inquiry", "vendor_signup"} or (
                record_type is None and source == "BandStand Media website"
            ):
                item["leadType"] = (
                    "Food Vendor" if record_type == "food_vendor_inquiry"
                    else "General Vendor"
                )
                item["leadStatus"] = item.get("leadStatus", "New")
                records.append(item)
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    records.sort(key=lambda item: int(item.get("createdAt", 0)), reverse=True)
    return records


def update_admin_vendor_status(body):
    key = str(body.get("email", "")).strip()
    status = str(body.get("leadStatus", "")).strip()
    allowed_statuses = {"New", "Contacted", "Pending Approval", "Approved", "Declined"}
    if not key or len(key) > 320:
        raise ValueError("A valid lead key is required.")
    if status not in allowed_statuses:
        raise ValueError("Select a valid lead status.")
    table.update_item(
        Key={"email": key},
        UpdateExpression="SET leadStatus = :status, leadStatusUpdatedAt = :updated",
        ConditionExpression=(
            "attribute_exists(email) AND "
            "(recordType = :food OR recordType = :vendor OR (attribute_not_exists(recordType) AND #src = :general))"
        ),
        ExpressionAttributeNames={"#src": "source"},
        ExpressionAttributeValues={
            ":status": status,
            ":updated": int(time.time()),
            ":food": "food_vendor_inquiry",
            ":vendor": "vendor_signup",
            ":general": "BandStand Media website",
        },
    )


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "")
    route_key = event.get("routeKey", "")
    headers = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "https://bandstandmedia.org",
        "Access-Control-Allow-Methods": "GET,PATCH,POST,OPTIONS",
        "Access-Control-Allow-Headers": "content-type,authorization",
        "Vary": "Origin",
    }

    if method == "OPTIONS":
        headers["Access-Control-Allow-Origin"] = "*"
        return {"statusCode": 204, "headers": headers, "body": ""}

    if route_key in {"GET /admin/vendor-leads", "PATCH /admin/vendor-leads"}:
        headers["Cache-Control"] = "private, no-store"
        if not admin_email_from_event(event):
            return {
                "statusCode": 403,
                "headers": headers,
                "body": json.dumps({"message": "Administrator access required."}),
            }
        try:
            if method == "GET":
                view = (event.get("queryStringParameters") or {}).get("view")
                data = admin_submissions() if view == "submissions" else admin_vendor_records()
                return {
                    "statusCode": 200,
                    "headers": headers,
                    "body": json.dumps(data, default=decimal_json_default),
                }
            body = json.loads(event.get("body") or "{}")
            if not isinstance(body, dict):
                return {
                    "statusCode": 400,
                    "headers": headers,
                    "body": json.dumps({"message": "Invalid request."}),
                }
            update_admin_vendor_status(body)
            return {
                "statusCode": 200,
                "headers": headers,
                "body": json.dumps({"message": "Lead status updated."}),
            }
        except ValueError as error:
            return {
                "statusCode": 400,
                "headers": headers,
                "body": json.dumps({"message": str(error)}),
            }
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return {
                    "statusCode": 404,
                    "headers": headers,
                    "body": json.dumps({"message": "Vendor lead not found."}),
                }
            print("Admin inbox error:", error.response.get("Error", {}).get("Code", "unknown"))
            return {
                "statusCode": 500,
                "headers": headers,
                "body": json.dumps({"message": "Unable to process vendor leads."}),
            }

    if method != "POST":
        return {
            "statusCode": 405,
            "headers": headers,
            "body": json.dumps({"message": "Method not allowed."}),
        }

    headers["Access-Control-Allow-Origin"] = "*"
    try:
        body = json.loads(event.get("body") or "{}")
        if not isinstance(body, dict):
            return {
                "statusCode": 400,
                "headers": headers,
                "body": json.dumps({"message": "Invalid request."}),
            }
        if body.get("type") == "food_vendor_inquiry":
            save_food_vendor_inquiry(body)
            return {
                "statusCode": 201,
                "headers": headers,
                "body": json.dumps({"message": "Thank you. Your food vendor inquiry has been received."}),
            }
        if body.get("type") == DISTRICT_QUOTE_TYPE:
            headers["Cache-Control"] = "no-store"
            try:
                save_district_quote(body)
            except ValueError as error:
                return {
                    "statusCode": 400, "headers": headers,
                    "body": json.dumps({"form": DISTRICT_QUOTE_TYPE, "message": str(error)}),
                }
            return {
                "statusCode": 200, "headers": headers,
                "body": json.dumps({"accepted": DISTRICT_QUOTE_TYPE}),
            }
        if body.get("type") == MUSIC_EXCHANGE_TYPE:
            try:
                save_music_exchange(body)
            except ValueError as error:
                return response(400, str(error))
            # Uniform response for new and duplicate requests avoids exposing membership.
            return {
                "statusCode": 200,
                "headers": headers,
                "body": json.dumps({"accepted": MUSIC_EXCHANGE_TYPE,
                                    "message": "Thanks. Your Music Exchange interest form was received."}),
            }
        if body.get("type") == "vendor_questionnaire_v1":
            try:
                created = save_vendor_questionnaire(body)
            except ValueError as error:
                return {
                    "statusCode": 400,
                    "headers": headers,
                    "body": json.dumps({"questionnaire": "vendor_questionnaire_v1", "message": str(error)}),
                }
            return {
                "statusCode": 201 if created else 200,
                "headers": headers,
                "body": json.dumps({"accepted": "vendor_questionnaire_v1",
                                    "message": "Thanks. Your vendor questionnaire was received."}),
            }
        email = str(body.get("email", "")).strip().lower()
        if len(email) > 254 or not EMAIL_REGEX.fullmatch(email):
            return {
                "statusCode": 400,
                "headers": headers,
                "body": json.dumps({"message": "Please enter a valid email address."}),
            }
        save_signup(body, email)
        return {
            "statusCode": 201,
            "headers": headers,
            "body": json.dumps({"message": "You're on the BandStand Media list!"}),
        }
    except ValueError as error:
        return {
            "statusCode": 400,
            "headers": headers,
            "body": json.dumps({"message": str(error)}),
        }
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return {
                "statusCode": 200,
                "headers": headers,
                "body": json.dumps({"message": "You're already on the BandStand Media list!"}),
            }
        print("Vendor inquiry storage error:", error)
        return {
            "statusCode": 500,
            "headers": headers,
            "body": json.dumps({"message": "Unable to save your inquiry right now."}),
        }
    except (json.JSONDecodeError, TypeError):
        return {
            "statusCode": 400,
            "headers": headers,
            "body": json.dumps({"message": "Invalid request."}),
        }

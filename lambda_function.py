import json
import os
import re
import time
import uuid
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ["TABLE_NAME"]

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)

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


def admin_vendor_records():
    records = []
    scan_kwargs = {"Limit": 250}
    while True:
        result = table.scan(**scan_kwargs)
        for item in result.get("Items", []):
            record_type = item.get("recordType")
            source = item.get("source")
            if record_type == "food_vendor_inquiry" or (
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
            "(recordType = :food OR #src = :general)"
        ),
        ExpressionAttributeNames={"#src": "source"},
        ExpressionAttributeValues={
            ":status": status,
            ":updated": int(time.time()),
            ":food": "food_vendor_inquiry",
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
        if not admin_email_from_event(event):
            return {
                "statusCode": 403,
                "headers": headers,
                "body": json.dumps({"message": "Administrator access required."}),
            }
        try:
            if method == "GET":
                return {
                    "statusCode": 200,
                    "headers": headers,
                    "body": json.dumps(admin_vendor_records(), default=decimal_json_default),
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
            print("Admin vendor lead error:", error)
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
        email = str(body.get("email", "")).strip().lower()
        if not EMAIL_REGEX.match(email):
            return {
                "statusCode": 400,
                "headers": headers,
                "body": json.dumps({"message": "Please enter a valid email address."}),
            }
        table.put_item(
            Item={
                "email": email,
                "createdAt": int(time.time()),
                "source": "BandStand Media website",
            },
            ConditionExpression="attribute_not_exists(email)",
        )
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

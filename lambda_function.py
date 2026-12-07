import json
import os
import re
import time
import uuid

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


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "")

    if method == "OPTIONS":
        return {
            "statusCode": 204,
            "headers": {
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "POST,OPTIONS",
                "Access-Control-Allow-Headers": "content-type",
            },
            "body": "",
        }

    try:
        body = json.loads(event.get("body") or "{}")
        if not isinstance(body, dict):
            return response(400, "Invalid request.")

        if body.get("type") == "food_vendor_inquiry":
            save_food_vendor_inquiry(body)
            return response(201, "Thank you. Your food vendor inquiry has been received.")

        # Preserve the existing email-only vendor interest signup behavior.
        email = str(body.get("email", "")).strip().lower()
        if not EMAIL_REGEX.match(email):
            return response(400, "Please enter a valid email address.")

        table.put_item(
            Item={
                "email": email,
                "createdAt": int(time.time()),
                "source": "BandStand Media website",
            },
            ConditionExpression="attribute_not_exists(email)",
        )
        return response(201, "You're on the BandStand Media list!")

    except ValueError as error:
        return response(400, str(error))
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return response(200, "You're already on the BandStand Media list!")
        print("Vendor inquiry storage error:", error)
        return response(500, "Unable to save your inquiry right now.")
    except (json.JSONDecodeError, TypeError):
        return response(400, "Invalid request.")

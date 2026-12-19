import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType
from unittest import TestCase
from unittest.mock import patch
import os


class FakeClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, *, Item, ConditionExpression):
        assert ConditionExpression == "attribute_not_exists(email)"
        if Item["email"] in self.items:
            raise FakeClientError("ConditionalCheckFailedException")
        self.items[Item["email"]] = Item

    def scan(self, **kwargs):
        projection = kwargs["ProjectionExpression"].split(",")
        assert len(projection) == len(set(x.strip() for x in projection))
        assert len(kwargs["ExpressionAttributeNames"].values()) == len(set(kwargs["ExpressionAttributeNames"].values()))
        return {"Items": list(self.items.values())}


class DistrictQuotes(TestCase):
    def setUp(self):
        self.table = FakeTable()
        boto = ModuleType("boto3")
        boto.resource = lambda _: self
        core = ModuleType("botocore")
        exceptions = ModuleType("botocore.exceptions")
        exceptions.ClientError = FakeClientError
        spec = importlib.util.spec_from_file_location(
            "district_quote_lambda", Path(__file__).resolve().parents[1] / "lambda_function.py"
        )
        self.app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"boto3": boto, "botocore": core, "botocore.exceptions": exceptions}):
            with patch.dict(os.environ, {"TABLE_NAME": "testing", "PROGRAM_INTEREST_TABLE_NAME": ""}):
                spec.loader.exec_module(self.app)
        self.body = {"type": "district_quote_v1", "consent": True,
                     "requestId": "12345678-1234-4abc-8abc-1234567890ab",
                     "answers": {"contactName": "Sample Buyer", "email": "buyer@example.org",
                                 "districtName": "Sample Public Schools", "region": "Louisiana",
                                 "product": "Both", "schoolCount": "12", "notes": "Fall rollout",
                                 "referralCode": "example-partner"}}

    def Table(self, _):
        return self.table

    def submit(self):
        result = self.app.lambda_handler({"requestContext": {"http": {"method": "POST"}},
                                          "body": json.dumps(self.body)}, None)
        return result["statusCode"], json.loads(result["body"])

    def test_store_retry_and_admin_inbox(self):
        self.assertEqual(self.submit(), (200, {"accepted": "district_quote_v1"}))
        self.assertEqual(self.submit(), (200, {"accepted": "district_quote_v1"}))
        self.assertEqual(len(self.table.items), 1)
        row, = self.app.admin_submissions()["submissions"]
        self.assertEqual(row["formSource"], "district_quote")
        self.assertEqual(row["answers"], self.body["answers"])
        self.assertNotIn("vendorKey", row)
        self.assertTrue(next(iter(self.table.items)).startswith("district-quote#"))

    def test_missing_consent_invalid_fields_and_no_writes(self):
        for key, value in (("email", "nope"), ("product", "invalid"),
                           ("schoolCount", "0"), ("schoolCount", "2.5"),
                           ("referralCode", "<bad>"), ("districtName", ""), ("notes", [])):
            with self.subTest(field=key, value=value), patch.dict(self.body["answers"], {key: value}):
                status, result = self.submit()
                self.assertEqual(status, 400)
                self.assertEqual(result["form"], "district_quote_v1")
        self.body["consent"] = "true"
        self.assertEqual(self.submit()[0], 400)
        self.body.pop("answers")
        self.assertEqual(self.submit()[0], 400)
        self.assertEqual(self.table.items, {})

    def test_signed_out_never_sees_quote(self):
        self.submit()
        reply = self.app.lambda_handler({
            "routeKey": "GET /admin/vendor-leads",
            "requestContext": {"http": {"method": "GET"}},
            "queryStringParameters": {"view": "submissions"}}, None)
        self.assertEqual(reply["statusCode"], 403)
        self.assertNotIn("buyer@example.org", reply["body"])

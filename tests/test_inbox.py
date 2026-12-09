import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class ClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}
        super().__init__(code)


class Table:
    def __init__(self, key, records=()):
        self.key = key
        self.records = {x[key]: dict(x) for x in records}
        self.calls = []
        self.error = None

    def put_item(self, Item, **kwargs):
        self.calls.append("put")
        if Item[self.key] in self.records:
            raise ClientError("ConditionalCheckFailedException")
        self.records[Item[self.key]] = Item

    def get_item(self, Key, **kwargs):
        self.calls.append("get")
        return {"Item": self.records.get(Key[self.key], {})}

    def scan(self, **kwargs):
        self.calls.append("scan")
        if self.error:
            raise ClientError(self.error)
        rows = list(self.records.values())
        fields = kwargs.get("ExpressionAttributeNames", {}).values()
        offset = kwargs.get("ExclusiveStartKey", {}).get("offset", 0)
        items = rows[offset:offset + 2]
        data = {"Items": [{k: v for k, v in row.items() if not fields or k in fields} for row in items]}
        if len(rows) > offset + 2:
            data["LastEvaluatedKey"] = {"offset": offset + 2}
        return data


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.subs = Table("email", [
            {"email": "existing@example.test", "source": "BandStand Media website", "createdAt": 40},
            {"email": "food-vendor#fixture", "contactEmail": "existing@example.test", "recordType": "food_vendor_inquiry",
             "businessName": "Sample Kitchen", "eventsInterestedIn": ["Battle of the Bands"], "setupNotes": "Needs power",
             "secretField": "exclude", "createdAt": 30},
        ])
        self.programs = Table("submissionId", [
            {"submissionId": "program-fixture", "email": "director@example.test", "name": "Sample Director",
             "school": "Sample Academy", "interests": ["BandStand TV"], "notes": "Planning fall events", "createdAt": 50,
             "secretField": "exclude"},
        ])
        cfg = {"TABLE_NAME": "Sub", "PROGRAM_INTEREST_TABLE_NAME": "Programs"}
        tables = {"Sub": self.subs, "Programs": self.programs}
        boto3 = types.SimpleNamespace(resource=lambda _: types.SimpleNamespace(Table=tables.__getitem__))
        with patch.dict(os.environ, cfg), patch.dict(sys.modules, {
            "boto3": boto3, "botocore": types.ModuleType("botocore"),
            "botocore.exceptions": types.SimpleNamespace(ClientError=ClientError),
        }):
            spec = importlib.util.spec_from_file_location("bandstand_inbox", Path(__file__).resolve().parents[1] / "lambda_function.py")
            self.mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.mod)

    def get(self, allowed=True):
        event = {"requestContext": {"http": {"method": "GET"}}, "routeKey": "GET /admin/vendor-leads",
                 "queryStringParameters": {"view": "submissions"}}
        if allowed:
            with patch.object(self.mod, "admin_email_from_event", return_value="administrator@example.test"):
                return self.mod.lambda_handler(event, None)
        return self.mod.lambda_handler(event, None)

    def post(self, **data):
        return self.mod.lambda_handler({"requestContext": {"http": {"method": "POST"}},
                                        "body": json.dumps(data)}, None)

    def records(self):
        return json.loads(self.get()["body"])["submissions"]

    def test_unauthenticated_read_never_queries_either_table(self):
        response = self.get(False)
        self.assertEqual(response["statusCode"], 403)
        self.assertIn("no-store", response["headers"]["Cache-Control"])
        self.assertEqual(self.subs.calls + self.programs.calls, [])

    def test_saved_answers_are_typed_private_and_projected(self):
        records = self.records()
        self.assertEqual([r["formSource"] for r in records],
                         ["program_interest", "unknown", "food_vendor_inquiry"])
        self.assertEqual(records[0]["answers"]["notes"], "Planning fall events")
        self.assertEqual(records[1]["answers"], {"email": "existing@example.test"})
        self.assertNotIn("vendorKey", records[1])
        self.assertEqual(records[2]["answers"]["email"], "existing@example.test")
        self.assertNotIn("secretField", json.dumps(records))

    def test_same_email_can_use_multiple_forms_without_reclassifying_legacy(self):
        email = "existing@example.test"
        for src in ["homepage_signup", "homepage_vendor_signup", "vendor_page_signup"]:
            self.assertEqual(self.post(email=email, formSource=src, role="Vendor")["statusCode"], 201)
            self.assertEqual(self.post(email=email, formSource=src, role="Vendor")["statusCode"], 200)
        records = self.records()
        self.assertEqual(len(records), 6)
        self.assertIn("unknown", [r["formSource"] for r in records])
        self.assertGreaterEqual(self.subs.calls.count("scan"), 2)  # verifies paging
        self.assertNotIn("recordType", self.subs.records[email])

    def questionnaire(self, **changes):
        answers = {"businessName": "Sample Apparel", "contactName": "Fixture Contact",
                   "email": "existing@example.test", "industry": "Apparel & merchandise",
                   "city": "Baton Rouge", "state": "LA",
                   "businessDescription": "Custom band shirts",
                   "eventsInterestedIn": ["Battle of the Bands booth", "Digital advertising"],
                   "setupNotes": "Ten-foot booth", "unexpectedField": "do not store"}
        return {"type": "vendor_questionnaire_v1", "consent": True,
                "submissionId": "a1234567-1111-2222-3333-0123456789ab", "answers": answers} | changes

    def test_questionnaire_answers_roundtrip_and_retries_are_idempotent(self):
        body = self.questionnaire()
        first = self.post(**body)
        self.assertEqual(first["statusCode"], 201)
        self.assertEqual(json.loads(first["body"])["accepted"], "vendor_questionnaire_v1")
        self.assertEqual(self.post(**body)["statusCode"], 200)
        rows = [r for r in self.records() if r["formSource"] == "vendor_questionnaire"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertIn("vendorKey", row)
        self.assertEqual(row["answers"]["industry"], "Apparel & merchandise")
        self.assertEqual(row["answers"]["businessDescription"], "Custom band shirts")
        self.assertEqual(row["answers"]["eventsInterestedIn"], ["Battle of the Bands booth", "Digital advertising"])
        self.assertNotIn("unexpectedField", json.dumps(self.subs.records))
        self.assertNotIn("recordType", self.subs.records["existing@example.test"])
        self.assertEqual(self.get(False)["statusCode"], 403)

    def test_questionnaire_validates_consent_industry_interests_and_fails_closed(self):
        body = self.questionnaire()
        bad = [self.questionnaire(consent=False), self.questionnaire(answers=None),
               self.questionnaire(submissionId="wrong")]
        for change in [{"industry": "bogus"}, {"industry": "Other"}, {"eventsInterestedIn": []},
                       {"eventsInterestedIn": [["nested"]]}, {"businessDescription": "X" * 601}]:
            bad.append(self.questionnaire(answers=body["answers"] | change))
        for data in bad:
            response = self.post(**data)
            self.assertEqual(response["statusCode"], 400)
            self.assertEqual(json.loads(response["body"])["questionnaire"], "vendor_questionnaire_v1")
        self.assertNotIn("put", self.subs.calls)

    def test_bad_source_and_invalid_role_do_not_store_rows(self):
        self.assertEqual(self.post(email="test@example.test", formSource="program_interest")["statusCode"], 400)
        self.assertEqual(self.post(email="test@example.test", formSource="homepage_signup", role="fake")["statusCode"], 400)
        self.assertNotIn("put", self.subs.calls)

    def test_invalid_program_permission_leaves_other_forms_visible(self):
        self.programs.error = "AccessDeniedException"
        result = json.loads(self.get()["body"])
        self.assertFalse(result["programInterestAvailable"])
        self.assertEqual(len(result["submissions"]), 2)
        self.assertNotIn("AccessDenied", json.dumps(result))

    def test_legacy_client_behavior_and_new_role_selection(self):
        email = "new@example.test"
        self.assertEqual(self.post(email=email, formSource="homepage_signup", role="Band Director")["statusCode"], 201)
        self.assertEqual(self.post(email=email, formSource="homepage_signup", role="Band Director")["statusCode"], 200)
        self.assertEqual(self.subs.records[email]["role"], "Band Director")
        self.assertEqual(self.post(email="legacy-client@example.test", role="Vendor")["statusCode"], 201)
        self.assertNotIn("formSource", self.subs.records["legacy-client@example.test"])


if __name__ == "__main__":
    unittest.main()

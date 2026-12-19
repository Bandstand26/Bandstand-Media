import json
import os
import unittest
from unittest.mock import patch

import affiliate_portal as portal

CLIENT = "affiliate-only-client"
ISSUER = "https://example-user-pool"


class Table:
    def __init__(self):
        self.lookups = []
        self.indexes = []
        self.records = [
            {"code": "affiliateA", "product": "ecriture", "recordedAt": "2026-12-19T13:00:00+00:00",
             "payoutAt": "2026-12-19T14:00:00+00:00", "sk": "SALE#pi_AlicePrivate"},
            {"code": "affiliateB", "product": "podiumora", "recordedAt": "2026-12-19T15:00:00+00:00",
             "sk": "SALE#pi_BobPrivate", "buyer": "private@example.invalid"},
        ]

    def get_item(self, Key, **kwargs):
        self.lookups.append(Key)
        if Key["sk"] in ("PARTNER#affiliateA", "PARTNER#affiliateB"):
            return {"Item": {"name": "Alice" if Key["sk"].endswith("A") else "Bob"}}
        return {}

    def query(self, **kwargs):
        assert kwargs["IndexName"] == "SalesByPartner"
        assert kwargs["KeyConditionExpression"] == "#code = :code"
        self.indexes.append(kwargs)
        return {"Items": [r for r in self.records if r["code"] == kwargs["ExpressionAttributeValues"][":code"]]}


class PortalTests(unittest.TestCase):
    def setUp(self):
        self.table = Table()
        for mock in (patch.object(portal, "db", return_value=self.table),
                     patch.dict(os.environ, AFFILIATE_PORTAL_CLIENT=CLIENT, AFFILIATE_PORTAL_ISSUER=ISSUER)):
            mock.start()
            self.addCleanup(mock.stop)

    def call(self, code="affiliateA", route="GET /affiliate/me", claims=None, query=None):
        if claims is None:
            claims = {"aud": CLIENT, "iss": ISSUER, "token_use": "id", "custom:partner_code": code}
        response = portal.handler({
            "routeKey": route, "queryStringParameters": query,
            "requestContext": {"authorizer": {"jwt": {"claims": claims}}},
        }, None)
        self.assertIn("no-store", response["headers"]["cache-control"])
        return response["statusCode"], json.loads(response["body"])

    def test_config_is_public_and_has_no_private_values(self):
        status, config = self.call(route="GET /affiliate-portal-config", claims={})
        self.assertEqual(status, 200)
        self.assertEqual(config, {"domain": portal.DOMAIN, "clientId": CLIENT})
        self.assertFalse(self.table.lookups)

    def test_two_affiliates_see_only_their_own_sales(self):
        sa, a = self.call(query={"ref": "affiliateB", "partner": "affiliateB"})
        sb, b = self.call(code="affiliateB", query={"ref": "affiliateA"})
        self.assertEqual((sa, sb), (200, 200))
        self.assertEqual(a["partner"], {"name": "Alice", "code": "affiliateA"})
        self.assertEqual(b["partner"], {"name": "Bob", "code": "affiliateB"})
        self.assertEqual(a["totals"]["ecriture"], {"sales": 1, "paid": 1, "unpaid": 0})
        self.assertEqual(b["totals"]["podiumora"], {"sales": 1, "paid": 0, "unpaid": 1})
        self.assertEqual(a["totals"]["podiumora"]["sales"], 0)
        self.assertEqual(b["totals"]["ecriture"]["sales"], 0)
        self.assertEqual([x["ExpressionAttributeValues"][":code"] for x in self.table.indexes],
                         ["affiliateA", "affiliateB"])
        for report in (a, b):
            self.assertEqual(set(report["sales"][0]), {"product", "recordedAt", "payoutAt"})
            self.assertNotIn("pi_", json.dumps(report))
            self.assertNotIn("private@example", json.dumps(report))

    def test_public_ref_and_other_tokens_cannot_unlock_portal(self):
        self.assertEqual(self.call(claims={}, query={"ref":"affiliateA"})[0], 403)
        for changes in ({"aud":"owner-app"}, {"iss":"other-pool"}, {"token_use":"access"},
                        {"custom:partner_code":"!?invalid"}):
            self.assertEqual(self.call(claims={"aud":CLIENT,"iss":ISSUER,"token_use":"id",
                "custom:partner_code":"affiliateA", **changes})[0], 403)
        self.assertFalse(self.table.lookups)

    def test_unknown_partner_and_owner_writes_denied(self):
        self.assertEqual(self.call(code="not-registered")[0], 403)
        self.assertEqual(self.call(route="POST /admin/affiliates")[0], 404)
        self.assertEqual(self.call(route="POST /affiliate/me")[0], 404)
        self.assertFalse(self.table.indexes)

    def test_unexpected_record_fails_closed(self):
        with patch.object(self.table, "query", return_value={"Items": self.table.records}):
            status, data = self.call()
        self.assertEqual(status, 503)
        self.assertNotIn("sales", data)

    def test_incomplete_totals_fail_closed(self):
        with patch.object(self.table, "query", return_value={"Items": [], "LastEvaluatedKey": {"code":"affiliateA"}}):
            status, data = self.call()
        self.assertEqual(status, 503)
        self.assertNotIn("totals", data)


if __name__ == "__main__":
    unittest.main()

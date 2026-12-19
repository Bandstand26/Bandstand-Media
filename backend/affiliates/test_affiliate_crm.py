import json
import os
import unittest
from unittest.mock import Mock, patch

import affiliate_crm as service


class Conditional(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class Table:
    def __init__(self):
        self.rows = {}
        self.calls = 0

    def put_item(self, Item, ConditionExpression):
        self.calls += 1
        self.assert_row(Item)
        if Item["sk"] in self.rows:
            raise Conditional
        self.rows[Item["sk"]] = Item.copy()

    def assert_row(self, item):
        assert item["pk"] == "PROGRAM"

    def get_item(self, Key, **kw):
        self.calls += 1
        self.assert_row(Key)
        return {"Item": self.rows.get(Key["sk"])}

    def update_item(self, Key, UpdateExpression, ConditionExpression, ExpressionAttributeValues, **kw):
        self.calls += 1
        self.assert_row(Key)
        row = self.rows.get(Key["sk"])
        if not row:
            raise Conditional
        if UpdateExpression.startswith("ADD"):
            if not row["active"]:
                raise Conditional
            field = kw["ExpressionAttributeNames"]["#counter"]
            row[field] = row.get(field, 0) + ExpressionAttributeValues[":one"]
        elif UpdateExpression.startswith("SET active"):
            row["active"] = ExpressionAttributeValues[":enabled"]
        elif UpdateExpression.startswith("SET #state = :sending"):
            if "inviteStatus" in row or not row["active"]:
                raise Conditional
            row["inviteStatus"] = "sending"
            row["inviteAttempt"] = ExpressionAttributeValues[":attempt"]
        elif "REMOVE inviteAttempt" in UpdateExpression or UpdateExpression.startswith("REMOVE #state"):
            if row.get("inviteStatus") != "sending" or row.get("inviteAttempt") != ExpressionAttributeValues[":attempt"]:
                raise Conditional
            del row["inviteAttempt"]
            if ":submitted" in ExpressionAttributeValues:
                row["inviteStatus"] = "submitted"
            else:
                del row["inviteStatus"]
        else:
            if "payoutAt" in row:
                raise Conditional
            row["payoutAt"] = ExpressionAttributeValues[":now"]

    def query(self, **kw):
        self.calls += 1
        return {"Items": list(self.rows.values())}


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.table = Table()
        t = patch.object(service, "_table", self.table)
        env = patch.dict(os.environ, AFFILIATE_OWNER_SUB="owner", AFFILIATE_CLIENT_ID="app")
        for p in (t, env):
            p.start()
            self.addCleanup(p.stop)

    def call(self, route="POST /admin/affiliates", data=None, sub="owner", origin=service.ORIGIN, use="id", client="app", verified="true"):
        claims = {"sub": sub, "token_use": use, "aud": client, "email_verified": verified}
        res = service.handler({"routeKey":route, "body":json.dumps(data), "headers":{"origin":origin},
            "requestContext":{"authorizer":{"jwt":{"claims":claims}}}}, None)
        return res["statusCode"], json.loads(res["body"]) if res["body"] else None

    def new_partner(self):
        status, obj = self.call(data={"action":"partner","name":"Test Director"})
        self.assertEqual(status,201)
        return obj["code"]

    def test_owner_only(self):
        for route in ("GET /admin/affiliates","POST /admin/affiliates"):
            for identity in ({"sub":"another"},{"use":"access"},{"client":"different"},{"verified":"false"}):
                self.assertEqual(self.call(route=route, **identity)[0],403)
        self.assertEqual(self.table.calls,0)

    def test_links_and_click_counts(self):
        code = self.new_partner()
        data = {"code":code,"product":"ecriture"}
        self.assertEqual(self.call("POST /affiliate-click",data,origin="https://somewhere.invalid")[0],403)
        self.assertEqual(self.call("POST /affiliate-click",{**data,"product":[]})[0],400)
        self.assertEqual(self.call("POST /affiliate-click",data,sub=None)[0],204)
        self.assertEqual(self.call("POST /affiliate-click",{**data,"product":"podiumora"},sub=None)[0],204)
        self.assertEqual(self.call(data={"action":"status","code":code,"active":False})[0],200)
        self.assertEqual(self.call("POST /affiliate-click",data,sub=None)[0],204)
        self.assertEqual(self.call("POST /affiliate-click",{**data,"code":"missing"},sub=None)[0],204)
        _, record = self.call("GET /admin/affiliates")
        self.assertEqual(len(record["partners"]),1)
        self.assertEqual(record["partners"][0]["clicks"],{"ecriture":1,"podiumora":1})
        self.assertFalse(record["partners"][0]["active"])

    def test_sale_requires_confirmation_and_deduplicates_across_products(self):
        code = self.new_partner()
        data = {"action":"sale","code":code,"product":"podiumora","payment":"pi_TestPayment123"}
        self.assertEqual(self.call(data=data)[0],400)
        data["ownerConfirmed"] = True
        self.assertEqual(self.call(data=data)[0],201)
        self.assertEqual(self.call(data={**data,"product":"ecriture"})[0],409)
        _, record = self.call("GET /admin/affiliates")
        self.assertEqual(len(record["sales"]),1)
        self.assertEqual(record["sales"][0]["product"],"podiumora")
        self.assertIsNone(record["sales"][0]["payoutAt"])

    def test_payout_requires_existing_sale_and_only_records_once(self):
        payment = "pi_TestPayment123"
        data = {"action":"payout","payment":payment}
        self.assertEqual(self.call(data=data)[0],409)
        code = self.new_partner()
        self.assertEqual(self.call(data={"action":"sale","code":code,"product":"ecriture","payment":payment,"ownerConfirmed":True})[0],201)
        self.assertEqual(self.call(data=data)[0],200)
        self.assertEqual(self.call(data=data)[0],409)
        _, record = self.call("GET /admin/affiliates")
        self.assertTrue(record["sales"][0]["payoutAt"])

    def test_invites_require_owner_review_and_active_partner(self):
        code = self.new_partner()
        data = {"action":"invite","code":code,"email":"invitee@example.invalid","ownerConfirmed":True}
        with patch.object(service, "idp") as idp, patch.dict(os.environ, AFFILIATE_INVITE_POOL_ID="invites-pool"):
            self.assertEqual(self.call(data=data, sub="someone-else")[0], 403)
            self.assertEqual(self.call(data={**data,"ownerConfirmed":False})[0], 400)
            self.assertEqual(self.call(data={**data,"email":"bad<input>@example.invalid"})[0], 400)
            self.call(data={"action":"status","code":code,"active":False})
            self.assertEqual(self.call(data=data), (409, {"code":"partner_inactive","message":"Choose an active partner."}))
            idp.assert_not_called()

    def test_invite_one_partner_one_send_with_exact_recipient(self):
        code = self.new_partner()
        data = {"action":"invite","code":code,"email":" First+Work@Example.invalid ","ownerConfirmed":True}
        with patch.object(service, "idp", return_value=Mock()) as factory, patch.dict(os.environ, AFFILIATE_INVITE_POOL_ID="invites-pool"):
            self.assertEqual(self.call(data=data), (201, {"invited":True}))
            factory.return_value.admin_create_user.assert_called_once_with(
                UserPoolId="invites-pool", Username="first+work@example.invalid", DesiredDeliveryMediums=["EMAIL"],
                ForceAliasCreation=False, UserAttributes=[
                    {"Name":"email","Value":"first+work@example.invalid"}, {"Name":"custom:partner_code","Value":code}])
            self.assertEqual(self.call(data={**data,"email":"another@example.invalid"})[1]["code"],"invite_already_started")
            self.assertEqual(factory.return_value.admin_create_user.call_count,1)
        _, workspace = self.call("GET /admin/affiliates")
        self.assertEqual(workspace["partners"][0]["inviteStatus"],"submitted")
        self.assertNotIn("example.invalid",json.dumps(workspace))

    def test_ambiguous_provider_failure_blocks_retries(self):
        code = self.new_partner()
        data = {"action":"invite","code":code,"email":"person@example.invalid","ownerConfirmed":True}
        with patch.object(service, "idp",return_value=Mock()) as factory, patch.dict(os.environ, AFFILIATE_INVITE_POOL_ID="invites-pool"):
            factory.return_value.admin_create_user.side_effect = TimeoutError()
            self.assertEqual(self.call(data=data)[0],503)
            self.assertEqual(self.call(data=data)[1]["code"],"invite_already_started")
            self.assertEqual(factory.return_value.admin_create_user.call_count,1)
        self.assertEqual(self.call("GET /admin/affiliates")[1]["partners"][0]["inviteStatus"], "sending")

    def test_existing_email_is_not_reinvited_or_remapped(self):
        class Exists(Exception):
            response = {"Error":{"Code":"UsernameExistsException"}}
        code = self.new_partner()
        data = {"action":"invite","code":code,"email":"already@example.invalid","ownerConfirmed":True}
        with patch.object(service, "idp",return_value=Mock()) as factory, patch.dict(os.environ, AFFILIATE_INVITE_POOL_ID="invites-pool"):
            factory.return_value.admin_create_user.side_effect = Exists()
            self.assertEqual(self.call(data=data)[1]["code"],"already_invited")
            _, workspace = self.call("GET /admin/affiliates")
            self.assertEqual(workspace["partners"][0]["inviteStatus"],"not_sent")
        self.assertNotIn("already@example.invalid",json.dumps(self.table.rows))

    def test_incomplete_reads_do_not_show_partial_totals(self):
        with patch.object(self.table,"query",return_value={"Items":[],"LastEvaluatedKey":{"pk":"PROGRAM","sk":"next"}}):
            status, obj = self.call("GET /admin/affiliates")
        self.assertEqual(status,503)
        self.assertNotIn("sales",obj)


if __name__ == "__main__":
    unittest.main()

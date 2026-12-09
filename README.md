# Bandstand-Media
explanation of bandstand 

## Submissions Inbox rollout

The admin entry point stays at `/admin/vendor-leads/` and uses the existing Cognito sign-in and API Gateway JWT authorizer. No public reading endpoint or new routes are needed. The dashboard requests `GET /admin/vendor-leads?view=submissions`; the legacy vendor response is unchanged for the existing URL without that query. The readout is admin-only and non-cacheable. Program-interest answers are read-only, and vendor status updates still use the existing authenticated PATCH.

Deploy the backend **before** merging/deploying the website, after reviewing the PR:

1. In AWS Ohio (us-east-2), find the existing signup/vendor Lambda attached to the current GET and PATCH vendor-leads routes. Confirm its table configuration and that the routes retain their existing JWT authorizer. Add `PROGRAM_INTEREST_TABLE_NAME=BandStandProgramInterest`, preserving `TABLE_NAME` and all other environment settings. The program-interest write Lambda does not need to change.
2. On the signup/vendor Lambda execution role, apply the scoped access in `dynamodb-policy.json`, preserving unrelated role policies. The subscriber table requires GetItem, PutItem, Scan and UpdateItem. The program-interest table requires Scan only. Verify table names and ARNs against the deployed configuration before applying.
3. Package the updated source from this revision, not the older tracked ZIP:
   `python3 -m zipfile -c /tmp/bandstand-submissions-lambda.zip lambda_function.py`
   Upload that ZIP to the existing signup/vendor Lambda with the existing `lambda_function.lambda_handler` handler. Do not replace the program-interest Lambda. Keep the prior backend version available for rollback.
4. After Amplify deploys the updated site, sign into the same admin link. Verify that the inbox loads and shows the form filters. Do not export or copy real contact details for a smoke test. If the dashboard says program interest is not connected, check the table setting and its read permission. Old email-only records intentionally stay labeled Source unknown; none are reclassified or deleted.

The website sends a form source on new signup requests. A food vendor application and a signup from the same email remain separate. The exported CSV is vendor-only and uses the active filters. Submissions do not imply acceptance or a booking.

### Local verification

`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py'`

`node --test tests/inbox.test.cjs`

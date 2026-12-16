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

## Vendor business questionnaire

The [vendor page](https://bandstandmedia.org/vendors/#register) collects business and contact names, industry, location, products or services, partnership interests, optional website or social link, and setup notes. The dedicated food vendor form and homepage email signup stay in place. Answers appear as **Vendor business questionnaire** in the protected Submissions Inbox and in its filtered vendor CSV. Older signups stay unchanged.

Before the website goes live, run `bash scripts/deploy-vendor-questionnaire.sh` from the reviewed checkout in AWS CloudShell (Ohio). It updates only the existing signup Lambda code, saves its previous ZIP, verifies the deployed hash, and checks the new request type without creating a lead. If the Submissions Inbox Lambda setup was never applied, also follow the inbox rollout instructions above for program-interest records. Do not upload the older tracked signup ZIP. If the new page is published before this backend, it retains the visitor's answers and does not report a false success.

## Public URL checks

Use `https://bandstandmedia.org` for public URLs. Add each new indexable page once in `sitemap.xml`, use that same absolute URL in the page's canonical tag, and link to that URL. List folder routes with a trailing slash, not `/index.html`. Do not list redirected, duplicate, or intentionally unindexed pages. The Amplify build runs `python3 scripts/validate-seo.py` before publishing; it can also be run from the checkout.

The build check covers repository files, not the live CDN. Hostname redirects are managed separately in Amplify. Save the existing Amplify redirect rules before changing them, and retain all unrelated rules. If consolidating the hosts, add a permanent domain-only 301 from `https://www.bandstandmedia.org` to `https://bandstandmedia.org`, not a wildcard path on the source hostname. Verify that a www deep link lands on the same path on non-www, test existing public entries such as vendor registration and the resource pages, and verify `/admin/vendor-leads/` still loads the sign-in flow without submitting a real form. If paths or sign-in regress, restore the prior rules. See [AWS Amplify redirect examples](https://docs.aws.amazon.com/amplify/hosting/userguide/redirect-rewrite-examples.html).


### Music Exchange inquiry rollout

The music-labels page and Music Exchange interest form reuse the Ohio signup Lambda and the protected Submissions Inbox. There is no new table, public read API, or automatic mailing-list enrollment.

1. From the reviewed checkout, run `python3 -m unittest discover -s tests` and `python3 scripts/validate-seo.py`.
2. Before publishing the frontend, run `bash scripts/deploy-vendor-questionnaire.sh` in the existing BandStand AWS CloudShell (Ohio). Despite its name, it deploys the complete `lambda_function.py` to the existing signup Lambda after verifying its routes and saving a rollback ZIP.
3. Verify the Music Exchange handler without creating a lead:
   ```sh
   curl -sS -i -H 'Content-Type: application/json' \
     -d '{"type":"music_exchange_interest_v1"}' \
     https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com
   ```
   Expect HTTP 400 with “Enter your information and agree to be contacted about Music Exchange.”
4. Merge and wait for Amplify. When ready, submit one clearly labeled test inquiry and check the protected Submissions Inbox under Form → Music Exchange interest. Do not use a real prospect for this check.

#!/usr/bin/env bash
# Run from the reviewed checkout before Amplify publishes the questionnaire.
# Requires the existing BandStand Ohio AWS account and AWS CLI, jq, Python, curl.
set -euo pipefail
export AWS_REGION=us-east-2 AWS_DEFAULT_REGION=us-east-2 AWS_PAGER=""
umask 077
account=950725739970
api=6pnfk4d1eb
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
src="$root/lambda_function.py"
grep -Fq 'def save_vendor_questionnaire(body):' "$src"
[[ $(aws sts get-caller-identity --query Account --output text) == "$account" ]] ||
  { echo "Stopped: use the BandStand AWS account."; exit 1; }

work=$(mktemp -d "${TMPDIR:-/tmp}/bandstand-vendor.XXXXXX")
aws apigatewayv2 get-routes --api-id "$api" > "$work/routes.json"
route() {
  jq -er --arg key "$1" --arg default "${2:-no}" '
    ([.Items[] | select(.RouteKey==$key)] |
     if length>0 or $default=="no" then . else input | [.Items[] | select(.RouteKey=="$default")] end)
    | select(length==1) | .[0] | select(.Target|startswith("integrations/"))
    | if ($key | contains("/admin/")) then select(.AuthorizationType=="JWT" and (.AuthorizerId|length)>0) else . end
    | .Target | split("/")[1]
  ' "$work/routes.json" "$work/routes.json"
}
resolve() {
  aws apigatewayv2 get-integration --api-id "$api" --integration-id "$1" --query IntegrationUri --output text |
    jq -Rer --arg account "$account" 'capture("(?<arn>arn:aws:lambda:us-east-2:"+$account+":function:[A-Za-z0-9_-]+)(/invocations)?$").arn'
}
fn=$(resolve "$(route 'POST /' yes)")
for method in GET PATCH; do
  target=$(resolve "$(route "$method /admin/vendor-leads")")
  [[ "$fn" == "$target" ]] ||
    { echo "Stopped: vendor signup and the protected admin routes use different Lambda functions."; exit 1; }
done

aws lambda get-function-configuration --function-name "$fn"   --query '{Handler:Handler,Table:Environment.Variables.TABLE_NAME,Status:LastUpdateStatus}' |
  jq -e '.Handler=="lambda_function.lambda_handler" and .Table=="BandStandMediaSubscribers" and .Status=="Successful"' >/dev/null
cp "$src" "$work/lambda_function.py"
python3 -m py_compile "$work/lambda_function.py"
python3 -m zipfile -c "$work/vendor-lambda.zip" "$work/lambda_function.py"
curl -fsSL "$(aws lambda get-function --function-name "$fn" --query Code.Location --output text)" -o "$work/previous-lambda.zip"

# No IAM, environment, API route or data changes. The previous ZIP is the rollback.
echo "Updating ${fn##*:}; previous Lambda ZIP saved in $work."
aws lambda update-function-code --function-name "$fn"   --zip-file "fileb://$work/vendor-lambda.zip" --query LastUpdateStatus --output text
aws lambda wait function-updated --function-name "$fn"
expected=$(openssl dgst -sha256 -binary "$work/vendor-lambda.zip" | openssl base64 -A)
aws lambda get-function-configuration --function-name "$fn" --query '{Status:LastUpdateStatus,Sha:CodeSha256}' |
  jq -e --arg sha "$expected" '.Status=="Successful" and .Sha==$sha' >/dev/null
base="https://$api.execute-api.us-east-2.amazonaws.com"
# Validation-only tests: no contact details and no writes.
status=$(curl -sS --max-time 15 -o "$work/district-validation.json" -w '%{http_code}' -H 'Content-Type: application/json' -d '{"type":"district_quote_v1"}' "$base")
[[ "$status" == 400 ]] && jq -e '.form=="district_quote_v1"' "$work/district-validation.json" >/dev/null
echo "District quote backend verified (validation only, no request created)."
status=$(curl -sS -o "$work/validation.json" -w '%{http_code}'   -H 'Content-Type: application/json' -d '{"type":"vendor_questionnaire_v1"}' "$base")
[[ "$status" == 400 ]] && jq -e '.questionnaire=="vendor_questionnaire_v1"' "$work/validation.json" >/dev/null
http=$(curl -sS -o /dev/null -w '%{http_code}' "$base/admin/vendor-leads?view=submissions")
case "$http" in
  401|403) echo "Vendor questionnaire backend verified. Admin sign-in is still required." ;;
  *) echo "Unexpected admin response: HTTP $http."; exit 1 ;;
esac

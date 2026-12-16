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
public_target=$(jq -er '
  [.Items[] | select(.RouteKey == "POST /")] |
  if length == 0 then empty else select(length == 1) | .[0] |
    select(.AuthorizationType == "NONE") | .Target end
' "$work/routes.json" || true)
if [[ -z "$public_target" ]]; then
  public_target=$(jq -er '
    [.Items[] | select(.RouteKey == "$default")] | select(length == 1) |
    .[0] | select(.AuthorizationType == "NONE") | .Target
  ' "$work/routes.json")
fi
[[ "$public_target" =~ ^integrations/[a-z0-9]+$ ]] ||
  { echo 'Stopped: no valid public integration target.'; exit 1; }
jq -e --arg target "$public_target" '
  [.Items[] | select(.RouteKey == "GET /admin/vendor-leads" or .RouteKey == "PATCH /admin/vendor-leads")] |
  length == 2 and all(.[]; .Target == $target and .AuthorizationType == "JWT" and ((.AuthorizerId // "") | length > 0))
' "$work/routes.json" >/dev/null ||
  { echo 'Stopped: inbox routes are not protected by JWT or do not share the signup integration.'; exit 1; }
fn=$(aws apigatewayv2 get-integrations --api-id "$api" --region us-east-2 --output json |
  jq -er --arg id "${public_target#integrations/}" --arg account "$account" '
    [.Items[] | select(.IntegrationId == $id and .IntegrationType == "AWS_PROXY")] |
    select(length == 1) | .[0].IntegrationUri |
    capture("(?<arn>arn:aws:lambda:us-east-2:"+$account+":function:[A-Za-z0-9_-]+)(/invocations)?$").arn
  ')
[[ -n "$fn" ]] || { echo 'Stopped: no matching Lambda.'; exit 1; }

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
# Validation-only test: no contact details and no writes.
status=$(curl -sS -o "$work/validation.json" -w '%{http_code}'   -H 'Content-Type: application/json' -d '{"type":"vendor_questionnaire_v1"}' "$base")
[[ "$status" == 400 ]] && jq -e '.questionnaire=="vendor_questionnaire_v1"' "$work/validation.json" >/dev/null
http=$(curl -sS -o /dev/null -w '%{http_code}' "$base/admin/vendor-leads?view=submissions")
case "$http" in
  401|403) echo "Vendor questionnaire backend verified. Admin sign-in is still required." ;;
  *) echo "Unexpected admin response: HTTP $http."; exit 1 ;;
esac


if grep -Fq 'def save_music_exchange(body):' "$src"; then
  status=$(curl -sS --max-time 15 -w '%{http_code}' -o "$work/music-check.json" \
    -H 'Content-Type: application/json' -d '{"type":"music_exchange_interest_v1"}' "$base")
  [[ "$status" == 400 ]] || { echo "Unexpected Music Exchange response: HTTP $status."; exit 1; }
  jq -e '.message | contains("about Music Exchange")' "$work/music-check.json" >/dev/null
  echo 'Music Exchange backend verified. No inquiry was created.'
fi

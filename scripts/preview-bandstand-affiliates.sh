#!/usr/bin/env bash
# Read existing settings, run local tests, and generate a no-execute AWS preview.
set -euo pipefail
export AWS_REGION=us-east-2 AWS_DEFAULT_REGION=us-east-2 AWS_PAGER="" SAM_CLI_TELEMETRY=0
umask 077
for tool in aws jq sam python3; do
  command -v "$tool" >/dev/null || { echo "Stopped: $tool is not available."; exit 1; }
done
account=950725739970
api=6pnfk4d1eb
client=4bsrumhbfn8ne7mo56a8obnq3t
email=fansb2270@gmail.com
[[ "$(aws sts get-caller-identity --query Account --output text)" == "$account" ]] ||
  { echo "Stopped: this isn't the BandStand Media AWS account."; exit 1; }
[[ "$(aws apigatewayv2 get-stage --api-id "$api" --stage-name '$default' --query AutoDeploy --output text)" == "True" ]] ||
  { echo 'Stopped: BandStand default stage is not set to auto-deploy.'; exit 1; }
auth=$(aws apigatewayv2 get-routes --api-id "$api" --output json | jq -er '
  .Items as $items
  | select(all($items[]; .RouteKey != "GET /admin/affiliates" and .RouteKey != "POST /admin/affiliates" and .RouteKey != "POST /affiliate-click"))
  | [$items[] | select(.RouteKey == "GET /admin/vendor-leads" or .RouteKey == "PATCH /admin/vendor-leads")] as $admin
  | select(($admin | length) == 2 and all($admin[]; .AuthorizationType == "JWT"))
  | ($admin | map(.AuthorizerId) | unique)
  | select(length == 1) | .[0] | select(type=="string" and test("^[A-Za-z0-9]+$"))
') || { echo 'Stopped: the existing API routes did not match the expected setup.'; exit 1; }
issuer=$(aws apigatewayv2 get-authorizer --api-id "$api" --authorizer-id "$auth" --output json |
  jq -er --arg client "$client" '
    select(.AuthorizerType == "JWT" and (.JwtConfiguration.Audience | index($client)))
    | .JwtConfiguration.Issuer
    | select(test("^https://cognito-idp[.]us-east-2[.]amazonaws[.]com/us-east-2_[A-Za-z0-9]+$"))
  ') || { echo 'Stopped: unable to verify the existing BandStand Cognito authorizer.'; exit 1; }
pool=${issuer##*/}
sub=$(aws cognito-idp list-users --user-pool-id "$pool" --filter "email = \"$email\"" --output json |
  jq -er --arg email "$email" '
    [.Users[] | select(.Enabled == true and .UserStatus == "CONFIRMED")
      | (.Attributes | map({key:.Name,value:.Value}) | from_entries)
      | select(.email == $email and .email_verified == "true")
      | .sub | select(test("^[0-9a-fA-F-]{36}$"))]
    | if length == 1 then .[0] else error("Owner not uniquely verified") end
  ') || { echo 'Stopped: unable to verify the existing BandStand administrator.'; exit 1; }
cd "$(dirname -- "${BASH_SOURCE[0]}")/../backend/affiliates"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_affiliate_crm
sam validate --lint --template-file template.yaml --region "$AWS_REGION"
sam deploy --template-file template.yaml --stack-name bandstand-media-affiliates \
  --region "$AWS_REGION" --resolve-s3 --capabilities CAPABILITY_IAM --no-execute-changeset \
  --parameter-overrides "ExistingApiId=$api" "ExistingAuthorizerId=$auth" "OwnerClientId=$client" "OwnerSub=$sub"
echo 'Preview only. No live affiliate routes or records were changed.'

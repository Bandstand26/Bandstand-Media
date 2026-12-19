#!/usr/bin/env bash
# Prepare, never execute, a change set for the existing BandStand affiliate stack.
set -euo pipefail
export AWS_REGION=us-east-2 AWS_DEFAULT_REGION=us-east-2 AWS_PAGER="" SAM_CLI_TELEMETRY=0
for tool in aws jq sam python3; do
  command -v "$tool" >/dev/null || { echo "Stopped: $tool is not available."; exit 1; }
done
[[ "$(aws sts get-caller-identity --query Account --output text)" == 950725739970 ]] ||
  { echo "Stopped: use the BandStand Media AWS account."; exit 1; }
stack=bandstand-media-affiliates
api=6pnfk4d1eb
client=4bsrumhbfn8ne7mo56a8obnq3t
cd "$(dirname -- "${BASH_SOURCE[0]}")/../backend/affiliates"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_affiliate_portal test_affiliate_crm
config=$(aws cloudformation describe-stacks --stack-name "$stack" --output json) ||
  { echo "Could not read the existing affiliate stack. Check it in CloudFormation before proceeding."; exit 1; }
identity=$(jq -ce --arg api "$api" --arg client "$client" '
  .Stacks | select(length==1) | .[0]
  | select(.StackStatus=="CREATE_COMPLETE" or .StackStatus=="UPDATE_COMPLETE" or .StackStatus=="UPDATE_ROLLBACK_COMPLETE")
  | (.Parameters | map({key:.ParameterKey,value:.ParameterValue}) | from_entries)
  | select(.ExistingApiId==$api and .OwnerClientId==$client)
  | select(.ExistingAuthorizerId | test("^[A-Za-z0-9]+$"))
  | select(.OwnerSub | test("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"))
' <<<"$config") || { echo "Stopped: the stack is not ready or its existing settings differ."; exit 1; }
unset config
auth=$(jq -r .ExistingAuthorizerId <<<"$identity")
sub=$(jq -r .OwnerSub <<<"$identity")
aws apigatewayv2 get-routes --api-id "$api" --output json | jq -e --arg auth "$auth" '
  .Items as $routes
  | all(["GET /admin/affiliates","POST /admin/affiliates"][]; . as $key |
      [$routes[] | select(.RouteKey==$key and .AuthorizationType=="JWT" and .AuthorizerId==$auth)] | length==1)
    and all($routes[]; .RouteKey != "GET /affiliate/me" and .RouteKey != "GET /affiliate-portal-config")
' >/dev/null || { echo "Stopped: BandStand routes no longer match the expected pre-portal setup."; exit 1; }
sam validate --lint --template-file template.yaml --region "$AWS_REGION"
sam deploy --template-file template.yaml --stack-name "$stack" --region "$AWS_REGION" \
  --resolve-s3 --capabilities CAPABILITY_IAM --no-execute-changeset \
  --parameter-overrides "ExistingApiId=$api" "ExistingAuthorizerId=$auth" "OwnerClientId=$client" "OwnerSub=$sub"
unset sub identity
echo "Preview only. Do not execute until the exact changes have been reviewed."

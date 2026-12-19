# BandStand Media · Affiliates

Public chooser: `https://bandstandmedia.org/partners.html?ref=<partner code>`.
Private workspace: `https://bandstandmedia.org/admin/vendor-leads/#affiliates`, using the existing BandStand admin sign-in.

One name creates one opaque partner code. Both product options carry that code to their existing product pages. Counts are non-unique outbound click attempts and are not proof of a sale. The public endpoint stores only aggregate counts for an active code; it exposes no partner, user, or payment data. The private API additionally checks the existing BandStand Cognito app and the verified owner's subject.

After independently verifying a successful Stripe payment and the referral, register it by Payment Intent ID once. A Podiumora plan that includes Écriture counts once as Podiumora. Confirm refunds before sending a commission; record payouts only after sending them elsewhere. The affiliate workspace does not initiate payments or change billing/entitlements, and does not infer Stripe attribution from clicks.

## Preview safely

From a pinned checkout of the reviewed branch in BandStand Media's AWS CloudShell (Ohio), run:

```sh
bash scripts/preview-bandstand-affiliates.sh
```

The script verifies the existing BandStand API, JWT authorizer and confirmed owner before generating a no-execute CloudFormation change set. No vendor routes, Cognito settings, submissions tables, or Écriture resources are modified. The preview should show only the affiliate table, function and role, one dedicated integration, three new routes, and their individual Lambda permissions. Do not execute if anything else is shown.

After review and authorization, apply the new stack before merging the website. Confirm both admin routes reject signed-out calls with 401. Then open Affiliates while signed in and use a designated test partner to verify both outbound counts on the real chooser. Do not initiate a checkout for this verification. Pause the test partner afterward. Keep all previously deployed vendor functionality unchanged. Removing the affiliate stack removes only its routes and compute; the table is retained.

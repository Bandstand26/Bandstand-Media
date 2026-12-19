# BandStand affiliate portal

- Shoppers go to `/partners.html?ref=<code>`. The share code routes traffic and never signs anyone in.
- BandStand owners use `/admin/vendor-leads/#affiliates` to create partner codes, record verified purchases, and mark separately sent payouts.
- Invitees sign into `/affiliate-dashboard.html` using a separate, invitation-only Cognito pool. An invite is created only on the owner's explicit direction after confirming the recipient and existing partner code. Public sign-up is disabled. No affiliate account is created by the website.

An operator creates an account in the **bandstand-media-affiliate-portal** user pool, not the BandStand admin pool. Use the invitee's confirmed email address in the email field and copy that partner's exact code into the immutable `custom:partner_code` attribute at creation. Use an individual approved invite; never share or paste credentials in chat. A typo in the assignment is corrected by disabling the incorrectly linked account and creating the correct one, not editing the claim. Disable an account in this pool to revoke future sign-in; issued browser tokens expire in at most five minutes.

The server verifies the separate login and queries the index only for the partner code placed in that verified identity. Reports contain recorded sales and payouts marked sent, not live Stripe totals, amounts, refunds, or guaranteed commissions. Partners cannot write anything. Recorded dates are when the owner entered a sale. The lookup is read-only, uses a short-lived login, and does not expose the names of customers or any Stripe identifiers. Payout updates may briefly lag because the sales index updates asynchronously.

## Verify before inviting anyone

1. In AWS Ohio review a no-execute change set for `bandstand-media-affiliates`. For a first install, use the existing guarded preview script from this revision. If the affiliate stack is already deployed, update that exact stack preserving all previous parameters (and inspect the existing route IDs). The only existing durable resource change should be an additive secondary index on AffiliateTable. The old affiliate function may show a shared package code reference change; never replace the table, vendor API/stage, owner authorizer, or owner account.
2. After deploying the reviewed change set, wait for the `SalesByPartner` index to become ACTIVE before testing. Check both existing owner routes still require auth, `GET /affiliate/me` rejects signed-out use, and the config endpoint exposes only the hosted login domain and app client ID.
3. Use two designated test affiliates so that distinct test records cannot be confused with live data. Confirm each sees only their own records, without customer info or payment IDs. Confirm each affiliate cannot use the owner endpoints. No Stripe payment is needed; run browser/API checks against test data rather than adding made-up transactions to the live ledger.
4. Verify the buyer page still works independently of the dashboard. No changes to checkout, passwords in the owner account, production partner invites, or commission settings are part of this change.

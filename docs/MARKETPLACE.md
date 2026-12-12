# Ardoka marketplace pilot v0.2

Run the existing setup commands in README.md, then open http://127.0.0.1:8765/marketplace. The 3D editor remains at /. SQLite migrates additively on startup; keep a backup of data before upgrading.

Seller: choose a shop label, list a product with stock, category, SKU, photo, dimensions and price. Generate a WaveSpeed 3D asset optionally. Existing studio products can be published by editing inventory. Client: choose a test buyer alias, search catalog, order products, join a group campaign and see test orders/reservations.

Group pricing example (illustrative): retail 50,000 DZD; 5 units at 45,000 DZD, 10 units at 40,000 DZD. Joining reserves actual stock. Seller may settle after the deadline or upon reaching the highest tier. All active commitments convert to orders at the same best unlocked price. If minimum not met at expiry, or seller cancels, stock is returned. No payment is collected. Expired campaigns require explicit settlement by seller. Inventory edits set AVAILABLE stock excluding holds. Cancellation releases stock; fulfilled orders cannot be cancelled. Saved room shopping list supports an all-or-nothing test checkout across sellers; general multi-product cart is still pending. The quote counts each placed object, verifies inventory and snapshots price. A changed quote or insufficient stock prevents checkout.

## Pilot boundaries
Local only. Actor names are not authentication. No private records or real transactions. No real payment gateway, tax/shipping, refunds, seller verification, automated settlement worker, subscriptions, tenant isolation, full inventory ledger, or production authorization. The underlying editor still has manually entered room dimensions and heuristic recommendations. Live WaveSpeed calls require your key and consume credits. Generated assets need QA before use. Do not expose publicly.

## Commercial roadmap
1. Auth, verified seller workspaces, role-based permissions, tenant isolation, audit trail, product moderation and safe uploads.
2. Product variants, physical stock ledger, cart, shipping quotes, taxes, checkout, payment authorizations/refunds, COD workflow, fraud controls and time-based campaign settlement.
3. Scene-to-cart bill of materials, budget fitting, room-fit confidence, shared designs, seller analytics, favorites, wish lists, designer partners.
4. Measured room reconstruction, automated geometry QA, placement constraints, WebXR after browser performance tests.
5. Production database migration (PostgreSQL), durable jobs, asset object storage, backup/restore, rate limits, observability, cost tracking, staged deployment, legal/privacy review.

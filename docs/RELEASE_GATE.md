# Ardoka v1.0 release gate

This is an active development branch, NOT a certified commercial v1.0. Main is unchanged.
User constraints: WaveSpeedAI only, SQLite, local no-login testing, prices in DZD.
The owner will supply/select the final placement algorithm. app/placement.py is its integration boundary; the old bounded heuristic remains only as a provisional implementation.

## Current capabilities
- Seller inventory, photo-to-GLB job, visual tags, conditional group discounts, saved room quotes and test orders.
- Room photo + prompt + budget, cached Qwen catalog selection, editable rectangular architectural shell with reviewed openings/obstacles, relative depth and estimated metric point-cloud reference with calibration.
- Replacements, fixed-pose bounded budget substitutions, geometry validation, camera orbit, scene editing, undo/redo and persisted prior layouts.
- Permanent generated assets, content validation, local DZD cost reservation ledger, known-prediction recovery. Old remote-only asset URLs need migration/recovery before expiration.
- API regression and real Chromium/WebGL smoke workflows. Paid WaveSpeed calls are not part of CI. Point cloud is not automatically converted to an authoritative complete room shell.

## Required release acceptance (do not mark passed without evidence)
1. **Geometry:** benchmark multiple measured real rooms (including door/window/stair geometry, occluded surfaces, nonrectangular rooms), establish quantitative error tolerances, compare depth/AI proposals to measurements, validate correction flow and preservation of architectural features. Automatic complete shell reconstruction remains open.
2. **Placement:** integrate owner's chosen algorithm; test valid and impossible layouts, rotation, door clearance, walkability, support relationships (floor/wall/table), aesthetic relationships, geometry boundaries and budgets. The current engine handles floor-standing objects only.
3. **Catalog:** live image-to-GLB calls, quality verification of actual generated geometry/textures, asset reuse, product variants and consistent inventory; wall and tabletop decor support not implemented. Product photos and model rights must be checked.
4. **Editor:** browser smoke passes only if CI says so. Real Windows browser/mobile performance, real GLB loading, point-cloud calibration, undo/redo, revisions and manual geometry correction require field acceptance. Locking currently applies only to budget substitution. Photorealistic rendering and multi-layout proposals remain open.
5. **AI:** live WaveSpeed key and funded test allowance; verify all actual endpoints, returned payloads, output hostnames, error handling, rates, expired outputs, request accounting. Estimated DZD ledger is not a billing statement; configure real rate and billing reconciliation. Never commit keys.
6. **Commerce:** group settlement and inventory consistency; automated expiry, product variants, actual payment/refund and delivery are open. No real payments in pilot.
7. **Public deployment:** no-login/shared SQLite pilot must stay loopback-only. Authentication/tenant authorization, production data/storage/jobs, privacy, admin, backup and restore drills, rate limiting, HTTPS and real payment gateway must be completed before public deployment. User approval/credentials are required for real financial transactions. No public release is authorized here.
8. **VR:** separate later phase per owner's plan; do not require it for the initial browser release.

## Local launch
git fetch origin
git switch dev
git pull --ff-only origin dev
python -m pip install -r requirements.txt
python -m pytest -q
Set WAVESPEED_API_KEY in your environment; optional ARDOKA_DZD_PER_USD and ARDOKA_DAILY_AI_LIMIT_DZD.
python run.py
Open http://127.0.0.1:8765. Back up data before upgrading.

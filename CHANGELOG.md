# Changelog

## 0.2.0 — 2026-12-10

- Add structured public-page adapters and explicit content/blocker states for WeChat, Weibo, Zhihu, Xiaohongshu, Douyin, Taobao/Tmall and JD.
- Match embedded article/post/video data to the requested content identity; avoid treating metadata, recommendations, login pages, challenges and application shells as target content.
- Add product-field extraction for matching JD mobile state and linked product JSON-LD. Accept only finite numeric prices, preserve login/masked price states, and require attributable title plus price or real details for product success.
- Add regression coverage for product price validation, SKU matching, title provenance and linked versus unlinked product descriptions.
- Add a manifest-allowlisted release package workflow and per-platform native verification procedure.
- Record the current native health and seven-platform `WORKER_FAILED` exit-2 blocker separately from prior successful baselines. Fresh native platform validation requires a DSH restart and repeat calls; no new live-content success is claimed.

Live platform access is network- and page-dependent. See `docs/platform-verification.md`; only results produced by direct DSH native-tool calls are recorded as live outcomes.

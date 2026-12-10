# Changelog

## 0.2.1 — 2026-12-10

- Extract a rendered Douyin video caption when embedded aweme data is null, using only the returned DOM. Require a matching target canonical/OG identity, exactly one h1, and agreement with the page title; retain embedded-state precedence and access-control failure states.
- Preserve Xiaohongshu business error 300031 as an unavailable result with empty data and a specific explanation. This response does not establish deletion or successful note-body extraction.
- Add six regressions for caption extraction, identity/heading boundaries, access denial, business errors, and preservation of full public share query parameters.
- Install 0.2.1 through the DSH plugin manager and record exact native arguments and complete returns for the two focused targets. Douyin browser mode returned the actual caption with matching ID, `ok: true`, `content` and `source: douyin-dom`; Xiaohongshu remained blocked by upstream business error 300031 with empty data. The other five platforms were not rerun, and fixtures or metadata do not count as live content success.

## 0.2.0 — 2026-12-10

- Add structured public-page adapters and explicit content/blocker states for WeChat, Weibo, Zhihu, Xiaohongshu, Douyin, Taobao/Tmall and JD.
- Match embedded article/post/video data to the requested content identity; avoid treating metadata, recommendations, login pages, challenges and application shells as target content.
- Add product-field extraction for matching JD mobile state and linked product JSON-LD. Accept only finite numeric prices, preserve login/masked price states, and require attributable title plus price or real details for product success.
- Add regression coverage for product price validation, SKU matching, title provenance and linked versus unlinked product descriptions.
- Add a manifest-allowlisted release package workflow and per-platform native verification procedure.
- Record the current native health and seven-platform `WORKER_FAILED` exit-2 blocker separately from prior successful baselines. Fresh native platform validation requires a DSH restart and repeat calls; no new live-content success is claimed.

Live platform access is network- and page-dependent. See `docs/platform-verification.md`; only results produced by direct DSH native-tool calls are recorded as live outcomes.

# Legacy inventory (read-only) - what The Signal reuses, and how

Read from `main` @ 83f14b2 on 2026-12-09. Legacy files are NEVER edited; adapters in `signal_platform/adapters/` import and call them.

## Entrypoints (not called by Signal)
- `main.py` - production run (`run2.yml`, cron `17 */3 * * *`). Writes the Google Sheet. Signal does NOT call `main()` (it would write the legacy Sheet and touch SMTP state).
- `config.py` - legacy tunables; importing it only reads env (`API_KEYS` -> env via setdefault). Safe to import.

## Signal sources reused (signal dict: company, country, source_platform, signal, source_url, evidence, domain_hint, people[])
| Legacy module | Callable | Signal category | Adapter |
|---|---|---|---|
| `sources/hiring.py` | `fetch()` | Hiring | `adapters/legacy_sources.py` connector `hiring` |
| `sources/funding.py` | `fetch()` | Funding | connector `funding` |
| `sources/shopify.py` | `fetch(prior)` | D2C_Shopify | connector `shopify` |
| `sources/ats.py`, `shopify_reviews.py`, `producthunt.py` | `fetch(deadline=)` via `batch1.SOURCES` | Hiring / Broken_Tracking_Review / Launch | connector per name |
| `sources/youtube.py`, `social_dorks.py`, `launches.py`, `marketplaces.py`, `competitor_reviews.py` | `fetch(deadline=)` via `batch2.SOURCES` | Help_Request / Launch / Store_Listing / Competitor_Complaint | connector per name |
| `sources/batch1.py` | `fetch(budget, sources)` | runner | not used (Signal has its own fair queue) |

## Enrichment reused
| Legacy | Callable | Used for |
|---|---|---|
| `core/auditor.py` | `audit(company, hint)` -> {domain, emails, phones, socials, industry, audit_facts, root, meta} | company audit, industry hint |
| `core/stakeholders.py` | `extract(root, extra_people)` -> [{name, role, track, priority...}] | decision-makers (5 tracks, cap 8) |
| `core/contacts.py` | `deep_emails(root, domain, homepage_html)` | on-domain emails |
| `core/verifier.py` | `layer1`, `dns_info`, `permutations`, `detect_pattern`, `verify` | syntax/MX/pattern (no SMTP) |
| `core/dedup.py` | `norm_email`, `li_slug`, `fingerprint` | identity normalisation |
| `core/qc.py` | `score(lead)` | lead score |
| `core/models.py` | `COLUMNS` (24) | Sheets export column contract |

## Explicitly NOT reused by Signal
- `core/smtp_gate.py`, `core/safety_guard.py`, `core/apiverify.smtp_last_resort` - shared-server SMTP stays owned by the legacy cron and its ceilings (60/day). Signal never performs SMTP probing.
- `core/sheets_sync.py` - writes the legacy Sheet; Signal has its own Sheets outbox (`signal_platform/adapters/sheets_outbox.py`).
- `core/alert.py` - Telegram; Signal uses its own events.

## Network safety
Legacy `core/net.py` uses one `requests.Session` (`net._S`). The adapter mounts an SSRF-checking transport on that session object at runtime (no file edit), so every legacy fetch inside Signal passes `signal_platform/security/ssrf.py`.

## Legacy schemas
- Sheet 24 columns (`core/models.COLUMNS`), tabs Raw_Leads, Hot_Leads_Ready, Needs_SMTP_Check, Master_Dedup_Index, Do_Not_Contact, State, Domain_Cache. Signal never writes these tabs.

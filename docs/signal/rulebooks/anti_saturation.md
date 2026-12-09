# Rulebook: anti-saturation (SIG-31..39)

Goal: one buyer (lead) is not sold to many competing tenants in the same industry at once.

1. Identity is multi-ID: email, E.164 phone, canonical profile URL. Each is HMAC-SHA256'd with `CONTACT_LOCK_HMAC_KEY` app-side; lock tables hold only HMACs (zero PII). Any one matching ID blocks (SIG-34).
2. Same-industry exclusivity: a lead locked by tenant A in industry X is blocked for every other tenant in X for >= 30 days (`campaigns.exclusivity_days >= 30`) (SIG-37). Other industries are allowed, subject to velocity.
3. Cross-industry velocity (SIG-32): a touch = a distinct (tenant, industry) claim in the last 30 days. Touches 1-2 are free (cross-industry allowed), the 3rd needs a 7-day cooling gap since the last touch, the 4th is refused (VELOCITY_CAP).
4. Hoarding: `tenant_quotas.daily_lock_quota` caps new locks per tenant per UTC day; untouched locks (`engaged_at IS NULL`) are released after 14 days by `reap_idle_locks()` (SIG-31).
5. Won shield: a Won conversion extends the lock to 90-180 days, max `max_won_shields_per_30d` per tenant (SIG-33).
6. B2B company lock blocks OTHER same-industry tenants from the company domain; the locking tenant may claim many distinct decision-makers there (SIG-35). Contacts are never deduped by company domain (SIG-36).
7. Delivery uniqueness `(tenant_id, contact_id, signal_fingerprint)`: an old signal is blocked forever; a fresh signal newer than the last delivery is allowed from day 31 (SIG-38).
8. Gate order in `settle_accepted_item_atomic` (SIG-39): Origin -> Global suppression/tombstone -> Tenant blocklist -> Geo & freshness -> Cross-industry velocity -> `claim_industry_lead_locks` -> unique delivery + 1 credit. Any rejection = REJECTED, 0 credits, 0 locks.
9. Locks are only touched through SECURITY DEFINER functions owned by `signal_lock_mgr`; HMACs are sorted before `FOR UPDATE` (no deadlocks).

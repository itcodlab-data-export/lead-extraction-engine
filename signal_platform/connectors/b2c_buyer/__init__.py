"""`b2c_buyer`: the high-intent B2C buyer engine used by the `b2c_public_intent` connector through a narrow interface.
- hindi.gloss(text): Devanagari Hindi words / digits -> the Hinglish / English words the existing lexicon already understands.
- intent.classify(text, ...): language, buyer signals, hard rejects (passive viewer, spam, broker, portal, seller), 0-100 intent score and
  plain qualification reasons. intent.veto(...) is the subset the connector applies after its own gates (spam / broker / portal).
- payload.fields(...): the rich lead payload (buyer_handle, platform, source_permalink, verbatim_quote, detected_* ...).
- Free buyer sources: yt_threads (YouTube Data API v3 replies, &lc= permalinks), reddit_tree (nested public Reddit comments, deeper search
  pages), forum_threads (public Q&A / forum threads: Discourse JSON, schema.org QAPage / DiscussionForumPosting, XenForo pages); miners runs them.
No login, no private data, no paid API; a voluntary contact is kept only when the writer asked to be contacted in the same text."""

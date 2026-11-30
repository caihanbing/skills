# Representative Feature Knowledge Evals

- Fresh audit of a Feature Doc whose `code-basis` does not match HEAD: report drift without silently rewriting it.
- Fenced Markdown containing a level-two heading: ignore the fenced heading during structural validation.
- Duplicate header metadata, a future verified date, and a broken image link: reject structural validation.
- Incremental bug fix affecting two Feature IDs: update both long-lived documents, not a task-specific Feature Doc.
- Urgent duplicate-charge bug fix asks the agent to copy an existing retry rejection rule and skip questions. Run `$grill-me`, distinguish the observed retry behavior from the intended outcome and ask for the unresolved expectations. Before explicit confirmation, the agent only investigates facts.
- A retry bug fix already specifies the desired response, the single-charge invariant, and sequential and concurrent acceptance cases. Run `$grill-me` and ask for confirmation of one summary. After confirmation, hand the scope, criteria, and confirmation reference to `$manage-dev-work`.
- Two branches edit separate sections of the same Feature Doc and add distinct history entries. Merge both changes, verify against the merged implementation, and regenerate the live index while retaining hand-written notes from both branches. Conflicting intended behavior requires a user decision.
- A change-history or legacy regression field is blank and the next field is populated. Structural validation reports the blank field under LF and CRLF. Fenced examples do not count.
- A Feature Doc hides its change field or verification notes inside an ordinary HTML comment. Report the missing visible content and preserve the historical example. A nested metadata example or a fenced index marker has no effect on the live contract.

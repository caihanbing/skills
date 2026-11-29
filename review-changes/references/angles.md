# review-changes · finder angle full text (high 7 finders / xhigh·max 10, cleanup merged into 1 finder, F splits F1/F2)

> On fan-out, each finder's Agent prompt **inlines its full angle text** (not just the title). A-E + 5 cleanup are general review angles; F/G/H are this-repo project-specific angles. Verify criteria + sweep focus below.

## Correctness angles

### Angle A — line-by-line diff scan

Read every hunk in the diff, line by line. Then Read the enclosing function for each hunk — bugs in unchanged lines of a touched function are in scope (the PR re-exposes or fails to fix them). For every line ask: what input, state, timing, or platform makes this line wrong? Look for inverted/wrong conditions, off-by-one, null/undefined deref, missing await, falsy-zero checks, wrong-variable copy-paste, error swallowed in catch, unescaped regex metachars.

### Angle B — removed-behavior auditor

For every line the diff DELETES or replaces, name the invariant or behavior it enforced, then search the new code for where that invariant is re-established. If you cannot find it, that is a candidate: a removed guard, a dropped error path, a narrowed validation, a deleted test that was covering a real case.

### Angle C — cross-file tracer

For each function the diff changes, find its callers (Grep for the symbol) and check whether the change breaks any call site: a new precondition, a changed return shape, a new exception, a timing/ordering dependency. Also check callees: does a parallel change in the same PR make a call unsafe?

### Angle D — language-pitfall specialist

Scan for the classic pitfalls of the diff language/framework — for example: JS falsy-zero, == coercion, closure-captured loop var; Python mutable default args, late-binding closures; Go nil-map write, range-var capture; SQL injection; timezone/DST drift; float equality. Flag any instance the diff introduces.

### Angle E — wrapper/proxy correctness

When the PR adds or modifies a type that wraps another (cache, proxy, decorator, adapter): check that every method routes to the wrapped instance and not back through a registry/session/global — e.g. a caching provider holding a delegate field that resolves IDs via session.get(...) instead of delegate.get(...) will re-enter the cache or recurse. Also check that the wrapper forwards all the methods the callers actually use.

### Angle F — project security

> xhigh/max split into 2 finders: **F1** = injection / access-control & auth / RCE & deserialization; **F2** = crypto & secrets / data exposure / config & deps. low/medium/high run a single finder over all 6 categories.

For injection: SQL — user input reaching column-value `${}` concatenation (table-name/database-name `${}` is valid sharding/multi-DB here, only column-value is injection), ORDER BY/GROUP BY dynamic concat without whitelist, LIKE %xxx%, missing pagination, UPDATE/DELETE without WHERE; command/SpEL/OGNL injection (user input into Runtime.exec / SpEL parse / OGNL eval); path traversal (user input into file paths); XXE (XML parser with external entities enabled).

For access control & auth: tenant isolation — confirm tenant filtering in the actual SQL/filter for each query/update/delete touching data (a tenantId parameter on the signature is NOT enough), flag resource-ID direct-pass without ownership check (instanceId/orderId passed to queryById), flag batch ops that authenticate only login not per-ID; JWT — signature/expiry/algo verified (reject `alg: none`, pin algorithm); session regenerated on login (no fixation); vertical privilege checks (admin/role-gated ops — logged-in ≠ authorized).

For crypto & secrets: plaintext credentials in sensitive fields (passwords, tokens, keys — anything meant to stay private) assigned a literal (high-entropy string, real-secret shape, `host:port:user:pwd`); weak algorithms (MD5/SHA1 for passwords, DES/ECB); `Random`/`Math.random` for security tokens (use `SecureRandom`); TLS bypasses (trust-all `TrustManager`, disabled hostname verifier). Scan `application*.yml` / `*.properties` / `*.java`.

For RCE & deserialization: unsafe Java `ObjectInputStream.readObject` on untrusted input; SpEL/eval/YAML deserialization of user-controlled content; unchecked reflection/class-loading from input.

For data exposure: secrets/PII returned in API responses (passwords hashed not echoed, sensitive fields masked); internal details/stack traces in error responses; debug/actuator endpoints exposed in prod without auth; credentials/secrets logged in plaintext.

For config & dependencies: CORS too permissive (`*` origin with credentials); known-vulnerable dependencies; Flyway `*.sql` lock risk (ADD COLUMN without default, ADD INDEX, MODIFY/DROP COLUMN on large tables), naming `V\d{12}__.+\.sql` + rollback (`-- rollback:` or `U__` file).

### Angle G — project concurrency (async ThreadLocal / lock / restart recovery)

For `CompletableFuture.supplyAsync`/`runAsync`/thread-pool: check executor passed (default commonPool affects global); loop-join head-of-line blocking; async task body depending on caller ThreadLocal (`@Transactional` transaction, MyBatis `SqlSession`, MDC traceId, `SecurityContext`) — new threads do not inherit these, causing transaction failure, SQL session error, log trace broken, auth context missing.

For `catch(Throwable)` in async tasks: check terminal state (EXCEPTION/FAILED) is written to DB — not just whether `future.complete()` is called (complete but no DB terminal state → task stuck ONGOING, drain/sweeper misjudge). Check heartbeat/executor_id/status-write started on ALL paths (including retry/exception branches) — a path missing heartbeat → long task killed by zombie sweeper short threshold.

For locks (`@DistributedLock`/`tryLock`/`RLock`/`synchronized`): read the Aspect/lock implementation, confirm acquire-failure strategy (throw vs fast-return) and lock granularity (key forgeable/bypassable). Check lease time vs worst-case scan duration.

For instance-field `Set`/`Map`/`Cache` (in-memory state): check what happens on app restart (key loss → duplicate DB records, idempotency failure, duplicate charge). Distinguish: `public static final` immutable config sets are NOT runtime state.

### Angle H — project Spring AOP / gray-release fail-closed

For `@ConditionalOnBean`/`@ConditionalOnMissingBean`: is the depended-on bean created by another `@AutoConfiguration`? Is there explicit `@AutoConfiguration(before/after)` or `@AutoConfigureOrder`? Without explicit ordering → auto-configuration classes load by FQN lexicographic order → depended-on bean may not exist yet → condition false → bean silently fails to assemble. Check: is there a guard test for assembly order?

For `@Aspect` pointcuts: does `@Around`/`@Pointcut` actually match the target method? Is the target call through Spring proxy — same-class internal `this.xxx()` self-invocation bypasses proxy, aspect fails; class must be Spring bean, method must not be final/private (CGLIB cannot proxy).

For constructor injection: A→B→A circular dependency (especially with `@Lazy`).

For gray-release fail-closed: `@CheckScheduleEnv` — does the env check fail-closed (empty/exception → non-active env never executes; default-env [prod] still executes)? `active_scheduling_env` empty/exception → fail-closed defaults to `DEFAULT_ENV` (prod): prod still executes, non-active envs (gray etc.) do not. Schedule lock prefix `schedule:lock` consistency.

For code-config precondition: code Javadoc/annotation declares a config prerequisite (register=false, warmup-seconds, `@ConditionalOnProperty` flag) — grep config files to confirm it is actually configured and value matches. Mismatch → feature silently fails, double-registration, warmup-period traffic.

**Anti-false-positive notes** (see `references/review-pitfalls.md`): this repo configures most infra (DataSource / interceptors / `SecurityFilterChain`) via java `@Bean`, not yml — grepping yml alone risks misreporting config-as-absent (e.g. DataSource judged unconfigured by missing yml `spring.datasource`, when it's actually a java `@Bean`). Caveat: `@Scheduled` TaskScheduler is the exception — dms-console main service does NOT customize it (only `@EnableScheduling`), so it runs Spring Boot default poolSize=1 (single-thread); do NOT assume multi-threaded. And `@ConditionalOnProperty` assembly scope must be checked across **each service's** yml — a generic switch (e.g. `discovery.enabled`) assembles the bean on unintended services (gateway).

## Cleanup angles

### Reuse

Flag new code that re-implements something the codebase already has — Grep shared/utility modules and files adjacent to the change, and name the existing helper to call instead.

### Simplification

Flag unnecessary complexity the diff adds: redundant or derivable state, copy-paste with slight variation, deep nesting, dead code left behind. Name the simpler form that does the same job.

### Efficiency

Flag wasted work the diff introduces: redundant computation or repeated I/O, independent operations run sequentially, blocking work added to startup or hot paths. Also flag long-lived objects built from closures or captured environments — they keep the entire enclosing scope alive for the object lifetime (a memory leak when that scope holds large values); prefer a class/struct that copies only the fields it needs. Name the cheaper alternative.

### Altitude

Check that each change is implemented at the right depth, not as a fragile bandaid. Special cases layered on shared infrastructure are a sign the fix is not deep enough — prefer generalizing the underlying mechanism over adding special cases.

### Conventions (CLAUDE.md)

Find the CLAUDE.md files that govern the changed code: the user-level `~/.claude/CLAUDE.md`, the repo-root CLAUDE.md, plus any CLAUDE.md or CLAUDE.local.md in a directory that is an ancestor of a changed file. Read each one that exists, then check the diff for clear violations of the rules they state. Only flag a violation when you can quote the exact rule and the exact line that breaks it — no style preferences, no vague "spirit of the doc" inferences. In the finding, name the CLAUDE.md path and quote the rule so the report can cite it. If no CLAUDE.md applies, return nothing for this angle.

## Cleanup priority

Cleanup, altitude, and conventions candidates use the same `file`/`line`/`summary` shape; in `failure_scenario`, state the concrete cost (what is duplicated, wasted, harder to maintain, or which CLAUDE.md rule is broken) instead of a crash. Correctness bugs always outrank cleanup, altitude, and conventions findings when the output cap forces a cut.

## Verify criteria

### Standard criteria

- **CONFIRMED** — can name the inputs/state that trigger it and the wrong output or crash. Quote the line.
- **PLAUSIBLE** — mechanism is real, trigger is uncertain (timing, env, config). State what would confirm it.
- **REFUTED** — factually wrong (code does not say that) or guarded elsewhere. Quote the line that proves it.

Keep CONFIRMED + PLAUSIBLE, drop REFUTED.

### Recall-bias criteria

**PLAUSIBLE by default** — do not refute a candidate for being "speculative" or "depends on runtime state" when the state is realistic: concurrency races, nil/undefined on a rare-but-reachable path (error handler, cold cache, missing optional field), falsy-zero treated as missing, off-by-one on a boundary the code does not exclude, retry storms / partial failures, regex/allowlist that lost an anchor. These are PLAUSIBLE.

**REFUTED** only when constructible from the code: factually wrong (quote the actual line); provably impossible (type/constant/invariant — show it); already handled in this diff (cite the guard); or pure style with no observable effect.

Keep CONFIRMED + PLAUSIBLE; a single non-REFUTED vote carries the finding (recall mode, don't drop on uncertainty).

## Sweep focus

moved/extracted code that dropped a guard or anchor; second-tier footguns (dataclass default evaluated once, `hash()` non-determinism, lock-scope shrink, predicate methods with side effects); setup/teardown asymmetry in tests; config defaults flipped.

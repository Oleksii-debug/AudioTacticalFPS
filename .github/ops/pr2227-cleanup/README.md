# Finite PR 2227 queue maintenance

This isolated operations branch cancels only explicitly listed obsolete first-attempt pull-request runs from `resonance/unified-product-final-20261205`. It does not merge into a product branch, change existing workflows, activate an owner, compile the application, or claim product acceptance.

## Reviewed scope

The frozen plan contains 98 unique targets and seven disjoint protected replacement runs. Read-only preparation proved strict ancestor relationships, unchanged workflow definitions, and complete nonempty queued job inventories. Live guards repeat repository, PR, workflow, attempt, immutable head, replacement viability and target job-state checks before each cancellation request. The nested historical PR head SHA is intentionally not used as a run identity.

The operation permits at most 100 cancel requests and 750 total API requests within 240 seconds, stops before spending the last 250 API requests, serializes cancellation requests at least one second apart, and never retries a cancellation. The job timeout is five minutes. Authorization errors, throttling and ambiguous transport stop further writes. Ineligible or changed targets are excluded.

The cancel API has no atomic queued-state precondition: a job can start after the final GET. The receipt explicitly records this race, accepted requests, confirmed cancellations, exclusions and incomplete outcomes separately. HTTP 202 is not treated as confirmation.

## Validation and activation

The corrected worker passed 32 fake-API safety tests, including malformed/incomplete inventories, queued runs with failed jobs, empty inventories, identity changes, protected replacements, rate/deadline limits, and ambiguous POST results. The exact 98-target plan was validated without network access. The workflow bootstrap checks the raw plan and worker SHA256 before execution.

The reviewed base is `f6178f726c5ad8d1ebf64fab037acac139380637`. All 57 pre-existing push listeners exclude the exact operations branch; no create or workflow_run listeners exist at that base. Activation is only the first push to `ops/resonance-queue-cleanup-a206-20261205`, never a product PR. Only the standard repository job token is used, with contents:read, actions:write and pull-requests:read. There are no checkout or third-party actions.

The original runtime receipt is emitted between `BEGIN_QUEUE_MAINTENANCE_RECEIPT` and `END_QUEUE_MAINTENANCE_RECEIPT` in the job log. A published commit or successful local safety suite does not establish that any remote cancellation happened.

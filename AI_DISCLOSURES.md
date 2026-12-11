# AI Disclosures

CXL Sentinel is human-directed software built with AI-assisted development tools. The human
maintainer owns the product decisions, deploy-tracking semantics, architecture, security
boundaries, and final release judgment. AI assistance is used to reduce the time spent on routine
execution, not to replace human responsibility for the parts of the system that require operations
reasoning, notification design, or risk judgment.

This document describes responsibility and decision ownership. It is not a line-by-line authorship
ledger: AI tools may generate, transform, or suggest code inside a human-owned area, but the human
maintainer defines the behavior, reviews the result, and remains accountable for accepting it.

A note on terminology: the Sentinel "agent" is a conventional system daemon that watches git
repositories. It is not an AI agent and contains no language model.

## Human responsibility

The human maintainer is responsible for the following parts of the project.

### Product direction and domain interpretation

- Choosing the deploy-tracking problem: detect `HEAD` changes on manually deployed servers and turn
  them into trustworthy notifications.
- Defining event semantics: what counts as a deploy, how events are deduplicated
  (`server_id + repo_alias + commit_hash`), and how environments group.
- Deciding the digest model: UTC-anchored windows, batching rules, and the `[NOTIFY]` immediate
  bypass.

### Complex functional areas

The human maintainer owns the design, invariants, acceptance criteria, and final review for the
functional core, including:

- `agent/detector.py`, `agent/collector.py`, and `agent/reporter.py`: HEAD-change detection,
  commit-range metadata, and the offline queue that preserves events across outages.
- `api/auth.py`: bearer tokens hashed with SHA-256 at rest and the `agent` / `admin` / `readonly`
  role boundaries.
- `api/digest_scheduler.py`: the 60-second tick, digest window math, and delivery bookkeeping.
- `api/notifications/`: rule matching, template rendering, secret redaction, and provider routing
  (SMTP/SendGrid).
- Install and runtime hardening decisions: unprivileged `sentinel` user, `git safe.directory`
  handling, and systemd unit constraints.

AI tools may assist with implementation inside these files, but they do not independently define
the rules above. The human maintainer decides the intended behavior, resolves ambiguity, evaluates
tradeoffs, and accepts or rejects the implementation.

### Privacy, security, and architecture

- Establishing the trust model: tokens hashed at rest, HTTPS required in production, all input
  validated, and the agent running without privileges.
- Defining what commit metadata is collected and what is redacted from notification templates.
- Deciding to keep the open-source core UI-free (CLI + email) and host the dashboard in a separate
  SaaS sibling, with the trust boundary between them.

### User experience, quality bar, and release approval

- Defining CLI workflows (`manage.py`, `doctor`, `print-install`), email templates, and branding
  rules.
- Reviewing all code changes. Code review is performed by the human maintainer for every change,
  whether the change was written by a human or with AI assistance.
- Reviewing tests and deciding when a release ships.

## AI-assisted execution

AI assistance is used primarily for repeatable, mechanical, or high-volume work performed within
human-defined constraints.

### Routine implementation

- Scaffolding routers, schemas, config loaders, and repetitive data-access code from an established
  pattern.
- Applying mechanical refactors, import updates, naming changes, and syntax formatting across
  files.
- Implementing routine plumbing (install scripts, systemd units, config examples) after inputs,
  outputs, and failure rules are defined.

### Testing and QA support

- Expanding test matrices, fixtures, and regression cases from human-defined invariants (detector,
  collector, reporter, auth, digest math, renderer).
- Running automated tests, collecting failures, and narrowing likely causes.
- Checking repeated edge cases such as offline queues, malformed configs, and provider failures.

Passing automation is evidence, not final authority. The human maintainer decides whether the test
models the intended behavior and whether the behavior is correct for the product.

### Documentation and maintenance

- Drafting and restructuring documentation from confirmed project behavior.
- Producing checklists, release notes, and other repetitive maintenance material.

## Execution layers

Work follows a human-controlled sequence:

1. **Human intent:** the maintainer defines the operations problem, constraints, and expected
   outcome.
2. **Human functional design:** event semantics, digest rules, security boundaries, and acceptance
   criteria are established before routine implementation is delegated.
3. **AI-assisted execution:** AI tools may scaffold, implement repetitive code, perform mechanical
   changes, draft tests, or propose a solution inside those boundaries.
4. **Automated verification:** tests and focused diagnostics exercise the implementation.
5. **Human review:** the maintainer reviews every change for behavior, security, and correctness.
6. **Human release decision:** only the maintainer accepts the change and decides whether it ships.

When a task moves from routine execution into event semantics, authentication, notification policy,
or architecture, responsibility returns to the human decision layer. AI output is treated as a
proposal until it has been reviewed and accepted.

## Runtime boundary

AI assistance is part of the development process, not a runtime feature of Sentinel. The agent and
the central API contain no AI model and make no calls to AI services. Deploy detection, digest
scheduling, and email rendering are deterministic application code driven by configuration and
templates. Commit metadata, tokens, and recipient addresses are never sent to an AI service in
order for Sentinel to operate.

---

*Owner: Craft & Logic. Last reviewed: 2026-12-10.*

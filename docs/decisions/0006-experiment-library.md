# ADR 0006 — Experiment library revisions and run policy

- **Status** Accepted for implementation by the owner's approval of the experiment usability plan.
- **Decision** An experiment library entry has one editable head and immutable revisions. Each run points to the exact saved revision or a hidden revision with the selected policy. A policy override keeps the other scenario inputs intact. Archived entries retain their revisions and run links. Hard deletion applies only to entries without any run history.
- **Lifecycle** Changes to a library head and run admission are serialized in the repository. Superseded, archived and run-only revisions remain readable. The active head is the only revision that accepts new runs. An active or queued run blocks removal.
- **Compatibility** SQLite v2 migrates existing experiments into single-revision entries. The existing experiment and run IDs continue to resolve. Clients that omit a run policy use the selected experiment revision's default policy.
- **Scope** This decision covers the owner-requested experiment flow. Existing simulation rules and policy algorithms supply the available choices.

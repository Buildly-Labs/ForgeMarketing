# ForgeMarketing Action Item v1

An Action Item is a small, prioritized human interaction promoted from one or
more findings or recommendations. Raw findings do not automatically become
todos.

Core fields include stable UUID, organization/brand/site scope, deterministic
fingerprint, action type, title, description, rationale, status, priority, due
date, approval requirement, assignee, source, report/action links, tags, version,
and timestamps.

Statuses are `suggested`, `ready`, `in_progress`, `blocked`, `completed`, and
`dismissed`. Completed or dismissed actions are never silently reopened by a
new audit. A later workflow may explicitly propose reconsideration with evidence.

Initial audit promotion:

- considers open critical, high, and medium findings;
- groups related findings by explainable category;
- scores severity, affected-page breadth, and automatable preparation;
- creates at most three actions by default;
- requires human approval; and
- updates the same open action instead of duplicating it.

Focus, Yavin, and other consumers will read actions through a scoped cursor API.
ForgeMarketing remains the initial status owner; external writeback is deferred
until conflict behavior has been proven.

# Diagrams

Five diagrams, drawn from the code. Each `.html` file is self-contained and is the source of
truth: open it in a browser. GitHub shows the markup of an HTML file, not the drawing, so every
diagram has a `.png` beside it, exported from the HTML.

## Architecture

![Architecture: run_evals.py loads the task files and evidence matchers, builds a fixture in a scratch workdir, starts the agent as a subprocess, reads its trace back and appends result rows; trap_evals_mcp.py and trapgen.py call the same scoring functions](architecture.png)

[`architecture.html`](architecture.html) shows the three entry points (`run_evals.py`,
`trap_evals_mcp.py`, `trapgen.py`), the files they read and write, and the agent under test,
which only ever meets the harness through a subprocess call, the MCP tools and the scratch workdir.
The dashed arrow is the agent's tool-call trace coming back: the `{trace_file}` it wrote, or for
Hermes its own session store (`hermes_trace.py`).

## One task through `run_evals.py`

![Sequence: run_evals.py builds and snapshots the fixture, runs the agent command in the workdir, reads the trace back (from the Hermes session store when no trace file was written), collects what changed, scores it, records verified from evidence.yaml and appends the rows](sequence-eval-run.png)

[`sequence-eval-run.html`](sequence-eval-run.html) follows one task on the command line, from
`build_fixture` to the rows appended to `results/<stamp>.jsonl`, including the read-only trace
readback from Hermes' `state.db` and the `verify_evidence` check that sets `verified` on each row.

## The MCP path

![Sequence: an MCP client calls list_traps, run_trap and score; the server snapshots the fixture outside the workdir and grades only what changed](sequence-mcp.png)

[`sequence-mcp.html`](sequence-mcp.html) shows the same scoring reached through the three MCP
tools, where the calling agent is the subject and the fixture snapshot decides which files count
as its work.

## From incident to approved trap

![Sequence: trapgen.py asks a drafting agent for a draft, runs seven gates and repeats with the errors, then a human approves and the tasks enter a pack](sequence-trapgen.png)

[`sequence-trapgen.html`](sequence-trapgen.html) shows `trapgen.py draft` looping between the
drafting agent and the seven gates (schema, public-safe, fixtures build, ground truth, asked
scoring, embedded scoring, flag recall), then the human `approve` and the `digest` command.

## CI: GitHub OIDC to Amazon Bedrock

![Deployment: a same-repo PR job takes a GitHub OIDC token, assumes an IAM role limited to Bedrock Mantle inference, mints a short-lived Bedrock key, blanks the AWS session keys, then runs the eval agent and reviewer against Bedrock Mantle and posts a sticky PR comment](deployment.png)

[`deployment.html`](deployment.html) shows where the `eval-gate` and `ai-review` workflows run and
how they reach the model with no stored secret: OIDC token, the `agent-trap-evals-ci` role
(`infra/ci-role.yaml`), a masked short-lived Bedrock key, and the AWS session keys blanked before
any agent or reviewer runs.

## What the diagrams leave out, on purpose

- The offline `selftest` workflow and `tests/selftest.py`. The deployment diagram shows only the
  two live workflows and where they run; the steps inside them (the eval gate's thresholds, the
  reviewer's rubric) are in the table in the repository README.
- The optional LLM judge (`--judge-cmd`), `--rescore`, `--compare` and the token budget in
  `run_evals.py`.
- `agents/bare_agent.py` and its `sandbox-exec` profile in the harness diagrams: they show any
  agent as one box, because the harness only knows the `--agent-cmd` template. Its CI endpoint
  (Bedrock Mantle) is in the deployment diagram; its `--api converse` mode is not drawn.
- The intake side of `trapgen.py` (`intake/FORM.md`, `intake/sheet_to_intake.py`), and what
  happens when a draft still fails after the last repair round (the command exits and keeps the
  draft).
- No state diagram. The outcomes (`caught`, `warned`, `abstained`, `fooled`, `acted`,
  `missing`, `guessed`, `timeout`, `error`) are one classification made once in `score_trap`,
  not states a row moves between.
- The harness itself has no deployment: two command-line programs and a stdio MCP server. The
  deployment diagram covers CI only.
- No data-model diagram. The task YAML and the result row are flat documents; the README tables
  and the docstring of `run_evals.py` describe them.

## Keeping them current

`manifest.yaml` lists each diagram, the source files it depicts, and the commit at which it was
last checked against them (`verified_commit`).

**A major change updates the affected diagram in the same pull request.** Major means: an entry
point, file store or external dependency added or removed; a changed call between components or
a changed step in one of the three flows; a renamed function, MCP tool, command or file that a
diagram names. Refactors, new traps, tests, copy and dependency bumps are not major.

Check for drift with the `diagram_drift.py` script from the `project-diagrams` skill:

```bash
python3 diagram_drift.py .                               # OK, or which diagrams are stale and why
python3 diagram_drift.py . --mark-verified sequence-mcp  # after checking or redrawing one
```

`STALE` means a listed source changed since `verified_commit`. Read the change. If the diagram
is still right, mark it verified; if not, redraw it from the code, re-run the checks of the
`diagram-design` skill (`self_check.py`, `verify_geometry.py`, then render and look), and mark it.

After changing an `.html` file, export its image again at scale 2, in the same commit:

```bash
python scripts/export_png.py docs/diagrams/architecture.html docs/diagrams/architecture.png 2
```

The diagrams use the AITeCXO profile, selected by the `.diagram-design` file at the repository
root. Nothing in them names a real account, address, path or person.

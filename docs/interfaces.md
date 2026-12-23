# Interfaces

All interfaces use the same service, so the same permissions and rules apply. Start the application with `uv run proof-before-autonomy serve`.

## JSON API

The interactive reference is at <http://localhost:8000/api/docs>. Paths start with `/api/v1`.

| Path | Purpose |
| --- | --- |
| `GET /requirements` | What a plan needs for a service on a date |
| `POST /cases`, `GET /cases`, `GET /cases/{id}` | Submit and read cases |
| `POST /cases/{id}/evaluate` | Assess the current version. Safe to repeat. Needs a role that may assess |
| `POST /cases/{id}/amendments` | Add evidence as a new version |
| `POST /cases/{id}/decision` | Record a human decision |
| `GET /cases/{id}/history`, `GET /traces/{id}` | Versions, and how the route was chosen |
| `GET /policies`, `/policies/search`, `/policies/{id}/versions` | Policies and clause search |
| `POST /evals/runs`, `GET /evals/runs/{id}`, `POST /gate/decisions` | Evaluate a release |
| `GET /calibration`, `GET /health` | Judge calibration, and status |

Send `X-Demo-Actor` to choose a persona, for example `um-reviewer`. The default is `learner`, which cannot decide anything. This is a simulation and not authentication.

```console
curl -X POST localhost:8000/api/v1/cases/PA-00001/decision \
  -H "X-Demo-Actor: um-reviewer" -H "Content-Type: application/json" \
  -d '{"case_version": 1, "decision": "APPROVE", "reason": "All four criteria are documented."}'
```

Errors always look like this. They name the field and the problem, and never repeat document text or reasons:

```json
{"error": {"code": "...", "message": "...", "remediation": "...", "trace_id": "..."}}
```

## FHIR-shaped endpoints

`POST /fhir/Claim/$submit` takes a Bundle whose first entry is a `Claim` with `use` set to `preauthorization`. It returns a `ClaimResponse`. `GET /fhir/Claim/$inquire?identifier={case}` returns the current one.

This is shaped after the HL7 Da Vinci Prior Authorization Support guide and is **not a conformant implementation**:

- Only the fields it uses are checked. There is no profile or terminology validation.
- A pended or escalated case is described in plain fields instead of the guide's review-action extension.
- `$inquire` is a simple GET by case number. The guide's operation takes a Bundle.
- Ready for review is returned as `queued` with no authorization number, because no person has approved it.

Questionnaire answers are turned into text and read like any other document, so they get the same screening. An answer of false or "no" becomes "Not confirmed: …", never a bare statement of the question. Every attachment and answer is read, and a type that cannot be read is an error, not a silent gap.

## MCP server

`uv run proof-before-autonomy mcp` speaks MCP over standard input and output. A typical client configuration:

```json
{
  "mcpServers": {
    "proof-before-autonomy": {
      "command": "uv",
      "args": ["--directory", "/path/to/proof-before-autonomy", "run", "proof-before-autonomy", "mcp"]
    }
  }
}
```

| Tool | Returns |
| --- | --- |
| `get_case` | A case, with a warning that its documents are untrusted |
| `list_missing_evidence` | What to ask the provider for |
| `draft_rationale` | The checked draft, marked as a draft |
| `search_policy_clauses` | Clauses in force on a date, with version, dates and owner |
| `get_policy_version` | One policy version |
| `run_evaluation_slice` | One slice of a release's results |
| `get_trace_summary` | Steps, versions and the rule that fired |

### Try it with MCP Inspector

[MCP Inspector](https://github.com/modelcontextprotocol/inspector) is a separate client, and needs Node.js. Version 2.13.0 was tested. List the tools, then ask what one case is missing:

```console
npx @modelcontextprotocol/inspector --cli uv run proof-before-autonomy mcp --method tools/list
npx @modelcontextprotocol/inspector --cli uv run proof-before-autonomy mcp --method tools/call --tool-name list_missing_evidence --tool-arg case_id=PA-00002
```

The server loads five guided cases the first time it runs. `PA-00002` is the one with a missing record.

### Resources, prompts and writes

There are also two resources (`policy://catalog`, `report://evaluation`) and two prompts (`review_case`, `investigate_slice`).

`record_human_decision`, `publish_policy` and `promote_candidate` do not exist unless the operator sets `PBA_MCP_WRITES=1`. The operator also sets who is acting, with `PBA_MCP_ACTOR`. See [ADR-0006](adr/0006-mcp-writes-disabled.md).

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `PBA_DATABASE_URL` | SQLite file in `~/.proof-before-autonomy` | Use `sqlite://` for a throwaway database |
| `PBA_HOME` | The repository | Folder that holds `data` and `prompts` |
| `PBA_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | Host names the server answers to |
| `PBA_MCP_WRITES` | `0` | `1` registers MCP write tools |
| `PBA_MCP_ACTOR` | `learner` | Persona used by the MCP server |

# Security and privacy

Use a dedicated environment and review [pinned provider revisions](src/grits_agent/versions.json) before installing them. Installing or invoking a provider runs external software with the permissions of your account. Inspect its documentation, dependencies, credentials, quotas and any order confirmation. The CLI preview and built-in examples need no data accounts.

`grits update` is an offline comparison of local markers and bundled pins. A matching marker alone does not prove package integrity. Keep the provider directory private and trusted. Only `--apply` authorizes software installation. The maintainer's `scripts/providers.py --github` checks public GitHub metadata and requires Git. Review the resulting diff and provider code before installing any changed revision.

`catalog discover` inspects metadata only at a trusted path or its immediate children. Keep its local path names private. A workspace query with `--plan` may read local values to check QC. It returns counts and proposed search windows. It does not contact data services, execute suggested commands, or authorize orders.

## Online lookup and confirmation

`query --online` is opt-in. It sends product names, requested or missing periods and, where needed, coordinates or grid bounds to fixed HTTPS catalogue endpoints. These requests can reveal an area of interest or gaps in local holdings. Use `--plan` for sensitive locations. Metadata lookup does not attach credentials or follow arbitrary links from a response. Treat returned metadata as untrusted and verify coverage, size, access terms and quotas separately.

Only confirm a reviewed job in a trusted CLI or Python session. The identifier binds a fresh lookup to the workspace and action. It is neither a password nor proof of authorization. The confirmed provider can access its own credentials, make network requests and consume quotas. The Agent requires an explicit per-job MiB limit for the two bounded download actions. Other actions generate plans or run checks. A separate manual invocation through `grits run` has the provider's own safeguards and permissions.

Keep `.grits/requests/` private. Review files, manifests and provider logs may contain identifiers, paths and sensitive information. Failed steps leave their working directory for inspection. Do not publish it, follow suggested commands from logs blindly or retry a transfer without checking any partial files.

## MCP access

The default server has no workspace. It provides five read-only tools using bundled files and synthetic examples. It offers no shell, arbitrary file reader, installer, remote search, data download or order tool. Use an absolute interpreter path from a trusted environment and keep the working directory separate from untrusted code.

A workspace server requires `mcp --online` to expose `online_plan`. This adds one read-only, open-world tool without a confirmation or execution interface. Hosts should require consent before sending location data.

Only configure `--workspace` for inputs that the host is permitted to process. Local registrations, archives and metadata must be trusted. A workspace selects input roots. It is **not an operating-system sandbox**. The host may retain requests and responses, including locations, time ranges, quality counts and measurements. CLI output may include source IDs. Keep secrets, identifiers and paths out of metadata fields. Use the default server when data cannot leave the machine.

Never publish credentials, local manifests, raw archives, logs with paths or notebook outputs. Keep data-service authentication in provider-managed local settings. This client does not require any AI provider key.

## Reporting a problem

Report a vulnerability privately to the repository owner through a private contact channel. Include the commit, affected command and a minimal example using synthetic inputs. Omit tokens, local paths and private observations. For ordinary issues, use the [issue tracker](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/issues).

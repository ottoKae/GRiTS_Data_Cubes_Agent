# Security and privacy

Use a dedicated environment and review [pinned provider revisions](src/grits_agent/versions.json) before installing them. Installing or invoking a provider runs external software with the permissions of your account. Inspect its documentation, dependencies, credentials, quotas and any order confirmation. The CLI preview and built-in examples need no data accounts.

## MCP access

The default server has no workspace. It provides five read-only tools using bundled files and synthetic examples. It offers no shell, arbitrary file reader, installer, remote search, data download or order tool. Use an absolute interpreter path from a trusted environment and keep the working directory separate from untrusted code.

Only configure `--workspace` for inputs that the host is permitted to process. Local registrations, archives and metadata must be trusted. A workspace selects input roots. It is **not an operating-system sandbox**. The host may retain requests and responses, including locations, time ranges, quality counts and measurements. CLI output may include source IDs. Keep secrets, identifiers and paths out of metadata fields. Use the default server when data cannot leave the machine.

Never publish credentials, local manifests, raw archives, logs with paths or notebook outputs. Keep data-service authentication in provider-managed local settings. This client does not require any AI provider key.

## Reporting a problem

Report a vulnerability privately to the repository owner through a private contact channel. Include the commit, affected command and a minimal example using synthetic inputs. Omit tokens, local paths and private observations. For ordinary issues, use the [issue tracker](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/issues).

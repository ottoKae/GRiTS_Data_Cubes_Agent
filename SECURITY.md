# Security and privacy

Use a dedicated environment and review [pinned provider revisions](src/grits_agent/versions.json) before installing them. Installing or invoking a provider runs external software with the permissions of your account. Inspect its documentation, dependencies, credentials, quotas and any order confirmation. The CLI preview and built-in examples need no data accounts.

`grits update` is an offline comparison of local markers and bundled pins. A matching marker alone does not prove package integrity. Keep the provider directory private and trusted. The CLI requires `--apply` for software installation. The optional Explorer installer requires a startup flag and a separate confirmation. The maintainer's `scripts/providers.py --github` checks public GitHub metadata and requires Git. Review the resulting diff and provider code before installing any changed revision.

`catalog discover` inspects metadata only at a trusted path or its immediate children. Keep its local path names private. A workspace query with `--plan` may read local values to check QC. It returns counts and proposed search windows. It does not contact data services, execute suggested commands, or authorize orders.

## Online lookup and confirmation

`query --online` is opt-in. It sends product names, requested or missing periods and, where needed, coordinates or grid bounds to fixed HTTPS catalogue endpoints. These requests can reveal an area of interest or gaps in local holdings. Use `--plan` for sensitive locations. Metadata lookup does not attach credentials or follow arbitrary links from a response. Treat returned metadata as untrusted and verify coverage, size, access terms and quotas separately.

Confirm a reviewed job only in a trusted local Explorer, CLI or Python session. The identifier binds a fresh lookup to the workspace and action. It is neither a password nor proof of authorization. The confirmed provider can access its own credentials, make network requests and consume quotas. Each NTL or S3 download and each [build](docs/USAGE.md#build-and-register) needs a positive per-job MiB limit. The default ERA5 action prepares a plan. With `--build`, confirmation authorizes the selected NCSS subsets, processing and local registration. A separate manual invocation through `grits run` has the provider's own safeguards and permissions.

With `--point-cube`, only reviewed assets may be sampled. The reader checks HTTPS byte ranges and validators before accepting a body. The budget covers product ranges across bands and quality layers. Allow separately for catalogue pages, authentication, signing, headers, transport overhead and any new attempt. This feature cannot enforce a network-wide or billing limit.

S1 and HLS use a local Earthdata Login entry for `urs.earthdata.nasa.gov`. Keep the netrc private. Basic authentication is restricted to the Earthdata authorization endpoint. Distribution hosts receive no login header or cookies. Landsat signing and any redirect parameters remain in memory. A changed host, range or validator can stop a job. Review the provider before retrying.

For gridded builds, keep the provider installation and the entire workspace private and trusted. NTL uses its own Earthdata Login configuration. S3 verifies its catalogue and reserves bytes per product request. The ERA5 processor uses one NCSS worker, a single attempt and a one-chunk reserve. The limit covers product payloads. Account separately for metadata, authentication, protocol overhead, new jobs and local storage.

A local read can start a fixed reader in the matching installed environment if the client's optional libraries are missing. The CLI command `catalog build JOB_ID` runs a fixed offline operation for an existing workspace job. It reads local manifests and files and can write native products, provenance and a registration. It has no transfer step. Keep untrusted job directories outside the workspace. Checksums help detect accidental changes. A person with write access can replace both files and their receipts.

Keep `.grits/requests/`, `.grits/batches/` and `.grits/points/` private. The Zarr store includes exact coordinates, native cell bounds, observation identifiers, raw pixel values and QA. Its digest detects changes relative to the local receipt. Protect the whole workspace and trust only inputs you control. Review files, manifests and provider logs may contain identifiers, paths and sensitive information. Failed steps leave their working directory for inspection. Do not publish it, follow suggested commands from logs blindly or retry a transfer without checking any partial files.

## Regional boundaries

Use trusted local WGS84 files. [Regional builds](docs/REGIONS.md) save normalized geometry without feature attributes. Keep the original file, `.grits/boundaries/`, `.grits/areas/` and job receipts private. They can identify a study site, acquisition times and source scenes. A workspace-enabled host may see saved names, bounds, variables and summaries. Only connect a workspace appropriate for that host. The MCP server accepts names and rectangles, never arbitrary file paths.

Online discovery can disclose bounding boxes or source tiles even for a polygon with holes. A confirmation includes the normalized boundary identity and a refreshed catalogue selection. A different polygon requires a fresh review. The same COG range controls and native transfer limits apply. The limit excludes catalogue requests and local storage. A native batch may remain available after a regional crop fails. Check the local registrations before retrying.

## Interactive Explorer

`grits explorer` binds only to IPv4 loopback on an automatically chosen port by default. Keep the private launch link in the terminal. The session secret moves from the URL fragment to per-tab storage. Browser API requests require the expected host, origin, session header and JSON body. Stop the process when finished. Never proxy, tunnel or expose this service to a shared network. Only use it on a trusted machine.

Select trusted folders locally. Additional folders are read-only inputs. New projects and their private logs stay in the writable library. Selecting a folder or inspecting a cube uses local files. Public catalogue searches and optional OpenStreetMap tiles can reveal your area of interest. Keep both off for sensitive work. The browser uses the operator's local provider setup without asking for credentials. A time-limited preview is bound to the running session. Stopping a batch takes effect between jobs. Closing the browser alone does not stop it.

The optional `--allow-install` flag exposes a per-tool installation button for the supported pinned providers. Review the target before confirming. This installs software under the running user's account and is independent of product download limits. The local server accepts no arbitrary executable, destination path or remote URL from the browser. MCP has no access to this confirmation interface.

## Projects and offline reports

Use a trusted local folder. Keep `project.yaml`, `.grits/`, inputs and exports private. The project's transfer ledger covers calls through this workspace. It cannot enforce provider billing or account quotas. Keep held reservations after failures with uncertain byte counts. Recheck provider receipts before increasing the ceiling. Standalone provider commands use their own controls.

The [Explorer snapshot](docs/PROJECTS.md) is a local HTML document with embedded scripts, geography, quality counts, series and sampled map values. Opening it needs no server. CSV exports can include values and grid identifiers. Review the contents before sharing any export. An ignored folder protects against accidental Git staging only. Keep credentials in the provider's approved local authentication mechanism.

## MCP access

The default server has no workspace. It provides five read-only tools using bundled files and synthetic examples. It offers no shell, arbitrary file reader, installer, remote search, data download or order tool. Use an absolute interpreter path from a trusted environment and keep the working directory separate from untrusted code.

A workspace server requires `mcp --online` to expose `online_plan`. This adds one read-only, open-world tool without a confirmation or execution interface. Hosts should require consent before sending location data.

Only configure `--workspace` for inputs that the host is permitted to process. Local registrations, archives and metadata must be trusted. A workspace selects input roots. It is **not an operating-system sandbox**. The host may retain requests and responses, including locations, time ranges, quality counts and measurements. CLI output may include source IDs. Keep secrets, identifiers and paths out of metadata fields. Use the default server when data cannot leave the machine.

Never publish credentials, local manifests, raw archives, logs with paths or notebook outputs. Keep data-service authentication in provider-managed local settings. This client does not require any AI provider key.

## Reporting a problem

Report a vulnerability privately to the repository owner through a private contact channel. Include the commit, affected command and a minimal example using synthetic inputs. Omit tokens, local paths and private observations. For ordinary issues, use the [issue tracker](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/issues).

# Atlas Sanitization Review

## Scope and Safety Constraints

This review prepares the repository for an internal white-listing review without
changing runtime behavior. Connection code, remote-system authentication,
network behavior, API contracts, database schema, business logic, and frontend
behavior were treated as read-only.

No discovered credential or connection value is reproduced in this document.

## 1. Files Scanned

The scan covered the complete workspace inventory.

- 117 project files outside `.venv` and generated `__pycache__` directories:
  - `Backend/`: 41
  - `Frontend/`: 31
  - `docs/`: 17
  - `tests/`: 12
  - `tools/`: 4
  - `instance/`: 3
  - `migrations/`: 3
  - Root configuration and documentation files: 6
- All Python, JavaScript, HTML, CSS, Markdown, text, JSON, SQL, PowerShell,
  batch, environment, XML, YAML, web-manifest, and ignore-rule files were
  scanned as text.
- 30 project images were checked for metadata. Documentation screenshots and
  the unit logo were also inspected visually.
- `instance/app.db` was inspected only for schema-level and aggregate
  sensitivity indicators; credential values were not printed.
- Filenames were scanned for databases, logs, exports, backups, temporary
  files, certificates, private keys, and screenshots.
- `.venv/` was inventoried as a generated third-party environment rather than
  audited as Atlas source. It contains installed packages and CA certificate
  bundles and must not be included in the white-listing source package.
- 92 generated `.pyc` files outside `.venv` were identified. They are ignored
  build artifacts, not source inputs.

## 2. Sensitive Patterns Searched

- Passwords, passphrases, secrets, tokens, API keys, encryption keys,
  credentials, private-key blocks, and certificate blocks.
- IPv4 addresses, URLs, hostnames, server names, usernames, namespaces, pod
  names, internal or operational names, and unit-identifying text.
- Absolute Windows and Linux paths, UNC-style paths, and environment-specific
  executable paths.
- Database, log, report, spreadsheet, PDF, backup, old, temporary, dump, and
  screenshot files.
- `TODO`, `FIXME`, `XXX`, and `HACK` comments.
- Environment-variable definitions and all `ATLAS_*` configuration references.

## 3. Findings

### High sensitivity

1. `.env`
   - Contains a configured administrator password and runtime configuration.
   - The encryption-key setting is empty.
   - The file is correctly excluded by `.gitignore`.
   - It must not be included in a white-listing or source-transfer package.

2. `instance/app.db`
   - Contains 7 system records, including 2 non-empty password fields,
     2 non-empty token fields, 4 non-empty host fields, and 2 non-empty
     username fields.
   - The password and token fields currently present in this database are not
     stored with the application's `enc:v1:` envelope.
   - It also contains 321 history rows and 26 pod-state rows, which may expose
     system, pod, version, status, and operational history information.
   - The file is correctly excluded by `.gitignore`.

3. Connection reference scripts under `docs/original_scripts/`
   - `SystemD_1.py` and `SystemD_2.py` contain non-placeholder literal host,
     username, and password values.
   - Other original scripts contain environment-specific executable paths,
     server/token fields, host fields, or credential fields, even where some
     values are currently empty.
   - These files were treated as connection-layer reference material and were
     not modified.

4. Documentation screenshots under `docs/sample_outputs/`
   - The screenshots expose combinations of local/UNC paths, workstation or
     project identifiers, usernames, internal hostnames, service/package
     names, pod names, and version outputs.
   - Image metadata did not contain EXIF tags, but the visible pixels contain
     information requiring manual clearance.

### Medium sensitivity

1. `docs/Atlas_Simulation.png`
   - Contains example private-network addresses, usernames, server labels,
     system names, commands, URLs, and local paths. These appear illustrative
     but still require confirmation before release.

2. Unit branding and identifying text
   - `Frontend/static/img/unit-logo-*`
   - `Frontend/static/img/unit-icon-*`
   - Related branding references in `Frontend/templates/`,
     `Frontend/static/css/atlas.css`, and `tools/generate_favicons.py`
   - These assets identify an internal unit and require organizational release
     approval.

3. Sample and fixture data
   - `instance/demo_pod_results.json`
   - `tests/fixtures/sample_outputs/`
   - `tools/seed_demo_data.py`
   - These contain sample system names, pod/service names, versions, private
     address ranges, `.local`-style endpoints, demo credentials/tokens, and
     Windows/Linux paths. They appear intended for tests or demonstrations,
     but they must be confirmed as synthetic.

4. Runtime connection adapters
   - `Backend/scripts/` obtains sensitive connection values from runtime
     configuration rather than hardcoding them.
   - `Backend/services/` contains expected credential, host, namespace, SSH,
     URL, and OpenShift handling.
   - These findings are architectural/functional references, not evidence of
     accidental literal secrets. The files remain read-only under this review.

### Low sensitivity or expected examples

- `.env.example` contains placeholders, safe loopback configuration, and
  non-secret operational defaults.
- `README.md` contains placeholder credential examples, loopback addresses,
  and generic example paths.
- Tests contain explicit test-only passwords, tokens, private-range addresses,
  `.local` endpoints, and temporary paths. These are test fixtures but should
  remain classified as synthetic-only data.
- No private-key block or application-owned certificate block was found
  outside `.venv`.
- No project log, exported `.xlsx`/`.pdf` report, backup, or temporary dump was
  found outside ignored/generated directories.
- No `TODO`, `FIXME`, `XXX`, or `HACK` comment was found.

## 4. Manual Review Required

The following actions require an authorized human decision:

1. Exclude `.env` and `instance/app.db` from every transfer package, regardless
   of `.gitignore`, and rotate any credential if either file has previously
   been shared.
2. Decide whether `instance/demo_pod_results.json` is approved synthetic data
   or should be regenerated with cleared names.
3. Review every file under `docs/original_scripts/`, especially
   `SystemD_1.py` and `SystemD_2.py`. Remove or sanitize the documentation
   copies only after confirming that they are not required as authoritative
   connection references.
4. Remove, replace, or redact all files under `docs/sample_outputs/` before
   release unless every visible hostname, username, path, system/pod/service
   name, and version is formally cleared.
5. Review `docs/Atlas_Simulation.png` for approval of its example network and
   server details.
6. Obtain release approval for unit logos, icons, names, and related branding.
7. Confirm that all values in `tools/seed_demo_data.py`,
   `instance/demo_pod_results.json`, and `tests/fixtures/sample_outputs/` are
   synthetic and approved.
8. Exclude `.venv/`, all `__pycache__/` directories, and `.pyc` files from the
   delivered source package. Rebuild dependencies from an approved source.
9. Review the approved deployment procedure for setting a valid
   `ATLAS_ENCRYPTION_KEY`. Existing unencrypted database credentials require a
   separate authorized migration/rotation plan; no migration was attempted.

## 5. Changes Actually Performed

- Updated `.env.example` so `ATLAS_ADMIN_PASSWORD` uses the explicit
  placeholder `replace-with-a-strong-password` instead of an empty example.
- Created `SANITIZATION_REVIEW.md`.
- No application source, connection code, test fixture, database, screenshot,
  or runtime configuration file was changed or deleted.

## 6. Items Intentionally Left Unchanged

- `.env`: runtime-local and ignored; changing it could alter authentication or
  deployment behavior.
- `instance/app.db`: runtime data; changing or deleting it could destroy
  required state and credentials.
- `docs/original_scripts/`: connection-related reference code; explicitly
  treated as read-only.
- `Backend/scripts/`, connection services, and configuration flow: production
  connection behavior is outside the permitted change scope.
- Screenshots, branding assets, sample data, and fixtures: automatic removal or
  redaction could break documentation, tests, demos, or approved UI assets.
- Test-only credentials and addresses: changing fixtures could alter test
  coverage or expected behavior.

## 7. Reasons for Leaving Items Unchanged

- Runtime behavior and current functionality must remain identical.
- Connection and remote-authentication code is explicitly read-only.
- The repository does not provide enough authority to determine whether
  internal names and imagery are approved for release.
- Database and environment files may contain active operational state.
- Tests and documentation rely on sample fixtures and images.
- Safe white-listing requires authorized classification and credential-rotation
  decisions rather than automated deletion.

## 8. Remaining Actions Before Final Military White-Listing

1. Build a clean delivery archive from an explicit allowlist, not from the
   working directory.
2. Verify the archive contains none of `.env`, `instance/app.db`, `.venv/`,
   `__pycache__/`, `.pyc`, exports, logs, reports, or temporary files.
3. Complete all items under **Manual Review Required**.
4. Rotate exposed or potentially exposed credentials and establish an approved
   encryption-key deployment process.
5. Replace or formally approve screenshots, unit branding, original scripts,
   and synthetic datasets.
6. Run the approved dependency and malware/license scan on the clean archive.
7. Run the complete offline test suite against the clean package.
8. Have an authorized security reviewer sign off on the final file manifest
   and checksums.

## Validation Performed

- Ran the complete local test suite with:
  `.venv\Scripts\python.exe -m unittest discover -s tests -v`.
- 61 of 62 tests passed.
- The existing
  `test_cache_reconstructs_multi_version_list` test errored because its
  `SimpleNamespace` fixture does not define the `connection_type` attribute
  expected by `VersionCacheService.stored_results`.
- The failure is unrelated to `.env.example` or this review document and was
  intentionally not corrected during the sanitization-readiness stage.
- No production or closed-network connection was attempted.

## Explicit Non-Modification Confirmation

- No server connection logic was modified.
- No backend communication logic was modified.
- No business logic was modified.
- No API endpoint or response structure was modified.
- No database schema or database content was modified.
- No frontend behavior, layout, or styling was modified.
- No dependency was added.

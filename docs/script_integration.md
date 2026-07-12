# Atlas script integration

## Reference policy

`docs/original_scripts` is read-only reference material. The Atlas adapters in
`Backend/scripts` parameterize credentials and endpoints through
`ATLAS_SYSTEM_CONFIG`, but retain the reference scripts' connection behavior:

- `SystemC`, `SystemD_1`, and `SystemD_2` use Paramiko `AutoAddPolicy`, a
  10-second connection timeout, and the original command execution flow.
- `SystemB_1` and `SystemB_2` retain the Kubernetes client configuration and
  package.json-then-pom.xml fallback commands.
- `System_E` retains `requests.get(..., timeout=10, verify=False)`.
- `SystemA` retains the local three-part version-folder lookup.

Production endpoints, credentials, commands, and authentication methods must
continue to be supplied from the existing environment. The adapters do not
invent or replace redacted reference values.

## Sample-output mapping

The screenshots under `docs/sample_outputs` map to the parsers as follows:

| Recognizable output | Adapter | Normalized result |
|---|---|---|
| `Galaxy Version: 23.46.7` | `SystemA.py` | `23.46.7` |
| `fac1`, `fac2`, and other URL rows | `System_E.py` | successful version values only |
| final `rak_108-web-1: 1.6.0` line | `SystemC.py` | `1.6.0` |
| `ErezConnLayer-v2.7.5` | `SystemD_1.py` | `2.7.5` |
| `VERSION OUTPUT: v3.0.5` | `SystemD_2.py` | `3.0.5` |
| pod table plus package.json/pom.xml | `SystemB_1.py` | available version values only |

Text fixtures transcribed from these screenshots live in
`tests/fixtures/sample_outputs` and are exercised by
`tests/test_script_output_parsers.py`.

## Result contract

Successful external scripts print one Atlas JSON object:

```json
{
  "status": "success",
  "system": "SystemB_1",
  "version": "2.1.2 | 1.7.5",
  "versions": ["2.1.2", "1.7.5"],
  "raw_output": "internal diagnostic output"
}
```

- `version` remains the backward-compatible display/storage value.
- `versions` contains structured, de-duplicated version values.
- Pod, service, host, and subsystem names are excluded from `version` and
  `versions`.
- `raw_output` is returned for debugging but is not rendered by the frontend
  and is not persisted to the database.
- Cached multi-version results reconstruct `versions` from the stored
  `version` value.

No database-schema change is required.

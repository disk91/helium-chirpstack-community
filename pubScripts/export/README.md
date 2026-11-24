# ChirpStack Fleet Export / Import

Export a ChirpStack fleet to LoRa Alliance standard YAML, then re-import it into any ChirpStack instance.

## Installation

```bash
pip3 install requests pyyaml

# Optional — gRPC support (export only)
pip3 install chirpstack-api grpcio
```

## Export

```
python3 export_la.py --server <url> --api-key <key> [options]
```

### Key options

| Option | Description |
|--------|-------------|
| `--server` / `-s` | ChirpStack server URL |
| `--api-key` / `-k` | Read-only API key (or env `CHIRPSTACK_API_KEY`) |
| `--rest` | Force REST API (default: gRPC → REST fallback) |
| `--tenant <uuid>` | Export one tenant |
| `--application <uuid>` | Export one application |
| `--device <DEVEUI>` | Export one device |
| `--deveui <EUI>` | Export specific devices (repeatable) |
| `--output` / `-o` | Output directory (default: `.`) |

### Examples

```bash
# All tenants
python3 export_la.py -s https://console.helium-iot.xyz -k $KEY -o ./exports

# One tenant
python3 export_la.py -s https://console.helium-iot.xyz -k $KEY --tenant 550e8400-...

# One application
python3 export_la.py -s https://console.helium-iot.xyz -k $KEY --application abc123-...

# Specific devices
python3 export_la.py -s https://console.helium-iot.xyz -k $KEY \
  --application abc123-... \
  --deveui 0102030405060708 --deveui AABBCCDD11223344

# REST API (useful if gRPC is blocked)
python3 export_la.py -s https://console.helium-iot.xyz -k $KEY --rest -o ./exports
```

### Output structure

```
exports/
  export_20261122_153516/
    export.md                        ← progress and status report
    <tenant_name>_<id>/
      tenant_meta.yaml
      applications/
        <app_name>_<id>/
          application_meta.yaml
          device_profiles/
            <profile>.yaml           ← LoRa Alliance DeviceProfile
          devices/
            <DEVEUI>/
              credentials.yaml       ← EndDeviceCredentials
              ns_session.yaml        ← NetworkServerSessionContext
              js_session.yaml        ← JoinServerSessionContext (OTAA only)
              as_session.yaml        ← ApplicationServerSessionContext
          multicast_groups/
            <name>.yaml
```

---

## Import

```
import_la.py --server <url> --api-key <key> --input <export_dir> [options]
```

The API key must have **write** permissions on the target instance.

### Key options

| Option | Description |
|--------|-------------|
| `--server` / `-s` | Target ChirpStack server URL |
| `--api-key` / `-k` | Write API key (or env `CHIRPSTACK_IMPORT_API_KEY`) |
| `--input` / `-i` | Export directory (produced by export_la.py) |
| `--tenant <uuid>` | Target tenant UUID |
| `--application <uuid>` | Target application UUID (all devices go here) |
| `--device <DEVEUI>` | Import one device |
| `--deveui <EUI>` | Import specific devices (repeatable) |
| `--create-tenant` | Create tenant(s) if they don't exist |
| `--overwrite` | Overwrite session/keys for existing devices |

### Tenant resolution

The import script automatically determines the target tenant:

- **`--tenant <uuid>` provided** → used directly.
- **Tenant-scoped API key** (single tenant, cannot list all tenants) → tenant resolved implicitly; `--tenant` is not needed.
- **Global API key + multiple tenants** → the script lists the available tenants and prompts you to pick one, unless `--tenant` or `--create-tenant` is provided.

### Examples

```bash
# Import all, into tenant implied by API key
python3 import_la.py -s https://byog.heyiot.xyz -k $KEY -i ./exports/export_20261122_153516

# Import all into a specific tenant
python3 import_la.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./exports/export_20261122_153516 --tenant 550e8400-...

# Import a specific application into an existing application
python3 import_la.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./exports/export_20261122_153516 \
  --tenant 550e8400-... --application abc123-...

# Import specific devices
python3 import_la.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./exports/export_20261122_153516 \
  --tenant 550e8400-... \
  --deveui 0102030405060708 --deveui AABBCCDD11223344

# Create new tenant(s) in the target instance
python3 import_la.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./exports/export_20261122_153516 --create-tenant

# Re-import, overwriting existing session keys
python3 import_la.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./exports/export_20261122_153516 --tenant 550e8400-... --overwrite
```

The import creates an **`import.md`** report in the export directory with the status of every imported concept.

---

## Notes

- **Idempotent** — existing applications and device profiles are reused (matched by name); devices are skipped unless `--overwrite` is used.
- **Profile names preserved** — original names including `(EU868)` / `(US915)` prefixes are stored in the YAML as `_chirpstack_profile_name` and restored exactly on import. The prefix convention can be used to identify equivalent profiles across regions.
- **Keys are sensitive** — `js_session.yaml` and `as_session.yaml` contain root keys and session keys. Keep export directories secured.
- **JoinNonce / DevNonce** — not exported by ChirpStack API; `js_session.yaml` will be missing these required LoRa Alliance fields. OTAA devices will rejoin on the target network.
- **VendorID / VendorProfileID** — set to `0` (placeholder); update manually if needed for LoRa Alliance compliance.

---

# ChirpStack-Native Export / Import

Exhaustive CS-to-CS migration preserving the full ChirpStack structure: device profiles with codec scripts, application integrations, device variables, session keys, root keys, and multicast groups with membership.

## Installation

```bash
pip3 install requests

# Optional — gRPC support (export only)
pip3 install chirpstack-api grpcio
```

## Export (CS-native)

```
python3 export_cs.py --server <url> --api-key <key> [options]
```

### Key options

| Option | Description |
|--------|-------------|
| `--server` / `-s` | ChirpStack server URL |
| `--api-key` / `-k` | Read-only API key (or env `CHIRPSTACK_API_KEY`) |
| `--rest` | Force REST API (default: gRPC → REST fallback) |
| `--insecure` | Disable TLS for gRPC (self-signed certs) |
| `--tenant <uuid>` | Export one tenant |
| `--application <uuid>` | Export one application |--
| `--device <DEVEUI>` | Export one device |
| `--deveui <EUI>` | Export specific devices (repeatable) |
| `--output` / `-o` | Output directory (default: `.`) |

> **Note:** Even in gRPC mode, raw data (device profiles with codec, integrations, variables) is fetched via REST for JSON fidelity. gRPC handles enumeration; REST handles raw export. If only REST is available, use `--rest`.

### Examples

```bash
# Full tenant export
python3 export_cs.py -s https://console.helium-iot.xyz -k $KEY --tenant 550e8400-... -o ./cs_exports

# One application
python3 export_cs.py -s https://console.helium-iot.xyz -k $KEY \
  --tenant 550e8400-... --application abc123-...

# Specific devices
python3 export_cs.py -s https://console.helium-iot.xyz -k $KEY \
  --tenant 550e8400-... \
  --deveui 0102030405060708 --deveui AABBCCDD11223344
```

### Output structure

```
cs_exports/
  cs_export_20261122_153516/
    export_meta.json
    export.md                        ← progress report
    <tenant_name>_<id>/
      tenant.json
      device_profiles/
        <name>_<id>.json             ← full profile + codec (base64)
      applications/
        <app_name>_<id>/
          application.json
          integrations/
            http.json                ← one file per configured integration
            influxdb.json
            ...
          devices/
            <DEVEUI>/
              device.json            ← config + variables (base64)
              activation.json        ← session keys (SENSITIVE)
              keys.json              ← root keys OTAA (SENSITIVE)
          multicast_groups/
            <name>_<id>.json         ← config + member DevEUIs
```

---

## Import (CS-native)

```
python3 import_cs.py --server <url> --api-key <key> --input <export_dir> [options]
```

### Key options

| Option | Description |
|--------|-------------|
| `--server` / `-s` | Target ChirpStack server URL |
| `--api-key` / `-k` | Write API key (or env `CHIRPSTACK_IMPORT_API_KEY`) |
| `--input` / `-i` | Export directory (produced by `export_cs.py`) |
| `--tenant <uuid>` | Target tenant UUID |
| `--application <uuid>` | Target application UUID (all devices go here) |
| `--device <DEVEUI>` | Import one device |
| `--deveui <EUI>` | Import specific devices (repeatable) |
| `--create-tenant` | Create tenant(s) from the export if missing |
| `--overwrite` | Overwrite session/keys for existing devices |

### Examples

```bash
# Full import — tenant-scoped key (tenant detected automatically)
python3 import_cs.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./cs_exports/cs_export_20261122_153516

# Full import — explicit tenant
python3 import_cs.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./cs_exports/cs_export_20261122_153516 --tenant bdb8bd0e-...

# Re-import overwriting keys
python3 import_cs.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./cs_exports/cs_export_20261122_153516 --tenant bdb8bd0e-... --overwrite

# Import specific devices
python3 import_cs.py -s https://byog.heyiot.xyz -k $KEY \
  -i ./cs_exports/cs_export_20261122_153516 \
  --deveui 0102030405060708
```

### Notes

- **Device profiles** are created on the target with the exact same names; existing profiles with the same name are reused.
- **Profile ID remapping** is automatic — all device references are updated to the new target IDs.
- **Codec scripts** are base64-decoded before import, preserving all characters.
- **Device variables** are base64-decoded before import.
- **Integrations** — all configured integrations are restored; existing integrations are updated.
- **Multicast group membership** is restored after devices are created.
- **JSON Schemas** for all file types are in `schemas/` and can be used with any JSON Schema validator (Draft 2020-12).

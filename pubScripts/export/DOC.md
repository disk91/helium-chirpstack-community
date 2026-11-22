# ChirpStack Fleet Export – Technical Documentation

## Architecture

```
export_la.py                   ← Main entry point, CLI argument parsing, orchestration
sub/
  __init__.py
  api_client.py             ← Abstract base class (ChirpStackAPIClient) + data models
  api_rest.py               ← REST API implementation (default fallback)
  api_grpc.py               ← gRPC API implementation (requires chirpstack-api package)
  mapper.py                 ← ChirpStack → LoRa Alliance data transformation
  writer.py                 ← YAML file writer, output directory management
```

---

## Data Flow

```
CLI args
   │
   ▼
get_api_client()           ← Selects gRPC or REST client based on --rest flag
   │
   ▼
ChirpStackAPIClient
  .list_tenants()          ← Paginated; returns TenantInfo[]
  .list_applications(tid)  ← Paginated; returns ApplicationInfo[]
  .list_device_profiles()  ← Paginated; returns DeviceProfileInfo[]
  .list_devices(aid)       ← Paginated; returns DeviceInfo[]
  .get_device_activation() ← Returns DeviceActivation (session keys)
  .get_device_keys()       ← Returns DeviceKeys (root keys for OTAA)
  .list_multicast_groups() ← Paginated; returns MulticastGroupInfo[]
   │
   ▼
mapper.py functions        ← Transform to LoRa Alliance schema dicts
   │
   ▼
writer.py ExportWriter     ← Writes YAML files in hierarchical directory structure
```

---

## Output Directory Structure

```
<output_dir>/
  export_<YYYYMMDD_HHMMSS>/
    <tenant_name>_<tenant_id>/
      tenant_meta.yaml                 ← ChirpStack metadata (non-standard)
      applications/
        <app_name>_<app_id>/
          application_meta.yaml        ← ChirpStack metadata (non-standard)
          device_profiles/
            <profile_name>_<id>.yaml   ← DeviceProfile (capabilities schema)
          devices/
            <DEVEUI>/
              credentials.yaml         ← EndDeviceCredentials schema
              ns_session.yaml          ← NetworkServerSessionContext schema
              js_session.yaml          ← JoinServerSessionContext schema (OTAA only)
              as_session.yaml          ← ApplicationServerSessionContext schema
          multicast_groups/
            <name>_<id>.yaml           ← MulticastGroupSessionContext schema
```

---

## Source Data: ChirpStack REST API v4

**Base URL:** `{server}/api`  
**Authentication:** `Authorization: Bearer <api_key>` and `Grpc-Metadata-Authorization: Bearer <api_key>`  
**Pagination:** `limit` (max 100) + `offset` parameters  

### Key Endpoints Used

| Endpoint | Purpose |
|----------|---------|
| `GET /api/tenants` | List all accessible tenants |
| `GET /api/tenants/{id}` | Get tenant metadata |
| `GET /api/applications?tenantId={id}` | List applications in tenant |
| `GET /api/applications/{id}` | Get application metadata |
| `GET /api/device-profiles?tenantId={id}` | List device profiles in tenant |
| `GET /api/device-profiles/{id}` | Get full device profile details |
| `GET /api/devices?applicationId={id}` | List devices in application |
| `GET /api/devices/{devEui}` | Get device metadata and JoinEUI |
| `GET /api/devices/{devEui}/activation` | Get session keys (devAddr, session keys, FCnt) |
| `GET /api/devices/{devEui}/keys` | Get root keys (AppKey, NwkKey for OTAA) |
| `GET /api/multicast-groups?applicationId={id}` | List multicast groups |
| `GET /api/multicast-groups/{id}` | Get multicast group details and keys |

---

## Source Data: ChirpStack gRPC API v4

**Package:** `chirpstack-api` (PyPI) + `grpcio`  
**Install:** `pip install chirpstack-api grpcio`  
**Default host:** `{server_host}:443` (TLS)  
**Authentication:** gRPC metadata `("authorization", "Bearer {api_key}")`  

### gRPC Services Used

| Service | Stub Class |
|---------|-----------|
| Tenants | `api.TenantServiceStub` |
| Applications | `api.ApplicationServiceStub` |
| Device Profiles | `api.DeviceProfileServiceStub` |
| Devices | `api.DeviceServiceStub` |
| Multicast Groups | `api.MulticastGroupServiceStub` |

### gRPC Enum Mappings

**Region (common.Region → RPBand):**  
`EU868=0`, `US915=2`, `CN779=3`, `EU433=4`, `AU915=5`, `CN470=6`, `AS923=7`, `AS923_2=8`, `AS923_3=9`, `AS923_4=10`, `KR920=11`, `IN865=12`, `RU864=13`

**MacVersion (common.MacVersion → LinkLayerVersion):**  
`LORAWAN_1_0_0=0` → "1.0", `LORAWAN_1_0_1=1` → "1.0.1", ..., `LORAWAN_1_1_0=5` → "1.1"

**RegParamsRevision:**  
`A=0`, `B=1`, `RP002_1_0_0=2`, `RP002_1_0_1=3`, `RP002_1_0_2=4`, `RP002_1_0_3=5`

---

## Target Data: LoRa Alliance Standard YAML Schemas

The output YAML files conform to the following LoRa Alliance Migration standard schemas:

| Schema File | Schema Name | Output File |
|-------------|------------|-------------|
| `end-device-credentials/v1/components.yaml` | `EndDeviceCredentials` | `credentials.yaml` |
| `end-device-capabilities/v1/components.yaml` | `DeviceProfile` | `<profile_name>.yaml` |
| `network-server-session-context/v1/components.yaml` | `NetworkServerSessionContext` | `ns_session.yaml` |
| `join-server-session-context/v1/components.yaml` | `JoinServerSessionContext` | `js_session.yaml` |
| `application-server-session-context/v1/components.yaml` | `ApplicationServerSessionContext` | `as_session.yaml` |
| `multicast-group-session-context/v1/components.yaml` | `MulticastGroupSessionContext` | multicast group files |

---

## Field Transformations

### ChirpStack `region` → LoRa Alliance `RPBand`
Direct string mapping via `REGION_TO_RPBAND` dict in `mapper.py`. Handles both underscore and
dash formats (e.g., `AS923_2` and `AS923-2`).

### ChirpStack `macVersion` → LoRa Alliance `LinkLayerVersion`
Maps ChirpStack enum strings like `LORAWAN_1_0_2` to LoRa Alliance version strings like `"1.0.2"`.

### ChirpStack `regParamsRevision` → LoRa Alliance `RPVersion`
Composite lookup using `(macVersion, regParamsRevision)` tuple. The "A" and "B" values from
ChirpStack are ambiguous in isolation and require the mac version context for correct mapping.
See `REG_PARAMS_TO_RP` in `mapper.py`.

### ChirpStack `pingSlotPeriod` → LoRa Alliance `PingSlotPeriodicity`
ChirpStack stores the ping slot period as an exponent `k` (period = 2^k beacon slots). The LoRa
Alliance v1 schema uses the actual number of slots as an enum: [32, 64, 128, 256, 512, 1024, 2048, 4096].
Mapped via `PING_SLOT_PERIOD_MAP` in `mapper.py`.

### Session Key Format
All session keys and EUIs are normalized to uppercase hexadecimal without separators (e.g., `A1B2C3D4E5F60011`).

### CorrelationID Generation
Generated as `uuid5(NAMESPACE_DNS, "{export_session_id}_{dev_eui}").hex.upper()`.
This produces a deterministic, unique 32-character hex string per device per export session.

---

## Installation

```bash
pip install requests pyyaml

# Optional: for gRPC support
pip install chirpstack-api grpcio
```

---

## Usage Examples

```bash
# Export all tenants (REST API)
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> --rest

# Export all tenants (gRPC, default)
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key>

# Export a specific tenant
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> \
  --tenant 550e8400-e29b-41d4-a716-446655440000

# Export a specific application
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> \
  --application 550e8400-e29b-41d4-a716-446655440001

# Export a specific device (requires --application for context)
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> \
  --application <uuid> --device 0102030405060708

# Export multiple specific devices
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> \
  --application <uuid> \
  --deveui 0102030405060708 \
  --deveui 0807060504030201

# Custom output directory
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> \
  -o /data/exports

# API key from environment variable
export CHIRPSTACK_API_KEY=<key>
python3 export_la.py --server https://console.helium-iot.xyz
```

---

## API Key Scope

ChirpStack supports two types of API keys:
- **Global API key** (admin): Can list and access all tenants
- **Tenant API key**: Can only access the specific tenant it belongs to

If using a tenant-level key, always specify `--tenant <id>` to avoid 403/401 errors on the
`/api/tenants` endpoint. The key's tenant ID can be found in the JWT payload's `sub` field when
the JWT type is `tenant_key` (not `key`).

---

## Reusable Components for Import

The following modules are designed to be reusable for a future import tool:
- `sub/api_client.py` – The abstract data models (`TenantInfo`, `DeviceInfo`, etc.) define the
  common data layer between export and import
- `sub/api_rest.py` and `sub/api_grpc.py` – The API clients can be used by an import script
  for read operations (e.g., verifying existing devices before import)
- `sub/mapper.py` – The reverse mapping (LoRa Alliance → ChirpStack fields) will be needed
  for the import script; the field mapping tables serve as documentation for both directions
- `sub/writer.py` – The `ExportWriter` could be refactored into a base I/O class

For import, you will need to implement:
- `POST /api/applications` – Create applications
- `POST /api/device-profiles` – Create device profiles
- `POST /api/devices` – Create devices
- `POST /api/devices/{devEui}/keys` – Set OTAA root keys
- `POST /api/devices/{devEui}/activation` – Set ABP session / post-join state
- `POST /api/multicast-groups` – Create multicast groups

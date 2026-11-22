#!/usr/bin/env python3
"""
ChirpStack Fleet Export Tool
Exports ChirpStack fleet configuration to LoRa Alliance standard YAML format.

Usage:
    export.py --server <url> --api-key <key> [options]

See --help for full options.
"""
import argparse
import logging
import os
import sys
import warnings
from datetime import datetime, timezone

warnings.filterwarnings("ignore", category=Warning, module="urllib3")
from pathlib import Path
from typing import Optional, List

# Ensure sub/ directory is on the path
sys.path.insert(0, str(Path(__file__).parent))

from sub.api_client import ChirpStackAPIClient, TenantInfo, ApplicationInfo
from sub.api_rest import ChirpStackRESTClient
from sub.mapper import (
    generate_correlation_id,
    map_device_credentials,
    map_device_capabilities,
    map_ns_session,
    map_js_session,
    map_as_session,
    map_multicast_session,
    _normalize_key,
)
from sub.writer import ExportWriter
from sub.report import MarkdownReport


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def get_api_client(args: argparse.Namespace) -> ChirpStackAPIClient:
    if args.rest:
        return ChirpStackRESTClient(args.server, args.api_key)
    try:
        from sub.api_grpc import ChirpStackGRPCClient, GRPC_AVAILABLE
        if not GRPC_AVAILABLE:
            raise ImportError("chirpstack-api not available")
        return ChirpStackGRPCClient(args.server, args.api_key, secure=not args.insecure)
    except (ImportError, RuntimeError) as e:
        print(f"  [info] gRPC unavailable ({e}), using REST API")
        return ChirpStackRESTClient(args.server, args.api_key)


def export_device(
    client: ChirpStackAPIClient,
    writer: ExportWriter,
    report: MarkdownReport,
    tenant: TenantInfo,
    app: ApplicationInfo,
    dev_eui: str,
    profile_map: dict,
    export_session_id: str,
) -> None:
    dev_eui = dev_eui.upper().replace(":", "").replace("-", "")
    try:
        device = client.get_device(dev_eui)
    except Exception as e:
        report.error("device", dev_eui, dev_eui, f"Could not fetch device: {e}")
        return

    correlation_id = generate_correlation_id(dev_eui, export_session_id)
    profile = profile_map.get(device.device_profile_id)
    details_parts = []

    # Credentials — also store the source profile name so import can match exactly
    credentials = map_device_credentials(device, correlation_id)
    if profile:
        credentials["_chirpstack_device_profile_name"] = profile.name
    writer.write_device_credentials(tenant.id, tenant.name, app.id, app.name, dev_eui, credentials)
    details_parts.append("credentials ✅")

    # Capabilities / device profile
    if profile:
        capabilities = map_device_capabilities(profile)
        writer.write_device_profile(
            tenant.id, tenant.name, app.id, app.name,
            profile.id, profile.name, capabilities,
        )
        details_parts.append(f"profile:{profile.name} ✅")
    else:
        details_parts.append("profile ⚠️ unknown")

    # Session activation
    activation = client.get_device_activation(dev_eui)
    if activation:
        if profile:
            ns_session = map_ns_session(device, activation, profile, correlation_id)
        else:
            ns_session = {
                "CorrelationID": correlation_id,
                "DevAddr": _normalize_key(activation.dev_addr),
                "NextFCntUp": activation.f_cnt_up,
                "NextNFCntDown": activation.n_f_cnt_down,
                "NextAFCntDown": activation.a_f_cnt_down,
                "NextFCntDown": activation.n_f_cnt_down,
            }
            nwk = activation.nwk_s_enc_key or activation.f_nwk_s_int_key
            if nwk:
                ns_session["NwkSKey"] = _normalize_key(nwk)
        writer.write_ns_session(tenant.id, tenant.name, app.id, app.name, dev_eui, ns_session)
        as_session = map_as_session(activation, correlation_id)
        writer.write_as_session(tenant.id, tenant.name, app.id, app.name, dev_eui, as_session)
        details_parts.append("session ✅")
    else:
        details_parts.append("session ⚠️ not activated")

    # Root keys (OTAA)
    if profile is None or profile.supports_otaa:
        keys = client.get_device_keys(dev_eui)
        if keys:
            js_session = map_js_session(keys, correlation_id, profile)
            if js_session:
                writer.write_js_session(
                    tenant.id, tenant.name, app.id, app.name, dev_eui, js_session
                )
                details_parts.append("root-keys ✅")
            else:
                details_parts.append("root-keys ⚠️ empty")
        else:
            details_parts.append("root-keys ⚠️ not found")

    writer.device_exported()
    device_name = device.name or dev_eui
    if "⚠️" in " ".join(details_parts) and not "session ✅" in " ".join(details_parts):
        report.warn("device", device_name, dev_eui, " | ".join(details_parts))
    else:
        report.ok("device", device_name, dev_eui, " | ".join(details_parts))


def export_application(
    client: ChirpStackAPIClient,
    writer: ExportWriter,
    report: MarkdownReport,
    tenant: TenantInfo,
    app: ApplicationInfo,
    profile_map: dict,
    export_session_id: str,
    dev_eui_filter: Optional[List[str]],
) -> None:
    report.section(f"Application: {app.name} ({app.id})")

    app_meta = {
        "id": app.id,
        "name": app.name,
        "description": app.description,
        "tenant_id": app.tenant_id,
        "tags": app.tags,
    }
    writer.write_application_meta(tenant.id, tenant.name, app.id, app.name, app_meta)
    report.ok("application", app.name, app.id)

    if dev_eui_filter:
        dev_euis = dev_eui_filter
    else:
        try:
            devices = client.list_devices(app.id)
            dev_euis = [d.dev_eui for d in devices]
            print(f"    → {len(dev_euis)} device(s) found")
        except Exception as e:
            report.error("devices", app.name, app.id, f"Cannot list devices: {e}")
            return

    for dev_eui in dev_euis:
        export_device(
            client, writer, report, tenant, app,
            dev_eui, profile_map, export_session_id,
        )

    # Multicast groups
    try:
        multicast_groups = client.list_multicast_groups(app.id)
        for mg in multicast_groups:
            mc_session = map_multicast_session(
                mg, generate_correlation_id(mg.id, export_session_id)
            )
            if mc_session:
                writer.write_multicast_session(
                    tenant.id, tenant.name, app.id, app.name,
                    mg.id, mg.name, mc_session,
                )
                report.ok("multicast_group", mg.name, mg.id)
    except Exception as e:
        report.warn("multicast_group", app.name, app.id, f"Could not list multicast groups: {e}")


def _get_tenant_safe(client: ChirpStackAPIClient, tenant_id: str):
    """Fetch tenant metadata, falling back to a minimal stub if the key is tenant-scoped."""
    from sub.api_client import TenantInfo
    try:
        return client.get_tenant(tenant_id)
    except Exception:
        print(f"  [warn] Cannot fetch tenant metadata for {tenant_id} (tenant-scoped key) — using UUID as name")
        return TenantInfo(id=tenant_id, name=tenant_id, description="", can_have_gateways=False, max_device_count=0, tags={})


def _discover_tenant_id(client) -> Optional[str]:
    """When list_tenants() is forbidden, try to infer the tenant from the applications list.
    Uses a raw request (no logging) since failure is expected on some deployments."""
    try:
        resp = client.session.get(
            f"{client.base_url}/applications",
            params={'limit': 1, 'offset': 0},
            timeout=10,
        )
        if resp.status_code == 200:
            result = resp.json().get('result', [])
            if result:
                return result[0].get('tenantId')
    except Exception:
        pass
    return None


def export_tenant(
    client: ChirpStackAPIClient,
    writer: ExportWriter,
    report: MarkdownReport,
    tenant: TenantInfo,
    export_session_id: str,
    dev_eui_filter: Optional[List[str]],
) -> None:
    report.section(f"Tenant: {tenant.name} ({tenant.id})")

    tenant_meta = {
        "id": tenant.id,
        "name": tenant.name,
        "description": tenant.description,
        "can_have_gateways": tenant.can_have_gateways,
        "tags": tenant.tags,
        "export_time": datetime.now(timezone.utc).isoformat(),
    }
    writer.write_tenant_meta(tenant.id, tenant.name, tenant_meta)
    report.ok("tenant", tenant.name, tenant.id)

    # Build profile map
    profile_map = {}
    try:
        profiles = client.list_device_profiles(tenant.id)
        for p in profiles:
            try:
                profile_map[p.id] = client.get_device_profile(p.id)
                report.ok("device_profile", p.name, p.id)
            except Exception as e:
                profile_map[p.id] = p
                report.warn("device_profile", p.name, p.id, f"Could not fetch full profile: {e}")
        print(f"    → {len(profile_map)} device profile(s) loaded")
    except Exception as e:
        report.error("device_profile", tenant.name, tenant.id, f"Cannot list device profiles: {e}")

    # Applications
    try:
        applications = client.list_applications(tenant.id)
        print(f"    → {len(applications)} application(s) found")
    except Exception as e:
        report.error("application", tenant.name, tenant.id, f"Cannot list applications: {e}")
        return

    for app in applications:
        export_application(
            client, writer, report, tenant, app,
            profile_map, export_session_id, dev_eui_filter,
        )


def run_export(args: argparse.Namespace) -> None:
    client = get_api_client(args)
    export_session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    writer = ExportWriter(args.output, export_session_id)
    report = MarkdownReport(server=args.server, operation="Export")

    print(f"\nChirpStack Export — session {export_session_id}")
    print(f"Output: {writer.root}\n")

    dev_eui_filter = None
    if args.device:
        dev_eui_filter = [args.device.upper().replace(":", "").replace("-", "")]
    elif args.deveui:
        dev_eui_filter = [e.strip().upper().replace(":", "").replace("-", "") for e in args.deveui]

    try:
        if args.application:
            app = client.get_application(args.application)
            tenant = _get_tenant_safe(client, app.tenant_id)
            profiles = client.list_device_profiles(tenant.id)
            profile_map = {}
            for p in profiles:
                try:
                    profile_map[p.id] = client.get_device_profile(p.id)
                except Exception:
                    profile_map[p.id] = p
            export_application(
                client, writer, report, tenant, app,
                profile_map, export_session_id, dev_eui_filter,
            )

        elif args.tenant:
            tenant = _get_tenant_safe(client, args.tenant)
            export_tenant(client, writer, report, tenant, export_session_id, dev_eui_filter)

        else:
            try:
                tenants = client.list_tenants()
            except Exception as list_err:
                discovered = _discover_tenant_id(client)
                if not discovered:
                    raise RuntimeError(
                        "Tenant-scoped API key: cannot list tenants automatically.\n"
                        "  → Add --tenant <uuid> with your tenant UUID.\n"
                        "  → Find it in the ChirpStack UI: Tenants → your tenant → the UUID is in the page URL."
                    ) from list_err
                print(f"  [info] Tenant-scoped key — auto-detected tenant {discovered}")
                tenants = [_get_tenant_safe(client, discovered)]
            print(f"  {len(tenants)} accessible tenant(s)")
            for tenant in tenants:
                export_tenant(client, writer, report, tenant, export_session_id, dev_eui_filter)

    except Exception as e:
        import traceback
        report.error("fatal", "export", "", str(e))
        if args.verbose:
            traceback.print_exc()
        report.write(writer.root / "export.md")
        sys.exit(1)

    report.write(writer.root / "export.md")
    report.print_summary()
    writer.print_summary()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export ChirpStack fleet configuration to LoRa Alliance standard YAML format.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Export all accessible tenants
  export.py --server https://console.helium-iot.xyz --api-key <key>

  # Export a specific tenant
  export.py --server https://console.helium-iot.xyz --api-key <key> --tenant <uuid>

  # Export a specific application
  export.py --server https://console.helium-iot.xyz --api-key <key> --application <uuid>

  # Export a specific device
  export.py --server https://console.helium-iot.xyz --api-key <key> \\
    --application <uuid> --device <DEVEUI>

  # Export multiple devices
  export.py --server https://console.helium-iot.xyz --api-key <key> \\
    --application <uuid> --deveui <EUI1> --deveui <EUI2>

  # Use REST API, write to specific directory
  export.py --server https://console.helium-iot.xyz --api-key <key> --rest -o /tmp/export
        """
    )

    conn = parser.add_argument_group("Connection")
    conn.add_argument("--server", "-s", required=True,
                      help="ChirpStack server URL (e.g. https://console.helium-iot.xyz)")
    conn.add_argument("--api-key", "-k", default=os.environ.get("CHIRPSTACK_API_KEY"),
                      help="ChirpStack API key (or set CHIRPSTACK_API_KEY env var)")
    conn.add_argument("--rest", action="store_true",
                      help="Force REST API (default: gRPC with REST fallback)")
    conn.add_argument("--insecure", action="store_true",
                      help="Disable TLS for gRPC connections")

    scope = parser.add_argument_group("Export scope")
    scope.add_argument("--tenant", "-t", metavar="UUID",
                       help="Export a specific tenant by UUID")
    scope.add_argument("--application", "-a", metavar="UUID",
                       help="Export a specific application by UUID")
    scope.add_argument("--device", "-d", metavar="DEVEUI",
                       help="Export a single device by DevEUI")
    scope.add_argument("--deveui", metavar="DEVEUI", action="append",
                       help="Export specific DevEUI(s) — repeatable")

    out = parser.add_argument_group("Output")
    out.add_argument("--output", "-o", default=".",
                     help="Output directory (default: current directory)")
    out.add_argument("--verbose", "-v", action="store_true",
                     help="Enable verbose debug logging")

    args = parser.parse_args()

    if not args.api_key:
        parser.error("API key required: use --api-key or set CHIRPSTACK_API_KEY")

    setup_logging(args.verbose)
    run_export(args)


if __name__ == "__main__":
    main()

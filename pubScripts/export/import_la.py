#!/usr/bin/env python3
"""
ChirpStack Fleet Import Tool
Imports a fleet exported by export.py into a ChirpStack instance.

Usage:
    import.py --server <url> --api-key <key> --input <export_dir> [options]

See --help for full options.
"""
import argparse
import logging
import os
import sys
import warnings
from pathlib import Path
from typing import Optional, List, Dict, Tuple

warnings.filterwarnings("ignore", category=Warning, module="urllib3")

sys.path.insert(0, str(Path(__file__).parent))

from sub.api_write_rest import ChirpStackWriteRESTClient
from sub.loader import (
    load_export_directory, find_devices_by_eui, find_application_by_id,
    TenantExport, ApplicationExport, DeviceExport,
)
from sub.reverse_mapper import (
    capabilities_to_device_profile, session_to_activation, js_session_to_keys,
)
from sub.report import MarkdownReport


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def get_write_client(args: argparse.Namespace) -> ChirpStackWriteRESTClient:
    # Import always uses REST (gRPC write client not implemented in v1)
    return ChirpStackWriteRESTClient(args.server, args.api_key)


# ─────────────────────────────────────────────────────────────────────────────


def resolve_target_tenant(
    client: ChirpStackWriteRESTClient,
    args: argparse.Namespace,
    report: MarkdownReport,
) -> Optional[str]:
    """
    Determine the target tenant ID.
    - If --tenant is provided → use it directly.
    - If not: check how many tenants the key can access.
      - 0 tenants accessible → key is tenant-scoped, tenant auto-detected via API.
      - 1 tenant → use it automatically.
      - >1 tenants → warn and ask the user to confirm or provide --tenant.
    Returns tenant_id or None on failure.
    """
    if args.tenant:
        return args.tenant

    accessible = client.get_accessible_tenants()

    if len(accessible) == 0:
        # Tenant-scoped key: tenant is implicit, we cannot list it but writes will work
        print("  [info] Tenant-scoped API key detected — tenant resolved implicitly by ChirpStack")
        return None   # Caller must supply tenantId in every request body

    if len(accessible) == 1:
        tid = accessible[0].id
        print(f"  [info] Single accessible tenant: {accessible[0].name} ({tid})")
        return tid

    # Multiple tenants — user must disambiguate
    print(f"\n  WARNING: {len(accessible)} tenants accessible with this API key:")
    for t in accessible:
        print(f"    • {t.name}  ({t.id})")
    print()

    if not args.create_tenant:
        print(
            "  Please re-run with --tenant <uuid> to specify the target tenant,\n"
            "  or use --create-tenant to create new tenant(s) from the export."
        )
        return _prompt_tenant_id()

    return None


def _prompt_tenant_id() -> Optional[str]:
    try:
        answer = input("  Enter target tenant UUID (or press Enter to abort): ").strip()
        return answer if answer else None
    except (EOFError, KeyboardInterrupt):
        return None


# ─────────────────────────────────────────────────────────────────────────────


def import_device(
    client: ChirpStackWriteRESTClient,
    report: MarkdownReport,
    dev: DeviceExport,
    target_app_id: str,
    target_profile_id: str,
    overwrite: bool,
) -> None:
    dev_eui = dev.dev_eui
    dev_name = dev.ns_session.get("DeviceName") or dev_eui

    already_exists = client.device_exists(dev_eui)
    if already_exists and not overwrite:
        report.skip("device", dev_name, dev_eui, "already exists (use --overwrite to replace)")
        return

    if not already_exists:
        device_body = {
            "devEui": dev_eui,
            "name": dev_name,
            "description": "",
            "applicationId": target_app_id,
            "deviceProfileId": target_profile_id,
            # skipFcntCheck=True avoids FCnt rejection on first uplink after migration
            "skipFcntCheck": True,
            "isDisabled": False,
            "joinEui": dev.join_eui or "",
            "tags": {},
            "variables": {},
        }
        try:
            client.create_device(device_body)
        except Exception as e:
            report.error("device", dev_name, dev_eui, f"Create failed: {e}")
            return

    details = []

    # Set OTAA root keys first (future joins).
    # POST /keys does NOT clear the existing session in ChirpStack v4.
    if dev.has_root_keys:
        keys_body = js_session_to_keys(dev.js_session, dev_eui)
        try:
            client.set_device_keys(dev_eui, keys_body)
            details.append("root-keys ✅")
        except Exception as e:
            details.append(f"root-keys ❌ {e}")

    # Restore session (DevAddr + session keys + FCnt counters).
    # This works for both ABP and OTAA devices that have already joined:
    # ChirpStack accepts POST /activation regardless of device type, so an OTAA
    # device resumes its existing session on the new instance without rejoining.
    if dev.has_session:
        activation_body = session_to_activation(dev.ns_session, dev.as_session, dev_eui)
        try:
            client.activate_device(dev_eui, activation_body)
            details.append("session ✅")
        except Exception as e:
            details.append(f"session ❌ {e}")
    else:
        # Device was never activated (OTAA device that never joined).
        # Root keys are set above; device will join naturally on the target network.
        details.append("session ⚠️ not activated (device will join on first contact)")

    if any("❌" in d for d in details):
        report.warn("device", dev_name, dev_eui, " | ".join(details))
    else:
        report.ok("device", dev_name, dev_eui, " | ".join(details))


def import_application(
    client: ChirpStackWriteRESTClient,
    report: MarkdownReport,
    app_export: ApplicationExport,
    target_tenant_id: str,
    target_app_id: Optional[str],     # None → create from export metadata
    dev_eui_filter: Optional[List[str]],
    overwrite: bool,
    profile_id_map: Dict[str, str],   # profile_stem → target_profile_id (populated here)
) -> None:
    report.section(f"Application: {app_export.name}")

    # Resolve or create application
    if target_app_id:
        app_id = target_app_id
        report.ok("application", app_export.name, app_id, "using existing target application")
    else:
        try:
            app_id, created = client.get_or_create_application(
                tenant_id=target_tenant_id,
                name=app_export.name,
                description=app_export.description,
                tags=app_export.tags,
            )
            verb = "created" if created else "already exists"
            report.ok("application", app_export.name, app_id, verb)
        except Exception as e:
            report.error("application", app_export.name, app_export.id, str(e))
            return

    # Ensure device profiles exist in target
    for profile_stem, capabilities in app_export.device_profiles.items():
        profile_name = capabilities.get("_chirpstack_profile_name", profile_stem)
        try:
            profile_body = capabilities_to_device_profile(
                capabilities, target_tenant_id, profile_name,
            )
            pid, created = client.get_or_create_device_profile(
                target_tenant_id, profile_name, profile_body,
            )
            verb = "created" if created else "already exists"
            report.ok("device_profile", profile_name, pid, verb)
            profile_id_map[profile_stem] = pid
        except Exception as e:
            report.error("device_profile", profile_name, profile_stem[:20], str(e))

    # Devices to import
    devices = app_export.devices
    if dev_eui_filter:
        filter_set = {e.upper().replace(":", "") for e in dev_eui_filter}
        devices = [d for d in devices if d.dev_eui in filter_set]

    print(f"    → {len(devices)} device(s) to import")

    for dev in devices:
        # Match device to its target profile ID.
        # Priority: exact name match (via _chirpstack_device_profile_name in credentials)
        # Fallback: first profile that shares the same RPBand + LinkLayerVersion.
        target_pid = ""
        dev_profile_name = dev.device_profile_name
        if dev_profile_name:
            for stem, capabilities in app_export.device_profiles.items():
                if capabilities.get("_chirpstack_profile_name") == dev_profile_name:
                    target_pid = profile_id_map.get(stem, "")
                    break
        if not target_pid:
            dev_profile = dev.device_profile
            ll = dev_profile.get("LinkLayerVersion", "")
            band = dev_profile.get("RPBand", "")
            for stem, pid in profile_id_map.items():
                if not (ll or band):
                    target_pid = pid
                    break
                caps = app_export.device_profiles.get(stem, {})
                if caps.get("LinkLayerVersion") == ll and caps.get("RPBand") == band:
                    target_pid = pid
                    break
            if not target_pid and profile_id_map:
                target_pid = next(iter(profile_id_map.values()))

        if not target_pid:
            report.warn("device", dev.dev_eui, dev.dev_eui, "No matching device profile found")

        import_device(client, report, dev, app_id, target_pid, overwrite)


def import_tenant(
    client: ChirpStackWriteRESTClient,
    report: MarkdownReport,
    tenant_export: TenantExport,
    target_tenant_id: str,
    target_app_id: Optional[str],
    dev_eui_filter: Optional[List[str]],
    overwrite: bool,
    create_apps: bool,
) -> None:
    report.section(f"Tenant: {tenant_export.name} ({tenant_export.id})")
    report.ok("tenant", tenant_export.name, target_tenant_id,
              f"target tenant {target_tenant_id}")

    profile_id_map: Dict[str, str] = {}

    for app_export in tenant_export.applications:
        if target_app_id and app_export.id != target_app_id:
            report.skip("application", app_export.name, app_export.id,
                        "not the target application")
            continue
        import_application(
            client, report, app_export,
            target_tenant_id, target_app_id if target_app_id else None,
            dev_eui_filter, overwrite, profile_id_map,
        )


# ─────────────────────────────────────────────────────────────────────────────


def run_import(args: argparse.Namespace) -> None:
    client = get_write_client(args)
    report = MarkdownReport(server=args.server, operation="Import")

    print(f"\nChirpStack Import")
    print(f"Source: {args.input}")
    print(f"Target: {args.server}\n")

    # Load export directory
    try:
        tenants, session_dir = load_export_directory(args.input)
    except FileNotFoundError as e:
        print(f"  [fatal] {e}")
        sys.exit(1)

    if not tenants:
        print("  [fatal] No tenant data found in export directory")
        sys.exit(1)

    print(f"  Found {len(tenants)} tenant(s) in export, "
          f"{sum(len(t.applications) for t in tenants)} application(s), "
          f"{sum(len(a.devices) for t in tenants for a in t.applications)} device(s)")

    # Resolve target tenant
    target_tenant_id = resolve_target_tenant(client, args, report)
    if target_tenant_id is None and not args.create_tenant and len(tenants) > 1:
        report.write(session_dir / "import.md")
        sys.exit(1)

    dev_eui_filter = None
    if args.device:
        dev_eui_filter = [args.device.upper().replace(":", "")]
    elif args.deveui:
        dev_eui_filter = [e.strip().upper().replace(":", "") for e in args.deveui]

    # Specific device(s) → find them in the export and import to --application
    if dev_eui_filter and not args.application:
        matches = find_devices_by_eui(tenants, dev_eui_filter)
        if not matches:
            print(f"  [error] No devices found in export for: {dev_eui_filter}")
            sys.exit(1)
        # Group by application export
        by_app: Dict[str, Tuple[ApplicationExport, TenantExport]] = {}
        for dev, app_exp, tenant_exp in matches:
            by_app[app_exp.id] = (app_exp, tenant_exp)
        for app_id_src, (app_exp, tenant_exp) in by_app.items():
            tid = target_tenant_id or (tenant_exp.id if args.create_tenant else "")
            profile_id_map: Dict[str, str] = {}
            if not tid:
                print("  [error] --tenant is required when importing specific devices without --create-tenant")
                sys.exit(1)
            report.section(f"Tenant: {tenant_exp.name}")
            import_application(
                client, report, app_exp,
                tid, None,
                dev_eui_filter, args.overwrite, profile_id_map,
            )
        report.write(session_dir / "import.md")
        report.print_summary()
        return

    # Full import or by application/tenant
    for tenant_export in tenants:
        # Optionally create tenant in target
        if args.create_tenant:
            try:
                new_tid = client.find_tenant_by_name(tenant_export.name)
                if new_tid:
                    print(f"  [info] Tenant '{tenant_export.name}' already exists: {new_tid}")
                    target_tid = new_tid
                else:
                    tenant_body = {
                        "name": tenant_export.name,
                        "description": tenant_export.description,
                        "canHaveGateways": tenant_export.can_have_gateways,
                        "maxGatewayCount": 0,
                        "maxDeviceCount": 0,
                        "privateGatewaysUp": False,
                        "privateGatewaysDown": False,
                        "tags": tenant_export.tags,
                    }
                    target_tid = client.create_tenant(tenant_body)
                    print(f"  [info] Tenant '{tenant_export.name}' created: {target_tid}")
            except Exception as e:
                report.error("tenant", tenant_export.name, tenant_export.id,
                             f"Cannot create tenant: {e}")
                continue
        else:
            target_tid = target_tenant_id or tenant_export.id

        import_tenant(
            client, report, tenant_export,
            target_tid, args.application,
            dev_eui_filter, args.overwrite,
            create_apps=True,
        )

    report.write(session_dir / "import.md")
    report.print_summary()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import a ChirpStack fleet export into a ChirpStack instance.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Import all tenants from an export into a single target tenant
  import.py --server https://byog.heyiot.xyz --api-key <key> \\
    --input ./export_20261122_153516 --tenant <target-tenant-uuid>

  # Import into the tenant implied by the API key (tenant-scoped key)
  import.py --server https://byog.heyiot.xyz --api-key <key> \\
    --input ./export_20261122_153516

  # Import a specific application into an existing application
  import.py --server https://byog.heyiot.xyz --api-key <key> \\
    --input ./export_20261122_153516 --tenant <uuid> --application <target-app-uuid>

  # Import specific devices into an existing application
  import.py --server https://byog.heyiot.xyz --api-key <key> \\
    --input ./export_20261122_153516 --tenant <uuid> \\
    --deveui 0102030405060708 --deveui AABBCCDD11223344

  # Create new tenant(s) in the target instance
  import.py --server https://byog.heyiot.xyz --api-key <key> \\
    --input ./export_20261122_153516 --create-tenant

  # Re-import and overwrite existing devices
  import.py --server https://byog.heyiot.xyz --api-key <key> \\
    --input ./export_20261122_153516 --tenant <uuid> --overwrite
        """
    )

    conn = parser.add_argument_group("Connection")
    conn.add_argument("--server", "-s", required=True,
                      help="Target ChirpStack server URL")
    conn.add_argument("--api-key", "-k", default=os.environ.get("CHIRPSTACK_IMPORT_API_KEY"),
                      help="API key with write permissions (or set CHIRPSTACK_IMPORT_API_KEY)")
    conn.add_argument("--insecure", action="store_true",
                      help="Disable TLS verification (not recommended)")

    src = parser.add_argument_group("Source")
    src.add_argument("--input", "-i", required=True,
                     help="Export directory produced by export.py")

    scope = parser.add_argument_group("Import scope")
    scope.add_argument("--tenant", "-t", metavar="UUID",
                       help="Target tenant UUID (required when API key is global and multiple tenants exist)")
    scope.add_argument("--application", "-a", metavar="UUID",
                       help="Target application UUID (import all devices into this application)")
    scope.add_argument("--device", "-d", metavar="DEVEUI",
                       help="Import a single device by DevEUI")
    scope.add_argument("--deveui", metavar="DEVEUI", action="append",
                       help="Import specific DevEUI(s) — repeatable")
    scope.add_argument("--create-tenant", action="store_true",
                       help="Create the tenant(s) in the target instance if they do not exist")
    scope.add_argument("--overwrite", action="store_true",
                       help="Overwrite session keys for devices that already exist")

    out = parser.add_argument_group("Output")
    out.add_argument("--verbose", "-v", action="store_true",
                     help="Enable verbose debug logging")

    args = parser.parse_args()

    if not args.api_key:
        parser.error("API key required: use --api-key or set CHIRPSTACK_IMPORT_API_KEY")

    setup_logging(args.verbose)
    run_import(args)


if __name__ == "__main__":
    main()

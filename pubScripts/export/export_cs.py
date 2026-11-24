#!/usr/bin/env python3
"""
ChirpStack-native fleet export.
Exports tenant(s) to JSON preserving the full ChirpStack structure:
device profiles (with codec), applications, integrations, devices,
root keys, session activation, and multicast groups.

Use import_cs.py to restore to any ChirpStack v4 instance.
Codec scripts and device variables are base64-encoded for safe JSON storage.
"""
import argparse
import logging
import os
import sys
import warnings
from datetime import datetime, timezone
from typing import List, Optional

warnings.filterwarnings("ignore", category=Warning, module="urllib3")

sys.path.insert(0, os.path.dirname(__file__))

from sub.api_client import ChirpStackAPIClient, TenantInfo
from sub.api_rest import ChirpStackRESTClient
from sub.cs_writer import CSExportWriter
from sub.report import MarkdownReport

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ client factory

def get_api_client(args: argparse.Namespace) -> ChirpStackAPIClient:
    """Return gRPC client (falling back to REST) or REST if --rest is set."""
    if args.rest:
        return ChirpStackRESTClient(args.server, args.api_key)
    try:
        from sub.api_grpc import ChirpStackGRPCClient, GRPC_AVAILABLE
        if not GRPC_AVAILABLE:
            raise ImportError("chirpstack-api not installed")
        return ChirpStackGRPCClient(args.server, args.api_key,
                                    secure=not getattr(args, 'insecure', False))
    except (ImportError, RuntimeError) as e:
        print(f"  [info] gRPC unavailable ({e}), using REST API")
        return ChirpStackRESTClient(args.server, args.api_key)


# ------------------------------------------------------------------ helpers

def _get_tenant_safe(client: ChirpStackAPIClient, tenant_id: str) -> TenantInfo:
    try:
        return client.get_tenant(tenant_id)
    except Exception:
        print(f"  [warn] Cannot fetch tenant metadata for {tenant_id}, using stub")
        return TenantInfo(id=tenant_id, name=tenant_id, description='',
                          can_have_gateways=False, max_device_count=0, tags={})


def _discover_tenant_id(client: ChirpStackAPIClient) -> Optional[str]:
    """Probe for the tenant ID via a lightweight REST call.
    Only works when the client has an HTTP session (REST mode).
    gRPC mode requires --tenant to be provided explicitly.
    """
    if not hasattr(client, 'session'):
        return None
    try:
        resp = client.session.get(
            f"{client.base_url}/applications",
            params={'limit': 1, 'offset': 0}, timeout=10,
        )
        if resp.status_code == 200:
            result = resp.json().get('result', [])
            if result:
                return result[0].get('tenantId')
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ exporters

def export_device(
    client: ChirpStackAPIClient, writer: CSExportWriter, report: MarkdownReport,
    tenant_id: str, tenant_name: str,
    app_id: str, app_name: str,
    dev_info,
) -> None:
    dev_eui = dev_info.dev_eui
    dev_name = dev_info.name
    details: List[str] = []

    try:
        raw = client.get_device_raw(dev_eui)
        if raw is None:
            report.error('device', dev_name, dev_eui, 'not found')
            return
        writer.write_device(tenant_id, tenant_name, app_id, app_name, dev_eui, raw)
    except Exception as e:
        report.error('device', dev_name, dev_eui, str(e))
        return

    try:
        act = client.get_device_activation_raw(dev_eui)
        if act:
            writer.write_activation(tenant_id, tenant_name, app_id, app_name, dev_eui, act)
            details.append('session ✅')
        else:
            details.append('session ✗')
    except Exception as e:
        logger.debug("activation %s: %s", dev_eui, e)
        details.append('session ✗')

    try:
        keys = client.get_device_keys_raw(dev_eui)
        if keys:
            writer.write_keys(tenant_id, tenant_name, app_id, app_name, dev_eui, keys)
            details.append('keys ✅')
        else:
            details.append('keys ✗')
    except Exception as e:
        logger.debug("keys %s: %s", dev_eui, e)
        details.append('keys ✗')

    report.ok('device', dev_name, dev_eui, ' · '.join(details))


def export_application(
    client: ChirpStackAPIClient, writer: CSExportWriter, report: MarkdownReport,
    tenant_id: str, tenant_name: str, app_info,
    dev_eui_filter: Optional[List[str]] = None,
) -> None:
    app_id = app_info.id
    app_name = app_info.name

    report.section(f"Application: {app_name}")

    try:
        raw_app = client.get_application_raw(app_id)
        if raw_app:
            writer.write_application(tenant_id, tenant_name, app_id, app_name, raw_app)
        else:
            report.error('application', app_name, app_id, 'not found')
            return
    except Exception as e:
        report.error('application', app_name, app_id, str(e))
        return

    # Integrations
    try:
        kinds = client.list_integrations(app_id)
        for kind in kinds:
            try:
                integ = client.get_integration(app_id, kind)
                if integ:
                    writer.write_integration(tenant_id, tenant_name, app_id, app_name, kind, integ)
                    report.ok('integration', kind, app_id)
            except Exception as e:
                report.warn('integration', kind, app_id, str(e))
    except Exception as e:
        logger.debug("list_integrations %s: %s", app_id, e)

    # Devices
    try:
        devices = client.list_devices(app_id)
    except Exception as e:
        report.error('device', '(list failed)', app_id, str(e))
        return

    if dev_eui_filter:
        filter_set = {e.upper() for e in dev_eui_filter}
        devices = [d for d in devices if d.dev_eui.upper() in filter_set]

    for dev in devices:
        export_device(client, writer, report,
                      tenant_id, tenant_name, app_id, app_name, dev)

    # Multicast groups
    try:
        for mc_raw in client.list_multicast_groups_raw(app_id):
            mg = mc_raw.get('multicastGroup', {})
            mc_id = mg.get('id', '')
            mc_name = mg.get('name', mc_id)
            try:
                members = client.list_multicast_group_devices(mc_id)
                mc_raw['_device_euis'] = members
            except Exception:
                pass
            writer.write_multicast_group(
                tenant_id, tenant_name, app_id, app_name, mc_id, mc_name, mc_raw)
            report.ok('multicast_group', mc_name, mc_id)
    except Exception as e:
        logger.debug("multicast_groups %s: %s", app_id, e)


def export_tenant(
    client: ChirpStackAPIClient, writer: CSExportWriter, report: MarkdownReport,
    tenant: TenantInfo,
    app_id_filter: Optional[str] = None,
    dev_eui_filter: Optional[List[str]] = None,
) -> None:
    report.section(f"Tenant: {tenant.name}")

    # Tenant raw metadata
    try:
        raw_tenant = client.get_tenant_raw(tenant.id)
        if raw_tenant:
            writer.write_tenant(tenant.id, tenant.name, raw_tenant)
            report.ok('tenant', tenant.name, tenant.id)
    except Exception as e:
        report.warn('tenant', tenant.name, tenant.id, str(e))

    # Device profiles — tenant-scoped, exported at tenant level
    try:
        profiles = client.list_device_profiles(tenant.id)
        for p in profiles:
            try:
                raw_p = client.get_device_profile_raw(p.id)
                if raw_p:
                    writer.write_device_profile(
                        tenant.id, tenant.name, p.id, p.name, raw_p)
                    report.ok('device_profile', p.name, p.id)
            except Exception as e:
                report.error('device_profile', p.name, p.id, str(e))
    except Exception as e:
        report.error('device_profile', '(list failed)', tenant.id, str(e))

    # Applications
    try:
        applications = client.list_applications(tenant.id)
    except Exception as e:
        report.error('application', '(list failed)', tenant.id, str(e))
        return

    for app in applications:
        if app_id_filter and app.id != app_id_filter:
            continue
        export_application(client, writer, report,
                           tenant.id, tenant.name, app, dev_eui_filter)


# ------------------------------------------------------------------ main

def run_export(args: argparse.Namespace) -> None:
    api_key = args.api_key or os.getenv('CHIRPSTACK_API_KEY', '')
    if not api_key:
        print("[fatal] No API key — use --api-key or set CHIRPSTACK_API_KEY", file=sys.stderr)
        sys.exit(1)

    client = get_api_client(args)
    session_id = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    writer = CSExportWriter(args.output or '.', session_id)
    report = MarkdownReport(args.server, operation='CS Export')

    print(f"\nChirpStack Native Export → {args.server}")

    # Resolve tenant(s)
    tenants_to_export: List[TenantInfo] = []
    if args.tenant:
        tenants_to_export = [_get_tenant_safe(client, args.tenant)]
    else:
        try:
            tenants_to_export = client.list_tenants()
        except Exception:
            discovered = _discover_tenant_id(client)
            if discovered:
                tenants_to_export = [_get_tenant_safe(client, discovered)]
            else:
                print(
                    "\n  [fatal] ❌ export — Tenant-scoped API key: cannot list tenants automatically.\n"
                    "  → Add --tenant <uuid> with your tenant UUID.",
                    file=sys.stderr,
                )
                sys.exit(1)

    app_filter = args.application or None
    dev_filter: Optional[List[str]] = list({e.upper() for e in (args.deveui or [])})
    if args.device:
        dev_filter.append(args.device.upper())
    dev_filter = dev_filter or None

    writer.write_export_meta(args.server, [t.id for t in tenants_to_export])

    for tenant in tenants_to_export:
        export_tenant(client, writer, report, tenant, app_filter, dev_filter)

    writer.print_summary()
    report.print_summary()
    report.write(writer.root / "export.md")


def _build_args() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "ChirpStack-native fleet export — exhaustive CS-to-CS migration.\n"
            "Exports device profiles (with codec), applications, integrations,\n"
            "devices (with variables), session keys, root keys, and multicast groups."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument('--server', '-s', required=True, metavar='URL',
                   help='ChirpStack server URL (https://...)')
    p.add_argument('--api-key', '-k', metavar='KEY',
                   help='Read-only API key (or env CHIRPSTACK_API_KEY)')
    p.add_argument('--tenant', metavar='UUID',
                   help='Export one specific tenant (UUID)')
    p.add_argument('--application', metavar='UUID',
                   help='Export one application (UUID)')
    p.add_argument('--device', metavar='DEVEUI',
                   help='Export one device (DevEUI)')
    p.add_argument('--deveui', metavar='EUI', action='append',
                   help='Export specific device(s) — repeatable')
    p.add_argument('--output', '-o', metavar='DIR',
                   help='Output directory (default: current directory)')
    p.add_argument('--rest', action='store_true',
                   help='Force REST API (default: gRPC → REST fallback)')
    p.add_argument('--insecure', action='store_true',
                   help='Disable TLS for gRPC (use with self-signed certs)')
    p.add_argument('--verbose', '-v', action='store_true',
                   help='Enable debug logging')
    return p


def main() -> None:
    p = _build_args()
    args = p.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format='%(levelname)s %(name)s: %(message)s',
    )
    try:
        run_export(args)
    except KeyboardInterrupt:
        print("\n  interrupted", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\n  [fatal] {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()

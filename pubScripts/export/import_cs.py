#!/usr/bin/env python3
"""
ChirpStack-native fleet import.
Restores a CS-native export (produced by export_cs.py) to a ChirpStack v4 instance.

ID remapping is handled automatically:
  - Device profile IDs are remapped after creation on the target.
  - Application IDs are remapped similarly.
  - Device EUIs are preserved as-is.

Codec scripts and device variables are decoded from base64 before import.
"""
import argparse
import logging
import os
import sys
import warnings
from typing import Dict, List, Optional

warnings.filterwarnings("ignore", category=Warning, module="urllib3")

sys.path.insert(0, os.path.dirname(__file__))

from sub.api_write_rest import ChirpStackWriteRESTClient
from sub.cs_loader import (
    load_cs_export, find_cs_devices,
    CSTenantExport, CSApplicationExport, CSDeviceExport,
)
from sub.report import MarkdownReport

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ helpers

def _discover_tenant_id(client: ChirpStackWriteRESTClient) -> Optional[str]:
    # ChirpStackWriteRESTClient always has session/base_url (REST only for import).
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


def _resolve_target_tenant(client: ChirpStackWriteRESTClient, args: argparse.Namespace) -> Optional[str]:
    if args.tenant:
        return args.tenant

    try:
        tenants = client.list_tenants()
        if len(tenants) == 1:
            print(f"  Auto-selected tenant: {tenants[0].name} ({tenants[0].id})")
            return tenants[0].id
        if len(tenants) > 1:
            if args.create_tenant:
                return None
            print("  Multiple tenants accessible. Use --tenant <uuid> to select one:")
            for t in tenants:
                print(f"    {t.id}  {t.name}")
            sys.exit(1)
    except Exception:
        pass

    discovered = _discover_tenant_id(client)
    if discovered:
        print(f"  Tenant-scoped key detected: tenant {discovered}")
        return discovered

    if args.create_tenant:
        return None

    print(
        "\n  [fatal] Cannot determine target tenant.\n"
        "  → Provide --tenant <uuid>, or the API key must be tenant-scoped.",
        file=sys.stderr,
    )
    sys.exit(1)


def _get_or_create_tenant(
    client: ChirpStackWriteRESTClient, tenant_export: CSTenantExport
) -> str:
    tenant_data = dict(tenant_export.tenant.get('tenant', {}))
    tenant_name = tenant_data.get('name', tenant_export.name)
    existing = client.find_tenant_by_name(tenant_name)
    if existing:
        print(f"  Reusing tenant: {tenant_name} ({existing})")
        return existing
    tenant_data.pop('id', None)
    tenant_data.pop('$schema', None)
    new_id = client.create_tenant(tenant_data)
    print(f"  Created tenant: {tenant_name} ({new_id})")
    return new_id


# ------------------------------------------------------ device profile import

def import_device_profiles(
    client: ChirpStackWriteRESTClient, report: MarkdownReport,
    tenant_export: CSTenantExport,
    target_tenant_id: str,
) -> Dict[str, str]:
    """Create all device profiles and return {source_id → target_id} map."""
    profile_id_map: Dict[str, str] = {}

    for source_id, profile_data in tenant_export.device_profiles.items():
        dp = dict(profile_data.get('deviceProfile', {}))
        profile_name = dp.get('name', source_id)
        dp.pop('id', None)
        dp.pop('$schema', None)
        dp['tenantId'] = target_tenant_id

        try:
            target_id, created = client.get_or_create_device_profile(
                target_tenant_id, profile_name, dp,
            )
            profile_id_map[source_id] = target_id
            report.ok('device_profile', profile_name, target_id,
                      'created' if created else 'reused')
        except Exception as e:
            report.error('device_profile', profile_name, source_id, str(e))

    return profile_id_map


# --------------------------------------------------- integration import

def import_integrations(
    client: ChirpStackWriteRESTClient, report: MarkdownReport,
    app_export: CSApplicationExport, target_app_id: str,
) -> None:
    for kind, integ_data in app_export.integrations.items():
        # Strip meta keys; keep only the integration body
        body: dict = {}
        for k, v in integ_data.items():
            if not k.startswith('$') and k != '_kind':
                body[k] = v

        # Update applicationId inside the integration payload
        for key, value in body.items():
            if isinstance(value, dict) and 'applicationId' in value:
                value = dict(value)
                value['applicationId'] = target_app_id
                body[key] = value

        try:
            client.set_or_update_integration(target_app_id, kind, body)
            report.ok('integration', kind, target_app_id)
        except Exception as e:
            report.warn('integration', kind, target_app_id, str(e))


# ------------------------------------------------------ device import

def import_device(
    client: ChirpStackWriteRESTClient, report: MarkdownReport,
    dev: CSDeviceExport,
    target_app_id: str,
    profile_id_map: Dict[str, str],
    overwrite: bool,
) -> None:
    dev_eui = dev.dev_eui
    dev_name = dev.name
    details: List[str] = []

    # Remap profile ID
    source_profile_id = dev.device_profile_id
    target_profile_id = profile_id_map.get(source_profile_id, '')
    if not target_profile_id:
        report.error('device', dev_name, dev_eui,
                     f"Profile {source_profile_id[:16]}… not in profile map")
        return

    # Build device body with remapped IDs
    device_body = dict(dev.device.get('device', {}))
    device_body.pop('applicationId', None)
    device_body.pop('deviceProfileId', None)
    device_body.pop('$schema', None)
    device_body['applicationId'] = target_app_id
    device_body['deviceProfileId'] = target_profile_id

    already_exists = client.device_exists(dev_eui)
    if already_exists and not overwrite:
        report.skip('device', dev_name, dev_eui, 'already exists')
        return

    if not already_exists:
        try:
            client.create_device(device_body)
        except Exception as e:
            report.error('device', dev_name, dev_eui, f"create: {e}")
            return

    # Root keys (OTAA)
    if dev.has_root_keys:
        keys_body = dict((dev.keys or {}).get('deviceKeys', {}))
        keys_body.pop('devEui', None)
        try:
            client.set_device_keys(dev_eui, keys_body)
            details.append('keys ✅')
        except Exception as e:
            report.warn('device', dev_name, dev_eui, f"keys: {e}")
            details.append('keys ✗')
    else:
        details.append('keys ✗')

    # Session activation (ABP or already-joined OTAA)
    if dev.has_session:
        activation_body = dict((dev.activation or {}).get('deviceActivation', {}))
        activation_body.pop('devEui', None)
        try:
            client.activate_device(dev_eui, activation_body)
            details.append('session ✅')
        except Exception as e:
            report.warn('device', dev_name, dev_eui, f"session: {e}")
            details.append('session ✗')
    else:
        details.append('session ✗')

    report.ok('device', dev_name, dev_eui, ' · '.join(details))


# ---------------------------------------------------- application import

def import_application(
    client: ChirpStackWriteRESTClient, report: MarkdownReport,
    app_export: CSApplicationExport,
    target_tenant_id: str,
    profile_id_map: Dict[str, str],
    target_app_id: Optional[str],
    dev_eui_filter: Optional[List[str]],
    overwrite: bool,
) -> None:
    report.section(f"Application: {app_export.name}")

    # Resolve / create application
    if target_app_id:
        app_id = target_app_id
        print(f"    Using target application {app_id}")
    else:
        app_data = dict(app_export.application.get('application', {}))
        app_name = app_data.get('name', app_export.name)
        app_data.pop('id', None)
        app_data.pop('$schema', None)
        app_data['tenantId'] = target_tenant_id
        try:
            app_id, created = client.get_or_create_application(
                target_tenant_id,
                app_name,
                app_data.get('description', ''),
                app_data.get('tags', {}),
            )
            report.ok('application', app_name, app_id,
                      'created' if created else 'reused')
        except Exception as e:
            report.error('application', app_export.name, '', str(e))
            return

    # Integrations
    if app_export.integrations:
        import_integrations(client, report, app_export, app_id)

    # Devices (filtered if requested)
    devices = app_export.devices
    if dev_eui_filter:
        filter_set = {e.upper() for e in dev_eui_filter}
        devices = [d for d in devices if d.dev_eui in filter_set]

    for dev in devices:
        import_device(client, report, dev, app_id, profile_id_map, overwrite)

    # Multicast groups (created after devices so membership can be assigned)
    for mc_data in app_export.multicast_groups:
        mc_payload = {k: v for k, v in mc_data.items() if not k.startswith('$')}
        mc_mg = dict(mc_payload.get('multicastGroup', mc_payload))
        mc_name = mc_mg.get('name', '')
        mc_id_src = mc_mg.get('id', '')
        mc_mg.pop('id', None)
        mc_mg['applicationId'] = app_id
        try:
            new_mc_id = client.create_multicast_group({'multicastGroup': mc_mg})
            report.ok('multicast_group', mc_name, new_mc_id, 'created')
            for dev_eui in mc_data.get('_device_euis', []):
                try:
                    client.add_device_to_multicast_group(new_mc_id, dev_eui)
                except Exception as e:
                    logger.debug("add %s to mc %s: %s", dev_eui, new_mc_id, e)
        except Exception as e:
            report.error('multicast_group', mc_name, mc_id_src, str(e))


# ---------------------------------------------------------------- tenant import

def import_tenant(
    client: ChirpStackWriteRESTClient, report: MarkdownReport,
    tenant_export: CSTenantExport,
    target_tenant_id: str,
    dev_eui_filter: Optional[List[str]],
    overwrite: bool,
    target_app_id: Optional[str],
) -> None:
    report.section(f"Tenant: {tenant_export.name}")

    profile_id_map = import_device_profiles(
        client, report, tenant_export, target_tenant_id,
    )

    for app_export in tenant_export.applications:
        import_application(
            client, report, app_export,
            target_tenant_id, profile_id_map,
            target_app_id, dev_eui_filter, overwrite,
        )


# ---------------------------------------------------------------- entry point

def run_import(args: argparse.Namespace) -> None:
    api_key = (args.api_key
               or os.getenv('CHIRPSTACK_IMPORT_API_KEY', '')
               or os.getenv('CHIRPSTACK_API_KEY', ''))
    if not api_key:
        print("[fatal] No API key — use --api-key or set CHIRPSTACK_IMPORT_API_KEY",
              file=sys.stderr)
        sys.exit(1)

    client = ChirpStackWriteRESTClient(args.server, api_key)
    report = MarkdownReport(args.server, operation='CS Import')

    print(f"\nChirpStack Native Import → {args.server}")

    try:
        tenants, session_dir = load_cs_export(args.input)
    except FileNotFoundError as e:
        print(f"\n  [fatal] {e}", file=sys.stderr)
        sys.exit(1)

    if not tenants:
        print("\n  [fatal] No tenant data found in export directory.", file=sys.stderr)
        sys.exit(1)

    target_tenant_id = _resolve_target_tenant(client, args)

    dev_filter: Optional[List[str]] = list({e.upper() for e in (args.deveui or [])})
    if args.device:
        dev_filter.append(args.device.upper())
    dev_filter = dev_filter or None

    for tenant_export in tenants:
        # --create-tenant: create/reuse a matching tenant per export entry
        effective_tenant_id = target_tenant_id
        if args.create_tenant and not target_tenant_id:
            effective_tenant_id = _get_or_create_tenant(client, tenant_export)

        import_tenant(
            client, report, tenant_export,
            effective_tenant_id,
            dev_filter, args.overwrite, args.application,
        )

    report_path = session_dir / "import.md"
    report.write(report_path)
    report.print_summary()


def _build_args() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "ChirpStack-native fleet import — restores an export_cs.py export.\n"
            "Remaps device profile IDs automatically; device EUIs are preserved."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument('--server', '-s', required=True, metavar='URL',
                   help='Target ChirpStack server URL')
    p.add_argument('--api-key', '-k', metavar='KEY',
                   help='Write API key (or env CHIRPSTACK_IMPORT_API_KEY)')
    p.add_argument('--input', '-i', required=True, metavar='DIR',
                   help='Export directory produced by export_cs.py')
    p.add_argument('--tenant', metavar='UUID',
                   help='Target tenant UUID')
    p.add_argument('--application', metavar='UUID',
                   help='Target application UUID — all imported devices go here')
    p.add_argument('--device', metavar='DEVEUI',
                   help='Import one specific device')
    p.add_argument('--deveui', metavar='EUI', action='append',
                   help='Import specific devices (repeatable)')
    p.add_argument('--rest', action='store_true',
                   help='(ignored — import always uses REST)')
    p.add_argument('--create-tenant', action='store_true',
                   help='Create missing tenant(s) from the export on the target instance')
    p.add_argument('--overwrite', action='store_true',
                   help='Re-import root keys and session for existing devices')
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
        run_import(args)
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

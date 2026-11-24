"""Loads a ChirpStack-native export directory (produced by export_cs.py)."""
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .cs_writer import restore_device_profile, restore_device

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(
    r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
    re.IGNORECASE,
)


def _load_json(path: Path) -> dict:
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _extract_uuid(dirname: str) -> Optional[str]:
    m = _UUID_RE.search(dirname)
    return m.group(0) if m else None


@dataclass
class CSDeviceExport:
    dev_eui: str
    directory: Path
    device: dict = field(default_factory=dict)
    activation: Optional[dict] = None
    keys: Optional[dict] = None

    @property
    def has_session(self) -> bool:
        a = (self.activation or {}).get('deviceActivation') or {}
        return bool(a.get('devAddr'))

    @property
    def has_root_keys(self) -> bool:
        k = (self.keys or {}).get('deviceKeys') or {}
        return bool(k.get('appKey') or k.get('nwkKey'))

    @property
    def device_profile_id(self) -> str:
        return self.device.get('device', {}).get('deviceProfileId', '')

    @property
    def name(self) -> str:
        return self.device.get('device', {}).get('name', self.dev_eui)


@dataclass
class CSApplicationExport:
    id: str
    name: str
    directory: Path
    application: dict = field(default_factory=dict)
    integrations: Dict[str, dict] = field(default_factory=dict)   # kind → raw dict
    devices: List[CSDeviceExport] = field(default_factory=list)
    multicast_groups: List[dict] = field(default_factory=list)


@dataclass
class CSTenantExport:
    id: str
    name: str
    directory: Path
    tenant: dict = field(default_factory=dict)
    device_profiles: Dict[str, dict] = field(default_factory=dict)  # source_id → restored dict
    applications: List[CSApplicationExport] = field(default_factory=list)


def _load_device(device_dir: Path) -> Optional[CSDeviceExport]:
    dev_eui = device_dir.name.upper()
    dev = CSDeviceExport(dev_eui=dev_eui, directory=device_dir)

    p = device_dir / 'device.json'
    if p.exists():
        dev.device = restore_device(_load_json(p))

    p = device_dir / 'activation.json'
    if p.exists():
        dev.activation = _load_json(p)

    p = device_dir / 'keys.json'
    if p.exists():
        dev.keys = _load_json(p)

    return dev


def _load_application(app_dir: Path) -> Optional[CSApplicationExport]:
    app_id = _extract_uuid(app_dir.name)
    if not app_id:
        return None

    app = CSApplicationExport(id=app_id, name=app_dir.name, directory=app_dir)

    p = app_dir / 'application.json'
    if p.exists():
        app.application = _load_json(p)
        app.name = app.application.get('application', {}).get('name', app_dir.name)

    integ_dir = app_dir / 'integrations'
    if integ_dir.exists():
        for f in sorted(integ_dir.glob('*.json')):
            data = _load_json(f)
            kind = data.get('_kind', f.stem.upper())
            app.integrations[kind] = data

    devices_dir = app_dir / 'devices'
    if devices_dir.exists():
        for d in sorted(devices_dir.iterdir()):
            if d.is_dir():
                dev = _load_device(d)
                if dev:
                    app.devices.append(dev)

    mc_dir = app_dir / 'multicast_groups'
    if mc_dir.exists():
        for f in sorted(mc_dir.glob('*.json')):
            app.multicast_groups.append(_load_json(f))

    return app


def _load_tenant(tenant_dir: Path) -> Optional[CSTenantExport]:
    tenant_id = _extract_uuid(tenant_dir.name)
    if not tenant_id:
        return None

    tenant = CSTenantExport(id=tenant_id, name=tenant_dir.name, directory=tenant_dir)

    p = tenant_dir / 'tenant.json'
    if p.exists():
        tenant.tenant = _load_json(p)
        tenant.name = tenant.tenant.get('tenant', {}).get('name', tenant_dir.name)

    profiles_dir = tenant_dir / 'device_profiles'
    if profiles_dir.exists():
        for f in sorted(profiles_dir.glob('*.json')):
            raw = _load_json(f)
            restored = restore_device_profile(raw)
            source_id = restored.get('deviceProfile', {}).get('id', f.stem)
            tenant.device_profiles[source_id] = restored

    apps_dir = tenant_dir / 'applications'
    if apps_dir.exists():
        for d in sorted(apps_dir.iterdir()):
            if d.is_dir():
                app = _load_application(d)
                if app:
                    tenant.applications.append(app)

    return tenant


def load_cs_export(export_dir: str) -> Tuple[List[CSTenantExport], Path]:
    """
    Load a CS-native export directory. Accepts:
    - The root output dir (contains cs_export_<session>/ subdirs)
    - A specific cs_export_<session>/ directory
    Returns (tenants, resolved_session_path).
    """
    root = Path(export_dir).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Export directory not found: {root}")

    session_dir = root
    cs_subdirs = sorted(root.glob("cs_export_*"))
    if cs_subdirs:
        session_dir = cs_subdirs[-1]
        logger.info("Using CS export session: %s", session_dir)

    tenants = []
    for item in sorted(session_dir.iterdir()):
        if item.is_dir() and _extract_uuid(item.name):
            t = _load_tenant(item)
            if t:
                tenants.append(t)

    # Fallback: session_dir is itself a tenant directory
    if not tenants and _extract_uuid(session_dir.name):
        t = _load_tenant(session_dir)
        if t:
            tenants = [t]

    return tenants, session_dir


def find_cs_devices(
    tenants: List[CSTenantExport], dev_euis: List[str]
) -> List[Tuple[CSDeviceExport, CSApplicationExport, CSTenantExport]]:
    """Find devices by DevEUI across all tenants in the export."""
    target = {e.upper().replace(':', '').replace('-', '') for e in dev_euis}
    results = []
    for tenant in tenants:
        for app in tenant.applications:
            for dev in app.devices:
                if dev.dev_eui in target:
                    results.append((dev, app, tenant))
    return results

"""
Reads an export directory produced by export.py and reconstructs the fleet
data as Python objects ready for import.
"""
import re
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import yaml

logger = logging.getLogger(__name__)

# UUID pattern (last segment of directory names like "<name>_<uuid>")
_UUID_RE = re.compile(
    r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.IGNORECASE
)


def _load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _extract_uuid(dirname: str) -> Optional[str]:
    """Extract the trailing UUID from a directory name like 'MyApp_abc123-...'."""
    m = _UUID_RE.search(dirname)
    return m.group(0) if m else None


@dataclass
class DeviceExport:
    dev_eui: str
    directory: Path
    credentials: dict = field(default_factory=dict)
    ns_session: dict = field(default_factory=dict)
    js_session: dict = field(default_factory=dict)
    as_session: dict = field(default_factory=dict)

    @property
    def join_eui(self) -> Optional[str]:
        return self.credentials.get("JoinEUI")

    @property
    def device_profile_name(self) -> str:
        """Original source profile name, stored during export."""
        return self.credentials.get("_chirpstack_device_profile_name", "")

    @property
    def device_profile(self) -> dict:
        """DeviceProfile is embedded in the NS session context."""
        return self.ns_session.get("DeviceProfile", {})

    @property
    def has_session(self) -> bool:
        return bool(self.ns_session.get("DevAddr"))

    @property
    def has_root_keys(self) -> bool:
        return bool(self.js_session.get("AppKey") or self.js_session.get("NwkKey"))

    @property
    def is_otaa(self) -> bool:
        return self.device_profile.get("SupportsJoin", True)


@dataclass
class ApplicationExport:
    id: str
    name: str
    description: str
    directory: Path
    tenant_id: str = ""
    tags: dict = field(default_factory=dict)
    device_profiles: Dict[str, dict] = field(default_factory=dict)   # profile_name → capabilities dict
    devices: List[DeviceExport] = field(default_factory=list)
    multicast_groups: List[dict] = field(default_factory=list)


@dataclass
class TenantExport:
    id: str
    name: str
    description: str
    directory: Path
    can_have_gateways: bool = False
    tags: dict = field(default_factory=dict)
    applications: List[ApplicationExport] = field(default_factory=list)


def load_device(device_dir: Path) -> Optional[DeviceExport]:
    dev_eui = device_dir.name.upper()
    dev = DeviceExport(dev_eui=dev_eui, directory=device_dir)
    cred_file = device_dir / "credentials.yaml"
    if cred_file.exists():
        dev.credentials = _load_yaml(cred_file)
    ns_file = device_dir / "ns_session.yaml"
    if ns_file.exists():
        dev.ns_session = _load_yaml(ns_file)
    js_file = device_dir / "js_session.yaml"
    if js_file.exists():
        dev.js_session = _load_yaml(js_file)
    as_file = device_dir / "as_session.yaml"
    if as_file.exists():
        dev.as_session = _load_yaml(as_file)
    return dev


def load_application(app_dir: Path) -> Optional[ApplicationExport]:
    app_id = _extract_uuid(app_dir.name)
    if not app_id:
        logger.warning("Cannot extract UUID from application directory: %s", app_dir.name)
        return None

    meta_file = app_dir / "application_meta.yaml"
    meta = _load_yaml(meta_file) if meta_file.exists() else {}

    app = ApplicationExport(
        id=meta.get("id", app_id),
        name=meta.get("name", app_dir.name),
        description=meta.get("description", ""),
        directory=app_dir,
        tenant_id=meta.get("tenant_id", ""),
        tags=meta.get("tags", {}),
    )

    # Device profiles
    profiles_dir = app_dir / "device_profiles"
    if profiles_dir.exists():
        for pf in profiles_dir.glob("*.yaml"):
            capabilities = _load_yaml(pf)
            # Key by profile file stem (name part before the id suffix)
            app.device_profiles[pf.stem] = capabilities

    # Devices
    devices_dir = app_dir / "devices"
    if devices_dir.exists():
        for dev_dir in sorted(devices_dir.iterdir()):
            if dev_dir.is_dir():
                dev = load_device(dev_dir)
                if dev:
                    app.devices.append(dev)

    # Multicast groups
    mc_dir = app_dir / "multicast_groups"
    if mc_dir.exists():
        for mcf in mc_dir.glob("*.yaml"):
            app.multicast_groups.append(_load_yaml(mcf))

    return app


def load_tenant(tenant_dir: Path) -> Optional[TenantExport]:
    tenant_id = _extract_uuid(tenant_dir.name)
    if not tenant_id:
        logger.warning("Cannot extract UUID from tenant directory: %s", tenant_dir.name)
        return None

    meta_file = tenant_dir / "tenant_meta.yaml"
    meta = _load_yaml(meta_file) if meta_file.exists() else {}

    tenant = TenantExport(
        id=meta.get("id", tenant_id),
        name=meta.get("name", tenant_dir.name),
        description=meta.get("description", ""),
        directory=tenant_dir,
        can_have_gateways=meta.get("can_have_gateways", False),
        tags=meta.get("tags", {}),
    )

    apps_dir = tenant_dir / "applications"
    if apps_dir.exists():
        for app_dir in sorted(apps_dir.iterdir()):
            if app_dir.is_dir():
                app = load_application(app_dir)
                if app:
                    tenant.applications.append(app)

    return tenant


def load_export_directory(export_dir: str) -> Tuple[List[TenantExport], Path]:
    """
    Load an export directory. Accepts either:
    - The root output directory (contains export_<session>/ subdirs)
    - A specific export_<session>/ directory
    - A tenant directory directly

    Returns (tenants, resolved_path).
    """
    root = Path(export_dir).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Export directory not found: {root}")

    # Find the actual export session directory
    session_dir = root
    # If root contains export_* subdirectories, pick the most recent one
    export_subdirs = sorted(root.glob("export_*"))
    if export_subdirs:
        session_dir = export_subdirs[-1]
        logger.info("Using export session directory: %s", session_dir)

    tenants = []
    for item in sorted(session_dir.iterdir()):
        if item.is_dir() and _extract_uuid(item.name):
            tenant = load_tenant(item)
            if tenant:
                tenants.append(tenant)

    if not tenants:
        # Maybe root IS the tenant directory
        tenant = load_tenant(session_dir)
        if tenant:
            tenants = [tenant]

    return tenants, session_dir


def find_devices_by_eui(tenants: List[TenantExport], dev_euis: List[str]) -> List[Tuple[DeviceExport, ApplicationExport, TenantExport]]:
    """Find devices matching a list of DevEUIs across all tenants."""
    target = {e.upper().replace(":", "").replace("-", "") for e in dev_euis}
    results = []
    for tenant in tenants:
        for app in tenant.applications:
            for dev in app.devices:
                if dev.dev_eui in target:
                    results.append((dev, app, tenant))
    return results


def find_application_by_id(tenants: List[TenantExport], app_id: str) -> Optional[Tuple[ApplicationExport, TenantExport]]:
    """Find an application by its source ID."""
    for tenant in tenants:
        for app in tenant.applications:
            if app.id == app_id:
                return app, tenant
    return None

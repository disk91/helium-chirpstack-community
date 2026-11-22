"""YAML file writer for ChirpStack export."""
import os
import re
import logging
from pathlib import Path
from typing import Any, Dict, Optional
import yaml

logger = logging.getLogger(__name__)


def _safe_name(name: str, max_len: int = 64) -> str:
    """Convert a string to a safe filesystem name."""
    safe = re.sub(r'[^\w\-.]', '_', name)
    safe = re.sub(r'_+', '_', safe).strip('_')
    return safe[:max_len] if len(safe) > max_len else safe


def _make_yaml_header(schema_ref: str, description: str = "") -> str:
    header = f"# LoRa Alliance standard schema: {schema_ref}\n"
    if description:
        header += f"# {description}\n"
    header += "---\n"
    return header


class ExportWriter:
    """Manages the directory structure and YAML file writing for export."""

    def __init__(self, output_dir: str, export_session_id: str):
        self.root = Path(output_dir) / f"export_{export_session_id}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.stats = {
            "tenants": 0,
            "applications": 0,
            "device_profiles": 0,
            "devices": 0,
            "devices_with_activation": 0,
            "devices_with_keys": 0,
            "multicast_groups": 0,
        }

    def _tenant_dir(self, tenant_id: str, tenant_name: str) -> Path:
        d = self.root / f"{_safe_name(tenant_name)}_{tenant_id}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _app_dir(self, tenant_dir: Path, app_id: str, app_name: str) -> Path:
        d = tenant_dir / "applications" / f"{_safe_name(app_name)}_{app_id}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _device_dir(self, app_dir: Path, dev_eui: str) -> Path:
        d = app_dir / "devices" / dev_eui.upper()
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _profile_dir(self, app_dir: Path) -> Path:
        d = app_dir / "device_profiles"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _write_yaml(self, path: Path, data: Any, header: str = "") -> None:
        with open(path, 'w', encoding='utf-8') as f:
            if header:
                f.write(header)
            yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

    def write_tenant_meta(self, tenant_id: str, tenant_name: str, meta: Dict[str, Any]) -> None:
        d = self._tenant_dir(tenant_id, tenant_name)
        path = d / "tenant_meta.yaml"
        self._write_yaml(path, meta, "# ChirpStack tenant metadata (non-standard, for reference)\n---\n")
        self.stats["tenants"] += 1
        logger.info("Written tenant metadata: %s", path)

    def write_application_meta(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str, meta: Dict[str, Any]
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        path = ad / "application_meta.yaml"
        self._write_yaml(path, meta, "# ChirpStack application metadata (non-standard, for reference)\n---\n")
        self.stats["applications"] += 1
        logger.info("Written application metadata: %s", path)

    def write_device_profile(
        self,
        tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        profile_id: str, profile_name: str,
        capabilities: Dict[str, Any],
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        pd = self._profile_dir(ad)
        filename = f"{_safe_name(profile_name)}_{profile_id[:8]}.yaml"
        path = pd / filename
        # Preserve original name (may contain special chars like parentheses)
        data = {"_chirpstack_profile_name": profile_name, **capabilities}
        self._write_yaml(
            path, data,
            _make_yaml_header(
                "end-device-capabilities/v1/components.yaml#/components/schemas/DeviceProfile",
                f"Device profile: {profile_name} (id: {profile_id})"
            )
        )
        self.stats["device_profiles"] += 1
        logger.info("Written device profile: %s", path)

    def write_device_credentials(
        self,
        tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        dev_eui: str,
        credentials: Dict[str, Any],
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = self._device_dir(ad, dev_eui)
        path = dd / "credentials.yaml"
        self._write_yaml(
            path, credentials,
            _make_yaml_header("end-device-credentials/v1/components.yaml#/components/schemas/EndDeviceCredentials")
        )

    def write_ns_session(
        self,
        tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        dev_eui: str,
        ns_session: Dict[str, Any],
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = self._device_dir(ad, dev_eui)
        path = dd / "ns_session.yaml"
        self._write_yaml(
            path, ns_session,
            _make_yaml_header(
                "network-server-session-context/v1/components.yaml#/components/schemas/NetworkServerSessionContext"
            )
        )
        self.stats["devices_with_activation"] += 1

    def write_js_session(
        self,
        tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        dev_eui: str,
        js_session: Dict[str, Any],
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = self._device_dir(ad, dev_eui)
        path = dd / "js_session.yaml"
        self._write_yaml(
            path, js_session,
            _make_yaml_header(
                "join-server-session-context/v1/components.yaml#/components/schemas/JoinServerSessionContext",
                "OTAA root keys - SENSITIVE DATA"
            )
        )
        self.stats["devices_with_keys"] += 1

    def write_as_session(
        self,
        tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        dev_eui: str,
        as_session: Dict[str, Any],
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = self._device_dir(ad, dev_eui)
        path = dd / "as_session.yaml"
        self._write_yaml(
            path, as_session,
            _make_yaml_header(
                "application-server-session-context/v1/components.yaml#/components/schemas/ApplicationServerSessionContext",
                "Application session key - SENSITIVE DATA"
            )
        )

    def write_multicast_session(
        self,
        tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        mc_id: str, mc_name: str,
        mc_session: Dict[str, Any],
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        mc_dir = ad / "multicast_groups"
        mc_dir.mkdir(parents=True, exist_ok=True)
        path = mc_dir / f"{_safe_name(mc_name)}_{mc_id[:8]}.yaml"
        self._write_yaml(
            path, mc_session,
            _make_yaml_header(
                "multicast-group-session-context/v1/components.yaml#/components/schemas/MulticastGroupSessionContext"
            )
        )
        self.stats["multicast_groups"] += 1

    def device_exported(self) -> None:
        self.stats["devices"] += 1

    def print_summary(self) -> None:
        print("\n--- Export Summary ---")
        for key, count in self.stats.items():
            print(f"  {key}: {count}")
        print(f"  output directory: {self.root}")

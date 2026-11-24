"""ChirpStack-native JSON writer for export_cs.py."""
import base64
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List

logger = logging.getLogger(__name__)


def _safe_name(name: str, max_len: int = 48) -> str:
    safe = re.sub(r'[^\w\-.]', '_', name)
    safe = re.sub(r'_+', '_', safe).strip('_')
    return safe[:max_len] if len(safe) > max_len else safe


def b64_encode(text: str) -> str:
    """UTF-8 string → base64 ASCII string."""
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def b64_decode(b64: str) -> str:
    """Base64 ASCII string → UTF-8 string."""
    return base64.b64decode(b64.encode('ascii')).decode('utf-8')


def _prepare_device_profile(raw: dict) -> dict:
    """
    Deep-copy the device profile response and base64-encode the codec script
    if present, to avoid multi-line / special-char issues in JSON storage.
    """
    data = json.loads(json.dumps(raw))
    dp = data.get('deviceProfile', data)
    script = dp.get('payloadCodecScript', '')
    if script:
        dp['payloadCodecScript_b64'] = b64_encode(script)
        dp.pop('payloadCodecScript', None)
    if 'deviceProfile' not in raw:
        return {'deviceProfile': dp}
    return data


def _prepare_device(raw: dict) -> dict:
    """
    Deep-copy the device response and base64-encode variable values,
    which can contain API tokens or other sensitive/complex strings.
    """
    data = json.loads(json.dumps(raw))
    device = data.get('device', data)
    variables = device.get('variables', {})
    if variables:
        device['variables_b64'] = {k: b64_encode(str(v)) for k, v in variables.items()}
        device.pop('variables', None)
    if 'device' not in raw:
        return {'device': device}
    return data


def restore_device_profile(stored: dict) -> dict:
    """Decode base64 codec; return a copy ready to POST to the ChirpStack API."""
    data = json.loads(json.dumps(stored))
    dp = data.get('deviceProfile', data)
    b64 = dp.pop('payloadCodecScript_b64', None)
    if b64:
        dp['payloadCodecScript'] = b64_decode(b64)
    elif 'payloadCodecScript' not in dp:
        dp['payloadCodecScript'] = ''
    if 'deviceProfile' not in stored:
        return {'deviceProfile': dp}
    return data


def restore_device(stored: dict) -> dict:
    """Decode base64 variables; return a copy ready to POST to the ChirpStack API."""
    data = json.loads(json.dumps(stored))
    device = data.get('device', data)
    vars_b64 = device.pop('variables_b64', None)
    if vars_b64:
        device['variables'] = {k: b64_decode(v) for k, v in vars_b64.items()}
    if 'device' not in stored:
        return {'device': device}
    return data


class CSExportWriter:
    """Writes a ChirpStack-native export directory tree."""

    def __init__(self, output_dir: str, session_id: str):
        self.root = Path(output_dir) / f"cs_export_{session_id}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.stats: dict = {
            'tenants': 0,
            'device_profiles': 0,
            'applications': 0,
            'integrations': 0,
            'devices': 0,
            'activations': 0,
            'keys': 0,
            'multicast_groups': 0,
        }

    # ----------------------------------------------------------------- internals

    def _write(self, path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        logger.debug("Written: %s", path)

    def _tenant_dir(self, tenant_id: str, tenant_name: str) -> Path:
        d = self.root / f"{_safe_name(tenant_name)}_{tenant_id}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _app_dir(self, td: Path, app_id: str, app_name: str) -> Path:
        d = td / "applications" / f"{_safe_name(app_name)}_{app_id}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ----------------------------------------------------------------- writers

    def write_export_meta(self, server: str, tenant_ids: List[str]) -> None:
        self._write(self.root / "export_meta.json", {
            '$schema': 'cs_export_meta.schema.json',
            'format': 'chirpstack-native-v1',
            'export_time': datetime.now(timezone.utc).isoformat(),
            'server': server,
            'tenant_ids': tenant_ids,
        })

    def write_tenant(self, tenant_id: str, tenant_name: str, data: dict) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        self._write(td / "tenant.json", {'$schema': 'cs_tenant.schema.json', **data})
        self.stats['tenants'] += 1

    def write_device_profile(
        self, tenant_id: str, tenant_name: str,
        profile_id: str, profile_name: str, raw: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        pd = td / "device_profiles"
        pd.mkdir(exist_ok=True)
        prepared = _prepare_device_profile(raw)
        prepared['$schema'] = 'cs_device_profile.schema.json'
        filename = f"{_safe_name(profile_name)}_{profile_id[:8]}.json"
        self._write(pd / filename, prepared)
        self.stats['device_profiles'] += 1

    def write_application(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str, data: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        self._write(ad / "application.json", {'$schema': 'cs_application.schema.json', **data})
        self.stats['applications'] += 1

    def write_integration(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str, kind: str, data: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        integ_dir = ad / "integrations"
        integ_dir.mkdir(exist_ok=True)
        payload = {'$schema': 'cs_integration.schema.json', '_kind': kind, **data}
        self._write(integ_dir / f"{kind.lower()}.json", payload)
        self.stats['integrations'] += 1

    def write_device(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str, dev_eui: str, raw: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = ad / "devices" / dev_eui.upper()
        dd.mkdir(parents=True, exist_ok=True)
        prepared = _prepare_device(raw)
        prepared['$schema'] = 'cs_device.schema.json'
        self._write(dd / "device.json", prepared)
        self.stats['devices'] += 1

    def write_activation(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str, dev_eui: str, data: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = ad / "devices" / dev_eui.upper()
        dd.mkdir(parents=True, exist_ok=True)
        self._write(dd / "activation.json", {'$schema': 'cs_activation.schema.json', **data})
        self.stats['activations'] += 1

    def write_keys(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str, dev_eui: str, data: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        dd = ad / "devices" / dev_eui.upper()
        dd.mkdir(parents=True, exist_ok=True)
        self._write(dd / "keys.json", {'$schema': 'cs_keys.schema.json', **data})
        self.stats['keys'] += 1

    def write_multicast_group(
        self, tenant_id: str, tenant_name: str,
        app_id: str, app_name: str,
        mc_id: str, mc_name: str, data: dict,
    ) -> None:
        td = self._tenant_dir(tenant_id, tenant_name)
        ad = self._app_dir(td, app_id, app_name)
        mc_dir = ad / "multicast_groups"
        mc_dir.mkdir(exist_ok=True)
        payload = {'$schema': 'cs_multicast_group.schema.json', **data}
        filename = f"{_safe_name(mc_name)}_{mc_id[:8]}.json"
        self._write(mc_dir / filename, payload)
        self.stats['multicast_groups'] += 1

    # ----------------------------------------------------------------- summary

    def print_summary(self) -> None:
        print("\n--- CS Export Summary ---")
        for key, count in self.stats.items():
            if count > 0:
                print(f"  {key}: {count}")
        print(f"  output directory: {self.root}")

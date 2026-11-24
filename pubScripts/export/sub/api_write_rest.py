"""
ChirpStack REST write client — POST/PUT operations needed for import.
Extends the read-only REST client with write methods.
Only read, create and activate operations are used (no delete, no arbitrary PUT).
"""
import logging
from typing import Optional, Dict, Any, List
import requests

from .api_rest import ChirpStackRESTClient

logger = logging.getLogger(__name__)


class ChirpStackWriteRESTClient(ChirpStackRESTClient):
    """REST client with write (POST) operations for import."""

    def _post(self, path: str, body: dict) -> Optional[dict]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            resp = self.session.post(url, json=body, timeout=30)
            resp.raise_for_status()
            return resp.json() if resp.content else {}
        except requests.HTTPError as e:
            status = e.response.status_code if e.response else 0
            text = e.response.text[:300] if e.response else ""
            logger.debug("POST %s → %d: %s", url, status, text)
            raise

    def _put(self, path: str, body: dict) -> Optional[dict]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            resp = self.session.put(url, json=body, timeout=30)
            resp.raise_for_status()
            return resp.json() if resp.content else {}
        except requests.HTTPError as e:
            status = e.response.status_code if e.response else 0
            text = e.response.text[:300] if e.response else ""
            logger.debug("PUT %s → %d: %s", url, status, text)
            raise

    # ------------------------------------------------------------------ tenant

    def create_tenant(self, tenant_body: dict) -> str:
        """Create a tenant. Returns the new tenant ID."""
        resp = self._post("tenants", {"tenant": tenant_body})
        return resp.get("id", "")

    def find_tenant_by_name(self, name: str) -> Optional[str]:
        """Return the ID of an existing tenant with this name, or None."""
        tenants = self.list_tenants()
        for t in tenants:
            if t.name == name:
                return t.id
        return None

    # --------------------------------------------------------------- application

    def create_application(self, app_body: dict) -> str:
        """Create an application. Returns the new application ID."""
        resp = self._post("applications", {"application": app_body})
        return resp.get("id", "")

    def find_application_by_name(self, tenant_id: str, name: str) -> Optional[str]:
        """Return the ID of an existing application with this name in the tenant."""
        apps = self.list_applications(tenant_id)
        for a in apps:
            if a.name == name:
                return a.id
        return None

    # ---------------------------------------------------------- device profile

    def create_device_profile(self, profile_body: dict) -> str:
        """Create a device profile. Returns the new profile ID."""
        resp = self._post("device-profiles", {"deviceProfile": profile_body})
        return resp.get("id", "")

    def find_device_profile_by_name(self, tenant_id: str, name: str) -> Optional[str]:
        """Return the ID of an existing device profile with this name in the tenant."""
        profiles = self.list_device_profiles(tenant_id)
        for p in profiles:
            if p.name == name:
                return p.id
        return None

    # ------------------------------------------------------------------ device

    def device_exists(self, dev_eui: str) -> bool:
        """Check whether a device with this DevEUI already exists.
        A tenant-scoped key returns 401 (not 404) when the device is absent,
        so we treat both as 'not found'."""
        import requests as _req
        try:
            data = self._get(f"devices/{dev_eui}")
            return data is not None
        except _req.HTTPError as e:
            if e.response is not None and e.response.status_code in (401, 403):
                return False
            raise

    def create_device(self, device_body: dict) -> None:
        """Create a device (devEUI is inside device_body)."""
        self._post("devices", {"device": device_body})

    def set_device_keys(self, dev_eui: str, keys_body: dict) -> None:
        """Set OTAA root keys — POST to create, PUT to update if keys already exist."""
        import requests as _req
        try:
            self._post(f"devices/{dev_eui}/keys", {"deviceKeys": keys_body})
        except _req.HTTPError as e:
            if e.response is not None and e.response.status_code in (409, 500):
                self._put(f"devices/{dev_eui}/keys", {"deviceKeys": keys_body})
            else:
                raise

    def activate_device(self, dev_eui: str, activation_body: dict) -> None:
        """Set session keys / activation state for a device."""
        self._post(f"devices/{dev_eui}/activate", {"deviceActivation": activation_body})

    # ------------------------------------------------------- multicast groups

    def create_multicast_group(self, mc_body: dict) -> str:
        """Create a multicast group. Returns the new ID."""
        resp = self._post("multicast-groups", {"multicastGroup": mc_body})
        return resp.get("id", "")

    def add_device_to_multicast_group(self, mc_id: str, dev_eui: str) -> None:
        """Add a device to a multicast group."""
        self._post(f"multicast-groups/{mc_id}/devices", {"devEui": dev_eui})

    # ---------------------------------------------------------------- helpers

    def get_or_create_application(
        self, tenant_id: str, name: str, description: str, tags: dict
    ) -> tuple:
        """
        Returns (app_id, created: bool).
        Reuses an existing application with the same name if found.
        """
        existing = self.find_application_by_name(tenant_id, name)
        if existing:
            return existing, False
        body = {"tenantId": tenant_id, "name": name, "description": description, "tags": tags}
        new_id = self.create_application(body)
        return new_id, True

    def get_or_create_device_profile(
        self, tenant_id: str, name: str, profile_body: dict
    ) -> tuple:
        """
        Returns (profile_id, created: bool).
        Reuses an existing device profile with the same name if found.
        """
        existing = self.find_device_profile_by_name(tenant_id, name)
        if existing:
            return existing, False
        profile_body = dict(profile_body)
        profile_body["tenantId"] = tenant_id
        profile_body["name"] = name
        new_id = self.create_device_profile(profile_body)
        return new_id, True

    # ---------------------------------------------------------------- integrations

    def create_integration(self, app_id: str, kind: str, body: dict) -> None:
        from .api_rest import INTEGRATION_PATH_MAP
        path = INTEGRATION_PATH_MAP.get(kind)
        if not path:
            raise ValueError(f"Unknown integration kind: {kind}")
        self._post(f"applications/{app_id}/integrations/{path}", body)

    def update_integration(self, app_id: str, kind: str, body: dict) -> None:
        from .api_rest import INTEGRATION_PATH_MAP
        path = INTEGRATION_PATH_MAP.get(kind)
        if not path:
            raise ValueError(f"Unknown integration kind: {kind}")
        self._put(f"applications/{app_id}/integrations/{path}", body)

    def set_or_update_integration(self, app_id: str, kind: str, body: dict) -> bool:
        """Create integration, update on conflict. Returns True if newly created."""
        import requests as _req
        try:
            self.create_integration(app_id, kind, body)
            return True
        except _req.HTTPError as e:
            if e.response is not None and e.response.status_code in (409, 500):
                self.update_integration(app_id, kind, body)
                return False
            raise

    def get_accessible_tenants(self) -> List[Any]:
        """List accessible tenants (may fail for tenant-scoped keys)."""
        try:
            return self.list_tenants()
        except Exception:
            return []

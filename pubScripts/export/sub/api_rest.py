"""ChirpStack REST API client implementation."""
import logging
from typing import List, Optional
import requests

from .api_client import (
    ChirpStackAPIClient, TenantInfo, ApplicationInfo, DeviceProfileInfo,
    DeviceInfo, DeviceActivation, DeviceKeys, MulticastGroupInfo
)

logger = logging.getLogger(__name__)

PAGE_SIZE = 100

# Maps ChirpStack integration kind (as returned by GET /integrations) to its REST path segment.
INTEGRATION_PATH_MAP = {
    "HTTP": "http",
    "INFLUXDB": "influx-db",
    "THINGSBOARD": "thingsboard",
    "MYDEVICES": "my-devices",
    "LORACLOUD": "lora-cloud",
    "AWS_SNS": "aws-sns",
    "AZURE_SERVICE_BUS": "azure-service-bus",
    "GCP_PUB_SUB": "gcp-pub-sub",
    "PILOT_THINGS": "pilot-things",
    "THING_PARK": "thing-park",
}


class ChirpStackRESTClient(ChirpStackAPIClient):
    """REST API client for ChirpStack."""

    def __init__(self, server_url: str, api_key: str):
        self.base_url = server_url.rstrip('/') + '/api'
        self.session = requests.Session()
        self.session.headers.update({
            'Grpc-Metadata-Authorization': f'Bearer {api_key}',
            'Accept': 'application/json',
            'Content-Type': 'application/json',
        })

    def _get(self, path: str, params: dict = None) -> dict:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            resp = self.session.get(url, params=params, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except requests.HTTPError as e:
            # NOTE: bool(Response) is False for 4xx/5xx — always use `is not None`
            resp = e.response
            status = resp.status_code if resp is not None else "?"
            body = resp.text[:200] if resp is not None else ""
            if resp is not None and resp.status_code == 404:
                return None
            if resp is not None and resp.status_code == 401:
                logger.debug(
                    "HTTP 401 Unauthorized for %s — body: %s", url, body,
                )
            else:
                logger.warning("HTTP %s for %s — body: %s", status, url, body)
            raise
        except requests.RequestException as e:
            logger.error("Request failed for %s: %s", url, e)
            raise

    def _paginate(self, path: str, result_key: str, base_params: dict = None) -> List[dict]:
        items = []
        offset = 0
        params = dict(base_params or {})
        params['limit'] = PAGE_SIZE
        while True:
            params['offset'] = offset
            data = self._get(path, params)
            if data is None:
                break
            page = data.get(result_key, [])
            items.extend(page)
            total = int(data.get('totalCount', 0))
            offset += len(page)
            if offset >= total or not page:
                break
        return items

    def list_tenants(self) -> List[TenantInfo]:
        rows = self._paginate('tenants', 'result')
        result = []
        for r in rows:
            result.append(TenantInfo(
                id=r.get('id', ''),
                name=r.get('name', ''),
                description=r.get('description', ''),
                can_have_gateways=r.get('canHaveGateways', False),
                max_device_count=int(r.get('maxDeviceCount', 0)),
                tags=r.get('tags', {}),
            ))
        return result

    def get_tenant(self, tenant_id: str) -> TenantInfo:
        data = self._get(f'tenants/{tenant_id}')
        if data is None:
            raise ValueError(f"Tenant {tenant_id} not found")
        t = data.get('tenant', data)
        return TenantInfo(
            id=t.get('id', ''),
            name=t.get('name', ''),
            description=t.get('description', ''),
            can_have_gateways=t.get('canHaveGateways', False),
            max_device_count=int(t.get('maxDeviceCount', 0)),
            tags=t.get('tags', {}),
        )

    def list_applications(self, tenant_id: str) -> List[ApplicationInfo]:
        rows = self._paginate('applications', 'result', {'tenantId': tenant_id})
        result = []
        for r in rows:
            result.append(ApplicationInfo(
                id=r.get('id', ''),
                tenant_id=r.get('tenantId', tenant_id),
                name=r.get('name', ''),
                description=r.get('description', ''),
                tags=r.get('tags', {}),
            ))
        return result

    def get_application(self, application_id: str) -> ApplicationInfo:
        data = self._get(f'applications/{application_id}')
        if data is None:
            raise ValueError(f"Application {application_id} not found")
        a = data.get('application', data)
        return ApplicationInfo(
            id=a.get('id', ''),
            tenant_id=a.get('tenantId', ''),
            name=a.get('name', ''),
            description=a.get('description', ''),
            tags=a.get('tags', {}),
        )

    def list_device_profiles(self, tenant_id: str) -> List[DeviceProfileInfo]:
        rows = self._paginate('device-profiles', 'result', {'tenantId': tenant_id})
        result = []
        for r in rows:
            result.append(self._parse_device_profile(r))
        return result

    def get_device_profile(self, profile_id: str) -> DeviceProfileInfo:
        data = self._get(f'device-profiles/{profile_id}')
        if data is None:
            raise ValueError(f"Device profile {profile_id} not found")
        p = data.get('deviceProfile', data)
        return self._parse_device_profile(p)

    def _parse_device_profile(self, p: dict) -> DeviceProfileInfo:
        return DeviceProfileInfo(
            id=p.get('id', ''),
            tenant_id=p.get('tenantId', ''),
            name=p.get('name', ''),
            description=p.get('description', ''),
            region=p.get('region', ''),
            mac_version=p.get('macVersion', ''),
            reg_params_revision=p.get('regParamsRevision', ''),
            supports_otaa=p.get('supportsOtaa', True),
            supports_class_b=p.get('supportsClassB', False),
            supports_class_c=p.get('supportsClassC', False),
            class_b_timeout=int(p.get('classBTimeout', 0)),
            class_c_timeout=int(p.get('classCTimeout', 0)),
            ping_slot_period=int(p.get('pingSlotPeriod', 0)),
            ping_slot_dr=int(p.get('pingSlotDr', 0)),
            ping_slot_freq=int(p.get('pingSlotFreq', 0)),
            abp_rx1_delay=int(p.get('abpRx1Delay', 1)),
            abp_rx1_dr_offset=int(p.get('abpRx1DrOffset', 0)),
            abp_rx2_dr=int(p.get('abpRx2Dr', 0)),
            abp_rx2_freq=int(p.get('abpRx2Freq', 0)),
            adr_algorithm_id=p.get('adrAlgorithmId', 'default'),
            payload_codec_runtime=p.get('payloadCodecRuntime', 'NONE'),
            payload_codec_script=p.get('payloadCodecScript', ''),
            flush_queue_on_activate=p.get('flushQueueOnActivate', True),
            uplink_interval=int(p.get('uplinkInterval', 3600)),
            tags=p.get('tags', {}),
            supports_32bit_fcnt=p.get('supports32bitFCnt', True),
        )

    def list_devices(self, application_id: str) -> List[DeviceInfo]:
        rows = self._paginate('devices', 'result', {'applicationId': application_id})
        result = []
        for r in rows:
            result.append(self._parse_device(r))
        return result

    def get_device(self, dev_eui: str) -> DeviceInfo:
        data = self._get(f'devices/{dev_eui}')
        if data is None:
            raise ValueError(f"Device {dev_eui} not found")
        d = data.get('device', data)
        return self._parse_device(d)

    def _parse_device(self, d: dict) -> DeviceInfo:
        return DeviceInfo(
            dev_eui=d.get('devEui', ''),
            name=d.get('name', ''),
            description=d.get('description', ''),
            application_id=d.get('applicationId', ''),
            device_profile_id=d.get('deviceProfileId', ''),
            is_disabled=d.get('isDisabled', False),
            skip_fcnt_check=d.get('skipFcntCheck', False),
            join_eui=d.get('joinEui', None),
            tags=d.get('tags', {}),
            variables=d.get('variables', {}),
        )

    def get_device_activation(self, dev_eui: str) -> Optional[DeviceActivation]:
        data = self._get(f'devices/{dev_eui}/activation')
        if data is None:
            return None
        a = data.get('deviceActivation') or {}
        if not a.get('devAddr'):
            return None
        return DeviceActivation(
            dev_eui=dev_eui,
            dev_addr=a.get('devAddr', ''),
            app_s_key=a.get('appSKey', ''),
            nwk_s_enc_key=a.get('nwkSEncKey', ''),
            s_nwk_s_int_key=a.get('sNwkSIntKey', ''),
            f_nwk_s_int_key=a.get('fNwkSIntKey', ''),
            f_cnt_up=int(a.get('fCntUp', 0)),
            n_f_cnt_down=int(a.get('nFCntDown', 0)),
            a_f_cnt_down=int(a.get('aFCntDown', 0)),
        )

    def get_device_keys(self, dev_eui: str) -> Optional[DeviceKeys]:
        data = self._get(f'devices/{dev_eui}/keys')
        if data is None:
            return None
        k = data.get('deviceKeys', {})
        if not k.get('nwkKey') and not k.get('appKey'):
            return None
        return DeviceKeys(
            dev_eui=dev_eui,
            nwk_key=k.get('nwkKey', ''),
            app_key=k.get('appKey', ''),
        )

    # ------------------------------------------------------------------ raw accessors
    # Return the full API JSON response without dataclass conversion.
    # Used by export_cs.py for ChirpStack-native (verbatim) export.

    def get_tenant_raw(self, tenant_id: str) -> Optional[dict]:
        return self._get(f'tenants/{tenant_id}')

    def get_device_profile_raw(self, profile_id: str) -> Optional[dict]:
        return self._get(f'device-profiles/{profile_id}')

    def get_application_raw(self, application_id: str) -> Optional[dict]:
        return self._get(f'applications/{application_id}')

    def get_device_raw(self, dev_eui: str) -> Optional[dict]:
        return self._get(f'devices/{dev_eui}')

    def get_device_activation_raw(self, dev_eui: str) -> Optional[dict]:
        data = self._get(f'devices/{dev_eui}/activation')
        if data is None:
            return None
        a = data.get('deviceActivation') or {}
        return data if a.get('devAddr') else None

    def get_device_keys_raw(self, dev_eui: str) -> Optional[dict]:
        data = self._get(f'devices/{dev_eui}/keys')
        if data is None:
            return None
        k = data.get('deviceKeys') or {}
        return data if (k.get('nwkKey') or k.get('appKey')) else None

    def list_integrations(self, app_id: str) -> List[str]:
        """Return list of integration kind strings configured for an application."""
        data = self._get(f'applications/{app_id}/integrations')
        if not data:
            return []
        return [item.get('kind', '') for item in data.get('result', []) if item.get('kind')]

    def get_integration(self, app_id: str, kind: str) -> Optional[dict]:
        path = INTEGRATION_PATH_MAP.get(kind)
        if not path:
            logger.debug("Unknown integration kind %s — skipping", kind)
            return None
        return self._get(f'applications/{app_id}/integrations/{path}')

    def list_multicast_groups_raw(self, application_id: str) -> List[dict]:
        """Return full multicast group dicts (including keys) for an application."""
        rows = self._paginate('multicast-groups', 'result', {'applicationId': application_id})
        result = []
        for r in rows:
            detail = self._get(f"multicast-groups/{r['id']}")
            if detail:
                result.append(detail)
        return result

    def list_multicast_group_devices(self, mc_id: str) -> List[str]:
        """Return DevEUIs of devices belonging to a multicast group."""
        rows = self._paginate(f'multicast-groups/{mc_id}/devices', 'result')
        return [r.get('devEui', '').upper() for r in rows if r.get('devEui')]

    def list_multicast_groups(self, application_id: str) -> List[MulticastGroupInfo]:
        rows = self._paginate('multicast-groups', 'result', {'applicationId': application_id})
        result = []
        for r in rows:
            detail = self._get(f"multicast-groups/{r['id']}")
            if detail is None:
                continue
            mg = detail.get('multicastGroup', r)
            result.append(MulticastGroupInfo(
                id=mg.get('id', ''),
                name=mg.get('name', ''),
                mc_addr=mg.get('mcAddr', ''),
                mc_nwk_s_key=mg.get('mcNwkSKey', ''),
                mc_app_s_key=mg.get('mcAppSKey', ''),
                f_cnt=int(mg.get('fCnt', 0)),
                group_type=mg.get('groupType', 'CLASS_C'),
                dr=int(mg.get('dr', 0)),
                frequency=int(mg.get('frequency', 0)),
                application_id=mg.get('applicationId', application_id),
            ))
        return result

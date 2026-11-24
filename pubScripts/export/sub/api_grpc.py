"""ChirpStack gRPC API client implementation."""
import logging
from typing import List, Optional

from .api_client import (
    ChirpStackAPIClient, TenantInfo, ApplicationInfo, DeviceProfileInfo,
    DeviceInfo, DeviceActivation, DeviceKeys, MulticastGroupInfo
)

logger = logging.getLogger(__name__)

try:
    import grpc
    from chirpstack_api import api as cs_api
    from chirpstack_api.common import common_pb2
    GRPC_AVAILABLE = True
except ImportError:
    GRPC_AVAILABLE = False
    logger.warning("chirpstack-api package not installed. Install with: pip install chirpstack-api grpcio")

PAGE_SIZE = 100

# ChirpStack gRPC enum → string mappings
REGION_MAP = {
    0: "EU868",
    2: "US915",
    3: "CN779",
    4: "EU433",
    5: "AU915",
    6: "CN470",
    7: "AS923",
    8: "AS923_2",
    9: "AS923_3",
    10: "AS923_4",
    11: "KR920",
    12: "IN865",
    13: "RU864",
}

MAC_VERSION_MAP = {
    0: "LORAWAN_1_0_0",
    1: "LORAWAN_1_0_1",
    2: "LORAWAN_1_0_2",
    3: "LORAWAN_1_0_3",
    4: "LORAWAN_1_0_4",
    5: "LORAWAN_1_1_0",
}

REG_PARAMS_REV_MAP = {
    0: "A",
    1: "B",
    2: "RP002_1_0_0",
    3: "RP002_1_0_1",
    4: "RP002_1_0_2",
    5: "RP002_1_0_3",
}


# Maps integration kind string to (gRPC request class name, stub method name).
INTEGRATION_GRPC_MAP = {
    'HTTP':               ('GetHttpIntegrationRequest',           'GetHttpIntegration'),
    'INFLUXDB':           ('GetInfluxDbIntegrationRequest',       'GetInfluxDbIntegration'),
    'THINGSBOARD':        ('GetThingsBoardIntegrationRequest',    'GetThingsBoardIntegration'),
    'MYDEVICES':          ('GetMyDevicesIntegrationRequest',      'GetMyDevicesIntegration'),
    'LORACLOUD':          ('GetLoraCloudIntegrationRequest',      'GetLoraCloudIntegration'),
    'AWS_SNS':            ('GetAwsSnsIntegrationRequest',         'GetAwsSnsIntegration'),
    'AZURE_SERVICE_BUS':  ('GetAzureServiceBusIntegrationRequest','GetAzureServiceBusIntegration'),
    'GCP_PUB_SUB':        ('GetGcpPubSubIntegrationRequest',      'GetGcpPubSubIntegration'),
    'PILOT_THINGS':       ('GetPilotThingsIntegrationRequest',    'GetPilotThingsIntegration'),
    'THING_PARK':         ('GetThingParkIntegrationRequest',      'GetThingParkIntegration'),
}


def _pb_to_dict(msg) -> dict:
    """Convert a protobuf message to a JSON-compatible dict (camelCase, enum strings)."""
    from google.protobuf import json_format
    return json_format.MessageToDict(
        msg,
        including_default_value_fields=True,
        preserving_proto_field_name=False,   # camelCase → matches ChirpStack REST format
        use_integers_for_enums=False,         # enum names as strings (e.g. "EU868")
    )


class ChirpStackGRPCClient(ChirpStackAPIClient):
    """gRPC API client for ChirpStack."""

    def __init__(self, server_host: str, api_key: str, secure: bool = True):
        if not GRPC_AVAILABLE:
            raise RuntimeError(
                "chirpstack-api package is required for gRPC. "
                "Install with: pip install chirpstack-api grpcio"
            )
        # server_host should be like "console.helium-iot.xyz:443"
        if '://' in server_host:
            server_host = server_host.split('://', 1)[1]
        if '/api' in server_host:
            server_host = server_host.split('/api')[0]
        if ':' not in server_host:
            server_host = server_host + (':443' if secure else ':8080')

        self.server_host = server_host
        self.metadata = [("authorization", f"Bearer {api_key}")]

        if secure:
            self.channel = grpc.secure_channel(server_host, grpc.ssl_channel_credentials())
        else:
            self.channel = grpc.insecure_channel(server_host)

        self.tenant_stub = cs_api.TenantServiceStub(self.channel)
        self.app_stub = cs_api.ApplicationServiceStub(self.channel)
        self.dp_stub = cs_api.DeviceProfileServiceStub(self.channel)
        self.device_stub = cs_api.DeviceServiceStub(self.channel)
        self.mc_stub = cs_api.MulticastGroupServiceStub(self.channel)

    def list_tenants(self) -> List[TenantInfo]:
        req = cs_api.ListTenantsRequest()
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.tenant_stub.List(req, metadata=self.metadata)
            for t in resp.result:
                result.append(TenantInfo(
                    id=t.id,
                    name=t.name,
                    description=t.description,
                    can_have_gateways=t.can_have_gateways,
                    max_device_count=t.max_device_count,
                    tags=dict(t.tags),
                ))
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

    def get_tenant(self, tenant_id: str) -> TenantInfo:
        req = cs_api.GetTenantRequest()
        req.id = tenant_id
        resp = self.tenant_stub.Get(req, metadata=self.metadata)
        t = resp.tenant
        return TenantInfo(
            id=t.id,
            name=t.name,
            description=t.description,
            can_have_gateways=t.can_have_gateways,
            max_device_count=t.max_device_count,
            tags=dict(t.tags),
        )

    def list_applications(self, tenant_id: str) -> List[ApplicationInfo]:
        req = cs_api.ListApplicationsRequest()
        req.tenant_id = tenant_id
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.app_stub.List(req, metadata=self.metadata)
            for a in resp.result:
                result.append(ApplicationInfo(
                    id=a.id,
                    tenant_id=tenant_id,
                    name=a.name,
                    description=a.description,
                    tags=dict(a.tags),
                ))
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

    def get_application(self, application_id: str) -> ApplicationInfo:
        req = cs_api.GetApplicationRequest()
        req.id = application_id
        resp = self.app_stub.Get(req, metadata=self.metadata)
        a = resp.application
        return ApplicationInfo(
            id=a.id,
            tenant_id=a.tenant_id,
            name=a.name,
            description=a.description,
            tags=dict(a.tags),
        )

    def list_device_profiles(self, tenant_id: str) -> List[DeviceProfileInfo]:
        req = cs_api.ListDeviceProfilesRequest()
        req.tenant_id = tenant_id
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.dp_stub.List(req, metadata=self.metadata)
            for p in resp.result:
                result.append(self._parse_device_profile_summary(p, tenant_id))
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

    def get_device_profile(self, profile_id: str) -> DeviceProfileInfo:
        req = cs_api.GetDeviceProfileRequest()
        req.id = profile_id
        resp = self.dp_stub.Get(req, metadata=self.metadata)
        return self._parse_device_profile(resp.device_profile)

    def _parse_device_profile_summary(self, p, tenant_id: str) -> DeviceProfileInfo:
        # Summary listing may not have all fields; fetch full profile
        return DeviceProfileInfo(
            id=p.id,
            tenant_id=tenant_id,
            name=p.name,
            description=p.description,
            region=REGION_MAP.get(p.region, str(p.region)),
            mac_version=MAC_VERSION_MAP.get(p.mac_version, str(p.mac_version)),
            reg_params_revision=REG_PARAMS_REV_MAP.get(p.reg_params_revision, str(p.reg_params_revision)),
            supports_otaa=p.supports_otaa,
            supports_class_b=p.supports_class_b,
            supports_class_c=p.supports_class_c,
        )

    def _parse_device_profile(self, p) -> DeviceProfileInfo:
        return DeviceProfileInfo(
            id=p.id,
            tenant_id=p.tenant_id,
            name=p.name,
            description=p.description,
            region=REGION_MAP.get(p.region, str(p.region)),
            mac_version=MAC_VERSION_MAP.get(p.mac_version, str(p.mac_version)),
            reg_params_revision=REG_PARAMS_REV_MAP.get(p.reg_params_revision, str(p.reg_params_revision)),
            supports_otaa=p.supports_otaa,
            supports_class_b=p.supports_class_b,
            supports_class_c=p.supports_class_c,
            class_b_timeout=p.class_b_timeout,
            class_c_timeout=p.class_c_timeout,
            ping_slot_period=p.ping_slot_period,
            ping_slot_dr=p.ping_slot_dr,
            ping_slot_freq=p.ping_slot_freq,
            abp_rx1_delay=p.abp_rx1_delay,
            abp_rx1_dr_offset=p.abp_rx1_dr_offset,
            abp_rx2_dr=p.abp_rx2_dr,
            abp_rx2_freq=p.abp_rx2_freq,
            adr_algorithm_id=p.adr_algorithm_id,
            payload_codec_runtime=str(p.payload_codec_runtime),
            payload_codec_script=p.payload_codec_script,
            flush_queue_on_activate=p.flush_queue_on_activate,
            uplink_interval=p.uplink_interval,
            tags=dict(p.tags),
            supports_32bit_fcnt=getattr(p, 'supports_32bit_f_cnt', True),
        )

    def list_devices(self, application_id: str) -> List[DeviceInfo]:
        req = cs_api.ListDevicesRequest()
        req.application_id = application_id
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.device_stub.List(req, metadata=self.metadata)
            for d in resp.result:
                result.append(DeviceInfo(
                    dev_eui=d.dev_eui,
                    name=d.name,
                    description=d.description,
                    application_id=application_id,
                    device_profile_id=d.device_profile_id,
                    is_disabled=d.is_disabled,
                    skip_fcnt_check=d.skip_fcnt_check,
                    join_eui=d.join_eui if d.join_eui else None,
                    tags=dict(d.tags),
                    variables=dict(d.variables),
                ))
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

    def get_device(self, dev_eui: str) -> DeviceInfo:
        req = cs_api.GetDeviceRequest()
        req.dev_eui = dev_eui
        resp = self.device_stub.Get(req, metadata=self.metadata)
        d = resp.device
        return DeviceInfo(
            dev_eui=d.dev_eui,
            name=d.name,
            description=d.description,
            application_id=d.application_id,
            device_profile_id=d.device_profile_id,
            is_disabled=d.is_disabled,
            skip_fcnt_check=d.skip_fcnt_check,
            join_eui=d.join_eui if d.join_eui else None,
            tags=dict(d.tags),
            variables=dict(d.variables),
        )

    def get_device_activation(self, dev_eui: str) -> Optional[DeviceActivation]:
        try:
            req = cs_api.GetDeviceActivationRequest()
            req.dev_eui = dev_eui
            resp = self.device_stub.GetActivation(req, metadata=self.metadata)
            a = resp.device_activation
            if not a.dev_addr:
                return None
            return DeviceActivation(
                dev_eui=dev_eui,
                dev_addr=a.dev_addr,
                app_s_key=a.app_s_key,
                nwk_s_enc_key=a.nwk_s_enc_key,
                s_nwk_s_int_key=a.s_nwk_s_int_key,
                f_nwk_s_int_key=a.f_nwk_s_int_key,
                f_cnt_up=a.f_cnt_up,
                n_f_cnt_down=a.n_f_cnt_down,
                a_f_cnt_down=a.a_f_cnt_down,
            )
        except Exception as e:
            logger.debug("No activation for %s: %s", dev_eui, e)
            return None

    def get_device_keys(self, dev_eui: str) -> Optional[DeviceKeys]:
        try:
            req = cs_api.GetDeviceKeysRequest()
            req.dev_eui = dev_eui
            resp = self.device_stub.GetKeys(req, metadata=self.metadata)
            k = resp.device_keys
            if not k.nwk_key and not k.app_key:
                return None
            return DeviceKeys(
                dev_eui=dev_eui,
                nwk_key=k.nwk_key,
                app_key=k.app_key,
            )
        except Exception as e:
            logger.debug("No keys for %s: %s", dev_eui, e)
            return None

    # ------------------------------------------------------------------ raw accessors
    # Return JSON-compatible dicts built from protobuf via MessageToDict.
    # Field names are camelCase and enum values are strings — same format as REST.

    def get_tenant_raw(self, tenant_id: str) -> Optional[dict]:
        req = cs_api.GetTenantRequest()
        req.id = tenant_id
        resp = self.tenant_stub.Get(req, metadata=self.metadata)
        return {'tenant': _pb_to_dict(resp.tenant)}

    def get_device_profile_raw(self, profile_id: str) -> Optional[dict]:
        req = cs_api.GetDeviceProfileRequest()
        req.id = profile_id
        resp = self.dp_stub.Get(req, metadata=self.metadata)
        return {'deviceProfile': _pb_to_dict(resp.device_profile)}

    def get_application_raw(self, application_id: str) -> Optional[dict]:
        req = cs_api.GetApplicationRequest()
        req.id = application_id
        resp = self.app_stub.Get(req, metadata=self.metadata)
        return {'application': _pb_to_dict(resp.application)}

    def get_device_raw(self, dev_eui: str) -> Optional[dict]:
        req = cs_api.GetDeviceRequest()
        req.dev_eui = dev_eui
        resp = self.device_stub.Get(req, metadata=self.metadata)
        return {'device': _pb_to_dict(resp.device)}

    def get_device_activation_raw(self, dev_eui: str) -> Optional[dict]:
        try:
            req = cs_api.GetDeviceActivationRequest()
            req.dev_eui = dev_eui
            resp = self.device_stub.GetActivation(req, metadata=self.metadata)
            a = resp.device_activation
            if not a.dev_addr:
                return None
            return {'deviceActivation': _pb_to_dict(a)}
        except Exception as e:
            logger.debug("No activation for %s: %s", dev_eui, e)
            return None

    def get_device_keys_raw(self, dev_eui: str) -> Optional[dict]:
        try:
            req = cs_api.GetDeviceKeysRequest()
            req.dev_eui = dev_eui
            resp = self.device_stub.GetKeys(req, metadata=self.metadata)
            k = resp.device_keys
            if not k.nwk_key and not k.app_key:
                return None
            return {'deviceKeys': _pb_to_dict(k)}
        except Exception as e:
            logger.debug("No keys for %s: %s", dev_eui, e)
            return None

    def list_integrations(self, app_id: str) -> List[str]:
        from google.protobuf import json_format
        req = cs_api.ListIntegrationsRequest()
        req.application_id = app_id
        resp = self.app_stub.ListIntegrations(req, metadata=self.metadata)
        resp_dict = json_format.MessageToDict(
            resp, including_default_value_fields=True, use_integers_for_enums=False,
        )
        return [item.get('kind', '') for item in resp_dict.get('result', [])
                if item.get('kind')]

    def get_integration(self, app_id: str, kind: str) -> Optional[dict]:
        entry = INTEGRATION_GRPC_MAP.get(kind)
        if entry is None:
            logger.debug("Unknown integration kind %s — skipping", kind)
            return None
        req_class_name, stub_method_name = entry
        req_class = getattr(cs_api, req_class_name, None)
        stub_method = getattr(self.app_stub, stub_method_name, None)
        if req_class is None or stub_method is None:
            logger.debug("gRPC integration %s not available in installed chirpstack-api", kind)
            return None
        try:
            req = req_class()
            req.application_id = app_id
            resp = stub_method(req, metadata=self.metadata)
            integ = getattr(resp, 'integration', None)
            if integ is None:
                return None
            return {'integration': _pb_to_dict(integ)}
        except Exception as e:
            logger.debug("get_integration %s %s: %s", app_id, kind, e)
            return None

    def list_multicast_groups_raw(self, application_id: str) -> List[dict]:
        req = cs_api.ListMulticastGroupsRequest()
        req.application_id = application_id
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.mc_stub.List(req, metadata=self.metadata)
            for mg in resp.result:
                detail_req = cs_api.GetMulticastGroupRequest()
                detail_req.id = mg.id
                detail_resp = self.mc_stub.Get(detail_req, metadata=self.metadata)
                result.append({'multicastGroup': _pb_to_dict(detail_resp.multicast_group)})
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

    def list_multicast_group_devices(self, mc_id: str) -> List[str]:
        req = cs_api.ListMulticastGroupDevicesRequest()
        req.multicast_group_id = mc_id
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.mc_stub.ListDevices(req, metadata=self.metadata)
            for item in resp.result:
                if item.dev_eui:
                    result.append(item.dev_eui.upper())
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

    def list_multicast_groups(self, application_id: str) -> List[MulticastGroupInfo]:
        req = cs_api.ListMulticastGroupsRequest()
        req.application_id = application_id
        req.limit = PAGE_SIZE
        req.offset = 0
        result = []
        while True:
            resp = self.mc_stub.List(req, metadata=self.metadata)
            for mg in resp.result:
                detail_req = cs_api.GetMulticastGroupRequest()
                detail_req.id = mg.id
                detail_resp = self.mc_stub.Get(detail_req, metadata=self.metadata)
                m = detail_resp.multicast_group
                result.append(MulticastGroupInfo(
                    id=m.id,
                    name=m.name,
                    mc_addr=m.mc_addr,
                    mc_nwk_s_key=m.mc_nwk_s_key,
                    mc_app_s_key=m.mc_app_s_key,
                    f_cnt=m.f_cnt,
                    group_type=str(m.group_type),
                    dr=m.dr,
                    frequency=m.frequency,
                    application_id=m.application_id,
                ))
            req.offset += len(resp.result)
            if req.offset >= resp.total_count or not resp.result:
                break
        return result

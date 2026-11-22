"""Abstract base class for ChirpStack API clients."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class TenantInfo:
    id: str
    name: str
    description: str
    can_have_gateways: bool = False
    max_device_count: int = 0
    tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class ApplicationInfo:
    id: str
    tenant_id: str
    name: str
    description: str
    tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class DeviceProfileInfo:
    id: str
    tenant_id: str
    name: str
    description: str
    region: str
    mac_version: str
    reg_params_revision: str
    supports_otaa: bool
    supports_class_b: bool
    supports_class_c: bool
    class_b_timeout: int = 0
    class_c_timeout: int = 0
    ping_slot_period: int = 0
    ping_slot_dr: int = 0
    ping_slot_freq: int = 0
    abp_rx1_delay: int = 1
    abp_rx1_dr_offset: int = 0
    abp_rx2_dr: int = 0
    abp_rx2_freq: int = 0
    adr_algorithm_id: str = "default"
    payload_codec_runtime: str = "NONE"
    payload_codec_script: str = ""
    flush_queue_on_activate: bool = True
    uplink_interval: int = 3600
    tags: Dict[str, str] = field(default_factory=dict)
    # LoRaWAN 1.1 specific
    supports_32bit_fcnt: bool = True


@dataclass
class DeviceInfo:
    dev_eui: str
    name: str
    description: str
    application_id: str
    device_profile_id: str
    is_disabled: bool = False
    skip_fcnt_check: bool = False
    join_eui: Optional[str] = None
    tags: Dict[str, str] = field(default_factory=dict)
    variables: Dict[str, str] = field(default_factory=dict)


@dataclass
class DeviceActivation:
    """Current session context for a device (ABP or post-join OTAA)."""
    dev_eui: str
    dev_addr: str
    app_s_key: str
    nwk_s_enc_key: str
    s_nwk_s_int_key: str
    f_nwk_s_int_key: str
    f_cnt_up: int = 0
    n_f_cnt_down: int = 0
    a_f_cnt_down: int = 0


@dataclass
class DeviceKeys:
    """Root keys for OTAA devices."""
    dev_eui: str
    nwk_key: str = ""    # LoRaWAN 1.1 network root key
    app_key: str = ""    # LoRaWAN 1.0 application root key (or LoRaWAN 1.1 AppKey)


@dataclass
class MulticastGroupInfo:
    id: str
    name: str
    mc_addr: str
    mc_nwk_s_key: str
    mc_app_s_key: str
    f_cnt: int = 0
    group_type: str = "CLASS_C"
    dr: int = 0
    frequency: int = 0
    application_id: str = ""


class ChirpStackAPIClient(ABC):
    """Abstract base class for ChirpStack API clients (REST and gRPC)."""

    @abstractmethod
    def list_tenants(self) -> List[TenantInfo]:
        """List all accessible tenants."""
        pass

    @abstractmethod
    def get_tenant(self, tenant_id: str) -> TenantInfo:
        """Get a specific tenant by ID."""
        pass

    @abstractmethod
    def list_applications(self, tenant_id: str) -> List[ApplicationInfo]:
        """List all applications in a tenant."""
        pass

    @abstractmethod
    def get_application(self, application_id: str) -> ApplicationInfo:
        """Get a specific application by ID."""
        pass

    @abstractmethod
    def list_device_profiles(self, tenant_id: str) -> List[DeviceProfileInfo]:
        """List all device profiles in a tenant."""
        pass

    @abstractmethod
    def get_device_profile(self, profile_id: str) -> DeviceProfileInfo:
        """Get a specific device profile by ID."""
        pass

    @abstractmethod
    def list_devices(self, application_id: str) -> List[DeviceInfo]:
        """List all devices in an application."""
        pass

    @abstractmethod
    def get_device(self, dev_eui: str) -> DeviceInfo:
        """Get a specific device by DevEUI."""
        pass

    @abstractmethod
    def get_device_activation(self, dev_eui: str) -> Optional[DeviceActivation]:
        """Get device session activation data. Returns None if not activated."""
        pass

    @abstractmethod
    def get_device_keys(self, dev_eui: str) -> Optional[DeviceKeys]:
        """Get device root keys (OTAA). Returns None if not available."""
        pass

    @abstractmethod
    def list_multicast_groups(self, application_id: str) -> List[MulticastGroupInfo]:
        """List all multicast groups in an application."""
        pass

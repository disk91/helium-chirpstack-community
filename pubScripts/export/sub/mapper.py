"""Maps ChirpStack data structures to LoRa Alliance standard YAML schemas."""
import uuid
import logging
from typing import Optional, Dict, Any

from .api_client import DeviceProfileInfo, DeviceInfo, DeviceActivation, DeviceKeys, MulticastGroupInfo

logger = logging.getLogger(__name__)

# --- ChirpStack → LoRa Alliance field mappings ---

# ChirpStack region string → LoRa Alliance RPBand
REGION_TO_RPBAND: Dict[str, str] = {
    "EU868": "EU868",
    "US915": "US915",
    "CN779": "CN779",
    "EU433": "EU433",
    "AU915": "AU915",
    "CN470": "CN470",
    "AS923": "AS923",
    "AS923_2": "AS923-2",
    "AS923-2": "AS923-2",
    "AS923_3": "AS923-3",
    "AS923-3": "AS923-3",
    "AS923_4": "AS923-4",
    "AS923-4": "AS923-4",
    "KR920": "KR920",
    "IN865": "IN865",
    "RU864": "RU864",
}

# ChirpStack macVersion → LoRa Alliance LinkLayerVersion
MAC_VERSION_TO_LL: Dict[str, str] = {
    "LORAWAN_1_0_0": "1.0",
    "LORAWAN_1_0_1": "1.0.1",
    "LORAWAN_1_0_2": "1.0.2",
    "LORAWAN_1_0_3": "1.0.3",
    "LORAWAN_1_0_4": "1.0.4",
    "LORAWAN_1_1_0": "1.1",
}

# (macVersion, regParamsRevision) → LoRa Alliance RPVersion
# "A" and "B" are ambiguous without the mac version context
REG_PARAMS_TO_RP: Dict[tuple, str] = {
    ("LORAWAN_1_0_0", "A"): "RP001-1.0.0",
    ("LORAWAN_1_0_0", "B"): "RP001-1.0.2",
    ("LORAWAN_1_0_1", "A"): "RP001-1.0.0",
    ("LORAWAN_1_0_1", "B"): "RP001-1.0.2",
    ("LORAWAN_1_0_2", "A"): "RP001-1.0.2",
    ("LORAWAN_1_0_2", "B"): "RP001-1.0.3",
    ("LORAWAN_1_0_3", "A"): "RP001-1.0.3",
    ("LORAWAN_1_0_3", "B"): "RP001-1.0.3",
    ("LORAWAN_1_0_4", "RP002_1_0_0"): "RP002-1.0.0",
    ("LORAWAN_1_0_4", "RP002_1_0_1"): "RP002-1.0.1",
    ("LORAWAN_1_0_4", "RP002_1_0_2"): "RP002-1.0.2",
    ("LORAWAN_1_0_4", "RP002_1_0_3"): "RP002-1.0.3",
    ("LORAWAN_1_1_0", "A"): "RP001-1.1.0",
    ("LORAWAN_1_1_0", "B"): "RP002-1.0.0",
    ("LORAWAN_1_1_0", "RP002_1_0_0"): "RP002-1.0.0",
    ("LORAWAN_1_1_0", "RP002_1_0_1"): "RP002-1.0.1",
    ("LORAWAN_1_1_0", "RP002_1_0_2"): "RP002-1.0.2",
    ("LORAWAN_1_1_0", "RP002_1_0_3"): "RP002-1.0.3",
}

# ChirpStack pingSlotPeriod (number of beacon slots, 2^k) → LoRa Alliance v1 enum values
# ChirpStack stores it as the exponent k, not the actual slot count.
# LoRa Alliance v1 enum: [32, 64, 128, 256, 512, 1024, 2048, 4096]
PING_SLOT_PERIOD_MAP: Dict[int, int] = {
    5: 32,    # 2^5 = 32 slots
    6: 64,    # 2^6 = 64 slots
    7: 128,   # 2^7 = 128 slots
    8: 256,   # 2^8 = 256 slots (less common)
    9: 512,
    10: 1024,
    11: 2048,
    12: 4096,
    # Direct values for cases where ChirpStack stores slot count directly
    32: 32, 64: 64, 128: 128, 256: 256, 512: 512, 1024: 1024, 2048: 2048, 4096: 4096,
}


def _normalize_key(key: str) -> str:
    """Normalize a hex key to uppercase without spaces."""
    if not key:
        return ""
    return key.upper().replace(" ", "").replace("-", "").replace(":", "")


def _normalize_eui(eui: str) -> str:
    """Normalize an EUI to 16 uppercase hex chars."""
    if not eui:
        return ""
    normalized = _normalize_key(eui)
    return normalized.upper()


def generate_correlation_id(dev_eui: str, export_session_id: str) -> str:
    """Generate a unique CorrelationID for a device migration."""
    # Format: hex string of at least 16 chars, up to 256 chars
    combined = f"{export_session_id}_{dev_eui}"
    return uuid.uuid5(uuid.NAMESPACE_DNS, combined).hex.upper()


def map_device_credentials(device: DeviceInfo, correlation_id: str) -> Dict[str, Any]:
    """Map ChirpStack device to LoRa Alliance EndDeviceCredentials schema."""
    result: Dict[str, Any] = {
        "CorrelationID": correlation_id,
    }
    if device.dev_eui:
        result["DevEUI"] = _normalize_eui(device.dev_eui)
    if device.join_eui:
        result["JoinEUI"] = _normalize_eui(device.join_eui)
    return result


def map_device_capabilities(profile: DeviceProfileInfo) -> Dict[str, Any]:
    """
    Map ChirpStack DeviceProfile to LoRa Alliance DeviceProfile (capabilities) schema.
    NOTE: VendorID and VendorProfileID are NOT available in ChirpStack.
    They are set to 0 as placeholders and must be updated manually.
    """
    rp_band = REGION_TO_RPBAND.get(profile.region)
    if rp_band is None:
        logger.warning("Unknown region '%s', using as-is", profile.region)
        rp_band = profile.region

    ll_version = MAC_VERSION_TO_LL.get(profile.mac_version)
    if ll_version is None:
        logger.warning("Unknown mac_version '%s', using as-is", profile.mac_version)
        ll_version = profile.mac_version

    rp_version = REG_PARAMS_TO_RP.get((profile.mac_version, profile.reg_params_revision))
    if rp_version is None:
        # Try direct mapping
        direct_map = {
            "RP002_1_0_0": "RP002-1.0.0",
            "RP002_1_0_1": "RP002-1.0.1",
            "RP002_1_0_2": "RP002-1.0.2",
            "RP002_1_0_3": "RP002-1.0.3",
        }
        rp_version = direct_map.get(profile.reg_params_revision)
        if rp_version is None:
            logger.warning(
                "Cannot map regParamsRevision '%s' with macVersion '%s', defaulting to RP002-1.0.3",
                profile.reg_params_revision, profile.mac_version
            )
            rp_version = "RP002-1.0.3"

    capabilities: Dict[str, Any] = {
        # VendorID/VendorProfileID not available in ChirpStack - placeholder values
        "SchemaVersion": 1,
        "VendorID": 0,           # NOT AVAILABLE: must be assigned by LoRa Alliance
        "VendorProfileID": 0,    # NOT AVAILABLE: must be assigned by vendor
        "LinkLayerVersion": ll_version,
        "RPVersion": rp_version,
        "RPBand": rp_band,
        "SupportsJoin": profile.supports_otaa,
        "Supports32bitFCnt": profile.supports_32bit_fcnt,
    }

    # DLSettings for ABP devices or profile-level settings
    dl_settings: Dict[str, Any] = {}
    if profile.abp_rx1_delay:
        dl_settings["ReceiveDelay1"] = profile.abp_rx1_delay
    if profile.abp_rx1_dr_offset:
        dl_settings["RX1DataRateIndexOffset"] = profile.abp_rx1_dr_offset
    if profile.abp_rx2_dr is not None:
        dl_settings["RX2DataRateIndex"] = profile.abp_rx2_dr
    if profile.abp_rx2_freq:
        dl_settings["RX2Frequency"] = profile.abp_rx2_freq
    if dl_settings:
        capabilities["DLSettings"] = dl_settings

    # Class B capabilities
    class_b: Dict[str, Any] = {
        "SupportsClassB": profile.supports_class_b,
    }
    if profile.supports_class_b:
        if profile.class_b_timeout:
            class_b["ClassBTimeout"] = profile.class_b_timeout
        ping_period = PING_SLOT_PERIOD_MAP.get(profile.ping_slot_period)
        if ping_period:
            class_b["PingSlotPeriodicity"] = ping_period
        if profile.ping_slot_dr is not None:
            class_b["PingSlotDataRateIndex"] = profile.ping_slot_dr
        if profile.ping_slot_freq:
            class_b["PingSlotFrequency"] = profile.ping_slot_freq
    capabilities["ClassB"] = class_b

    # Class C capabilities
    class_c: Dict[str, Any] = {
        "SupportsClassC": profile.supports_class_c,
    }
    if profile.supports_class_c and profile.class_c_timeout:
        class_c["ClassCTimeout"] = profile.class_c_timeout
    capabilities["ClassC"] = class_c

    # TXPowerParameters not available in ChirpStack device profile
    # Placeholder - must be filled manually or from device datasheet
    capabilities["TXPowerParameters"] = {
        "MaxEIRP": 16,     # NOT AVAILABLE: typical EU868 default, must be verified
    }

    return capabilities


def map_ns_session(
    device: DeviceInfo,
    activation: DeviceActivation,
    profile: DeviceProfileInfo,
    correlation_id: str,
) -> Dict[str, Any]:
    """Map ChirpStack activation data to LoRa Alliance NetworkServerSessionContext schema."""
    is_lorawan_11 = profile.mac_version == "LORAWAN_1_1_0"

    ns_session: Dict[str, Any] = {
        "CorrelationID": correlation_id,
        "DevAddr": _normalize_key(activation.dev_addr),
        "NextFCntUp": activation.f_cnt_up,
        "NextNFCntDown": activation.n_f_cnt_down,
        "NextAFCntDown": activation.a_f_cnt_down,
        "NextFCntDown": activation.n_f_cnt_down,
    }

    # Session keys - naming depends on LoRaWAN version
    if is_lorawan_11:
        # LoRaWAN 1.1: separate keys
        if activation.f_nwk_s_int_key:
            ns_session["FNwkSIntKey"] = _normalize_key(activation.f_nwk_s_int_key)
        if activation.s_nwk_s_int_key:
            ns_session["SNwkSIntKey"] = _normalize_key(activation.s_nwk_s_int_key)
        if activation.nwk_s_enc_key:
            ns_session["NwkSEncKey"] = _normalize_key(activation.nwk_s_enc_key)
    else:
        # LoRaWAN 1.0.x: single NwkSKey (stored in nwk_s_enc_key in ChirpStack)
        nwk_s_key = activation.nwk_s_enc_key or activation.f_nwk_s_int_key
        if nwk_s_key:
            ns_session["NwkSKey"] = _normalize_key(nwk_s_key)

    # Include DeviceProfile in NS session context
    ns_session["DeviceProfile"] = map_device_capabilities(profile)

    # Fields not available from ChirpStack API:
    # - ADRAckDelayCurrent, ADRAckLimitCurrent: not exposed
    # - ChannelsCurrent: not exposed in device activation API
    # - MaxEIRPCurrent, MinEIRPCurrent, TxPowerCurrent: not exposed
    # - NbTransCurrent: not exposed
    # - BeaconFrequencyCurrent: not exposed
    # - ClassBTimeoutCurrent, ClassCTimeoutCurrent: not exposed
    # - DwellTime settings: not exposed
    # - PendingMACRequests: not exposed
    # - PingSlot*Current: not exposed

    return ns_session


def map_js_session(
    keys: DeviceKeys,
    correlation_id: str,
    profile: DeviceProfileInfo,
) -> Optional[Dict[str, Any]]:
    """
    Map ChirpStack device keys to LoRa Alliance JoinServerSessionContext schema.
    Returns None if no OTAA keys are available.
    NOTE: NextJoinNonce and DevNonce are not reliably available through ChirpStack API.
    """
    if not keys.app_key and not keys.nwk_key:
        return None

    is_lorawan_11 = profile.mac_version == "LORAWAN_1_1_0"

    js_session: Dict[str, Any] = {
        "CorrelationID": correlation_id,
        # NextJoinNonce: NOT AVAILABLE through ChirpStack API
        # DevNonce: NOT AVAILABLE through ChirpStack API (not exposed in keys endpoint)
    }

    if is_lorawan_11:
        # LoRaWAN 1.1: NwkKey is required, AppKey optional
        if keys.nwk_key:
            js_session["NwkKey"] = _normalize_key(keys.nwk_key)
        if keys.app_key:
            js_session["AppKey"] = _normalize_key(keys.app_key)
    else:
        # LoRaWAN 1.0.x: AppKey is used for both
        app_key = keys.app_key or keys.nwk_key
        if app_key:
            js_session["AppKey"] = _normalize_key(app_key)

    # Mark missing required fields
    if "NwkKey" not in js_session and is_lorawan_11:
        logger.warning("NwkKey missing for LoRaWAN 1.1 device - required field")

    return js_session


def map_as_session(
    activation: DeviceActivation,
    correlation_id: str,
) -> Dict[str, Any]:
    """Map ChirpStack activation to LoRa Alliance ApplicationServerSessionContext schema."""
    return {
        "CorrelationID": correlation_id,
        "AppSKey": _normalize_key(activation.app_s_key),
    }


def map_multicast_session(
    mg: MulticastGroupInfo,
    correlation_id: str,
) -> Optional[Dict[str, Any]]:
    """Map ChirpStack multicast group to LoRa Alliance MulticastGroupSessionContext schema."""
    if not mg.mc_addr:
        return None
    return {
        "CorrelationID": correlation_id,
        "MulticastGroupList": [
            {
                "McGroupID": 0,  # ChirpStack doesn't expose McGroupID index per device
                "MulticastGroupParameters": {
                    "McAddress": _normalize_key(mg.mc_addr),
                    "McKey": _normalize_key(mg.mc_app_s_key or mg.mc_nwk_s_key),
                    "NextMcFCnt": mg.f_cnt,
                },
            }
        ],
    }

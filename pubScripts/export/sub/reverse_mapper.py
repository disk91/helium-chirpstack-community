"""
Maps LoRa Alliance standard YAML structures back to ChirpStack API request bodies.
Reverse of mapper.py.
"""
from typing import Any, Dict, Optional

# --- Reverse lookup tables ---

# LoRa Alliance RPBand → ChirpStack region string
RPBAND_TO_REGION: Dict[str, str] = {
    "EU868": "EU868",
    "US915": "US915",
    "CN779": "CN779",
    "EU433": "EU433",
    "AU915": "AU915",
    "CN470": "CN470",
    "AS923": "AS923",
    "AS923-2": "AS923_2",
    "AS923-3": "AS923_3",
    "AS923-4": "AS923_4",
    "KR920": "KR920",
    "IN865": "IN865",
    "RU864": "RU864",
}

# LoRa Alliance LinkLayerVersion → ChirpStack macVersion
LL_TO_MAC_VERSION: Dict[str, str] = {
    "1.0": "LORAWAN_1_0_0",
    "1.0.1": "LORAWAN_1_0_1",
    "1.0.2": "LORAWAN_1_0_2",
    "1.0.3": "LORAWAN_1_0_3",
    "1.0.4": "LORAWAN_1_0_4",
    "1.1": "LORAWAN_1_1_0",
}

# LoRa Alliance RPVersion → ChirpStack regParamsRevision
# Combined with macVersion for context
RP_TO_REG_PARAMS: Dict[str, str] = {
    "RP001-1.0.0": "A",
    "RP001-1.0.2": "B",
    "RP001-1.0.3": "B",
    "RP001-1.1.0": "A",
    "RP002-1.0.0": "RP002_1_0_0",
    "RP002-1.0.1": "RP002_1_0_1",
    "RP002-1.0.2": "RP002_1_0_2",
    "RP002-1.0.3": "RP002_1_0_3",
}

# LoRa Alliance PingSlotPeriodicity (slot count) → ChirpStack pingSlotPeriod exponent
PING_SLOT_TO_CS: Dict[int, int] = {
    32: 5, 64: 6, 128: 7, 256: 8, 512: 9, 1024: 10, 2048: 11, 4096: 12,
}


def capabilities_to_device_profile(
    capabilities: dict,
    tenant_id: str,
    name: str,
    description: str = "",
) -> Dict[str, Any]:
    """
    Convert a LoRa Alliance DeviceProfile (capabilities) dict to a
    ChirpStack device profile creation request body.
    """
    rp_band = capabilities.get("RPBand", "EU868")
    ll_version = capabilities.get("LinkLayerVersion", "1.0.2")
    rp_version = capabilities.get("RPVersion", "RP002-1.0.3")

    region = RPBAND_TO_REGION.get(rp_band, rp_band)
    mac_version = LL_TO_MAC_VERSION.get(ll_version, "LORAWAN_1_0_2")
    reg_params = RP_TO_REG_PARAMS.get(rp_version, "A")

    dl = capabilities.get("DLSettings", {})
    class_b = capabilities.get("ClassB", {})
    class_c = capabilities.get("ClassC", {})

    ping_slot_cs = PING_SLOT_TO_CS.get(class_b.get("PingSlotPeriodicity", 0), 0)

    return {
        "tenantId": tenant_id,
        "name": name,
        "description": description,
        "region": region,
        "macVersion": mac_version,
        "regParamsRevision": reg_params,
        "supportsOtaa": capabilities.get("SupportsJoin", True),
        "supports32bitFCnt": capabilities.get("Supports32bitFCnt", True),
        "supportsClassB": class_b.get("SupportsClassB", False),
        "classBTimeout": class_b.get("ClassBTimeout", 0),
        "pingSlotPeriod": ping_slot_cs,
        "pingSlotDr": class_b.get("PingSlotDataRateIndex", 0),
        "pingSlotFreq": class_b.get("PingSlotFrequency", 0),
        "supportsClassC": class_c.get("SupportsClassC", False),
        "classCTimeout": class_c.get("ClassCTimeout", 0),
        "abpRx1Delay": dl.get("ReceiveDelay1", 1),
        "abpRx1DrOffset": dl.get("RX1DataRateIndexOffset", 0),
        "abpRx2Dr": dl.get("RX2DataRateIndex", 0),
        "abpRx2Freq": dl.get("RX2Frequency", 0),
        "adrAlgorithmId": "default",
        "payloadCodecRuntime": "NONE",
        "flushQueueOnActivate": True,
        "uplinkInterval": 3600,
        "tags": {},
    }


def session_to_activation(
    ns_session: dict,
    as_session: dict,
    dev_eui: str,
) -> Dict[str, Any]:
    """
    Convert NS + AS session context dicts to a ChirpStack device activation
    request body (POST /api/devices/{devEui}/activation).
    Handles both LoRaWAN 1.0 (NwkSKey) and 1.1 (FNwkSIntKey etc.) formats.
    """
    dev_addr = ns_session.get("DevAddr", "")
    app_s_key = as_session.get("AppSKey", "")

    # LoRaWAN 1.1 uses three separate network keys
    f_nwk_s_int_key = ns_session.get("FNwkSIntKey", "")
    s_nwk_s_int_key = ns_session.get("SNwkSIntKey", "")
    nwk_s_enc_key = ns_session.get("NwkSEncKey", "")

    # LoRaWAN 1.0 uses a single NwkSKey — map it to all three ChirpStack fields
    nwk_s_key_10 = ns_session.get("NwkSKey", "")
    if nwk_s_key_10:
        f_nwk_s_int_key = nwk_s_key_10
        s_nwk_s_int_key = nwk_s_key_10
        nwk_s_enc_key = nwk_s_key_10

    return {
        "devEui": dev_eui,
        "devAddr": dev_addr,
        "appSKey": app_s_key,
        "nwkSEncKey": nwk_s_enc_key,
        "sNwkSIntKey": s_nwk_s_int_key,
        "fNwkSIntKey": f_nwk_s_int_key,
        "fCntUp": ns_session.get("NextFCntUp", 0),
        "nFCntDown": ns_session.get("NextNFCntDown", 0),
        "aFCntDown": ns_session.get("NextAFCntDown", 0),
    }


def js_session_to_keys(js_session: dict, dev_eui: str) -> Dict[str, Any]:
    """Convert JoinServerSessionContext to ChirpStack device keys request body."""
    return {
        "devEui": dev_eui,
        "nwkKey": js_session.get("NwkKey", ""),
        "appKey": js_session.get("AppKey", ""),
    }

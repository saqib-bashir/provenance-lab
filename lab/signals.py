"""Report explicit source-type declarations, never infer a provider from pixels."""
import re
from xml.etree import ElementTree as ET

IPTC = "{http://iptc.org/std/Iptc4xmpExt/2008-02-29/}DigitalSourceType"
RESOURCE = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}resource"
CODE = re.compile(r"https?://cv\.iptc\.org/newscodes/digitalsourcetype/([A-Za-z0-9]+)")
LABELS = {"trainedAlgorithmicMedia": "AI generation declared",
          "compositeWithTrainedAlgorithmicMedia": "Generative edit declared"}
MAX_XMP = 1024 * 1024


def image_source_types(info, warnings):
    """Read a bounded UTF-8 XMP packet from Pillow, without resolving entities."""
    packet = info.get("xmp") or info.get("XML:com.adobe.xmp")
    if not packet:
        return []
    try:
        if not isinstance(packet, (str, bytes)) or len(packet) > MAX_XMP:
            raise ValueError
        if isinstance(packet, bytes):
            packet = packet.decode("utf-8-sig")
        if "\0" in packet or "<!DOCTYPE" in packet or "<!ENTITY" in packet:
            raise ValueError
        root = ET.fromstring(packet)
    except (UnicodeError, ET.ParseError, ValueError, LookupError):
        warnings.append("XMP source type unreadable or outside the 1 MiB UTF-8 inspection scope.")
        return []
    found = []
    for item in root.iter():
        value = item.attrib.get(IPTC)
        if item.tag == IPTC:
            value = item.attrib.get(RESOURCE) or item.text
        if value and value.strip():
            found.append({"scope": "XMP", "key": "DigitalSourceType", "value": value.strip()[:512]})
        if len(found) == 32:
            warnings.append("XMP source type inventory limited to 32 entries.")
            break
    return found


def source_declarations(tags, credentials):
    findings = []

    def add(channel, value):
        if isinstance(value, str):
            match = CODE.fullmatch(value.strip())
            if match:
                code = match.group(1)
                entry = {"channel": channel, "code": code, "meaning": LABELS.get(code, "Other source declaration")}
                if entry not in findings and len(findings) < 64:
                    findings.append(entry)

    for tag in tags:
        if tag["key"].casefold() in {"digitalsourcetype", "iptc4xmpext:digitalsourcetype"}:
            add(tag["scope"], tag["value"])
    store = credentials.get("manifest") or {}
    active = store.get("active_manifest")
    manifest = (store.get("manifests") or {}).get(active) if isinstance(active, str) else None
    if isinstance(manifest, dict):
        for assertion in manifest.get("assertions") or []:
            if not isinstance(assertion, dict) or not re.fullmatch(r"c2pa\.actions(?:\.v\d+)?", str(assertion.get("label"))):
                continue
            data = assertion.get("data")
            if isinstance(data, dict) and isinstance(data.get("actions"), list):
                for action in data["actions"]:
                    if isinstance(action, dict):
                        add("Active C2PA action", action.get("digitalSourceType"))
    return findings

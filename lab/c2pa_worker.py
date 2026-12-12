"""Bounded subprocess entry point for offline C2PA SDK inspection."""
import json
import sys


def inspect(path):
    try:
        import c2pa
    except (ImportError, OSError) as exc:
        return {"status": "unavailable", "detail": str(exc)}
    try:
        settings = c2pa.Settings.from_dict({"verify": {"remote_manifest_fetch": False, "ocsp_fetch": False}})
        with settings, c2pa.Context(settings=settings) as context:
            with c2pa.Reader(path, context=context) as reader:
                manifest = json.loads(reader.json())
                if not manifest.get("manifests"):
                    return {"status": "not_found", "detail": "No embedded manifest returned by the SDK; remote lookup disabled."}
                return {"status": "present", "detail": "Embedded Content Credentials parsed. Presence alone does not establish valid signatures, trusted identity, or AI origin.", "validation_state": reader.get_validation_state(), "validation_results": reader.get_validation_results(), "manifest": manifest, "sdk_version": c2pa.sdk_version(), "network_fetch": False}
    except c2pa.C2paError.ManifestNotFound:
        return {"status": "not_found", "detail": "SDK found no embedded manifest. External credentials and pixel/audio watermarks are not excluded."}
    except c2pa.C2paError.NotSupported as exc:
        return {"status": "unavailable", "detail": "C2PA SDK does not support this format: " + str(exc)[:500]}
    except Exception as exc:
        return {"status": "error", "detail": type(exc).__name__ + ": " + str(exc)[:1000]}


if __name__ == "__main__":
    print(json.dumps(inspect(sys.argv[1]), ensure_ascii=True))

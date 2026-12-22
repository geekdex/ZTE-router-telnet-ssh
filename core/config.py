"""Strict, offline ZTE type-4 configuration preparation."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET
import zlib

import zcu.compression
from zcu.xcryptors import CBCXcryptor

KEY = "SR7410Key80748010"  # Public model parameter, NOT a user password.
IV = "SR7410Iv80748010"
DEVICES_DIR = Path(__file__).resolve().parents[1] / "devices"
MAGIC = 0x01020304
MAX_CONFIG = 16 * 1024 * 1024


def load_devices(devices_dir: Path = DEVICES_DIR) -> tuple[dict[str, tuple[str, str, str]], dict[str, str]]:
    """Load declarative device key profiles from devices/*.json."""
    entries = []
    for path in sorted(devices_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Invalid device profile {path.name}: expected JSON object")
        dev_id = data.get("id")
        key = data.get("key")
        iv = data.get("iv")
        profile = data.get("profile")
        if not all(isinstance(v, str) and v for v in (dev_id, key, iv, profile)):
            raise ValueError(f"Invalid device profile {path.name}: missing id/key/iv/profile")
        aliases = data.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(a, str) and a for a in aliases):
            raise ValueError(f"Invalid device profile {path.name}: aliases must be a list of strings")
        order = data.get("order", 100)
        if not isinstance(order, int) or isinstance(order, bool):
            raise ValueError(f"Invalid device profile {path.name}: order must be an integer")
        entries.append((order, path.name, dev_id.lower(), key, iv, profile, [a.lower() for a in aliases]))
    if not entries:
        raise ValueError(f"No device profiles found in {devices_dir}")
    entries.sort(key=lambda item: (item[0], item[1]))
    model_keys: dict[str, tuple[str, str, str]] = {}
    model_aliases: dict[str, str] = {}
    for _, fname, dev_id, key, iv, profile, aliases in entries:
        if dev_id in model_keys or dev_id in model_aliases:
            raise ValueError(f"Duplicate device id '{dev_id}' in {fname}")
        model_keys[dev_id] = (key, iv, profile)
        model_aliases[dev_id] = dev_id
        for alias in aliases:
            if alias in model_aliases:
                raise ValueError(f"Duplicate device alias '{alias}' in {fname}")
            model_aliases[alias] = dev_id
    return model_keys, model_aliases


MODEL_KEYS, MODEL_ALIASES = load_devices()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decode(binary: bytes, key: str = KEY, iv: str = IV) -> tuple[bytes, int]:
    """Accept only the exact type-4/no-outer-header format tested here."""
    require(72 <= len(binary) <= MAX_CONFIG, "Unsupported configuration size")
    header = struct.unpack(">15I", binary[:60])
    require(header == (MAGIC, 4) + (0,) * 13,
            "Unsupported outer format: expected type 4 without extra header")
    plain_size, encrypted_size, more = struct.unpack(">3I", binary[60:72])
    require(more == 0 and encrypted_size == len(binary) - 72 and
            encrypted_size % 16 == 0 and 60 <= plain_size <= encrypted_size and
            encrypted_size - plain_size < 16, "Invalid AES payload lengths")
    decoder = CBCXcryptor()
    decoder.set_key(key, iv)
    compressed = decoder.decrypt(io.BytesIO(binary[60:])).read()
    require(len(compressed) == plain_size, "Invalid decrypted length")
    inner = struct.unpack(">15I", compressed[:60])
    require(inner[0:2] == (MAGIC, 0) and inner[7:] == (0,) * 8,
            "Unsupported compression format")
    require(0 < inner[2] <= MAX_CONFIG and inner[4] == 65536,
            "Unsupported XML size or compression chunk size")
    require(inner[6] == zlib.crc32(compressed[:24]) & 0xFFFFFFFF,
            "Compression header CRC mismatch")
    cursor, total, crc = 60, bytearray(), 0
    while True:
        require(cursor + 12 <= len(compressed), "Missing compression block")
        size, packed_size, next_block = struct.unpack(">3I", compressed[cursor:cursor+12])
        cursor += 12
        require(0 < size <= inner[4] and 0 < packed_size <= len(compressed) - cursor,
                "Invalid compression block size")
        packed = compressed[cursor:cursor+packed_size]
        cursor += packed_size
        inflater = zlib.decompressobj()
        chunk = inflater.decompress(packed, size + 1)
        require(len(chunk) == size and inflater.eof and not inflater.unused_data and
                not inflater.unconsumed_tail, "Invalid compressed block")
        total.extend(chunk)
        require(len(total) <= MAX_CONFIG, "Decompressed configuration is too large")
        crc = zlib.crc32(packed, crc)
        if not next_block:
            require(inner[3] == cursor - packed_size - 12,
                    "Compression cumulative length mismatch")
            break
        require(next_block == cursor, "Compression block offset mismatch")
    require(cursor == len(compressed) and len(total) == inner[2] and
            crc & 0xFFFFFFFF == inner[5], "Compression data CRC/length mismatch")
    xml = bytes(total)
    require(b"<!DOCTYPE" not in xml.upper() and b"<!ENTITY" not in xml.upper(),
            "XML entities/DTD are not supported")
    ET.fromstring(xml)
    return xml, inner[4]


def encode(xml: bytes, chunk_size: int = 65536, key: str = KEY, iv: str = IV) -> bytes:
    compressed = zcu.compression.compress(io.BytesIO(xml), chunk_size=chunk_size)
    encoder = CBCXcryptor(payload_type=4)
    encoder.set_key(key, iv)
    return encoder.encrypt(compressed).read()


def decode_auto(binary: bytes, model: str = "auto") -> tuple[bytes, int, str, str, str]:
    """Decode config.bin with an explicit model key or by trying supported keys in order."""
    if model == "auto":
        candidates = list(MODEL_KEYS.keys())
    else:
        canonical = MODEL_ALIASES.get(model.lower())
        supported = ", ".join(("auto", *MODEL_ALIASES.keys()))
        require(canonical is not None,
                f"Unsupported model '{model}': expected {supported}")
        candidates = [canonical]
    last_error = None
    for name in candidates:
        key, iv, profile = MODEL_KEYS[name]
        try:
            xml, chunk_size = decode(binary, key=key, iv=iv)
            return xml, chunk_size, key, iv, profile
        except (ValueError, struct.error, zlib.error, ET.ParseError) as exc:
            last_error = exc
    raise ValueError(
        f"Failed to decrypt config.bin with supported model keys ({', '.join(candidates)}): {last_error}"
    )


def telnet_row(xml: bytes):
    tables = [t for t in ET.fromstring(xml).iter("Tbl") if t.get("name") == "TelnetCfg"]
    require(len(tables) == 1, "Expected exactly one TelnetCfg table")
    rows = tables[0].findall("Row")
    require(len(rows) == 1 and rows[0].get("No") == "0",
            "Expected exactly one TelnetCfg Row 0")
    fields = rows[0].findall("DM")
    require(len({f.get("name") for f in fields}) == len(fields),
            "Duplicate TelnetCfg fields")
    values = {f.get("name"): f.get("val") for f in fields}
    require(all(k in values for k in ("TS_Enable", "Lan_Enable", "Wan_Enable",
                                     "TS_UName", "TS_UPwd", "TS_Port")),
            "Required TelnetCfg fields missing")
    return values


def patch_telnet(xml: bytes) -> tuple[bytes, list[dict]]:
    fields = telnet_row(xml)
    require(fields["Wan_Enable"] == "0", "WAN Telnet must already be disabled; refusing")
    require(fields["TS_Enable"] in ("0", "1") and fields["Lan_Enable"] in ("0", "1"),
            "Unsupported Telnet switch values")
    tables = list(re.finditer(
        rb'<Tbl\b(?=[^>]*\bname="TelnetCfg")[^>]*>.*?</Tbl>', xml, re.S))
    require(len(tables) == 1, "Unsupported XML layout")
    match = tables[0]
    table, changes = match.group(), []
    for field in ("TS_Enable", "Lan_Enable"):
        pattern = rb'(<DM\b(?=[^>]*\bname="' + field.encode() + rb'")[^>]*\bval=")([01])(")'
        hits = list(re.finditer(pattern, table))
        require(len(hits) == 1, "Unsupported switch XML layout")
        if fields[field] == "0":
            table = re.sub(pattern, rb"\g<1>1\3", table)
            changes.append({"table": "TelnetCfg", "row": "0", "field": field,
                            "before": "0", "after": "1"})
    modified = xml[:match.start()] + table + xml[match.end():]
    expected = dict(fields, TS_Enable="1", Lan_Enable="1")
    require(telnet_row(modified) == expected, "Unexpected Telnet field changes")
    # Byte-preserving edits above leave everything outside these value bytes intact.
    return modified, changes


def dlspeed_row(xml: bytes):
    """Return DLSPEEDPLUGIN row fields, or None when the table is absent.

    The boot hook lives in dlspeed_monitor.sh and only runs when dlspeedplugind
    starts the monitor, which is gated by DLSPEEDPLUGIN.Enable. Any value other
    than 1 therefore breaks SSH autostart after reboot, so the tool makes sure
    the flag reads 1 and leaves it untouched when it already does.
    """
    tables = [t for t in ET.fromstring(xml).iter("Tbl") if t.get("name") == "DLSPEEDPLUGIN"]
    if not tables:
        return None
    require(len(tables) == 1, "Expected exactly one DLSPEEDPLUGIN table")
    rows = tables[0].findall("Row")
    require(len(rows) == 1 and rows[0].get("No") == "0",
            "Expected exactly one DLSPEEDPLUGIN Row 0")
    fields = rows[0].findall("DM")
    values = {f.get("name"): f.get("val") for f in fields}
    require("Enable" in values, "DLSPEEDPLUGIN.Enable field missing")
    return values


def patch_dlspeed(xml: bytes) -> tuple[bytes, list[dict]]:
    """Set DLSPEEDPLUGIN.Enable=1 when the table exists. No-op otherwise."""
    fields = dlspeed_row(xml)
    if fields is None or fields.get("Enable") == "1":
        return xml, []
    require(fields["Enable"] in ("0", "1"), "Unsupported DLSPEEDPLUGIN.Enable value")
    tables = list(re.finditer(
        rb'<Tbl\b(?=[^>]*\bname="DLSPEEDPLUGIN")[^>]*>.*?</Tbl>', xml, re.S))
    require(len(tables) == 1, "Unsupported XML layout")
    match = tables[0]
    table = match.group()
    pattern = rb'(<DM\b(?=[^>]*\bname="Enable")[^>]*\bval=")([01])(")'
    hits = list(re.finditer(pattern, table))
    require(len(hits) == 1, "Unsupported DLSPEEDPLUGIN.Enable XML layout")
    table = re.sub(pattern, rb"\g<1>1\3", table)
    modified = xml[:match.start()] + table + xml[match.end():]
    require(dlspeed_row(modified)["Enable"] == "1", "Unexpected DLSPEEDPLUGIN change")
    return modified, [{"table": "DLSPEEDPLUGIN", "row": "0", "field": "Enable",
                       "before": "0", "after": "1"}]


def private_write(path: Path, data: bytes, overwrite: bool = True):
    """Write private file with mode 0600. Idempotent when overwrite=True."""
    flags = os.O_CREAT | (os.O_TRUNC if overwrite else os.O_EXCL) | os.O_WRONLY
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def prepare(source: Path, destination: Path, model: str = "auto") -> dict:
    binary = source.read_bytes()
    xml, chunk_size, key, iv, profile = decode_auto(binary, model=model)
    require(encode(xml, chunk_size, key=key, iv=iv) == binary,
            "Original encode/decode round trip differs: STOP, do not import")
    modified, changes = patch_telnet(xml)
    modified, dlspeed_changes = patch_dlspeed(modified)
    changes += dlspeed_changes
    output = encode(modified, chunk_size, key=key, iv=iv)
    require(decode(output, key=key, iv=iv)[0] == modified, "Modified configuration round trip failed")
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destination, 0o700)
    for name, data in (
        ("config-original.bin", binary), ("config-original.xml", xml),
        ("config-telnet-lan-only.xml", modified), ("config-telnet-lan-only.bin", output),
    ):
        private_write(destination / name, data, overwrite=True)
    report = {
        "profile": profile,
        "changes": changes, "wan_telnet_enabled": False,
        "credentials_preserved": True, "original_roundtrip_identical": True,
        "modified_roundtrip_identical": True,
        "original_sha256": hashlib.sha256(binary).hexdigest(),
        "modified_sha256": hashlib.sha256(output).hexdigest(),
    }
    private_write(destination / "report.json",
                  (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode(),
                  overwrite=True)
    return report


def main():
    parser = argparse.ArgumentParser(description="离线生成并校验 ZTE 路由器 LAN Telnet 配置")
    parser.add_argument("config", type=Path, help="从自己的路由器导出的 config.bin")
    parser.add_argument("--model", choices=("auto", *MODEL_ALIASES.keys()), default="auto",
                        help="指定型号密钥（默认 auto 自动识别）")
    parser.add_argument("--output-dir", type=Path, default=Path("private/telnet"),
                        help="输出目录，默认 private/telnet")
    args = parser.parse_args()
    args.config = args.config.expanduser()
    args.output_dir = args.output_dir.expanduser()
    os.umask(0o077)
    try:
        report = prepare(args.config, args.output_dir, model=args.model)
    except (OSError, ValueError, ET.ParseError, struct.error, zlib.error) as exc:
        parser.exit(1, f"停止：{exc}\n")
    print(f"校验通过（{report['profile']}）；修改了 {len(report['changes'])} 个开关。")
    print(f"待导入文件：{args.output_dir / 'config-telnet-lan-only.bin'}")
    print("WAN Telnet 保持关闭，账号密码保持原值；不会连接或修改路由器。")


if __name__ == "__main__":
    main()

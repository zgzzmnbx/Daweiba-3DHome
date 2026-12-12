"""Door password authentication and signed session cookies for the A1 panel."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import json
import math
import os
import secrets
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 260_000
COOKIE_NAME = "julong_door"
SESSION_TTL = 14 * 86400
MAX_FAILS_PER_CLIENT = 5
MAX_FAILS_GLOBAL = 20
FAIL_WINDOW = 300
LOCK_DURATION = 300
MIN_PASSWORD_LEN = 8
MIN_TEMP_PASSWORD_LEN = 4
MAX_TEMP_TTL_SECONDS = 30 * 86400


def _write_json_atomic(target: Path, config: dict) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)
    return target


def _read_auth_dict(target: Path) -> tuple[dict, tuple[int, int]]:
    if not target.is_file():
        raise ValueError(f"缺少入户密码配置文件: {target}")
    try:
        with target.open("rb") as fh:
            st = os.fstat(fh.fileno())
            data = json.loads(fh.read().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"无法读取入户密码配置文件: {target}") from exc
    if not isinstance(data, dict) or data.get("algorithm") != ALGORITHM:
        raise ValueError("入户密码配置文件格式无效")
    return data, (st.st_mtime_ns, st.st_size)


def _parse_temp_passwords(raw) -> list[tuple[bytes, bytes, int, int, str]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("临时密码配置格式无效")
    parsed: list[tuple[bytes, bytes, int, int, str]] = []
    for item in raw:
        if not isinstance(item, dict) or item.get("algorithm") != ALGORITHM:
            raise ValueError("临时密码配置格式无效")
        iterations = item.get("iterations")
        expires_at = item.get("expires_at")
        salt_hex = item.get("salt")
        hash_hex = item.get("hash")
        label = item.get("label", "")
        if label is None:
            label = ""
        if (
            isinstance(iterations, bool)
            or not isinstance(iterations, int)
            or iterations < 100_000
            or isinstance(expires_at, bool)
            or not isinstance(expires_at, int)
            or expires_at <= 0
            or not isinstance(salt_hex, str)
            or not isinstance(hash_hex, str)
            or not isinstance(label, str)
        ):
            raise ValueError("临时密码配置格式无效")
        try:
            salt = bytes.fromhex(salt_hex)
            digest = bytes.fromhex(hash_hex)
        except ValueError as exc:
            raise ValueError("临时密码配置格式无效") from exc
        if len(salt) < 16 or len(digest) < 32:
            raise ValueError("临时密码配置格式无效")
        parsed.append((salt, digest, iterations, expires_at, label))
    return parsed


def _decode_credentials(
    salt_hex: str,
    hash_hex: str,
    secret_hex: str,
    iterations: int,
    temp_passwords: list[dict] | None,
) -> tuple[bytes, bytes, bytes, int, list[tuple[bytes, bytes, int, int, str]]]:
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 100_000:
        raise ValueError("入户认证迭代次数无效")
    try:
        salt = bytes.fromhex(salt_hex)
        digest = bytes.fromhex(hash_hex)
        secret = bytes.fromhex(secret_hex)
    except (TypeError, ValueError) as exc:
        raise ValueError("入户认证密钥格式有误") from exc
    if len(salt) < 16 or len(digest) < 32 or len(secret) < 32:
        raise ValueError("入户认证密钥长度不足")
    return salt, digest, secret, iterations, _parse_temp_passwords(temp_passwords)


def create_auth_config(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> dict:
    """Derive a salted PBKDF2-SHA256 verifier and cookie signing key."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"入户密码至少需要 {MIN_PASSWORD_LEN} 个字符")
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 100_000:
        raise ValueError("PBKDF2 迭代次数无效")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    secret = secrets.token_bytes(32)
    return {
        "algorithm": ALGORITHM,
        "iterations": iterations,
        "salt": salt.hex(),
        "hash": digest.hex(),
        "session_secret": secret.hex(),
        "updated_at": int(time.time()),
    }


def save_auth_file(path: Path, password: str, *, iterations: int = PBKDF2_ITERATIONS) -> Path:
    """Atomically persist hashed door password configuration to JSON."""
    target = Path(path)
    config = create_auth_config(password, iterations=iterations)
    return _write_json_atomic(target, config)


def add_temp_password(
    path: Path,
    password: str,
    *,
    ttl_seconds: int = 86400,
    label: str = "",
    iterations: int | None = None,
    now: float | None = None,
) -> dict:
    """Add an expiring temporary door password while preserving the primary password and secret."""
    if not isinstance(password, str) or len(password) < MIN_TEMP_PASSWORD_LEN or not password.strip():
        raise ValueError(f"临时密码至少需要 {MIN_TEMP_PASSWORD_LEN} 个字符")
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= MAX_TEMP_TTL_SECONDS:
        raise ValueError("临时密码有效期无效")
    target = Path(path)
    data, _ = _read_auth_dict(target)
    _decode_credentials(
        data.get("salt", ""),
        data.get("hash", ""),
        data.get("session_secret", ""),
        data.get("iterations", 0),
        data.get("temp_passwords"),
    )
    iters = data["iterations"] if iterations is None else iterations
    if isinstance(iters, bool) or not isinstance(iters, int) or iters < 100_000:
        raise ValueError("PBKDF2 迭代次数无效")

    created_at = int(time.time() if now is None else now)
    expires_at = created_at + ttl_seconds
    raw_existing = data.get("temp_passwords") or []
    kept = [dict(entry) for entry in raw_existing if entry["expires_at"] > created_at]

    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    label_text = str(label or "")
    kept.append(
        {
            "algorithm": ALGORITHM,
            "iterations": iters,
            "salt": salt.hex(),
            "hash": digest.hex(),
            "created_at": created_at,
            "expires_at": expires_at,
            "label": label_text,
        }
    )
    data["temp_passwords"] = kept
    _write_json_atomic(target, data)
    return {
        "path": str(target),
        "created_at": created_at,
        "expires_at": expires_at,
        "label": label_text,
        "active_count": len(kept),
    }


def clear_temp_passwords(path: Path) -> int:
    """Remove all temporary passwords from auth JSON while keeping the primary password intact."""
    target = Path(path)
    data, _ = _read_auth_dict(target)
    raw_existing = data.get("temp_passwords")
    _parse_temp_passwords(raw_existing)
    removed = len(raw_existing) if isinstance(raw_existing, list) else 0
    if "temp_passwords" in data:
        data.pop("temp_passwords", None)
        _write_json_atomic(target, data)
    return removed


class PanelAuth:
    def __init__(
        self,
        salt_hex: str,
        hash_hex: str,
        secret_hex: str,
        *,
        iterations: int = PBKDF2_ITERATIONS,
        ttl: int = SESSION_TTL,
        cookie_name: str = COOKIE_NAME,
        clock_fn=time.time,
        temp_passwords: list[dict] | None = None,
        source_path: Path | None = None,
        source_sig: tuple[int, int] | None = None,
    ):
        salt, digest, secret, iters, temps = _decode_credentials(
            salt_hex, hash_hex, secret_hex, iterations, temp_passwords
        )
        self._salt = salt
        self._hash = digest
        self._secret = secret
        self._iterations = iters
        self._temp_passwords = temps
        self._source_path = Path(source_path) if source_path is not None else None
        self._source_sig = source_sig
        self.ttl = int(ttl)
        self.cookie_name = cookie_name
        self._clock = clock_fn
        self._lock = Lock()
        self._client_fails: dict[str, list[float]] = {}
        self._client_locks: dict[str, float] = {}
        self._global_fails: list[float] = []
        self._global_lock_until = 0.0

    @classmethod
    def from_file(cls, path: Path, *, ttl: int = SESSION_TTL, clock_fn=time.time) -> PanelAuth:
        target = Path(path)
        data, sig = _read_auth_dict(target)
        return cls(
            data.get("salt", ""),
            data.get("hash", ""),
            data.get("session_secret", ""),
            iterations=data.get("iterations", 0),
            ttl=ttl,
            clock_fn=clock_fn,
            temp_passwords=data.get("temp_passwords"),
            source_path=target,
            source_sig=sig,
        )

    def _reload_if_changed_locked(self) -> None:
        if self._source_path is None:
            return
        try:
            st = self._source_path.stat()
            if (st.st_mtime_ns, st.st_size) == self._source_sig:
                return
            data, sig = _read_auth_dict(self._source_path)
            salt, digest, secret, iters, temps = _decode_credentials(
                data.get("salt", ""),
                data.get("hash", ""),
                data.get("session_secret", ""),
                data.get("iterations", 0),
                data.get("temp_passwords"),
            )
        except (OSError, ValueError):
            return
        self._salt = salt
        self._hash = digest
        self._secret = secret
        self._iterations = iters
        self._temp_passwords = temps
        self._source_sig = sig

    def _active_lock_locked(self, client_key: str, now: float) -> int:
        cutoff = now - FAIL_WINDOW
        self._global_fails = [t for t in self._global_fails if t >= cutoff]
        for key in list(self._client_fails):
            kept = [t for t in self._client_fails[key] if t >= cutoff]
            if kept:
                self._client_fails[key] = kept
            else:
                del self._client_fails[key]
        for key in list(self._client_locks):
            if now >= self._client_locks[key]:
                del self._client_locks[key]

        if now < self._global_lock_until:
            return max(1, math.ceil(self._global_lock_until - now))
        client_until = self._client_locks.get(client_key, 0.0)
        if now < client_until:
            return max(1, math.ceil(client_until - now))
        return 0

    def authenticate(self, password: str, client_key: str) -> tuple[bool, int, int | None]:
        if not isinstance(password, str):
            password = ""
        key = str(client_key or "unknown")
        with self._lock:
            self._reload_if_changed_locked()
            now = self._clock()
            retry_after = self._active_lock_locked(key, now)
            if retry_after > 0:
                return False, retry_after, None
            salt = self._salt
            primary_hash = self._hash
            iterations = self._iterations
            now_i = int(now)
            active_temps = [item for item in self._temp_passwords if item[3] > now_i]

        encoded = password.encode("utf-8")
        primary_digest = hashlib.pbkdf2_hmac("sha256", encoded, salt, iterations)
        matched_primary = hmac.compare_digest(primary_digest, primary_hash)
        matched_temp_exp: int | None = None
        if not matched_primary:
            for t_salt, t_hash, t_iters, t_exp, _label in active_temps:
                t_digest = hashlib.pbkdf2_hmac("sha256", encoded, t_salt, t_iters)
                if hmac.compare_digest(t_digest, t_hash) and (matched_temp_exp is None or t_exp > matched_temp_exp):
                    matched_temp_exp = t_exp

        with self._lock:
            now = self._clock()
            retry_after = self._active_lock_locked(key, now)
            if retry_after > 0:
                return False, retry_after, None
            if matched_primary:
                self._client_fails.pop(key, None)
                self._client_locks.pop(key, None)
                return True, 0, None
            if matched_temp_exp is not None and matched_temp_exp > int(now):
                self._client_fails.pop(key, None)
                self._client_locks.pop(key, None)
                return True, 0, matched_temp_exp

            self._global_fails.append(now)
            fails = self._client_fails.setdefault(key, [])
            fails.append(now)
            if len(self._global_fails) >= MAX_FAILS_GLOBAL:
                self._global_lock_until = now + LOCK_DURATION
            if len(fails) >= MAX_FAILS_PER_CLIENT:
                self._client_locks[key] = now + LOCK_DURATION
            return False, 0, None

    def verify_password(self, password: str, client_key: str) -> tuple[bool, int]:
        ok, retry_after, _ = self.authenticate(password, client_key)
        return ok, retry_after

    def issue_session(self, *, max_expires_at: int | None = None) -> tuple[str, int]:
        with self._lock:
            self._reload_if_changed_locked()
            secret = self._secret
        now_i = int(self._clock())
        default_exp = now_i + self.ttl
        exp = min(default_exp, int(max_expires_at)) if max_expires_at is not None else default_exp
        max_age = max(1, exp - now_i)
        nonce = secrets.token_hex(16)
        payload = f"{exp}.{nonce}".encode("ascii")
        sig = hmac.new(secret, payload, "sha256").hexdigest()
        return f"{exp}.{nonce}.{sig}", max_age

    def issue_token(self, *, expires_at: int | None = None) -> str:
        return self.issue_session(max_expires_at=expires_at)[0]

    def verify_token(self, token: str) -> bool:
        if not isinstance(token, str):
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        exp_str, nonce, sig = parts
        if not exp_str.isdigit() or len(nonce) != 32 or len(sig) != 64:
            return False
        with self._lock:
            self._reload_if_changed_locked()
            secret = self._secret
        if int(exp_str) <= int(self._clock()):
            return False
        payload = f"{exp_str}.{nonce}".encode("ascii")
        expected = hmac.new(secret, payload, "sha256").hexdigest()
        return hmac.compare_digest(sig, expected)

    def verify_cookie_header(self, cookie_header: str) -> bool:
        if not cookie_header or not isinstance(cookie_header, str):
            return False
        for part in cookie_header.split(";"):
            name, sep, value = part.strip().partition("=")
            if not sep or name.strip() != self.cookie_name:
                continue
            val = value.strip()
            if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
                val = val[1:-1]
            if self.verify_token(val):
                return True
        return False

    def cookie_header(self, token: str, *, secure: bool, max_age: int | None = None) -> str:
        age = self.ttl if max_age is None else max(0, int(max_age))
        base = f"{self.cookie_name}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={age}"
        return base + ("; Secure" if secure else "")

    def clear_cookie_header(self, *, secure: bool) -> str:
        base = f"{self.cookie_name}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
        return base + ("; Secure" if secure else "")


def _read_cli_password(prompt_text: str, *, confirm: bool = False) -> str | None:
    if sys.stdin.isatty():
        pw1 = getpass.getpass(prompt_text)
        if confirm:
            pw2 = getpass.getpass("请再次确认密码: ")
            if pw1 != pw2:
                print("两次输入的密码不一致。", file=sys.stderr)
                return None
        return pw1
    return sys.stdin.readline().rstrip("\r\n")


def main() -> int:
    cli = argparse.ArgumentParser(description="聚龙湾 A1 控制台入户密码配置")
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--set", dest="set_path", metavar="AUTH_JSON", help="写入哈希后的主入户密码文件")
    group.add_argument("--add-temp", dest="add_temp_path", metavar="AUTH_JSON", help="追加有效期内可用的临时入户密码")
    group.add_argument("--clear-temp", dest="clear_temp_path", metavar="AUTH_JSON", help="清空所有临时入户密码")
    cli.add_argument("--hours", type=float, default=24.0, help="临时密码有效期（小时，默认 24）")
    cli.add_argument("--label", default="", help="临时密码备注")
    args = cli.parse_args()

    if args.clear_temp_path:
        try:
            removed = clear_temp_passwords(Path(args.clear_temp_path))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"已清除 {removed} 个临时入户密码: {args.clear_temp_path}")
        return 0

    if args.add_temp_path:
        if not math.isfinite(args.hours) or args.hours <= 0:
            print("临时密码有效期无效", file=sys.stderr)
            return 2
        password = _read_cli_password(f"请输入临时密码（至少 {MIN_TEMP_PASSWORD_LEN} 位）: ")
        if password is None:
            return 2
        try:
            info = add_temp_password(
                Path(args.add_temp_path),
                password,
                ttl_seconds=round(args.hours * 3600),
                label=args.label,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        tz_bj = timezone(timedelta(hours=8))
        exp_str = datetime.fromtimestamp(info["expires_at"], tz_bj).strftime("%Y-%m-%d %H:%M:%S CST")
        print(f"已添加临时入户密码: {info['path']}（有效期至 {exp_str}，当前有效 {info['active_count']} 个）")
        return 0

    password = _read_cli_password("请输入入户密码（至少 8 位）: ", confirm=True)
    if password is None:
        return 2
    try:
        out = save_auth_file(Path(args.set_path), password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"已更新入户密码配置: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

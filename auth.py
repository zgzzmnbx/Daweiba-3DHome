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
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)
    return target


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
    ):
        if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 100_000:
            raise ValueError("入户认证迭代次数无效")
        try:
            self._salt = bytes.fromhex(salt_hex)
            self._hash = bytes.fromhex(hash_hex)
            self._secret = bytes.fromhex(secret_hex)
        except (TypeError, ValueError) as exc:
            raise ValueError("入户认证密钥格式有误") from exc
        if len(self._salt) < 16 or len(self._hash) < 32 or len(self._secret) < 32:
            raise ValueError("入户认证密钥长度不足")
        self._iterations = iterations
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
        if not target.is_file():
            raise ValueError(f"缺少入户密码配置文件: {target}")
        try:
            data = json.loads(target.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法读取入户密码配置文件: {target}") from exc
        if not isinstance(data, dict) or data.get("algorithm") != ALGORITHM:
            raise ValueError("入户密码配置文件格式无效")
        return cls(
            data.get("salt", ""),
            data.get("hash", ""),
            data.get("session_secret", ""),
            iterations=data.get("iterations", 0),
            ttl=ttl,
            clock_fn=clock_fn,
        )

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

    def verify_password(self, password: str, client_key: str) -> tuple[bool, int]:
        if not isinstance(password, str):
            password = ""
        key = str(client_key or "unknown")
        with self._lock:
            retry_after = self._active_lock_locked(key, self._clock())
            if retry_after > 0:
                return False, retry_after

        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), self._salt, self._iterations)
        matched = hmac.compare_digest(digest, self._hash)

        with self._lock:
            now = self._clock()
            retry_after = self._active_lock_locked(key, now)
            if retry_after > 0:
                return False, retry_after
            if matched:
                self._client_fails.pop(key, None)
                self._client_locks.pop(key, None)
                return True, 0

            self._global_fails.append(now)
            fails = self._client_fails.setdefault(key, [])
            fails.append(now)
            if len(self._global_fails) >= MAX_FAILS_GLOBAL:
                self._global_lock_until = now + LOCK_DURATION
            if len(fails) >= MAX_FAILS_PER_CLIENT:
                self._client_locks[key] = now + LOCK_DURATION
            return False, 0

    def issue_token(self) -> str:
        exp = int(self._clock() + self.ttl)
        nonce = secrets.token_hex(16)
        payload = f"{exp}.{nonce}".encode("ascii")
        sig = hmac.new(self._secret, payload, "sha256").hexdigest()
        return f"{exp}.{nonce}.{sig}"

    def verify_token(self, token: str) -> bool:
        if not isinstance(token, str):
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        exp_str, nonce, sig = parts
        if not exp_str.isdigit() or len(nonce) != 32 or len(sig) != 64:
            return False
        if int(exp_str) <= int(self._clock()):
            return False
        payload = f"{exp_str}.{nonce}".encode("ascii")
        expected = hmac.new(self._secret, payload, "sha256").hexdigest()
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

    def cookie_header(self, token: str, *, secure: bool) -> str:
        base = f"{self.cookie_name}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={self.ttl}"
        return base + ("; Secure" if secure else "")

    def clear_cookie_header(self, *, secure: bool) -> str:
        base = f"{self.cookie_name}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
        return base + ("; Secure" if secure else "")


def main() -> int:
    cli = argparse.ArgumentParser(description="聚龙湾 A1 控制台入户密码配置")
    cli.add_argument("--set", dest="path", metavar="AUTH_JSON", required=True, help="写入哈希后的入户密码文件")
    args = cli.parse_args()
    if sys.stdin.isatty():
        pw1 = getpass.getpass("请输入入户密码（至少 8 位）: ")
        pw2 = getpass.getpass("请再次确认入户密码: ")
        if pw1 != pw2:
            print("两次输入的密码不一致。", file=sys.stderr)
            return 2
        password = pw1
    else:
        password = sys.stdin.readline().rstrip("\r\n")
    try:
        out = save_auth_file(Path(args.path), password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"已更新入户密码配置: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

from getpass import getpass
import secrets

from werkzeug.security import generate_password_hash


def main() -> None:
    first = getpass("Mật khẩu web mới: ")
    second = getpass("Nhập lại mật khẩu: ")
    if len(first) < 12:
        raise SystemExit("Mật khẩu phải có ít nhất 12 ký tự.")
    if first != second:
        raise SystemExit("Hai mật khẩu không giống nhau.")
    print(generate_password_hash(first, method="scrypt"))


if __name__ == "__main__":
    main()

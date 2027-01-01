"""One-time Ring sign-in, run by hand on the cluster: `task poller:ring-login`.

Asks for the Ring email, password and code, and saves only the resulting tokens (see ring.py).
"""

import getpass

from ring import STATE_FILE, Ring, RingAuthError, TwoFactorRequired, load_state


def main() -> None:
    try:
        old = load_state()
    except RingAuthError:
        old = {}
    # keep the folder names, and the device id so Ring's device list does not fill up
    ring = Ring({k: old[k] for k in ("hardware_id", "cameras") if k in old})

    email = input("Ring email: ").strip()
    password = getpass.getpass("Ring password (hidden): ")
    try:
        ring.sign_in(email, password)
    except TwoFactorRequired:
        ring.sign_in(email, password, input("Code from Ring: ").strip())
    ring.refresh()

    print(f"Signed in, saved to {STATE_FILE}. Cameras:")
    for name in ring.update_cameras().values():
        print(" ", name)


if __name__ == "__main__":
    main()

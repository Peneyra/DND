"""Find this computer's address on the home network, for the player link."""
import socket


def lan_ip() -> str:
    """The address other devices on the network can reach. No traffic is sent."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()

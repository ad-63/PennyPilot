import socket
from app import app

def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()

if __name__ == "__main__":
    ip = lan_ip()
    print("\nPennyPilot is running.")
    print("On this PC:             http://127.0.0.1:5000")
    print(f"On phones and tablets:  http://{ip}:5000  (same Wi-Fi)\n")
    app.run(host="0.0.0.0", port=5000)

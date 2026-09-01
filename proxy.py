# TCP proxy: forwards 0.0.0.0:11435 → 127.0.0.1:11434 (Ollama)
import socket
import threading


def handle_client(client_socket: socket.socket) -> None:
    """Bridges a client socket to the target service via two forwarding threads."""
    target_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        target_socket.connect(("127.0.0.1", 11434))
    except OSError:
        client_socket.close()
        return

    def forward(src: socket.socket, dst: socket.socket) -> None:
        # Bidirectional byte relay
        try:
            while True:
                data = src.recv(4096)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            src.close()
            dst.close()

    threading.Thread(target=forward, args=(client_socket, target_socket), daemon=True).start()
    threading.Thread(target=forward, args=(target_socket, client_socket), daemon=True).start()


if __name__ == "__main__":
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", 11435))
    server.listen(5)
    print("Proxy listening on 0.0.0.0:11435")

    while True:
        client, _ = server.accept()
        handle_client(client)


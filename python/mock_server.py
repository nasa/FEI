import socket
import ssl
import threading
import time
import random

def handle_client(conn):
    try:
        print("Client connected.")

        # Handle auth request
        request = conn.recv(1024).decode().strip()
        print(f"Received: {request}")
        if request.startswith("auth"):
            conn.sendall(b"0: dummy_token\n")
            print("Sent auth response.")
        else:
            conn.sendall(b"1: expected auth\n")
            print("Sent auth error.")
            return

        # Handle subscribe request
        request = conn.recv(1024).decode().strip()
        print(f"Received: {request}")
        if request.startswith("subscribe"):
            conn.sendall(b"0: OK\n")
            print("Sent subscribe response.")
        else:
            conn.sendall(b"1: expected subscribe\n")
            print("Sent subscribe error.")
            return

        # Send a continuous stream of file notifications
        i = 0
        while True:
            time.sleep(2)
            i += 1
            size = random.randint(1000, 5000)
            timestamp = time.strftime("%Y-%m-%dT%H:%M:%S")
            filename = f"test_file_{i}.dat"

            conn.sendall(f"0: {filename} {size} {timestamp}\n".encode())
            print(f"Sent file notification {i}.")

            # The client will now send a get request.
            # I need to handle it here.
            request = conn.recv(1024).decode().strip()
            print(f"Received: {request}")
            if request == f"get {filename}":
                conn.sendall(f"0:put {filename}\t{size}\t{timestamp}\n".encode())
                print(f"Sent get response for {filename}.")
                # The Java client expects a "go" message to proceed with the transfer.
                go_request = conn.recv(1024).decode().strip()
                print(f"Received: {go_request}")
                if go_request == f"0:Proceed with transfer of '{filename}'":
                    conn.sendall(b"a" * size)
                else:
                    print(f"Error: expected 'go', but got '{go_request}'")
                    return
                print(f"Sent file data for {filename}.")
            else:
                # This is the case where the client did not send a get request.
                # This can happen if the client is not interested in the file.
                # In this case, the server should just continue to the next notification.
                # However, the client I have written *always* sends a get request.
                # So if I get here, it's an error.
                print(f"Error: expected 'get {filename}', but got '{request}'")
                conn.sendall(b"1: expected get\n")

    except (ConnectionResetError, BrokenPipeError):
        print("Client disconnected abruptly.")
    finally:
        conn.close()
        print("Client disconnected.")

def main():
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certfile="server.crt", keyfile="server.key")

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM, 0) as sock:
        sock.bind(('127.0.0.1', 8080))
        sock.listen(5)
        with context.wrap_socket(sock, server_side=True) as ssock:
            print("Server listening on port 8080...")
            while True:
                try:
                    conn, addr = ssock.accept()
                    client_thread = threading.Thread(target=handle_client, args=(conn,))
                    client_thread.daemon = True
                    client_thread.start()
                except KeyboardInterrupt:
                    break

if __name__ == "__main__":
    main()

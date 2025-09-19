#!/usr/bin/env python

import argparse
import sys
import socket
import ssl
import os
from fei5.domain import Domain
from fei5.result import Result

class Fei5Client:
    def __init__(self, domain_file, file_type, trust_store=None, restart=False, output_dir="."):
        self.domain = Domain(domain_file)
        self.group, self.type = self._parse_file_type(file_type)
        self.server_info = None
        self.socket = None
        self.ssl_socket = None
        self.token = None
        self.trust_store = trust_store
        self.restart = restart
        self.output_dir = output_dir
        self._restart_file = os.path.join(self.output_dir, f".fei5-restart-{self.group}-{self.type}")

    def _parse_file_type(self, file_type):
        if ":" in file_type:
            return file_type.split(":", 1)
        else:
            # If no group is specified, use the default group
            return self.domain.root.find("fei:defaultGroup", self.domain._namespaces).text, file_type

    def connect(self):
        ft_info = self.domain.get_file_type_info(self.group, self.type)
        if not ft_info:
            raise Exception(f"File type not found: {self.group}:{self.type}")

        if not ft_info.servers:
            raise Exception(f"No servers found for file type: {self.group}:{self.type}")

        self.server_info = ft_info.servers[0]

        print(f"Connecting to {self.server_info.host}:{self.server_info.port}...")
        self.socket = socket.create_connection((self.server_info.host, self.server_info.port))

        context = ssl.create_default_context()
        if self.trust_store:
            context.load_verify_locations(self.trust_store)
            context.verify_mode = ssl.CERT_REQUIRED
        else:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE

        self.ssl_socket = context.wrap_socket(self.socket, server_hostname=self.server_info.host)
        print("Connected.")

    def login(self, username, password):
        print(f"Logging in as {username}...")
        # The login command is 'auth <username> <password>'
        # The server responds with '0: <token>' on success
        response = self.send_request(f"auth {username} {password}")
        if response.startswith("0:"):
            self.token = response.split(":", 1)[1].strip()
            print("Logged in.")
        else:
            raise Exception(f"Login failed: {response}")

    def subscribe(self):
        print("Subscribing...")

        last_timestamp = None
        if self.restart:
            try:
                with open(self._restart_file, "r") as f:
                    last_timestamp = f.read().strip()
            except FileNotFoundError:
                pass

        command = f"subscribe {self.group}:{self.type}"
        if last_timestamp:
            command += f" {last_timestamp}"

        response = self.send_request(command)
        if response.startswith("0:"):
            print("Subscribed.")
        else:
            raise Exception(f"Subscription failed: {response}")

    def listen(self):
        print("Listening for file notifications...")
        while True:
            response = self.read_line()
            if not response:
                break
            result = Result.from_string(response)
            print(result)
            if result.name:
                print(f"Downloading {result.name}...")
                self.send_command(f"get {result.name}")
                get_response = self.read_line()
                if get_response.startswith("0:put"):
                    response_parts = get_response.split(" ", 1)[1].split("\t")
                    filename = response_parts[0]
                    file_size = int(response_parts[1])
                    self.send_command(f"0:Proceed with transfer of '{filename}'")
                    with open(os.path.join(self.output_dir, result.name), "wb") as f:
                        data_read = 0
                        while data_read < file_size:
                            chunk = self.ssl_socket.recv(min(file_size - data_read, 1024))
                            if not chunk:
                                raise Exception("Socket connection broken")
                            f.write(chunk)
                            data_read += len(chunk)
                    print(f"Downloaded {result.name}.")
                    if self.restart:
                        with open(self._restart_file, "w") as f:
                            f.write(result.mod_time)
                else:
                    print(f"Failed to download {result.name}: {get_response}")

    def send_command(self, command):
        self.ssl_socket.sendall(f"{command}\n".encode())

    def read_line(self):
        line = ""
        while not line.endswith("\n"):
            line += self.ssl_socket.recv(1).decode()
        return line.strip()

    def send_request(self, request):
        self.send_command(request)
        return self.read_line()

    def close(self):
        if self.ssl_socket:
            self.ssl_socket.close()
        if self.socket:
            self.socket.close()
        print("Connection closed.")


def main():
    """
    Main function for the fei5subscribe command.
    """
    parser = argparse.ArgumentParser(
        description="FEI5 Subscribe Client",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    parser.add_argument(
        "filetype",
        help="The file type to subscribe to, in the format <server_group>:<type>",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Restart the subscription from the last known file.",
    )
    parser.add_argument(
        "-o", "--output",
        default=".",
        help="The output directory for downloaded files.",
    )
    parser.add_argument(
        "-u", "--user",
        required=True,
        help="The username to use for authentication.",
    )
    parser.add_argument(
        "-p", "--password",
        required=True,
        help="The password to use for authentication.",
    )
    parser.add_argument(
        "--trust-store",
        help="The path to the SSL trust store.",
    )
    parser.add_argument(
        "--domain",
        default="domain.xml",
        help="The path to the domain file.",
    )
    args = parser.parse_args()

    client = Fei5Client(
        args.domain,
        args.filetype,
        args.trust_store,
        restart=args.restart,
        output_dir=args.output,
    )
    try:
        client.connect()
        client.login(args.user, args.password)
        client.subscribe()
        client.listen()
    except (socket.error, ssl.SSLError) as e:
        print(f"A network error occurred: {e}")
    except argparse.ArgumentError as e:
        print(f"An argument error occurred: {e}")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
    finally:
        client.close()


if __name__ == "__main__":
    main()

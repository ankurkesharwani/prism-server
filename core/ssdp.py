"""SSDP: how players find the server on the network without being told its address.

SSDP (Simple Service Discovery Protocol) is HTTP-formatted text sent over UDP
to the multicast address 239.255.255.250, port 1900. Every UPnP device on the
LAN listens there. Two kinds of message matter:

* **NOTIFY** (we send, unasked): "ssdp:alive, I'm a MediaServer, my description
  is at http://192.168.0.9:8200/description.xml". Sent at startup and every
  minute; "ssdp:byebye" on shutdown.
* **M-SEARCH** (a player sends): "is there a MediaServer out there?" We answer
  each matching search directly (unicast) to the player with our LOCATION.

Either way, the player ends up with the LOCATION URL and fetches the device
description over normal HTTP. See docs/03-discovery-ssdp.md.
"""

import logging
import socket
import threading
import time
from email.utils import formatdate

from .constants import CDS_TYPE, CMS_TYPE, DEVICE_TYPE, SERVER_ID

log = logging.getLogger("tagdlna")


class SSDP:
    MULTICAST_ADDRESS = ("239.255.255.250", 1900)
    ANNOUNCE_EVERY_SECONDS = 60  # well within the max-age=1800 we promise

    def __init__(self, ip, http_port, udn):
        """
        ip:        our LAN address, put in the LOCATION URL players will open
        http_port: the HTTP server's port
        udn:       "uuid:<device uuid>", the device's unique name
        """
        self.ip, self.udn = ip, udn
        self.location = f"http://{ip}:{http_port}/description.xml"
        # We answer searches for, and announce, each of these "notification types".
        self.targets = ["upnp:rootdevice", udn, DEVICE_TYPE, CDS_TYPE, CMS_TYPE]
        self.stopped = threading.Event()
        self.sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        # TTL 2: multicast may cross at most one router (UPnP recommends a small TTL).
        self.sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        try:
            # Send multicast out of the interface that has our LAN address.
            self.sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
        except OSError:
            pass

    def unique_service_name(self, target):
        """The USN for a target: the device's UDN, plus "::<type>" for anything but the UDN itself."""
        return self.udn if target == self.udn else f"{self.udn}::{target}"

    def start(self):
        threading.Thread(target=self._listen_for_searches, daemon=True).start()
        threading.Thread(target=self._announce_periodically, daemon=True).start()

    def stop(self):
        self.stopped.set()
        self._notify("ssdp:byebye")  # tell players we're gone so they drop us right away

    def _listen_for_searches(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        # Other UPnP software on this computer may also listen on port 1900; share it.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        try:
            listener.bind(("", 1900))
        except OSError as error:
            log.error("Cannot listen on UDP port 1900 (%s); players may not find the server automatically.", error)
            return
        # Join the multicast group, preferably on our LAN interface.
        for interface_ip in (self.ip, "0.0.0.0"):
            try:
                listener.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                    socket.inet_aton(self.MULTICAST_ADDRESS[0]) + socket.inet_aton(interface_ip))
                break
            except OSError:
                continue
        while not self.stopped.is_set():
            try:
                data, sender_address = listener.recvfrom(8192)
                self._handle_packet(data, sender_address)
            except Exception as error:
                log.debug("SSDP error: %s", error)

    def _handle_packet(self, data, sender_address):
        """Answer an M-SEARCH if it's looking for something we are. Everything else is ignored."""
        lines = data.decode("utf-8", "replace").splitlines()
        if not lines or not lines[0].upper().startswith("M-SEARCH"):
            return  # e.g. other devices' NOTIFY messages
        headers = {}
        for line in lines[1:]:
            name, colon, value = line.partition(":")
            if colon:
                headers[name.strip().upper()] = value.strip()
        search_target = headers.get("ST", "")
        if search_target == "ssdp:all":
            matching = self.targets
        elif search_target in self.targets:
            matching = [search_target]
        else:
            return
        log.debug("M-SEARCH from %s for %s", sender_address[0], search_target)
        for target in matching:
            reply = ("HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\n"
                     f"DATE: {formatdate(usegmt=True)}\r\nEXT:\r\nLOCATION: {self.location}\r\n"
                     f"SERVER: {SERVER_ID}\r\nST: {target}\r\nUSN: {self.unique_service_name(target)}\r\n"
                     "Content-Length: 0\r\n\r\n")
            try:
                self.sender.sendto(reply.encode(), sender_address)  # unicast, straight back to the player
            except OSError:
                pass

    def _notify(self, notification_subtype):
        """Multicast a NOTIFY ("ssdp:alive" or "ssdp:byebye") for each of our targets."""
        for target in self.targets:
            message = ("NOTIFY * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nCACHE-CONTROL: max-age=1800\r\n"
                       f"LOCATION: {self.location}\r\nNT: {target}\r\nNTS: {notification_subtype}\r\n"
                       f"SERVER: {SERVER_ID}\r\nUSN: {self.unique_service_name(target)}\r\n\r\n")
            try:
                self.sender.sendto(message.encode(), self.MULTICAST_ADDRESS)
            except OSError as error:
                log.debug("SSDP notify failed: %s", error)

    def _announce_periodically(self):
        # UDP can drop packets, so the first announcement is sent three times.
        for _ in range(3):
            if self.stopped.is_set():
                return
            self._notify("ssdp:alive")
            time.sleep(1)
        while not self.stopped.wait(self.ANNOUNCE_EVERY_SECONDS):
            self._notify("ssdp:alive")

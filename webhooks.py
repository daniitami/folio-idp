"""Direct HTTPS webhook transport. No proxies, redirects or arbitrary headers."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
from urllib.parse import urlsplit


class UnsafeDestination(ValueError):
    pass


def destination(url):
    error = UnsafeDestination("Use a public HTTPS hostname on port 443 without credentials or fragments.")
    if not url or not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise error
    if any(c in url for c in "\\#@"):
        raise error
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.netloc.lower() not in (host,host+":443")
            or len(host)>253 or "." not in host or not host.split(".")[-1].isalpha()
            or host.endswith((".localhost",".local",".internal",".lan",".home",".arpa"))
            or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                   for part in host.split("."))):
        raise error
    return host, (parsed.path or "/") + ("?"+parsed.query if parsed.query else "")


def resolve(host):
    # Resolve once per attempt. Never pass the hostname to a second resolver.
    answers = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    if not answers:
        raise OSError("Resolution failed")
    for family, _, _, _, address in answers:
        ip = ipaddress.ip_address(address[0])
        if (family not in (socket.AF_INET,socket.AF_INET6) or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                    or ip not in ipaddress.ip_network("2000::/3")))):
            raise UnsafeDestination("Destination is not public.")
    return answers[0]


class PublicConnection(http.client.HTTPSConnection):
    def connect(self):
        family, kind, proto, _, address = resolve(self.host)
        raw = socket.socket(family,kind,proto)
        try:
            raw.settimeout(self.timeout)
            raw.connect(address)
            self.sock = self._context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def deliver(url, credential, payload, event_id):
    host, path = destination(url)
    headers = {"Content-Type":"application/json", "Idempotency-Key":event_id,
               "User-Agent":"Folio/1", "Connection":"close"}
    if credential:
        headers["Authorization"] = "Bearer "+credential
    client = PublicConnection(host, timeout=10, context=ssl.create_default_context())
    try:
        client.request("POST",path,json.dumps(payload,allow_nan=False).encode(),headers)
        response = client.getresponse()
        remote = response.getheader("X-Record-ID","")
        return response.status, remote if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}",remote) else None
    finally:
        client.close()

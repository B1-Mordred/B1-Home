"""Site-specific JARVIS terminal. No OS/browser trust store or LAN enrollment."""
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import sys
import tempfile
import threading
import time

BASE = Path(__file__).resolve().parent
PORT = 8843
LAN = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def station(digest):
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Ungültige CA-Prüfsumme")
    return "jarvis-" + digest[:16] + ".local"


def certificate(folder, digest):
    station(digest)
    path = folder / "ca.crt"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
        raise ValueError("Öffentliche CA fehlt")
    with path.open("rb") as stream:
        pem = stream.read(16385)
    if len(pem) > 16384 or hashlib.sha256(pem).hexdigest() != digest:
        raise ValueError("Die CA-Datei passt nicht zu diesem Paket")
    text = pem.decode("ascii")
    trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    trust.minimum_version = ssl.TLSVersion.TLSv1_2
    trust.load_verify_locations(cadata=text)
    roots = trust.get_ca_certs(binary_form=True)
    if len(roots) != 1 or ssl.DER_cert_to_PEM_cert(roots[0]) != text:
        raise ValueError("Genau eine öffentliche CA erforderlich")
    return pem, trust


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        tmp = Path(pending.name)
        try:
            pending.write(data)
            pending.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def install(source, destination, name, digest, confirm):
    if name != station(digest):
        raise ValueError("B1-Name und Zertifikat stimmen nicht überein")
    pem, _ = certificate(source, digest)
    target = destination / digest
    if target.is_symlink():
        raise ValueError("Ungeeigneter Installationsordner")
    # Keep old profiles and trust anchors isolated, even after a CA change.
    try:
        known = certificate(target, digest)[0] == pem
    except (OSError, ValueError):
        known = False
    if not known and not confirm(name, digest):
        return False
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    write(target / "room.py", (source / "room.py").read_bytes())
    write(target / "ca.crt", pem)
    return True


def probe(name, trust):
    # Re-resolve on each attempt. A LAN address is a route, never an identity.
    ips = {row[4][0] for row in socket.getaddrinfo(name, PORT, socket.AF_INET, socket.SOCK_STREAM)}
    for ip in sorted(ips)[:16]:
        if not any(ipaddress.ip_address(ip) in net for net in LAN):
            continue
        try:
            with socket.create_connection((ip, PORT), timeout=5) as raw:
                with trust.wrap_socket(raw, server_hostname=name) as link:
                    leaf = link.getpeercert(binary_form=True)
                    link.sendall((f"GET /.well-known/b1-terminal HTTP/1.1\r\nHost: {name}:{PORT}\r\n"
                                  "Connection: close\r\n\r\n").encode("ascii"))
                    with http.client.HTTPResponse(link) as response:
                        response.begin()
                        if (leaf and response.status == 200 and json.loads(response.read(4097)) ==
                                {"service": "b1-jarvis", "version": 1, "name": name}):
                            return leaf
                        raise ValueError("Kein passendes Terminal")
        except ssl.SSLError:
            raise
        except OSError:
            continue
    raise ConnectionError("Kein lokales B1")


def launch():
    from PyQt6.QtCore import QCoreApplication, QEvent, QLockFile, Qt, QTimer, QUrl, pyqtSignal
    from PyQt6.QtGui import QKeySequence, QShortcut
    from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QMessageBox
    from PyQt6.QtWebEngineCore import (QWebEngineCertificateError, QWebEnginePage, QWebEngineProfile,
                                         QWebEngineSettings, QWebEngineUrlRequestInterceptor)
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    app = QApplication(["JARVIS Terminal"])
    app.setApplicationName("JARVIS Terminal")

    def confirm(site, fingerprint):
        groups = " ".join(fingerprint[i:i+8] for i in range(0, 64, 8))
        return QMessageBox.question(
            None, "JARVIS · Terminal einrichten",
            f"{site}\n\nSHA-256 der CA-Datei\n{groups}\n\n"
            "Stammt das Paket aus einem vertrauenswürdigen Download deines B1 "
            "oder hast du den Wert direkt auf B1 verglichen? Nur dann fortfahren. "
            "Dieses Zertifikat gilt ausschließlich für das JARVIS-Terminal.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    try:
        if len(sys.argv) == 5 and sys.argv[1] == "--install":
            return 0 if install(BASE, Path(sys.argv[2]), sys.argv[3], sys.argv[4], confirm) else 2
        if len(sys.argv) != 3 or sys.argv[1] != "--run":
            raise ValueError("Paketstarter verwenden")
        digest = sys.argv[2]
        name = station(digest)
        _, trust = certificate(BASE, digest)
    except (OSError, ValueError):
        QMessageBox.warning(None, "JARVIS", "Installation oder Terminal-CA ungültig. Bitte das Paket von B1 erneut prüfen.")
        return 2

    lock = QLockFile(str(BASE / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(None, "JARVIS", "Terminal läuft bereits oder Profil ist gesperrt.")
        return 0

    def allowed(url):
        return (url.scheme() == "https" and url.host() == name and
                url.port() == PORT and not url.userInfo())

    class Boundary(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, request):
            url = request.requestUrl()
            if url.scheme() not in ("data", "blob", "about") and not allowed(url):
                request.block(True)

    class Window(QMainWindow):
        checked = pyqtSignal(bytes, str)

        def __init__(self):
            super().__init__()
            self.setWindowTitle("JARVIS Terminal")
            self.notice = QLabel()
            self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.notice.setStyleSheet("background:#04101f;color:#abeaff;font:18px sans-serif")
            self.setCentralWidget(self.notice)
            self.view = None
            self.leaf = b""
            self.busy = False
            self.closing = False
            self.failures = []
            self.retry = QTimer(self)
            self.retry.setSingleShot(True)
            self.retry.timeout.connect(self.check)
            self.checked.connect(self.ready)
            self.f11 = QShortcut(QKeySequence("F11"), self)
            self.f11.activated.connect(lambda: self.showNormal() if self.isFullScreen() else self.showFullScreen())
            self.check()

        def check(self):
            if self.busy or self.closing:
                return
            self.busy = True
            if not self.view:
                self.notice.setText(f"J A R V I S\n\nSuche {name} …")

            def worker():
                try:
                    result = probe(name, trust), ""
                except (ssl.SSLError, ValueError):
                    result = b"", "Zertifikat oder B1-Identität abgelehnt. Uhrzeit und Paket prüfen."
                except (OSError, http.client.HTTPException, RecursionError):
                    result = b"", "B1 im lokalen Netz nicht erreichbar."
                if not self.closing:
                    self.checked.emit(*result)

            try:
                threading.Thread(target=worker, daemon=True).start()
            except (OSError, RuntimeError):
                self.ready(b"", "Verbindungsprüfung aktuell nicht möglich.")

        def ready(self, leaf, error):
            self.busy = False
            if self.closing:
                return
            self.leaf = leaf
            if error:
                if self.view:
                    self.statusBar().show()
                    self.statusBar().showMessage(error + " Neuer Versuch in 15 Sekunden.")
                else:
                    self.notice.setText("J A R V I S\n\n" + error + "\nNeuer Versuch in 15 Sekunden.")
                self.retry.start(15000)
                return
            if not self.view:
                self.open_view()
            else:
                self.statusBar().hide()
            self.view.setUrl(QUrl(f"https://{name}:{PORT}/"))

        def open_view(self):
            self.profile = QWebEngineProfile(digest, app)
            self.profile.setPersistentStoragePath(str(BASE / "profile"))
            self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
            self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
            if hasattr(self.profile, "setPersistentPermissionsPolicy"):
                self.profile.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.StoreInMemory)
            self.scope = Boundary(self.profile)
            self.profile.setUrlRequestInterceptor(self.scope)
            self.view = QWebEngineView(self)
            self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            page = QWebEnginePage(self.profile, self.view)
            self.view.setPage(page)
            for attr, enabled in (("PlaybackRequiresUserGesture", False), ("JavascriptCanOpenWindows", False),
                                  ("LocalContentCanAccessFileUrls", False), ("LocalContentCanAccessRemoteUrls", False),
                                  ("WebRTCPublicInterfacesOnly", True)):
                page.settings().setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), enabled)
            page.certificateError.connect(self.validate)
            if hasattr(page, "permissionRequested"):
                page.permissionRequested.connect(self.permission)
            else:
                page.featurePermissionRequested.connect(self.legacy_permission)
            page.renderProcessTerminated.connect(self.stopped)
            self.view.loadFinished.connect(self.loaded)
            self.setCentralWidget(self.view)

        def validate(self, error):
            # Qt uses the platform trust list. Authorize only the exact leaf
            # just verified with our isolated CA, hostname, dates and TLS rules.
            chain = error.certificateChain()
            if (self.leaf and error.type() == QWebEngineCertificateError.Type.CertificateAuthorityInvalid
                    and error.isOverridable() and allowed(error.url()) and chain
                    and not chain[0].isBlacklisted() and bytes(chain[0].toDer()) == self.leaf):
                error.acceptCertificate()
            else:
                error.rejectCertificate()

        def microphone(self, url):
            return allowed(url) and QMessageBox.question(
                self, "Mikrofon", "Darf JARVIS das Mikrofon während dieser Sitzung nutzen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

        def permission(self, permission):
            if permission.permissionType().name == "MediaAudioCapture" and self.microphone(permission.origin()):
                permission.grant()
            else:
                permission.deny()

        def legacy_permission(self, url, feature):
            policy = QWebEnginePage.PermissionPolicy
            grant = feature.name == "MediaAudioCapture" and self.microphone(url)
            self.view.page().setFeaturePermission(url, feature,
                policy.PermissionGrantedByUser if grant else policy.PermissionDeniedByUser)

        def loaded(self, ok):
            if not self.closing and not ok and not self.retry.isActive():
                self.retry.start(11000)

        def stopped(self, reason, code):
            if self.closing or reason == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
                return
            now = time.monotonic()
            self.failures = [t for t in self.failures if now-t < 120] + [now]
            if len(self.failures) <= 2:
                self.retry.start(2500)
            else:
                self.retry.stop()
                QMessageBox.warning(self, "JARVIS", "Webansicht mehrfach beendet. Bitte Speicherplatz prüfen.")
                self.close()

        def closeEvent(self, event):
            self.closing = True
            self.retry.stop()
            super().closeEvent(event)

    window = Window()
    window.showFullScreen()
    code = app.exec()
    window.closing = True
    if window.view:
        window.view.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return code


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(launch())
    except ImportError:
        sys.exit("Python mit PyQt6 und PyQt6-WebEngine erforderlich. Siehe Anleitung.md.")

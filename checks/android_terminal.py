"""Offline SDK check. Only temporary synthetic Android identities are used."""
import hashlib
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from xml.etree import ElementTree
import zipfile


ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "terminals/android"
IP = "192.168.10.32"

PROBE = r"""
package de.b1home.terminal;
import java.net.InetAddress;

public class Probe {
    public static void main(String[] args) throws Exception {
        String instance = Station.HOST.split("[.]")[0];
        InetAddress lan = InetAddress.getByAddress(new byte[]{10, 4, 3, 2});
        assert "10.4.3.2".equals(Site.resolved(instance.toUpperCase(), 8843, lan));
        assert Site.resolved("other", 8843, lan) == null;
        assert Site.resolved(instance, 443, lan) == null;
        assert Site.resolved(instance, 8843, null) == null;
        assert Site.resolved(instance, 8843, InetAddress.getByAddress(new byte[]{8,8,8,8})) == null;
        assert Site.origin(Station.HOST).equals(Station.ORIGIN);
        assert Site.origin(Station.FALLBACK).equals("https://192.168.10.32:8843");
        for (String host : new String[]{"172.16.0.1", "172.31.255.1", "10.1.2.3", "192.168.1.1"})
            assert Site.privateAddress(host);
        for (String host : new String[]{"", null, "127.0.0.1", "::1", "10.0.0.256", "10.1.2.03",
                "10.0.0.1@other", "172.32.0.1", "172.15.0.1", "192.167.1.1", "other.local"}) {
            try { Site.origin(host); throw new AssertionError(host); }
            catch (IllegalArgumentException expected) {}
        }
        assert Site.local("https", Station.AUTHORITY, Station.ORIGIN);
        assert !Site.local("http", Station.AUTHORITY, Station.ORIGIN);
        assert !Site.local("https", Station.HOST, Station.ORIGIN);
        assert !Site.local("https", "name@" + Station.AUTHORITY, Station.ORIGIN);
        assert !Site.local("https", Station.FALLBACK + ":8843", Station.ORIGIN);
        assert Site.image("content", "image/jpeg") && Site.image("content", "image/png");
        assert !Site.image("file", "image/png") && !Site.image("content", "image/svg+xml");
        assert !Site.image("https", "image/jpeg") && !Site.image("content", null);

        Navigation page = new Navigation();
        int old = page.id();
        page.reset();
        int current = page.id();
        assert !page.pending(old) && page.pending(current) && !page.ready();
        page.complete();
        assert page.ready() && !page.pending(current);
        page.reset();
        assert !page.pending(current) && !page.ready();
    }
}
"""


def check(folder, sdk):
    tools = sdk / "build-tools/35.0.0"
    jar = sdk / "platforms/android-35/android.jar"

    def run(*cmd, password=None):
        return subprocess.run(cmd, check=True, cwd=folder, stdout=subprocess.PIPE,
                              input=password, env={**os.environ, "HOME": str(folder)}).stdout

    # Separate CA and signing key. Never open a developer's personal keystore.
    password = secrets.token_hex(24).encode() + b"\n"
    for alias in ("root", "test"):
        run("keytool", "-genkeypair", "-alias", alias, "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "2", "-dname", "CN=Test " + alias, "-ext", "BC=ca:" + str(alias == "root").lower(),
            "-storetype", "PKCS12", "-keystore", alias + ".p12", password=password * 2)
    run("keytool", "-exportcert", "-rfc", "-alias", "root", "-keystore", "root.p12",
        "-file", "ca.crt", password=password)
    signer = run("keytool", "-exportcert", "-alias", "test", "-keystore", "test.p12", password=password)
    ca = (folder / "ca.crt").read_text().strip().encode("ascii") + b"\n"
    host = b"jarvis-" + hashlib.sha256(ca).hexdigest()[:16].encode() + b".local"
    run("sh", ANDROID / "build.sh", IP, "ca.crt", "test.p12", "test.apk", password=password)
    run(tools / "zipalign", "-c", "4", "test.apk")
    verified = run(tools / "apksigner", "verify", "--verbose", "--print-certs", "test.apk")
    assert hashlib.sha256(signer).hexdigest().encode() in verified and b"Number of signers: 1" in verified
    info = run(tools / "aapt2", "dump", "badging", "test.apk")
    assert b"launchable-activity: name='de.b1home.terminal.Terminal'" in info
    assert b"minSdkVersion:'28'" in info and b"targetSdkVersion:'35'" in info
    app = ElementTree.parse(ANDROID / "AndroidManifest.xml").find("application")
    android = "{http://schemas.android.com/apk/res/android}"
    assert app.get(android + "allowBackup") == app.get(android + "usesCleartextTraffic") == "false"
    assert app.get(android + "networkSecurityConfig") == "@xml/trust"
    trust = ElementTree.parse(ANDROID / "trust.xml")
    assert trust.find("base-config").get("cleartextTrafficPermitted") == "false"
    assert [entry.get("src") for entry in trust.iter("certificates")] == ["@raw/b1ca"]
    with zipfile.ZipFile(folder / "test.apk") as apk:
        assert apk.testzip() is None and apk.read("res/raw/b1ca.crt") == ca
        assert all(not name.endswith((".key", ".p12", ".pass")) for name in apk.namelist())
        dex = apk.read("classes.dex")
        assert host in dex and IP.encode() in dex

    (folder / "res/raw").mkdir(parents=True)
    run("python3", ANDROID.parent / "provision.py", IP, "ca.crt", ".", "android")
    (folder / "Probe.java").write_text(PROBE)
    run("javac", "--release", "11", "-cp", jar, "-d", ".", "Station.java", ANDROID / "Terminal.java", "Probe.java")
    run("java", "-ea", "-cp", ".", "de.b1home.terminal.Probe")
    for bad in ("127.0.0.1", "8.8.8.8", "192.168.10.32:8843"):
        invalid = subprocess.run(["python3", ANDROID.parent / "provision.py", bad, "ca.crt", ".", "android"],
                                 cwd=folder, capture_output=True)
        assert invalid.returncode and b"ValueError" in invalid.stderr


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Prüfung ohne -O starten")
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp), Path(os.environ["ANDROID_HOME"]).resolve())
    print("Android · APK, Signatur, CA, Erkennung, Seitenwechsel und Eingabegrenzen geprüft")

#!/bin/sh
# Install in the current desktop account. No system or trust store changes.
set -eu
umask 077
cfg=${XDG_CONFIG_HOME:-"$HOME/.config"}
data=${XDG_DATA_HOME:-"$HOME/.local/share"}/jarvis-terminal
entry="$cfg/autostart/jarvis-terminal.desktop"
case ${1:-} in
  --remove)
    rm -f "$entry"
    echo "Autostart entfernt. Kopplung am B1 bei Bedarf widerrufen."
    exit ;;
  --run)
    host=$(cat "$data/address")
    station=$(cat "$data/station") ;;
  *) host=${1:-}; station=${2:-} ;;
esac
browser=$(command -v chromium || command -v chromium-browser || command -v google-chrome) ||
    { echo "Chromium fehlt" >&2; exit 1; }
python3 - "$host" "$station" "$data" "$entry" "$browser" "$0" "${1:-}" <<'PY'
import ipaddress,json,os,pathlib,re,shutil,socket,subprocess,sys,time
host,station,folder,desktop,browser,source,mode=sys.argv[1:]
data=pathlib.Path(folder)
entry=pathlib.Path(desktop)
pattern=r"jarvis-[0-9a-f]{16}\.local"
def private(raw):
    ip=ipaddress.IPv4Address(raw)
    return any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
if (host and not private(host)) or (station and not re.fullmatch(pattern,station)):
    raise SystemExit("Private IPv4-Adresse oder lokaler JARVIS-Name erforderlich")
if mode!="--run":
    start=data/"start.sh"
    if not start.is_absolute() or any(c in str(start) for c in '\n\r"\\$`%'):
        raise SystemExit("Ungeeigneter Autostartpfad")
    data.mkdir(mode=0o700,parents=True,exist_ok=True)
    entry.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(pathlib.Path(source).with_name("search.html"),data/"search.html")
    shutil.copyfile(source,start);start.chmod(0o700)
    (data/"address").write_text(host+"\n")
    (data/"station").write_text(station+"\n")
    entry.write_text('[Desktop Entry]\nType=Application\nName=JARVIS Terminal\n'
                     f'Exec="{start}" --run\nTerminal=false\n')
    print("Autostart eingerichtet. Sofort starten mit",start,"--run")
    sys.exit()

def discover():
    found=set()
    try:
        proc=subprocess.run(["avahi-browse","-prt","_b1-jarvis._tcp"],timeout=5,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=False)
        for line in proc.stdout[:65536].decode("utf8","ignore").splitlines():
            row=line.split(";")
            if len(row)<9 or row[0]!="=" or row[2]!="IPv4" or row[4:6]!=["_b1-jarvis._tcp","local"]:continue
            name=row[6].rstrip(".").lower()
            try:
                if row[8]=="8843" and re.fullmatch(pattern,name) and row[3]+".local"==name and private(row[7]):
                    found.add(name)
            except ValueError:pass
    except (OSError,subprocess.TimeoutExpired):pass
    # A site package also works without avahi-utils when the OS resolves .local.
    target=station or host
    if target and target not in found:
        try:
            ip=socket.gethostbyname(target)
            if private(ip):
                with socket.create_connection((ip,8843),timeout=2):found.add(target)
        except OSError:pass
    return sorted(found)[:16]

def publish(names):
    pending=data/("routes."+str(os.getpid()))
    pending.write_text("stations("+",".join(map(json.dumps,(station or host,host,names)))+");")
    pending.replace(data/"routes.js")
publish([])
child=subprocess.Popen([browser,"--user-data-dir="+str(data/"profile"),"--no-first-run",
    "--no-default-browser-check","--disable-background-networking","--disable-sync",
    "--kiosk",(data/"search.html").as_uri()])
while child.poll() is None:
    publish(discover())
    try:child.wait(timeout=6)
    except subprocess.TimeoutExpired:pass
sys.exit(child.returncode)
PY

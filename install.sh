#!/bin/bash
# Installe le pilote du capteur d'empreinte Goodix GXFP3200 (puce 0x220F) de l'Unowhy Y13 de 2020.
# Ne marche pas sur les Y13 plus récents (le script le détecte et n'installe rien).
#
# Ce que fait ce script :
#   1. installe de quoi compiler (build-essential, libfprint-2-tod-dev) et fprintd ;
#   2. compile le pilote (module "TOD" chargé par le libfprint d'Ubuntu / Mint) ;
#   3. branche le capteur sur spidev (règle udev) ;
#   4. lit l'identifiant de la puce et s'arrête en annulant tout si ce n'est pas une 0x220F ;
#   5. installe le module et redémarre fprintd.
# Le libfprint du système n'est pas remplacé. PAM n'est pas modifié (voir le README).
#
# Usage : sudo ./install.sh
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "Lance ce script avec sudo : sudo ./install.sh"; exit 1; }
cd "$(dirname "$0")"

D=/sys/bus/spi/devices/spi-GXFP3200:00
REGLE=data/60-goodixmilan-spidev.rules
REGLE_DEST=/etc/udev/rules.d/60-goodixmilan-spidev.rules

[ -e "$D" ] || { echo "Capteur GXFP3200 introuvable ($D) : ce PC n'a pas ce capteur."; exit 1; }

annuler_spidev() {
  rm -f "$REGLE_DEST"
  udevadm control --reload
  [ -e "$D/driver" ] && echo spi-GXFP3200:00 > "$D/driver/unbind" || true
  [ -e "$D/driver_override" ] && echo > "$D/driver_override" || true
}

echo "== 1/5 Dépendances"
apt-get install -y -qq build-essential pkg-config libfprint-2-tod-dev fprintd libpam-fprintd >/dev/null

echo "== 2/5 Compilation"
# compiler en tant qu'utilisateur pour ne pas laisser de fichiers appartenant à root
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then
  sudo -u "$SUDO_USER" make -s
else
  make -s
fi

echo "== 3/5 Branchement du capteur sur spidev"
install -D -m 644 "$REGLE" "$REGLE_DEST"
udevadm control --reload
if [ -e "$D/driver" ] && [ "$(basename "$(readlink "$D/driver")")" != spidev ]; then
  echo "Le capteur est déjà pris par un autre pilote ($(basename "$(readlink "$D/driver")")). Arrêt."
  exit 1
fi
[ -e "$D/driver" ] || udevadm trigger --action=add "$D"
for _ in $(seq 50); do ls "$D/spidev" >/dev/null 2>&1 && break; sleep 0.1; done
if ! ls "$D/spidev" >/dev/null 2>&1; then
  echo "   La règle udev n'a pas suffi, branchement direct..."
  { modprobe spidev && echo spidev > "$D/driver_override" \
      && echo spi-GXFP3200:00 > /sys/bus/spi/drivers/spidev/bind; } || true
  for _ in $(seq 30); do ls "$D/spidev" >/dev/null 2>&1 && break; sleep 0.1; done
fi
NOEUD=$(ls "$D/spidev" 2>/dev/null | head -1 || true)
if [ -z "$NOEUD" ]; then
  echo "Le capteur n'a pas pu être branché sur spidev. Rien n'a été installé."
  annuler_spidev
  exit 1
fi
echo "   OK : /dev/$NOEUD"

echo "== 4/5 Vérification de la puce"
systemctl stop fprintd.service 2>/dev/null || true
# Même lecture que le pilote : registre 0x0000, 4 octets (F0 00 00, puis F1 + lecture).
ID=$(python3 -I - "/dev/$NOEUD" <<'PY'
import ctypes, fcntl, os, struct, sys

fd = os.open(sys.argv[1], os.O_RDWR)
fcntl.ioctl(fd, 0x40016B01, struct.pack('B', 0))   # SPI_IOC_WR_MODE = 0
fcntl.ioctl(fd, 0x40016B03, struct.pack('B', 8))   # SPI_IOC_WR_BITS_PER_WORD = 8
keep = []

def message(parts):
    desc = b''
    for tx, rxlen in parts:
        if tx is not None:
            b = ctypes.create_string_buffer(tx, len(tx))
            desc += struct.pack('=QQIIHBBBBBB', ctypes.addressof(b), 0, len(tx), 0, 0, 8, 0, 0, 0, 0, 0)
        else:
            b = ctypes.create_string_buffer(rxlen)
            desc += struct.pack('=QQIIHBBBBBB', 0, ctypes.addressof(b), rxlen, 0, 0, 8, 0, 0, 0, 0, 0)
        keep.append(b)
    fcntl.ioctl(fd, 0x40006B00 | ((32 * len(parts)) << 16), desc)   # SPI_IOC_MESSAGE(n)
    return keep[-1].raw

message([(b'\xF0\x00\x00', 0)])
b = message([(b'\xF1', 0), (None, 4)])
message([(b'\xC0', 0)])                                # retour au repos
os.close(fd)
print('0x%08x' % (b[2] << 24 | b[3] << 16 | b[0] << 8 | b[1]))
PY
) || { echo "Impossible de lire la puce par SPI. Rien n'a été installé."; annuler_spidev; exit 2; }
echo "   Puce : $ID"
case "$ID" in
  0x00220f*)
    echo "   Puce compatible (0x220Fxx, 80 x 64 pixels)."
    ;;
  *)
    echo "Ce pilote ne gère que la puce 0x220Fxx des Y13 de 2020, pas $ID. Rien n'a été installé."
    echo "Pour une autre variante, voir tools/diagnostic-capteur.sh et le README."
    annuler_spidev
    exit 2
    ;;
esac

echo "== 5/5 Installation du pilote"
make -s install
udevadm control --reload
systemctl restart fprintd.service
sleep 1
UTIL="${SUDO_USER:-root}"
if fprintd-list "$UTIL" 2>&1 | grep -q "Goodix Milan"; then
  echo "   OK : fprintd voit le capteur."
  echo
  echo "C'est installé. Enregistre ton doigt avec l'application « Empreintes digitales »"
  echo "(Fingwit, dans le menu de Linux Mint), ou dans un terminal :"
  echo "    fprintd-enroll -f right-index-finger      (16 appuis, décale un peu le doigt à chaque fois)"
else
  fprintd-list "$UTIL" 2>&1 | head -5
  echo "fprintd ne voit pas le capteur. Regarde : journalctl -u fprintd -b"
  exit 3
fi

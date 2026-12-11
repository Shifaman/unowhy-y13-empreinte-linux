#!/bin/bash
# Diagnostic du capteur d'empreinte Goodix GXFP3200 : branche le capteur sur spidev le temps
# du test, essaie plusieurs séquences de capture (tools/diagnostic-capteur.py), enregistre
# des images brutes, puis remet tout comme avant. N'installe rien.
#
# Utile pour une autre variante de puce que 0x220F. ATTENTION : les fichiers enregistrés
# contiennent des images de tes empreintes. Ne les publie pas (ni dans un ticket GitHub).
#
# Usage : sudo ./tools/diagnostic-capteur.sh   (fprintd doit être arrêté, le script s'en charge)
set -u
[ "$(id -u)" = 0 ] || { echo "Lance ce script avec sudo : sudo $0"; exit 1; }

ICI="$(cd "$(dirname "$0")" && pwd)"
D=/sys/bus/spi/devices/spi-GXFP3200:00
OUT="$ICI/resultats-$(date +%Y%m%d-%H%M%S)"
[ -e "$D" ] || { echo "Capteur GXFP3200 introuvable."; exit 1; }
mkdir -p "$OUT"

systemctl stop fprintd.service 2>/dev/null || true

DEJA=0
if [ -e "$D/driver" ]; then
  if [ "$(basename "$(readlink "$D/driver")")" = spidev ]; then DEJA=1
  else echo "Le capteur est pris par un autre pilote. Arrêt."; exit 1; fi
fi
if [ "$DEJA" = 0 ]; then
  modprobe spidev && echo spidev > "$D/driver_override" \
    && echo spi-GXFP3200:00 > /sys/bus/spi/drivers/spidev/bind
fi
for _ in $(seq 30); do ls "$D/spidev" >/dev/null 2>&1 && break; sleep 0.1; done
NOEUD=$(ls "$D/spidev" 2>/dev/null | head -1)

RC=1
if [ -n "$NOEUD" ]; then
  echo "Capteur branché : /dev/$NOEUD"
  python3 -I "$ICI/diagnostic-capteur.py" "/dev/$NOEUD" "$OUT"
  RC=$?
else
  echo "Le capteur n'a pas pu être branché sur spidev."
fi

# remettre comme avant
if [ "$DEJA" = 0 ]; then
  [ -e "$D/driver" ] && echo spi-GXFP3200:00 > /sys/bus/spi/drivers/spidev/unbind
  echo > "$D/driver_override"
fi
chown -R "${SUDO_USER:-root}": "$OUT"
echo "Résultats dans : $OUT"
exit $RC
